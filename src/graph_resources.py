"""Read a graph's local package and the desktop build's Core instructions together."""

from dataclasses import dataclass, field
from hashlib import sha256
from io import StringIO
from pathlib import PurePosixPath

from assistant.followups.contracts import FollowupError
from assistant.followups.validation import parse_followup_rules
from resolver.configuration_merge import merge_configuration_layer
from resolver.contracts import ValueProvenance
from resolver.errors import ConfigResolverError
from resolver.resource_schemas import PROMPT_VARIABLE_PATTERN, validate_followup_registry, validate_prompt_registry
from ruamel.yaml import YAML

from .broker_form import ID
from .configuration import ConfigError, config_revision, read_manifest, resource_paths
from .import_source import local_path, mapping, resource_name
from .model_form import FormError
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


def rule_actions(content, path):
    try:
        rules = parse_followup_rules(content, source_path=path)
        actions = [action for rule in rules for action in rule.actions]
        for action in actions:
            if action.template and not resource_name(action.template, (".sparql",)).startswith("queries/"):
                raise FormError(f"A query template in {path} is outside its queries folder.")
        return actions
    except FollowupError as error:
        line = error.variables.get("line")
        location = f" at line {line}" if line else ""
        raise FormError(f"Check the follow-up rule in {path}{location} ({error.code}).") from None


