"""Plan graph-local feature and prompt registry edits without modifying their sources."""

from copy import deepcopy
from io import StringIO
from pathlib import PurePosixPath

from ruamel.yaml import YAML

from .graph_resources import GraphResources, PACKAGE
from .import_source import local_path, mapping, resource_name
from .errors import FormError
from .package_import import REGISTRIES
from .prompt_workbench import markdown_references


class ScenarioPackage:
    def __init__(self, resources):
        self.resources = resources
        self.files = {}
        self.registration = {}
        self.registries = {}
        self.yaml = YAML()
        self.yaml.preserve_quotes = True
        self._siblings = {}

    def registry(self, kind):
        if kind in self.registries:
            return self.registries[kind]
        r = self.resources
        setting, runtime, current, effective, valid = r.registries[kind]
        if not valid:
            raise FormError(f"Resolve the {kind} registry before editing scenarios.")
        target = current
        if not current:
            target = (
                str(PurePosixPath(runtime).with_name(f"{r.key}-rules.yml"))
                if kind == "rules"
                else f"profiles/{r.key}/prompts/registry.yml"
            )
        elif r.shared_registry(setting, current, runtime):
            target = str(PurePosixPath(current).with_name(f"{r.key}-{kind}.yml"))
        bundled, old = r.layers(target, track=False)
        if target != current:
            if (
                bundled is not None
                or old is not None
                or r.shared_registry(setting, target, runtime)
            ):
                raise FormError(
                    f"The destination registry {target} already exists or is registered elsewhere."
                )
            self.registration[setting] = target
        if current == target and old is not None:
            data = self.yaml.load(old)
        elif current and current != runtime:
            data = deepcopy(effective)
        elif kind == "rules":
            data = {
                "schemaVersion": 1,
                "rules": {},
                "chain": list(r.chain),
                "limits": dict(effective["limits"]),
            }
        else:
            data = {"schemaVersion": 1}
        self.registries[kind] = target, data
        return target, data

    def owns_file(self, kind, key):
        r = self.resources
        item = r.items[kind].get(key)
        setting, runtime, current, _, _ = r.registries[kind]
        if (
            not current
            or not item
            or item.origin != PACKAGE
            or item.registry != current
            or item.path in r.instance_paths[kind]
            or r.shared_registry(setting, current, runtime)
        ):
            return False
        if any(other.key != key and other.path == item.path for other in r.items[kind].values()):
            return False
        if kind == "prompts" and item.path in markdown_references(
            mapping(local_path(r.root, "config.yml").read_bytes(), "config.yml")
        ):
            return False
        for other, graph in r.profiles.items():
            registry = graph.get(setting)
            if (
                other == r.key
                or not registry
                or not PurePosixPath(item.path).is_relative_to(PurePosixPath(registry).parent)
            ):
                continue
            if other not in self._siblings:
                self._siblings[other] = GraphResources(r.root, other)
            sibling = self._siblings[other]
            if not sibling.registries[kind][-1] or any(
                row.path == item.path for row in sibling.items[kind].values()
            ):
                return False
        return True

    def put(self, kind, key, text, entry=None):
        target, doc = self.registry(kind)
        r = self.resources
        item = r.items[kind].get(key)
        suffix = REGISTRIES[r.registries[kind][0]][1]
        if self.owns_file(kind, key):
            relative = item.entry["file"]
        else:
            relative = f"overrides/{r.key}/{key}{suffix}"
            index = 2
            while any(
                raw is not None
                for raw in r.layers(str(PurePosixPath(target).parent / relative), track=False)
            ):
                relative = f"overrides/{r.key}/{key}-{index}{suffix}"
                index += 1
        path = str(PurePosixPath(target).parent / resource_name(relative, (suffix,)))
        doc.setdefault(kind, {})[key] = {**(entry or {}), "file": relative}
        self.files[path] = r.layers(path, track=False)[1], text.encode()
        return path

    def remove(self, kind, key):
        _, doc = self.registry(kind)
        if key in doc.get(kind, {}):
            del doc[kind][key]
            if self.owns_file(kind, key):
                path = self.resources.items[kind][key].path
                self.files[path] = self.resources.layers(path)[1], None

    def finish(self):
        for kind, (name, doc) in self.registries.items():
            if kind == "prompts":
                for section in ("prompts", "rulePrompts"):
                    if not doc.get(section):
                        doc.pop(section, None)
            output = StringIO()
            self.yaml.dump(doc, output)
            self.files[name] = (
                self.resources.layers(name, track=False)[1],
                output.getvalue().encode(),
            )
