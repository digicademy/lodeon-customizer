"""Project just the selected graph's active scenarios for one Assistant follow-up check."""

from pathlib import PurePosixPath
from textwrap import dedent, indent

from .graph_resources import GraphResources, PACKAGE, scenarios_in
from .import_source import mapping, resource_name
from .scenario_workspace import feature_details


def editorial_capabilities(root, key):
    r = GraphResources(root, key, instance_rule_references=True)

    def contributed(kind):
        setting, runtime, graph, _, _ = r.registries[kind]
        if graph or r.layers(runtime)[1] is not None:
            return True
        return any(item.origin == PACKAGE for item in r.items[kind].values())

    return {
        "hasPrompts": contributed("prompts"),
        "hasQuestions": bool(r.graph.get("competencyQuestionsFile")),
        "hasScenarios": contributed("rules")
        or any(item.origin == PACKAGE for item in r.items["queries"].values()),
    }


def candidates(item, phase, task):
    rules = {rule.id: rule for rule in scenarios_in(item.text, item.path)}
    feature = feature_details(item.text, item.path)
    selected = []
    for scene in feature["scenarios"]:
        rule = rules[scene["id"]]
        context = {"followupPhaseIs": phase, "modelTaskIs": task}
        if any(c.type in context and c.value != context[c.type] for c in rule.conditions):
            continue
        selected.append((scene, rule))
    if not selected:
        return None
    lines = ["Feature: " + feature["title"]]
    previous = None
    for scene, rule in selected:
        group = scene["group"]
        if group and group != previous:
            lines.append("  Rule: " + group)
        # In a valid feature every ungrouped scenario precedes the first Rule.
        padding = "    " if group else "  "
        if rule.tags:
            lines.append(padding + " ".join(rule.tags))
        lines.append(indent(dedent(scene["source"]), padding))
        previous = group
    return "\n".join(lines)


def scenario_contribution(root, key, action, data):
    r = GraphResources(root, key, instance_rule_references=True)
    _, runtime, graph_registry, effective, valid = r.registries["rules"]
    if not valid:
        raise ValueError("graph_resource_unavailable")
    if action == "scenarios":
        if set(data) != {"phase", "modelTask"} or not all(
            isinstance(s, str) for s in data.values()
        ):
            raise ValueError("invalid_request")
        # A file-only override inherits the instance's chain and limits.
        path = graph_registry or runtime
        _, raw = r.layers(path)
        edited = mapping(raw, path)
        result = {k: effective[k] for k in ("chain", "limits") if k in edited}
        result["features"] = {}
        for file_id in r.chain:
            item = r.items["rules"].get(file_id)
            if item and item.registration == PACKAGE and item.problem:
                raise ValueError("graph_resource_unavailable")
            if item is not None and item.origin == PACKAGE:
                if item.problem:
                    raise ValueError("graph_resource_unavailable")
                result["features"][file_id] = candidates(item, data["phase"], data["modelTask"])
        return result

    if set(data) != {"ruleId", "template"} or not all(isinstance(s, str) for s in data.values()):
        raise ValueError("invalid_request")
    name = resource_name(data["template"], (".sparql",))
    if not name.startswith("queries/"):
        raise ValueError("invalid_request")
    owner = r.scenario_locations.get(data["ruleId"])
    if owner is None:
        return {"text": None}
    item = r.items["rules"][owner[0]]
    rule = next(rule for rule in scenarios_in(item.text, item.path) if rule.id == data["ruleId"])
    if not any(a.template == name for a in rule.actions):
        raise ValueError("denied")
    path = (PurePosixPath(graph_registry or runtime).parent / name).as_posix()
    _, raw = r.layers(path)
    return {"text": raw.decode("utf-8-sig") if raw is not None else None}