class GraphResources:
    def __init__(self, root, key):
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
        self.defaults = mapping(core_config.read_bytes(), "Core config.yml")["assistant"] | config.get("assistant", {})
        self.files = {}
        self.items = {"prompts": {}, "rules": {}, "queries": {}}
        self.issues = []
        self.registries = {}
        self.chains = {}
        self.chain = []
        for setting, (kind, suffix) in REGISTRIES.items():
            self.load_registries(setting, kind, suffix)
        self.link_resources()

    def layers(self, path):
        if path not in self.files:
            bundled = None
            if (path.startswith(("runtime/prompts/", "runtime/followups/"))
                    and not any(path == name or path.startswith(name + "/") for name in self.removals)):
                core_file = local_path(self.core, path)
                if core_file.is_file():
                    bundled = core_file.read_bytes()
            file = local_path(self.root, path)
            local = file.read_bytes() if file.is_file() else None
            self.digest.update(path.encode() + b"\0" + (sha256(local).digest() if local is not None else b"-"))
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
            item.problem = str(error) if isinstance(error, FormError) else f"Cannot read {item.path} as UTF-8."
            self.issues.append(f"{item.key} · {item.problem}")

    def load_registries(self, setting, kind, suffix):
        graph_registry = self.graph.get(setting)
        runtime = self.defaults[setting]
        records = self.items[kind]
        valid = True
        active = {}
        for name in (runtime, graph_registry) if graph_registry else (runtime,):
            try:
                bundled, local = self.layers(resource_name(name, (".yml", ".yaml")))
                if bundled is None and local is None:
                    raise FormError(f"{name} is missing from the open package and bundled Core.")
                merged = merge_configuration_layer(mapping(bundled, name), {}, mapping(local, name),
                    source=ValueProvenance(PACKAGE, self.root, name))
                active = merged.values
                entries = active.get(kind)
                if not isinstance(entries, dict):
                    raise FormError(f"{name} has no {kind} mapping.")
                try:
                    if kind == "prompts":
                        validate_prompt_registry(active, inherited_prompt_ids=frozenset(records) if name != runtime else frozenset())
                    else:
                        validate_followup_registry(active, inherited_rule_ids=frozenset(records) if name != runtime else frozenset())
                except ConfigResolverError as error:
                    valid = False
                    self.issues.append(f"{name} · {error.variables.get('path')} ({error.variables.get('reason')}).")
                for key, entry in entries.items():
                    if not isinstance(entry, dict) or not isinstance(key, str):
                        continue
                    origin = CORE if bundled and "file" in entry else MISSING
                    if (kind, key, "file") in merged.provenance:
                        origin = PACKAGE
                    item = Resource(key, name, origin, entry)
                    self.read_text(item, suffix)
                    records[key] = item
                if kind == "prompts":
                    chains = active.get("chains")
                    if isinstance(chains, dict):
                        self.chains.update(chains)
                else:
                    chain = active.get("chain")
                    self.chain = chain if isinstance(chain, list) else []
            except (FormError, OSError, TypeError, ValueError) as error:
                valid = False
                self.issues.append(f"Cannot resolve the {kind} for this graph. {error}")
                if name == graph_registry:
                    if kind == "rules":
                        self.chain = []
                    else:
                        self.chains.clear()
        self.registries[kind] = (setting, runtime, graph_registry, active, valid)

    def link_resources(self):
        prompts, rules = self.items["prompts"], self.items["rules"]
        for chain, sequence in self.chains.items():
            if not isinstance(sequence, list):
                continue
            for position, step in enumerate(sequence, 1):
                if not isinstance(step, dict):
                    continue
                key = step.get("prompt")
                if isinstance(key, str) and key in prompts:
                    when = f", when {step['when']}" if step.get("when") else ""
                    prompts[key].uses.append(f"{chain} · position {position} ({step.get('role')}{when})")
                else:
                    self.issues.append(f"Workflow {chain} needs the unresolved prompt {key}.")
        for position, key in enumerate(self.chain or [], 1):
            if isinstance(key, str) and key in rules:
                rules[key].uses.append(f"Follow-up order · position {position}")
            else:
                self.issues.append(f"The follow-up chain needs the unresolved rule {key}.")
        _, runtime, graph_registry, _, _ = self.registries["rules"]
        for rule in rules.values():
            if rule.text is None:
                continue
            try:
                for action in rule_actions(rule.text, rule.path):
                    if action.template:
                        query = action.template
                        ref = ("queries", query)
                        if query not in self.items["queries"]:
                            item = Resource(query, graph_registry or runtime, rule.registration, {"file": query})
                            self.read_text(item, ".sparql")
                            self.items["queries"][query] = item
                    elif action.type in ("continueModelLoopWithPrompt", "retryModelWithPrompt"):
                        ref = ("prompts", action.value)
                    else:
                        continue
                    if ref not in rule.references:
                        rule.references.append(ref)
                        target = self.items[ref[0]].get(ref[1])
                        if target:
                            target.uses.append(f"Follow-up rule · {rule.key}")
                        else:
                            self.issues.append(f"Rule {rule.key} needs the unresolved prompt {ref[1]}.")
            except FormError as error:
                rule.problem = str(error)
                self.issues.append(rule.problem)

    def shared_registry(self, setting, name, runtime):
        return name == runtime or any(graph.get(setting) == name for key, graph in self.profiles.items() if key != self.key)

    def can_customize(self, kind, item):
        if kind == "queries" or item.text is None or item.problem:
            return False
        return self.registries[kind][-1]

    def save(self, kind, key, revision, content, identity, *, create=False, workflow=None, preview=False):
        if revision != self.digest.hexdigest():
            raise ConfigError("config_changed")
        if kind not in ("prompts", "rules") or not ID.fullmatch(key) or not content.strip():
            raise FormError("Choose an instruction or rule ID and enter its text.")
        setting, runtime, graph_registry, effective, valid = self.registries[kind]
        item = self.items[kind].get(key)
        if not valid or (create and item is not None) or (not create and (item is None or not self.can_customize(kind, item))):
            raise FormError("Choose a unique ID for a new resource or edit the registered resource.")
        entry = dict(item.entry) if item else {}
        if kind == "prompts":
            variables = set(PROMPT_VARIABLE_PATTERN.findall(content))
            if create:
                entry["variables"] = sorted(variables)
            elif variables - set(entry["variables"]):
                raise FormError("Use registered prompt variables only.")
        else:
            actions = rule_actions(content, item.path if item else key)
            for action in actions:
                if action.type in ("continueModelLoopWithPrompt", "retryModelWithPrompt") and action.value not in self.items["prompts"]:
                    raise FormError("Choose a registered instruction for this action.")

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
            raise FormError(f"Another graph or the runtime uses {name}. Choose a separate graph registry.")
        bundled, old = self.layers(name)
        if name != graph_registry and (old is not None or bundled is not None):
            raise FormError(f"A file already exists at {name}. Check the graph registry before saving.")
        yaml = YAML()
        yaml.preserve_quotes = True
        if graph_registry and name == graph_registry:
            registry = (yaml.load(old) or {}) if old else {}
        elif graph_registry and graph_registry != runtime:
            registry = dict(effective)
        elif kind == "prompts":
            registry = {"schemaVersion": 1, "prompts": {}, "chains": {}}
        else:
            registry = {"schemaVersion": 1, "rules": {}, "chain": effective["chain"], "limits": effective["limits"]}
        relative = f"overrides/{self.key}/{key}{REGISTRIES[setting][1]}"
        shared_file = False
        if item and item.origin == PACKAGE and item.registry == name:
            shared_file = any(resource.key != key and resource.path == item.path for resource in self.items[kind].values())
            for other, graph in self.profiles.items():
                if other == self.key or not graph.get(setting) or shared_file:
                    continue
                if PurePosixPath(item.path).is_relative_to(PurePosixPath(graph[setting]).parent):
                    sibling = GraphResources(self.root, other)
                    shared_file = bool(sibling.issues) or any(resource.path == item.path for resource in sibling.items[kind].values())
            if not shared_file and not name.startswith("runtime/"):
                relative = item.entry["file"]
        path = str(target.parent / resource_name(relative, (REGISTRIES[setting][1],)))
        bundled_file, old_file = self.layers(path)
        if (bundled_file is not None or old_file is not None) and not (
                item and item.path == path and item.registry == name and item.origin == PACKAGE and not shared_file):
            raise FormError(f"A file already exists at {path}. Your change has not been saved.")
        registry.setdefault(kind, {})[key] = {**entry, "file": relative}
        if create and kind == "rules":
            registry["chain"] = [*self.chain, key]
        if workflow is not None:
            chain, role, condition = (workflow.get(k) for k in ("chain", "role", "when"))
            sequence = list(self.chains.get(chain, []))
            position = workflow.get("position")
            if kind != "prompts" or not create or chain not in self.chains or type(position) is not int or not 0 <= position <= len(sequence):
                raise FormError("Choose a workflow and a position within it.")
            step = {"prompt": key, "role": role}
            if condition:
                step["when"] = condition
            sequence.insert(position, step)
            registry.setdefault("chains", {})[chain] = sequence
        try:
            if kind == "prompts":
                validate_prompt_registry(registry, inherited_prompt_ids=frozenset(self.items[kind]))
            else:
                validate_followup_registry(registry, inherited_rule_ids=frozenset(self.items[kind]))
        except ConfigResolverError as error:
            raise FormError(f"Check the {kind} registration ({error.variables.get('path')}).") from None
        buffer = StringIO()
        yaml.dump(registry, buffer)

        def register(doc):
            doc["knowledgeGraph"]["profiles"][self.key][setting] = name

        files = {path: (old_file, content.encode("utf-8")), name: (old, buffer.getvalue().encode("utf-8"))}
        if preview:
            return [*files, *(["config.yml"] if self.graph.get(setting) != name else [])]
        save_files(self.root / "config.yml", self.config_revision, files, register, identity)
