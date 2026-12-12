"""Read and edit the selected graph's prompt overlay using the bundled Core contract."""

from collections import Counter
from copy import deepcopy
from io import StringIO
from pathlib import PurePosixPath

from resolver.errors import ConfigResolverError
from resolver.prompt_policy import (
    BROKER_ROUTING_VARIABLES,
    STEP_FACTS,
    _step_variables,
    compose_prompt_policy,
)
from resolver.resource_schemas import PROMPT_VARIABLE_PATTERN, validate_prompt_registry
from ruamel.yaml import YAML

from .broker_policy import ID
from .configuration import ConfigError
from .graph_resources import CORE, MISSING, PACKAGE, GraphResources, Resource
from .import_source import local_path, mapping, resource_name
from .errors import FormError
from .package_write import save_files


SETTING = "promptRegistryFile"


def policy_fields(registry):
    return {
        name: registry[name]
        for name in ("systemPrompt", "steps", "rulePrompts")
        if name in registry
    }


def describe(item):
    return {
        "key": item.key,
        "text": item.text,
        "path": item.path,
        "registry": item.registry,
        "variables": item.entry.get("variables", []),
        "problem": item.problem,
        "origin": {CORE: "Core", PACKAGE: "Package", MISSING: "Unresolved"}[item.origin],
        "registration": "Package" if item.registration == PACKAGE else "Core",
    }


def markdown_references(value):
    # A directly configured Markdown file may also serve another purpose, e.g. competency questions.
    if isinstance(value, dict):
        for entry in value.values():
            yield from markdown_references(entry)
    elif isinstance(value, list):
        for entry in value:
            yield from markdown_references(entry)
    elif isinstance(value, str) and value.lower().endswith(".md"):
        yield value


