"""Plan and commit a selection from a local package without changing the source."""

import hashlib
import json
import re
from copy import deepcopy
from io import StringIO
from pathlib import PurePosixPath, PureWindowsPath

from gherkin.parser import Parser
from lodeon_model_runtime.profiles import MODEL_PROFILE_REQUIRED_FIELDS
from resolver.contracts import PACKAGE_MANIFEST_NAME
from ruamel.yaml import YAML

from .broker_form import check_routing_prompt_owner
from .broker_policy import ID
from .configuration import (
    ConfigError,
    assigned_prompt_ids,
    config_revision,
    effective_prompt_registry,
    package_settings,
    read_manifest,
    read_model_environment,
    registered_routing_prompt,
    resource_paths,
)
from .import_source import local_path, mapping, resource_name
from .errors import FormError
from .model_form import available_key_variable
from .package_inventory import registered_files
from .profile_workspace import profile_directory
from .package_write import save_files


SECTIONS = {
    "graph": ("knowledgeGraph", "profiles"),
    "model": ("assistant", "modelProfiles"),
    "broker": ("assistant", "modelBrokers"),
}
REGISTRIES = {
    "promptRegistryFile": ("prompts", ".md"),
    "followupRegistryFile": ("rules", ".feature"),
}


def definitions(doc, path):
    for field in path:
        doc = doc.get(field, {})
    return doc


def choices(doc, area):
    result = {}
    for kind in ("graph",) if area == "graphs" else ("model", "broker"):
        for key, entry in definitions(doc, SECTIONS[kind]).items():
            if not isinstance(key, str) or not ID.fullmatch(key) or not isinstance(entry, dict):
                raise FormError("The source contains an invalid profile definition.")
            result[f"{kind}/{key}"] = f"{kind.title()} · {entry.get('label') or key} ({key})"
    return result


def query_templates(content, name):
    try:
        children = Parser().parse(content.decode("utf-8-sig"))["feature"]["children"]
    except Exception:
        raise FormError(f"Cannot read the Gherkin scenarios in {name}.") from None
    for child in children:
        for item in child["rule"]["children"] if "rule" in child else [child]:
            for step in item.get("scenario", {}).get("steps", []):
                match = re.fullmatch(
                    r'execute tool "[A-Za-z_][A-Za-z0-9_-]*" with query template "([^"]+)"',
                    step["text"],
                )
                if match:
                    path = resource_name(match[1], (".sparql",))
                    if not path.startswith("queries/"):
                        raise FormError(
                            f"A query template in {name} is outside its queries folder."
                        )
                    yield path


class ImportPlan:
    def __init__(self, root, source):
        self.root = root
        self.source = source.path
        self.source_id = (source.manifest.package_id, source.manifest.version)
        self.config = local_path(root, "config.yml")
        raw = self.config.read_bytes()
        self.revision = config_revision(self.config, raw)
        self.destination = mapping(raw, "config.yml")
        self.entries = {}
        self.files = {}
        self.conflicts = {}
        self.notes = []
        self.shared_scope = False

    def entry(self, path, key, value):
        location = (*path, key)
        if key in definitions(self.destination, path):
            self.conflict(location, "This ID already exists in the destination.")
        self.entries[location] = value

    def conflict(self, location, message):
        messages = self.conflicts.setdefault(location, [])
        if message not in messages:
            messages.append(message)

    def required_resource(self, source, name, target):
        data = source.read(name, optional=True)
        if data is None:
            self.files.setdefault(target, (None, None))
            self.conflict(target, f"Required source file is missing: {name}.")
        return data

    def copy_resource(self, source, name, target):
        data = self.required_resource(source, name, target)
        if data is not None:
            self.file(target, data)
        return data

    def file(self, name, data, *, merge_registry=False):
        old = None
        try:
            path = local_path(self.root, name)
            if self.source in path.parents:
                self.conflict(name, "Writing this file would change the source package.")
            if path.exists():
                if path.stat().st_size != len(data) and not merge_registry:
                    self.conflict(name, "A different destination file already uses this path.")
                else:
                    old = path.read_bytes()
        except FormError as error:
            self.conflict(name, str(error))
        if name in self.files and self.files[name][1] != data:
            self.conflict(name, "Selected resources use this path for different files.")
        if old is not None and old != data and not merge_registry:
            self.conflict(name, "A different destination file already uses this path.")
        self.files[name] = (old, data)

    def stamp(self):
        def digest(data):
            return hashlib.sha256(data).hexdigest() if data is not None else None

        state = [
            self.revision,
            str(self.source),
            self.source_id,
            digest(local_path(self.root, "lodeon.package.yml").read_bytes()),
            [(list(path), entry) for path, entry in self.entries.items()],
            [(name, digest(old), digest(new)) for name, (old, new) in sorted(self.files.items())],
            self.notes,
            self.shared_scope,
        ]
        return digest(json.dumps(state, sort_keys=True, allow_nan=False).encode())

    def apply(self, identity):
        if self.conflicts:
            raise FormError("Resolve the import conflicts before copying.")

        def edit(doc):
            for path, entry in self.entries.items():
                group = doc
                for field in path[:-1]:
                    group = group.setdefault(field, {})
                if path[-1] in group:
                    raise ConfigError("config_changed")
                group[path[-1]] = entry

        return save_files(self.config, self.revision, self.files, edit, identity)


