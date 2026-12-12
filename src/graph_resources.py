"""Read a graph's local package and the desktop build's Core instructions together."""

import json
from dataclasses import dataclass, field
from hashlib import sha256
from io import StringIO
from pathlib import PurePosixPath

from assistant.followups.contracts import FollowupError
from assistant.followups.validation import parse_followup_rules
from resolver.configuration_merge import merge_configuration_layer
from resolver.contracts import ValueProvenance
from resolver.errors import ConfigResolverError
from resolver.followup_actions import model_action
from resolver.prompt_policy import compose_prompt_policy, validate_prompt_uses
from resolver.resource_schemas import (
    PROMPT_VARIABLE_PATTERN,
    validate_followup_registry,
    validate_prompt_registry,
)
from ruamel.yaml import YAML

from .broker_policy import ID
from .configuration import ConfigError, config_revision, read_manifest, resource_paths
from .import_source import local_path, mapping, resource_name
from .errors import FormError
from .package_import import REGISTRIES
from .package_write import save_files


CORE, PACKAGE = "Inherited from Core", "From this package"
MISSING = "Unresolved"


@dataclass
class Resource:
    key: str
    registry: str
    registration: str
    entry: dict
    path: str = ""
    origin: str = MISSING
    text: str | None = None
    uses: list[str] = field(default_factory=list)
    references: list[tuple[str, str]] = field(default_factory=list)
    problem: str = ""


def scenarios_in(content, path):
    try:
        rules = parse_followup_rules(content, source_path=path)
        actions = [action for rule in rules for action in rule.actions]
        for action in actions:
            if action.template and not resource_name(action.template, (".sparql",)).startswith(
                "queries/"
            ):
                raise FormError(f"A query template in {path} is outside its queries folder.")
        return rules
    except FollowupError as error:
        line = error.variables.get("line")
        location = f" at line {line}" if line else ""
        raise FormError(f"Check the follow-up rule in {path}{location} ({error.code}).") from None


def detached_scenarios(resources):
    private = resources.root / ".data"
    if private.is_symlink():
        raise ConfigError("invalid_private_settings")
    name = f"{resources.key}.detached-scenarios.json"
    path = local_path(private, name)
    raw = path.read_bytes() if path.is_file() else None
    try:
        records = json.loads(raw) if raw is not None else {}
        if not isinstance(records, dict) or not all(
            isinstance(row, dict)
            and all(isinstance(row.get(field), str) for field in ("file", "scenario"))
            for row in records.values()
        ):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise FormError(f"Check the local scenario references in .data/{name}.") from None
    return name, raw, records