class PromptWorkbench:
    def __init__(self, root, key):
        resources = self.resources = GraphResources(root, key)
        _, runtime, current, _, valid = resources.registries["prompts"]
        self.current = current
        self.registry = current or f"profiles/{key}/prompts/registry.yml"
        self.shared_registry = bool(
            current and resources.shared_registry(SETTING, current, runtime)
        )
        if self.shared_registry:
            self.registry = str(PurePosixPath(current).with_name(f"{key}-prompts.yml"))
        self.folder = str(PurePosixPath(self.registry).parent / "overrides" / key)
        self.read_only = not valid or resources.instance_prompts is None

        instance = resources.instance_prompts or {}
        self.rule_ids = set(resources.scenario_instructions)
        self.routers = {
            key: broker["router"]["prompt"]
            for key, broker in resources.defaults.get("modelBrokers", {}).items()
            if broker.get("router", {}).get("prompt")
            and any(task.get("strategy") == "routed" for task in broker.get("tasks", {}).values())
        }
        ordinary = {
            resources.system_prompt,
            *(row["prompt"] for rows in resources.steps.values() for row in rows),
        }
        self.hidden = self.rule_ids | (set(self.routers.values()) - ordinary)
        self.items = {}

        protected = set(resources.instance_paths["prompts"])
        protected.update(
            markdown_references(mapping(local_path(root, "config.yml").read_bytes(), "config.yml"))
        )
        uses = Counter(item.path for item in resources.items["prompts"].values())
        protected.update(path for path, count in uses.items() if count > 1)
        unresolved_folders = set()
        # Inspect the other registrations once. Relative references can span nested graph folders.
        siblings = {g.get(SETTING) for other, g in resources.profiles.items() if other != key} - {
            None,
            runtime,
        }
        for sibling in sorted(siblings):
            try:
                name = resource_name(sibling, (".yml", ".yaml"))
                layers = resources.layers(name)
                if all(raw is None for raw in layers):
                    unresolved_folders.add(PurePosixPath(name).parent)
                for raw in layers:
                    for entry in mapping(raw, name).get("prompts", {}).values():
                        protected.add(
                            str(PurePosixPath(name).parent / resource_name(entry["file"], (".md",)))
                        )
            except (FormError, AttributeError, KeyError, TypeError, OSError):
                unresolved_folders.add(PurePosixPath(sibling).parent)
        self.protected = protected
        runtime_entries = (
            mapping(resources.layers(runtime)[1], runtime).get("prompts", {}) if valid else {}
        )
        for pid, item in resources.items["prompts"].items():
            if pid in self.hidden:
                continue
            lower = None
            local = bool(current and pid in resources.graph_prompts.get("prompts", {}))
            if local and pid in instance.get("prompts", {}):
                inherited = Resource(pid, runtime, CORE, instance["prompts"][pid])
                if "file" in runtime_entries.get(pid, {}):
                    inherited.registration = PACKAGE
                resources.read_text(inherited, ".md")
                lower = describe(inherited)
            shared = item.path in protected or any(
                PurePosixPath(item.path).is_relative_to(parent) for parent in unresolved_folders
            )
            owned_file = (
                local
                and current == self.registry
                and item.origin == PACKAGE
                and not shared
                and not item.path.startswith("runtime/")
            )
            destination = item.path if owned_file else f"{self.folder}/{pid}.md"
            if not owned_file:
                # Never reuse an existing or already registered file for an override.
                index = 2
                while destination in protected or local_path(root, destination).exists():
                    destination = f"{self.folder}/{pid}-{index}.md"
                    index += 1
            resources.digest.update(destination.encode() + b"\0")
            self.items[pid] = dict(
                describe(item),
                local=local,
                inherited=lower,
                sharedFile=shared,
                sharedRegistration=local and self.shared_registry,
                destination=destination,
            )

    def state(self):
        r = self.resources
        return {
            "key": r.key,
            "label": r.graph.get("label", r.key),
            "revision": r.digest.hexdigest(),
            "registry": self.registry,
            "folder": self.folder,
            "items": self.items,
            "readOnly": self.read_only,
            "instance": {"steps": {}, "rulePrompts": {}, **policy_fields(r.instance_prompts or {})},
            "overlay": policy_fields(r.graph_prompts),
            "rulePromptIds": sorted(self.rule_ids),
            "routers": self.routers,
            "routerVariables": sorted(BROKER_ROUTING_VARIABLES),
            "reservedIds": sorted(
                set(r.items["prompts"]) | self.rule_ids | set(self.routers.values())
            ),
            "scenarios": list(r.scenario_locations),
            "issues": list(dict.fromkeys(r.issues)),
            "conditions": {step: sorted(facts) for step, facts in STEP_FACTS.items()},
            "stepVariables": {
                step: {when: sorted(_step_variables(step, when)) for when in ["", *sorted(facts)]}
                for step, facts in STEP_FACTS.items()
            },
        }

    def write(self, revision, changes, identity):
        r = self.resources
        if revision != r.digest.hexdigest():
            raise ConfigError("config_changed")
        if self.read_only:
            raise FormError(
                "Resolve the missing or invalid prompt registry before editing these instructions."
            )
        if not isinstance(changes, dict) or set(changes) - {
            "systemPrompt",
            "steps",
            "clearRulePrompts",
            "wording",
            "remove",
        }:
            raise FormError("Invalid prompt changes.")
        if not changes:
            return
        name = self.registry
        bundled, old = r.layers(name, track=False)
        if name != self.current and (
            bundled is not None
            or old is not None
            or r.shared_registry(SETTING, name, r.defaults[SETTING])
        ):
            raise FormError(f"The destination registry {name} is already in use.")
        yaml = YAML()
        yaml.preserve_quotes = True
        if self.current and name != self.current:
            registry = deepcopy(r.graph_prompts)
        else:
            registry = yaml.load(old) if old else {"schemaVersion": 1}
        if "systemPrompt" in changes:
            base = changes["systemPrompt"]
            if base is None:
                registry.pop("systemPrompt", None)
            elif isinstance(base, str) and base not in self.hidden:
                registry["systemPrompt"] = base
            else:
                raise FormError("Choose an available system prompt.")
        detached = r.detached.copy()
        if "clearRulePrompts" in changes:
            if changes["clearRulePrompts"] is not True or not registry.get("systemPrompt"):
                raise FormError(
                    "Choose the graph's system prompt before removing extra instructions."
                )
            inherited = {
                row["prompt"] for row in r.instance_prompts.get("rulePrompts", {}).values() if row
            }
            for scenario, binding in registry.pop("rulePrompts", {}).items():
                if (
                    binding
                    and (pid := binding["prompt"]) not in inherited
                    and pid in r.items["prompts"]
                ):
                    detached[pid] = {
                        "scenario": scenario,
                        "file": r.items["prompts"][pid].path,
                        "role": binding["role"],
                    }

        steps = changes.get("steps", {})
        if not isinstance(steps, dict) or set(steps) - STEP_FACTS.keys():
            raise FormError("Choose an available Assistant step.")
        for step, rows in steps.items():
            if rows is None:
                registry.get("steps", {}).pop(step, None)
            elif isinstance(rows, list) and all(
                isinstance(row, dict)
                and isinstance(row.get("prompt"), str)
                and row["prompt"] not in self.hidden
                for row in rows
            ):
                registry.setdefault("steps", {})[step] = rows
            else:
                raise FormError(f"Choose an available prompt for {step}.")

        texts, remove = changes.get("wording", {}), changes.get("remove", [])
        if (
            not isinstance(texts, dict)
            or not isinstance(remove, list)
            or not all(isinstance(pid, str) and ID.fullmatch(pid) for pid in [*texts, *remove])
            or set(remove) & texts.keys()
            or self.hidden.intersection([*texts, *remove])
        ):
            raise FormError("Choose an editable prompt and a unique ID for each new file.")
        if remove:
            policy = compose_prompt_policy(
                r.instance_prompts, registry, scenario_ids=r.scenario_locations
            )
            assigned = {
                policy["systemPrompt"],
                *self.routers.values(),
                *(entry["prompt"] for rows in policy["steps"].values() for entry in rows),
                *(entry["prompt"] for entry in policy["rulePrompts"].values()),
            }
            used = (set(remove) & assigned) - r.instance_prompts.get("prompts", {}).keys()
            if used:
                raise FormError(f"Remove the uses of {sorted(used)[0]} before deleting it.")
        files = {}
        for pid in remove:
            item = self.items.get(pid)
            if (
                not item
                or not item["local"]
                or item["sharedRegistration"]
                or pid not in registry.get("prompts", {})
            ):
                raise FormError(f"The registration for {pid} is inherited or shared.")
            del registry["prompts"][pid]
            if item["destination"] == item["path"] and not item["sharedFile"]:
                raw = r.layers(item["path"])[1]
                if raw is not None:
                    files[item["path"]] = (raw, None)
        for pid, wording in texts.items():
            if not isinstance(wording, str):
                raise FormError(f"Enter Markdown wording for {pid}.")
            item = self.items.get(pid)
            path = item["destination"] if item else f"{self.folder}/{pid}.md"
            if not item and path in self.protected:
                raise FormError(
                    f"The file at {path} is registered elsewhere. Choose a different prompt ID."
                )
            original, local = r.layers(path, track=False)
            if (original is not None or local is not None) and not (
                item
                and item["local"]
                and not item["sharedFile"]
                and self.current == name
                and item["path"] == path
                and item["origin"] == "Package"
            ):
                raise FormError(f"A file already exists at {path}. Choose a different prompt ID.")
            entry = {"file": str(PurePosixPath(path).relative_to(PurePosixPath(name).parent))}
            variables = list(dict.fromkeys(PROMPT_VARIABLE_PATTERN.findall(wording)))
            if variables:
                entry["variables"] = variables
            registry.setdefault("prompts", {})[pid] = entry
            files[path] = (local, wording.encode("utf-8"))
        for section in ("prompts", "steps"):
            if not registry.get(section):
                registry.pop(section, None)
        try:
            validate_prompt_registry(registry, overlay=True, path=name)
        except ConfigResolverError as error:
            raise FormError(
                f"Check {error.variables.get('path')} ({error.variables.get('reason')})."
            ) from None
        output = StringIO()
        yaml.dump(registry, output)
        files[name] = (old, output.getvalue().encode("utf-8"))
        pending = {path: new for path, (_, new) in files.items()}
        proposed = GraphResources(r.root, r.key, pending=pending, registration={SETTING: name})
        if proposed.policy_issues:
            raise FormError(proposed.policy_issues[0])
        for problem in proposed.issues:
            if problem not in r.issues:
                raise FormError(problem)

        def register(doc):
            doc["knowledgeGraph"]["profiles"][r.key][SETTING] = name

        save_files(
            r.root / "config.yml",
            r.config_revision,
            files,
            register if self.current != name else None,
            identity,
            private_files=r.detached_changes(detached),
        )


def prompt_state(root, key):
    return PromptWorkbench(root, key).state()


def save_prompts(root, key, revision, changes, identity):
    PromptWorkbench(root, key).write(revision, changes, identity)
    return prompt_state(root, key)