def registry_files(source, plan, field, source_name, target_name, *, graph=False):
    section, suffix = REGISTRIES[field]
    source_dir = PurePosixPath(source_name).parent
    target_dir = PurePosixPath(target_name).parent
    data = plan.copy_resource(
        source,
        resource_name(source_name, (".yml", ".yaml")),
        resource_name(target_name, (".yml", ".yaml")),
    )
    if data is None:
        return
    registry = mapping(data, source_name)
    entries = registry.get(section, {})
    if section == "prompts":
        effective_prompt_registry(
            source.path, source_name, registry, source.manifest.removals, graph=graph
        )
        referenced = assigned_prompt_ids(registry)
    else:
        referenced = set(registry.get("chain", []))
    inherited = referenced - entries.keys()
    if inherited:
        plan.notes.append(f"{source_name} inherits {section}: {', '.join(sorted(inherited))}.")
    for entry in entries.values():
        if "file" not in entry:
            plan.notes.append(
                f"{source_name} includes a partial {section} registration supplied at assembly."
            )
            continue
        child = resource_name(entry["file"], (suffix,))
        name = (source_dir / child).as_posix()
        content = plan.copy_resource(source, name, (target_dir / child).as_posix())
        if content is not None and section == "rules":
            for query in query_templates(content, name):
                plan.copy_resource(
                    source, (source_dir / query).as_posix(), (target_dir / query).as_posix()
                )


def import_graph(source, plan, key, defaults, include_runtime):
    graph = definitions(source.config, SECTIONS["graph"])[key]
    plan.entry(SECTIONS["graph"], key, graph)
    context = graph.get("contextFiles", {})
    schema = context.get("assistantSchema")
    resources = [(p, (".ttl", ".rdf", ".owl")) for p in context.get("ontologies", [])]
    resources.extend([(schema, (".json",)), (graph.get("competencyQuestionsFile"), (".md",))])
    turtle = None
    for node in ("sparql", "graphExplorer"):
        path = ("nodes", node, "profiles")
        if key in (profiles := definitions(source.config, path)):
            plan.entry(path, key, profiles[key])
            if node == "sparql":
                turtle = profiles[key].get("configFile")
                resources.append((turtle, (".ttl",)))
    for name, suffixes in resources:
        if name:
            plan.copy_resource(source, resource_name(name, suffixes), name)
    base = profile_directory(key, (schema, turtle))
    for leaf in (
        "profile.yml",
        "model.json",
        "generated/assistant-schema.json",
        "generated/sparnatural.ttl",
    ):
        name = f"{base}/{leaf}"
        if (content := source.read(name, optional=True)) is not None:
            plan.file(name, content)
    for tool in graph.get("externalMcpTools", []):
        plan.notes.append(f"{key} requires the instance tool {tool['server']} / {tool['tool']}.")
    if not graph.get("sparql", {}).get("endpoint"):
        plan.notes.append(f"{key} requires an endpoint from another package.")
    for field in REGISTRIES:
        global_source = resource_name(
            source.config.get("assistant", {}).get(field, defaults[field]), (".yaml", ".yml")
        )
        global_target = resource_name(
            plan.destination.get("assistant", {}).get(field, defaults[field]), (".yaml", ".yml")
        )
        graph_name = graph.get(field)
        if graph_name:
            registry_files(source, plan, field, graph_name, graph_name, graph=True)
            if graph_name == global_target:
                plan.shared_scope = True
        if source.contains(global_source) and (
            global_source != graph_name or global_source != global_target
        ):
            if include_runtime:
                registry_files(source, plan, field, global_source, global_target)
                plan.shared_scope = True
            else:
                plan.notes.append(
                    f"Source package-wide registry {global_source} is excluded. The graph inherits the destination settings."
                )


