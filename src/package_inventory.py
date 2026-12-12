"""Describe the files and references of the open package for its local editor."""

import os
from collections import defaultdict
from pathlib import Path

import yaml
from resolver.contracts import PACKAGE_EXCLUDED_SOURCE_PARTS, PACKAGE_MANIFEST_NAME

from .configuration import ConfigError, load_configuration, package_settings, read_manifest

PRIVATE_PARTS = PACKAGE_EXCLUDED_SOURCE_PARTS | {".ds_store", ".venv", "node_modules"}


def public_name(name):
    name = name.casefold()
    return name not in PRIVATE_PARTS and (not name.startswith(".env.") or name == ".env.example")


def public_files(root, issues):
    files = set()

    def unreadable(error):
        issues.append(f"Cannot list {Path(error.filename).relative_to(root)}.")

    for folder, dirs, names in os.walk(root, onerror=unreadable):
        here = Path(folder)
        dirs[:] = [d for d in dirs if public_name(d) and not (here / d).is_symlink()]
        for name in names:
            path = here / name
            if public_name(name) and not path.is_symlink() and path.is_file():
                files.add(path.relative_to(root).as_posix())

    return files


def package_inventory(root, *, file_kinds=None):
    issues = []
    files = public_files(root, issues)
    return files, registered_files(root, files.__contains__, issues, file_kinds=file_kinds), issues


def registered_files(root, present, issues, *, file_kinds=None):
    references = defaultdict(set)

    def register(name, owner, kind=None):
        if isinstance(name, str) and name:
            path = Path(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or not all(public_name(part) for part in path.parts)
            ):
                issues.append(f"{owner} references a path outside the public package.")
                return
            references[name].add(owner)
            if kind and file_kinds is not None:
                file_kinds[name] = kind

    manifest = read_manifest(root / PACKAGE_MANIFEST_NAME)
    register(PACKAGE_MANIFEST_NAME, "Package identity")
    register("config.yml", "Package configuration")
    if extension := manifest.editor_extensions:
        for name in (extension.entry, *extension.styles):
            register(name, "Editor extension")

    config = root / "config.yml"
    effective = load_configuration(config, dependencies=issues)
    doc = package_settings(config)
    assistant = doc.get("assistant", {})
    graphs = doc.get("knowledgeGraph", {})
    models = assistant.get("modelProfiles", {})
    for broker, definition in assistant.get("modelBrokers", {}).items():
        for member in definition.get("members", {}):
            if member not in models:
                issues.append(
                    f"Broker {broker} uses model {member} from the instance or another package."
                )
    graph_ids = graphs.get("profiles", {})
    if (default := graphs.get("defaultProfile")) and default not in graph_ids:
        issues.append(f"The default graph {default} has no graph definition in this package.")

    registries = defaultdict(set)
    for owner, settings in [("Assistant", assistant), *graph_ids.items()]:
        for field, section in (
            ("promptRegistryFile", "prompts"),
            ("followupRegistryFile", "rules"),
        ):
            name = settings.get(field)
            if settings is assistant and not name:
                inherited = effective["assistant"][field]
                if present(inherited):
                    name = inherited
            if name:
                register(
                    name,
                    f"{owner} · {section}",
                    "Prompt registry" if section == "prompts" else "Follow-up rule registry",
                )
                registries[name].add(section)

    for registry, sections in registries.items():
        if not present(registry):
            continue
        try:
            entries = package_settings(root / registry)
            for section in sections:
                for key, entry in entries.get(section, {}).items():
                    if isinstance(entry, dict) and isinstance(entry.get("file"), str):
                        register(
                            (Path(registry).parent / entry["file"]).as_posix(),
                            f"{section} · {key}",
                            "Assistant prompt" if section == "prompts" else "Scenario feature",
                        )
        except (OSError, AttributeError, ConfigError, yaml.YAMLError):
            issues.append(f"Cannot read the registrations in {registry}.")

    for key, graph in graph_ids.items():
        context = graph.get("contextFiles", {})
        register(context.get("assistantSchema"), f"{key} · Assistant schema")
        for name in context.get("ontologies", []):
            register(name, f"{key} · Ontology")
        register(graph.get("competencyQuestionsFile"), f"{key} · Competency questions")
        for tool in graph.get("externalMcpTools", []):
            server = tool.get("server")
            registered = assistant.get("externalMcp", {}).get("servers", {}).get(server, {})
            if tool.get("tool") not in registered.get("tools", {}):
                issues.append(
                    f"{key} uses external tool {server} / {tool.get('tool')} from another package."
                )

    for kind in ("sparql", "graphExplorer"):
        for key, profile in doc.get("nodes", {}).get(kind, {}).get("profiles", {}).items():
            register(profile.get("configFile"), f"{key} · Visual query builder")
            if key not in graph_ids:
                issues.append(
                    f"{kind} settings for {key} need its graph definition from another package."
                )

    editor = doc.get("editor", {})
    register(editor.get("welcomeStory", {}).get("file"), "Welcome story")
    register(editor.get("richText", {}).get("configFile"), "Rich text")
    register(doc.get("metadata", {}).get("configFile"), "Metadata")
    register(doc.get("renderer", {}).get("enginesFile"), "Rendering engines")
    for asset, variants in doc.get("application", {}).get("branding", {}).items():
        for theme, name in variants.items():
            register(name, f"{asset} · {theme}")

    return references
