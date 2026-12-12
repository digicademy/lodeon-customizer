"""Group the selected package's public files and link each to its actual editor."""

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from urllib.parse import quote, urlencode

from resolver.errors import ConfigResolverError

from .configuration import (
    effective_prompt_registry,
    package_settings,
    read_manifest,
    resource_paths,
)
from .graph_resources import GraphResources
from .import_source import local_path
from .package_inventory import package_inventory
from .profile_workspace import profile_directory

CATEGORIES = {
    "Package configuration": ("Package identity", "Package configuration", "Git exclusions"),
    "Prompts": ("Prompt registry", "Assistant prompt", "Broker routing prompt"),
    "Scenarios & rules": ("Follow-up rule registry", "Scenario feature", "Rule instruction"),
    "Competency questions": ("Competency questions",),
    "Ontologies": ("Ontology",),
    "Query Builder": (
        "Query paths and classes",
        "Generated Assistant schema",
        "Generated query builder",
    ),
    "SPARQL queries": ("SPARQL query",),
    "Documentation": ("Markdown document",),
    "Other files": ("Package file",),
}
KINDS = {kind: group for group, kinds in CATEGORIES.items() for kind in kinds}
EXTENSIONS = {
    ".md": "Markdown document",
    ".feature": "Scenario feature",
    ".rq": "SPARQL query",
    ".sparql": "SPARQL query",
}
EDITABLE = {"SPARQL query", "Markdown document"}


@dataclass
class FileUse:
    kind: str
    owners: set[str] = field(default_factory=set)
    editors: dict[str, str] = field(default_factory=dict)


def catalog(root):
    for required in ("config.yml", "lodeon.package.yml"):
        local_path(root, required)
    kinds = {}
    files, references, issues = package_inventory(root, file_kinds=kinds)
    items = {
        path: FileUse(
            kinds.get(path) or EXTENSIONS.get(PurePosixPath(path).suffix.lower(), "Package file")
        )
        for path in sorted(files)
    }

    def register(path, kind, owner="", url="", caption=""):
        item = items.get(path)
        if item is None:
            return
        if owner:
            item.owners.add(owner)
        if url:
            item.editors[url] = caption
        # A Markdown file can serve multiple graphs and prompt IDs. Keep all
        # links and put scenario-owned wording in its dedicated category.
        if kind != "Assistant prompt" or item.kind != "Rule instruction":
            item.kind = kind

    register("lodeon.package.yml", "Package identity", url="/", caption="Edit package details")
    register(".gitignore", "Git exclusions")
    for area, label in (
        ("models", "Models"),
        ("brokers", "Brokers"),
        ("graphs", "Knowledge Graphs"),
    ):
        register("config.yml", "Package configuration", url="/" + area, caption=label)

    config = package_settings(root / "config.yml")
    assistant = config.get("assistant", {})
    defaults = package_settings(resource_paths()[0])["assistant"]
    runtime = assistant.get("promptRegistryFile", defaults["promptRegistryFile"])
    routing_ids = {}
    for broker, spec in assistant.get("modelBrokers", {}).items():
        routing_ids.setdefault(spec.get("router", {}).get("prompt"), []).append(
            (broker, spec.get("label", broker))
        )
    local_registry = package_settings(root / runtime) if runtime in files else {}
    try:
        removals = read_manifest(root / "lodeon.package.yml").removals
        # Files also describes partial packages whose system prompt comes from another package.
        policy = effective_prompt_registry(root, runtime, local_registry, removals, graph=True)
    except ConfigResolverError:
        issues.append(f"Cannot resolve prompt uses in {runtime}.")
        policy = {}
    scenario_prompts = {
        binding["prompt"] for binding in policy.get("rulePrompts", {}).values() if binding
    }
    for key, entry in policy.get("prompts", {}).items():
        if isinstance(entry, dict) and entry.get("file"):
            path = str(PurePosixPath(runtime).parent / entry["file"])
            register(path, "Rule instruction" if key in scenario_prompts else "Assistant prompt")
            for broker, label in routing_ids.get(key, ()):
                register(
                    path,
                    "Broker routing prompt",
                    label,
                    "/brokers/edit/" + quote(broker, safe=""),
                    "Edit routing prompt",
                )

    builders = config.get("nodes", {}).get("sparql", {}).get("profiles", {})
    for key, graph in config.get("knowledgeGraph", {}).get("profiles", {}).items():
        owner = graph.get("label", key)
        graph_id = quote(key, safe="")
        scenarios = f"/graphs/scenarios/{graph_id}"
        prompts = f"/graphs/prompts/{graph_id}"
        context = graph.get("contextFiles", {})
        schema = context.get("assistantSchema")
        visual = builders.get(key, {}).get("configFile")
        profile = profile_directory(key, (schema, visual)) + "/profile.yml"
        for path, kind in (
            (profile, "Query paths and classes"),
            (schema, "Generated Assistant schema"),
            (visual, "Generated query builder"),
        ):
            register(path, kind, owner, f"/graphs/query-builder/{graph_id}", "Open Query Builder")
        for path in context.get("ontologies", []):
            register(path, "Ontology", owner, f"/graphs/ontologies/{graph_id}", "Open Ontologies")
        register(
            graph.get("competencyQuestionsFile"),
            "Competency questions",
            owner,
            f"/graphs/questions/{graph_id}",
            "Open Questions",
        )
        prompt_registry = graph.get("promptRegistryFile", runtime)
        rules_registry = graph.get(
            "followupRegistryFile",
            assistant.get("followupRegistryFile", defaults["followupRegistryFile"]),
        )
        register(prompt_registry, "Prompt registry", owner, prompts, "Open Prompts")
        register(prompt_registry, "Prompt registry", owner, scenarios, "Open Scenarios")
        register(rules_registry, "Follow-up rule registry", owner, scenarios, "Open Scenarios")

        state = GraphResources(root, key)
        for prompt, item in state.items["prompts"].items():
            if item.path not in items:
                continue
            if prompt in state.scenario_instructions:
                scenario = state.scenario_instructions[prompt]
                register(item.path, "Rule instruction", owner)
                active = state.scenario_locations.get(scenario)
                locations = (
                    [active] if active else state.inactive_scenario_locations.get(scenario, [])
                )
                for feature, index, title in locations:
                    register(
                        item.path,
                        "Rule instruction",
                        owner,
                        scenarios
                        + "?"
                        + urlencode({"feature": feature, "scenario": index, "instruction": prompt}),
                        "Edit scenario · " + title,
                    )
            elif items[item.path].kind != "Broker routing prompt":
                register(
                    item.path,
                    "Assistant prompt",
                    owner,
                    prompts + "?" + urlencode({"id": prompt}),
                    "Edit in Prompts",
                )
        for feature, item in state.items["rules"].items():
            register(
                item.path,
                "Scenario feature",
                owner,
                scenarios + "?" + urlencode({"feature": feature}),
                "Open feature in Scenarios",
            )
        for query in state.items["queries"].values():
            register(query.path, "SPARQL query", owner)
    return items, references, issues