def broker_prompt(source, plan, prompt, default, pending):
    if not isinstance(prompt, str) or not ID.fullmatch(prompt):
        raise FormError("The routed broker needs a registered prompt ID.")
    source_name = resource_name(
        source.config.get("assistant", {}).get("promptRegistryFile", default), (".yml", ".yaml")
    )
    target = resource_name(
        plan.destination.get("assistant", {}).get("promptRegistryFile", default), (".yml", ".yaml")
    )
    raw = plan.required_resource(source, source_name, target)
    if raw is None:
        return target
    contribution = mapping(raw, source_name)
    registry = effective_prompt_registry(
        source.path, source_name, contribution, source.manifest.removals
    )
    entry = registry.get("prompts", {}).get(prompt)
    if not entry:
        plan.files.setdefault(target, (None, None))
        plan.conflict(
            target, f"The source needs a complete routing prompt registration for {prompt}."
        )
        return target
    child = resource_name(entry["file"], (".md",))
    text = plan.copy_resource(
        source,
        (PurePosixPath(source_name).parent / child).as_posix(),
        (PurePosixPath(target).parent / child).as_posix(),
    )
    if text is not None and not registered_routing_prompt(text.decode("utf-8"), entry):
        raise FormError(f"Check the routing prompt {prompt} in the source package.")
    pending[prompt] = entry
    return target


def add_prompt_registrations(plan, name, entries):
    path = local_path(plan.root, name)
    raw = path.read_bytes() if path.exists() else None
    writer = YAML()
    writer.preserve_quotes = True
    doc = writer.load(raw) if raw else {"schemaVersion": 1}
    if not isinstance(doc, dict) or not isinstance(doc.get("prompts", {}), dict):
        raise FormError(f"Check the destination prompt registry {name}.")
    manifest = read_manifest(plan.root / PACKAGE_MANIFEST_NAME)
    existing = effective_prompt_registry(plan.root, name, doc, manifest.removals).get("prompts", {})
    prompts = doc.setdefault("prompts", {})
    changed = False
    for key, entry in entries.items():
        if key in prompts and prompts[key] != entry:
            plan.conflict(
                name, f"The destination has a different registration for routing prompt {key}."
            )
        if key not in prompts:
            prompts[key] = entry
            changed = True
    out = StringIO()
    registry = effective_prompt_registry(plan.root, name, doc, manifest.removals)
    for key, entry in entries.items():
        target = plan.root / PurePosixPath(name).parent / entry["file"]
        old, new = plan.files[target.relative_to(plan.root).as_posix()]
        previous = existing.get(key)
        reassigned = previous is not None and (
            previous["file"] != entry["file"]
            or set(previous.get("variables", [])) != set(entry.get("variables", []))
        )
        try:
            check_routing_prompt_owner(
                plan.config,
                name,
                registry,
                key,
                target,
                manifest.removals,
                changes_text=old != new or reassigned,
            )
        except FormError as error:
            plan.conflict(name, str(error))
    writer.dump(doc, out)
    plan.file(name, out.getvalue().encode() if changed else raw, merge_registry=True)
    plan.shared_scope = any(old != new for old, new in plan.files.values())
    plan.notes.append("The destination prompt registry uses " + ", ".join(sorted(entries)) + ".")