class GraphResources:
    def __init__(
        self, root, key, *, pending=None, registration=None, instance_rule_references=False
    ):
        self.pending = pending or {}
        self.instance_rule_references = instance_rule_references
        self.root = root
        self.key = key
        core_config, _ = resource_paths()
        self.core = core_config.parent.resolve()
        raw = local_path(root, "config.yml").read_bytes()
        self.config_revision = config_revision(root / "config.yml", raw)
        self.digest = sha256(self.config_revision.encode())
        manifest = local_path(root, "lodeon.package.yml")
        self.digest.update(sha256(manifest.read_bytes()).digest())
        self.removals = read_manifest(manifest).removals
        config = mapping(raw, "config.yml")
        self.profiles = config.get("knowledgeGraph", {}).get("profiles", {})
        if not ID.fullmatch(key) or key not in self.profiles:
            raise FormError("Choose a graph in the open package.")
        self.graph = self.profiles[key]
        if registration:
            self.graph.update(registration)
        self.defaults = mapping(core_config.read_bytes(), "Core config.yml")[
            "assistant"
        ] | config.get("assistant", {})
        self.files = {}
        self.items = {"prompts": {}, "rules": {}, "queries": {}}
        self.issues = []
        self.policy_issues = []
        self.registries = {}
        self.instance_paths = {}
        self.instance_rules = {}
        self.instance_prompts = None
        self.graph_prompts = {}
        self.system_prompt = None
        self.rule_prompts = {}
        self.scenario_locations = {}
        self.inactive_scenario_locations = {}
        self.steps = {}
        self.chain = []
        for setting, (kind, suffix) in REGISTRIES.items():
            self.load_registries(setting, kind, suffix)
        self.link_resources()
        self.detached_name, self.detached_bytes, self.detached = detached_scenarios(self)
        self.digest.update(self.detached_bytes or b"")
        self.scenario_instructions = self.scenario_owners()

    def scenario_owners(self):
        """Map active and retained scenario instructions to their editing context."""
        owners = {}
        for policy in (self.instance_prompts or {}, self.graph_prompts):
            owners.update(
                {
                    row["prompt"]: scenario
                    for scenario, row in policy.get("rulePrompts", {}).items()
                    if row
                }
            )
        owners.update(
            {
                pid: row["scenario"]
                for pid, row in self.detached.items()
                if pid in self.items["prompts"] and self.items["prompts"][pid].path == row["file"]
            }
        )
        editorial = {
            self.system_prompt,
            *(row["prompt"] for rows in self.steps.values() for row in rows),
        }
        editorial.update(
            broker.get("router", {}).get("prompt")
            for broker in self.defaults.get("modelBrokers", {}).values()
        )
        for pid in editorial:
            owners.pop(pid, None)
        owners.update({row["prompt"]: scenario for scenario, row in self.rule_prompts.items()})
        return owners

    def detached_changes(self, records):
        if records == self.detached:
            return {}
        return {self.detached_name: (self.detached_bytes, json.dumps(records, indent=2).encode())}

    def layers(self, path, *, track=True):
        if path not in self.files:
            bundled = None
            if path.startswith(("runtime/prompts/", "runtime/followups/")) and not any(
                path == name or path.startswith(name + "/") for name in self.removals
            ):
                core_file = local_path(self.core, path)
                if core_file.is_file():
                    bundled = core_file.read_bytes()
            file = local_path(self.root, path)
            local = (
                self.pending[path]
                if path in self.pending
                else (file.read_bytes() if file.is_file() else None)
            )
            if track:
                self.digest.update(
                    path.encode() + b"\0" + (sha256(local).digest() if local is not None else b"-")
                )
            self.files[path] = bundled, local
        return self.files[path]

    def read_text(self, item, suffix):
        try:
            name = resource_name(item.entry.get("file"), (suffix,))
            item.path = str(PurePosixPath(item.registry).parent / name)
            bundled, local = self.layers(item.path)
            if local is not None:
                item.text, item.origin = local.decode("utf-8-sig"), PACKAGE
            elif bundled is not None:
                item.text, item.origin = bundled.decode("utf-8-sig"), CORE
            else:
                raise FormError(f"{item.path} is missing from the open package and bundled Core.")
        except (FormError, UnicodeDecodeError, OSError) as error:
            item.problem = (
                str(error) if isinstance(error, FormError) else f"Cannot read {item.path} as UTF-8."
            )
            self.issues.append(f"{item.key} · {item.problem}")

    def load_registries(self, setting, kind, suffix):
        graph_registry = self.graph.get(setting)
        runtime = self.defaults[setting]
        records = self.items[kind]
        self.instance_paths[kind] = set()
        valid = True
        active = {}
        scopes = [(runtime, False)]
        if graph_registry:
            scopes.append((graph_registry, True))
        for name, overlay in scopes:
            try:
                bundled, local = self.layers(resource_name(name, (".yml", ".yaml")))
                if bundled is None and local is None:
                    raise FormError(f"{name} is missing from the open package and bundled Core.")
                merged = merge_configuration_layer(
                    mapping(bundled, name),
                    {},
                    mapping(local, name),
                    source=ValueProvenance(PACKAGE, self.root, name),
                )
                active = merged.values
                if kind == "prompts":
                    validate_prompt_registry(active, overlay=overlay, path=name)
                    if overlay:
                        self.graph_prompts = active
                    else:
                        self.instance_prompts = active
                else:
                    inherited = frozenset(records) if overlay else frozenset()
                    if self.instance_rule_references and isinstance(active.get("chain"), list):
                        # The instance resolves its own file IDs. Only local definitions
                        # get read here, and unresolved IDs never acquire local contents.
                        inherited |= frozenset(
                            key for key in active["chain"] if isinstance(key, str)
                        )
                    validate_followup_registry(active, inherited_rule_ids=inherited)
                    self.chain = active["chain"]
                for key, entry in active.get(kind, {}).items():
                    source = PACKAGE if (kind, key, "file") in merged.provenance else CORE
                    item = Resource(key, name, source, entry)
                    self.read_text(item, suffix)
                    if not overlay:
                        self.instance_paths[kind].add(item.path)
                        if kind == "rules":
                            self.instance_rules[key] = item
                    if (
                        kind == "prompts"
                        and item.text is not None
                        and set(PROMPT_VARIABLE_PATTERN.findall(item.text))
                        != set(entry.get("variables", []))
                    ):
                        item.problem = f"The variables in {item.path} differ from its registration."
                        self.issues.append(item.problem)
                    records[key] = item
            except ConfigResolverError as error:
                valid = False
                self.issues.append(
                    f"{name} · {error.variables.get('path')} ({error.variables.get('reason')})."
                )
            except (FormError, OSError, UnicodeError) as error:
                valid = False
                self.issues.append(f"Cannot resolve the {kind} for this graph. {error}")
        self.registries[kind] = (setting, runtime, graph_registry, active, valid)

    def read_scenarios(self):
        rules = self.items["rules"]
        _, runtime, graph_registry, _, _ = self.registries["rules"]
        scenarios = {}
        owners = {}
        for key, rule in rules.items():
            if rule.text is None:
                continue
            try:
                parsed = scenarios_in(rule.text, rule.path)
            except FormError as error:
                rule.problem = str(error)
                self.issues.append(rule.problem)
                continue
            lines = rule.text.splitlines()
            for index, scenario in enumerate(parsed):
                location = key, index, scenario.scenario_name
                if key in self.chain:
                    if scenario.id in scenarios:
                        self.issues.append(
                            f"Duplicate scenario in the follow-up order: {scenario.id}."
                        )
                    self.scenario_locations[scenario.id] = location
                    owners[scenario.id] = rule
                    scenarios[scenario.id] = tuple(
                        recipient[0]
                        for action in scenario.actions
                        if (
                            recipient := model_action(
                                lines[action.line - 1].strip().split(maxsplit=1)[1]
                            )
                        )
                    )
                else:
                    self.inactive_scenario_locations.setdefault(scenario.id, []).append(location)
                for action in scenario.actions:
                    query = action.template
                    if not query or ("queries", query) in rule.references:
                        continue
                    if query not in self.items["queries"]:
                        item = Resource(
                            query, graph_registry or runtime, rule.registration, {"file": query}
                        )
                        self.read_text(item, ".sparql")
                        self.items["queries"][query] = item
                    self.items["queries"][query].uses.append(f"Follow-up rule · {key}")
                    rule.references.append(("queries", query))
        for position, key in enumerate(self.chain, 1):
            if key in rules:
                rules[key].uses.append(f"Follow-up order · position {position}")
        return scenarios, owners

    def link_resources(self):
        scenarios, owners = self.read_scenarios()
        prompts = self.items["prompts"]
        if self.instance_prompts is None:
            return
        instance, graph = self.instance_prompts, self.graph_prompts
        policy = compose_prompt_policy(instance, graph, scenario_ids=scenarios)
        self.system_prompt, self.steps, self.rule_prompts = (
            policy["systemPrompt"],
            policy["steps"],
            policy["rulePrompts"],
        )
        # Inherited bindings can be inactive when a graph replaces the follow-up order.
        explicit = (
            graph
            if self.graph.get("promptRegistryFile") or self.graph.get("followupRegistryFile")
            else instance
        )
        for scenario in explicit.get("rulePrompts", {}):
            if scenario not in scenarios:
                self.policy_issues.append(
                    f"The prompt registry references an unknown scenario: {scenario}."
                )
        routers = {
            key: broker["router"]["prompt"]
            for key, broker in self.defaults.get("modelBrokers", {}).items()
            if broker.get("router", {}).get("prompt")
            and any(task.get("strategy") == "routed" for task in broker.get("tasks", {}).values())
        }
        try:
            validate_prompt_uses(
                policy,
                scenarios,
                routers,
                self.graph.get("promptRegistryFile") or self.defaults["promptRegistryFile"],
            )
        except ConfigResolverError as error:
            self.policy_issues.append(
                f"{error.variables.get('path')} ({error.variables.get('reason')})."
            )
        for key in {self.system_prompt, *routers.values()}:
            if key in prompts and prompts[key].text is not None and not prompts[key].text.strip():
                self.policy_issues.append(f"The selected prompt {key} is empty.")
        self.issues.extend(self.policy_issues)
        if self.system_prompt in prompts:
            prompts[self.system_prompt].uses.append("System prompt")
        for step, assignments in self.steps.items():
            for position, assignment in enumerate(assignments, 1):
                prompt = prompts.get(assignment["prompt"])
                if prompt:
                    when = f", when {assignment['when']}" if assignment.get("when") else ""
                    prompt.uses.append(f"{step} · position {position} ({assignment['role']}{when})")
        for scenario, assignment in self.rule_prompts.items():
            key = assignment["prompt"]
            rule = owners[scenario]
            rule.references.append(("prompts", key))
            if key in prompts:
                prompts[key].uses.append(f"Follow-up rule · {rule.key}")
        for broker, key in routers.items():
            if key in prompts:
                prompts[key].uses.append(f"Broker router · {broker}")

    def shared_registry(self, setting, name, runtime):
        return name == runtime or any(
            graph.get(setting) == name for key, graph in self.profiles.items() if key != self.key
        )

    def can_customize(self, kind, item):
        if kind == "queries" or item.text is None or item.problem:
            return False
        return self.registries[kind][-1]

    def save(
        self, kind, key, revision, content, identity, *, create=False, workflow=None, preview=False
    ):
        if revision != self.digest.hexdigest():
            raise ConfigError("config_changed")
        if kind not in ("prompts", "rules") or not ID.fullmatch(key) or not content.strip():
            raise FormError("Choose an instruction or rule ID and enter its text.")
        setting, runtime, graph_registry, effective, valid = self.registries[kind]
        item = self.items[kind].get(key)
        if (
            not valid
            or (create and item is not None)
            or (not create and (item is None or not self.can_customize(kind, item)))
        ):
            raise FormError(
                "Choose a unique ID for a new resource or edit the registered resource."
            )
        entry = dict(item.entry) if item else {}
        if kind == "prompts":
            variables = set(PROMPT_VARIABLE_PATTERN.findall(content))
            if variables != set(entry.get("variables", [])):
                entry["variables"] = sorted(variables)
        else:
            scenarios_in(content, item.path if item else key)

        # Keep relative file and query references valid when forking a shared registry.
        if graph_registry:
            target = PurePosixPath(graph_registry)
            if self.shared_registry(setting, graph_registry, runtime):
                target = target.with_name(f"{self.key}-{kind}.yml")
        elif kind == "rules":
            target = PurePosixPath(runtime).with_name(f"{self.key}-rules.yml")
        else:
            target = PurePosixPath("profiles", self.key, "prompts", "registry.yml")
        name = str(target)
        if self.shared_registry(setting, name, runtime):
            raise FormError(
                f"Another graph or the runtime uses {name}. Choose a separate graph registry."
            )
        bundled, old = self.layers(name, track=False)
        if name != graph_registry and (old is not None or bundled is not None):
            raise FormError(
                f"A file already exists at {name}. Check the graph registry before saving."
            )
        yaml = YAML()
        yaml.preserve_quotes = True
        if graph_registry and name == graph_registry:
            registry = (yaml.load(old) or {}) if old else {}
        elif graph_registry and (kind == "prompts" or graph_registry != runtime):
            registry = dict(effective)
        elif kind == "prompts":
            registry = {"schemaVersion": 1}
        else:
            registry = {
                "schemaVersion": 1,
                "rules": {},
                "chain": effective["chain"],
                "limits": effective["limits"],
            }
        relative = f"overrides/{self.key}/{key}{REGISTRIES[setting][1]}"
        shared_file = False
        if item and item.origin == PACKAGE and item.registry == name:
            shared_file = item.path in self.instance_paths[kind] or any(
                resource.key != key and resource.path == item.path
                for resource in self.items[kind].values()
            )
            for other, graph in self.profiles.items():
                if other == self.key or not graph.get(setting) or shared_file:
                    continue
                if PurePosixPath(item.path).is_relative_to(PurePosixPath(graph[setting]).parent):
                    sibling = GraphResources(self.root, other)
                    shared_file = bool(sibling.issues) or any(
                        resource.path == item.path for resource in sibling.items[kind].values()
                    )
            if not shared_file and not name.startswith("runtime/"):
                relative = item.entry["file"]
        path = str(target.parent / resource_name(relative, (REGISTRIES[setting][1],)))
        bundled_file, old_file = self.layers(path, track=False)
        if (bundled_file is not None or old_file is not None) and not (
            item
            and item.path == path
            and item.registry == name
            and item.origin == PACKAGE
            and not shared_file
        ):
            raise FormError(f"A file already exists at {path}. Your change has not been saved.")
        registry.setdefault(kind, {})[key] = {**entry, "file": relative}
        if create and kind == "rules":
            registry["chain"] = [*self.chain, key]
        if workflow is not None:
            step_id, role, condition = (workflow.get(k) for k in ("step", "role", "when"))
            sequence = list(self.steps.get(step_id, []))
            position = workflow.get("position")
            if (
                kind != "prompts"
                or not create
                or step_id not in self.steps
                or type(position) is not int
                or not 0 <= position <= len(sequence)
            ):
                raise FormError("Choose a workflow and a position within it.")
            step = {"prompt": key, "role": role}
            if condition:
                step["when"] = condition
            sequence.insert(position, step)
            registry.setdefault("steps", {})[step_id] = sequence
        try:
            if kind == "prompts":
                validate_prompt_registry(registry, overlay=True, path=name)
            else:
                validate_followup_registry(registry, inherited_rule_ids=frozenset(self.items[kind]))
        except ConfigResolverError as error:
            raise FormError(
                f"Check the {kind} registration ({error.variables.get('path')})."
            ) from None
        buffer = StringIO()
        yaml.dump(registry, buffer)

        def register(doc):
            doc["knowledgeGraph"]["profiles"][self.key][setting] = name

        files = {
            path: (old_file, content.encode("utf-8")),
            name: (old, buffer.getvalue().encode("utf-8")),
        }
        proposed = GraphResources(
            self.root,
            self.key,
            pending={p: new for p, (_, new) in files.items()},
            registration={setting: name},
        )
        new_issues = [issue for issue in proposed.issues if issue not in self.issues]
        if new_issues:
            raise FormError(new_issues[0])
        if preview:
            return [*files, *(["config.yml"] if self.graph.get(setting) != name else [])]
        detached = self.detached.copy()
        if kind == "prompts" and item and key in detached and detached[key]["file"] == item.path:
            detached[key] = {**detached[key], "file": path}
        save_files(
            self.root / "config.yml",
            self.config_revision,
            files,
            register,
            identity,
            private_files=self.detached_changes(detached),
        )