def make_plan(source, root, area, selected, *, include_runtime=False, instance_models=()):
    available = choices(source.config, area)
    if not selected or set(selected) - available.keys():
        raise FormError("Choose at least one of the listed definitions.")
    plan = ImportPlan(root, source)
    defaults = package_settings(resource_paths()[0])["assistant"]
    models = definitions(source.config, SECTIONS["model"])
    existing = definitions(plan.destination, SECTIONS["model"])
    brokers = definitions(plan.destination, SECTIONS["broker"])
    pending = {}
    reserved = {
        p.get(field)
        for p in [*existing.values(), *models.values()]
        for field in ("apiKeyEnv", "baseURLEnv")
    }
    for token in sorted(set(selected)):
        kind, key = token.split("/")
        if kind == "graph":
            import_graph(source, plan, key, defaults, include_runtime)
            continue
        other = "model" if kind == "broker" else "broker"
        location = (*SECTIONS[kind], key)
        if key in (existing if other == "model" else brokers):
            plan.conflict(location, f"A {other} in the destination already uses this ID.")
        if f"{other}/{key}" in selected:
            plan.conflict(location, "The selected model and broker use the same ID.")
        entry = deepcopy(definitions(source.config, SECTIONS[kind])[key])
        if kind == "model" and "apiKey" in entry:
            del entry["apiKey"]
            reserved.update(read_model_environment(root / ".env"))
            variable = available_key_variable(key, reserved)
            reserved.add(variable)
            entry["apiKeyEnv"] = variable
            plan.notes.append(
                f"Set {variable} in the destination using Edit model → Provider API key."
            )
        elif kind == "model" and "apiKeyEnv" in entry:
            plan.notes.append(
                f"{key} reads its provider key from the destination variable {entry['apiKeyEnv']}."
            )
        if kind == "model":
            missing = sorted(MODEL_PROFILE_REQUIRED_FIELDS - entry.keys())
            if not {"baseURLEnv", "baseURL"}.intersection(entry):
                missing.append("endpoint")
            if missing:
                plan.notes.append(f"{key} needs additional model settings: {', '.join(missing)}.")
        if kind == "model" and "baseURLEnv" in entry:
            plan.notes.append(
                f"{key} reads its endpoint from the destination variable {entry['baseURLEnv']}."
            )
        plan.entry(SECTIONS[kind], key, entry)
        if kind == "broker":
            for member in entry.get("members", {}):
                if member in existing:
                    usage = "already in the destination"
                elif f"model/{member}" in selected:
                    usage = "included in this import"
                elif member in instance_models:
                    usage = "available from the connected instance"
                elif member in models:
                    usage = "available in the source; select this model too or supply it through the instance"
                else:
                    usage = "requires an authorized instance model"
                plan.notes.append(f"{key} · {member} — {usage}.")
            if any(task.get("strategy") == "routed" for task in entry.get("tasks", {}).values()):
                target = broker_prompt(
                    source,
                    plan,
                    entry.get("router", {}).get("prompt"),
                    defaults["promptRegistryFile"],
                    pending,
                )
    if pending:
        try:
            add_prompt_registrations(plan, target, pending)
        except FormError as error:
            plan.files.setdefault(target, (None, None))
            plan.conflict(target, str(error))
    if plan.files:
        paths = {}
        for name in plan.files:
            paths.setdefault(PureWindowsPath(name), []).append(name)
        for path, names in paths.items():
            overlaps = [other for parent in path.parents for other in paths.get(parent, ())]
            if len(names) > 1 or overlaps:
                for name in [*names, *overlaps]:
                    plan.conflict(
                        name, "Selected files have overlapping paths. Rename them in the source."
                    )

        def present(name):
            if name in plan.conflicts:
                return False
            return local_path(root, name).is_file()

        registered = registered_files(root, present, [])
        for name, (old, new) in plan.files.items():
            if name in registered:
                plan.notes.append(f"{name} is used by {', '.join(sorted(registered[name]))}.")
                if old != new:
                    plan.shared_scope = True
    return plan
