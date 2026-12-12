"""Project only the registered instructions or example questions needed by one graph call."""

from competency_questions import (
    COMPETENCY_QUESTION_ID_RE,
    parse_competency_questions,
    sample_suggestion_questions,
)
from resolver.errors import ConfigResolverError
from resolver.prompt_policy import STEP_FACTS
from resolver.resource_schemas import validate_prompt_registry

from .graph_resources import GraphResources, PACKAGE, scenarios_in
from .import_source import local_path, mapping, resource_name
from .errors import FormError


def _scenario_step(resources, rule_id, step):
    location = resources.scenario_locations.get(rule_id)
    if not location:
        return False
    feature = resources.items["rules"][location[0]]
    rule = next(rule for rule in scenarios_in(feature.text, feature.path) if rule.id == rule_id)
    for action in rule.actions:
        if action.type == "retryModel" and step in {
            "chat",
            "synthesisContinuation",
            "proposalRetry",
        }:
            return True
        if action.type == "requestOneProposalAfterEvidence" and step == "proposalRetry":
            return True
        if action.type == "requestFinalSynthesis" and step == "finalSynthesis":
            return True
        if action.type == "continueModelLoop" and step == (
            "finalSynthesis" if action.task == "answer" else "synthesisContinuation"
        ):
            return True
    return False


def _prompt_step(root, key, request):
    step = request.get("step")
    facts = request.get("facts")
    rule = request.get("ruleId")
    if (
        set(request) != {"step", "facts", "policy", "ruleId"}
        or not isinstance(step, str)
        or step not in STEP_FACTS
        or not isinstance(facts, dict)
        or facts.keys() - STEP_FACTS[step]
        or any(type(value) is not bool for value in facts.values())
        or (rule is not None and not isinstance(rule, str))
    ):
        raise FormError("Invalid Assistant prompt step.")
    hosted = request["policy"]
    try:
        validate_prompt_registry(hosted)
    except ConfigResolverError:
        raise FormError("Invalid Assistant prompt assignments.") from None
    if (
        set(hosted) - {"schemaVersion", "systemPrompt", "steps", "rulePrompts"}
        or set(hosted.get("steps", {})) - {step}
        or set(hosted.get("rulePrompts", {})) - {rule}
    ):
        raise FormError("Expected the assignments for the active Assistant step.")

    resources = GraphResources(root, key)
    _, runtime, _, _, valid = resources.registries["prompts"]
    if not valid:
        raise FormError("Check the registered prompts for this graph.")
    local = mapping(resources.layers(runtime)[1], runtime)
    graph = resources.graph_prompts
    # A graph selecting its own base starts a fresh set of additions, except for the probe.
    patch = {}
    base = graph.get("systemPrompt", local.get("systemPrompt"))
    if base is not None:
        patch["systemPrompt"] = base
    if step in graph.get("steps", {}):
        patch["steps"] = {step: graph["steps"][step]}
    elif "systemPrompt" in graph and step != "toolCallingProbe":
        patch["steps"] = {step: []}
    elif step in local.get("steps", {}):
        patch["steps"] = {step: local["steps"][step]}
    if rule:
        if rule in graph.get("rulePrompts", {}):
            patch["rulePrompts"] = {rule: graph["rulePrompts"][rule]}
        elif "systemPrompt" in graph:
            patch["rulePrompts"] = {rule: None}
        elif rule in local.get("rulePrompts", {}):
            patch["rulePrompts"] = {rule: local["rulePrompts"][rule]}
    # The patch describes individual changes after inheritance. An instance base edit
    # alone keeps the active step assignments.
    effective = dict(hosted, **patch)
    # Hosted assignments describe this call. Only the package's own effective
    # assignments authorize disclosure of locally registered wording.
    uses = [
        use
        for use in effective.get("steps", {}).get(step, [])
        if use in resources.steps.get(step, [])
        and use["prompt"] not in resources.scenario_instructions
    ]
    if (
        step != "toolCallingProbe"
        and effective["systemPrompt"] == resources.system_prompt
        and resources.system_prompt not in resources.scenario_instructions
    ):
        uses.append({"prompt": resources.system_prompt})
    binding = effective.get("rulePrompts", {}).get(rule)
    if binding:
        if binding == resources.rule_prompts.get(rule) and _scenario_step(resources, rule, step):
            uses.append(binding)
        elif rule in patch.get("rulePrompts", {}):
            raise FormError("The selected graph has no instruction for that scenario at this step.")
    definitions = {}
    for use in uses:
        pid = use["prompt"]
        item = resources.items["prompts"].get(pid)
        if item is None or PACKAGE not in (item.origin, item.registration):
            continue
        if item.problem or item.text is None:
            raise FormError("A registered instruction for this step is unavailable.")
        definition = definitions.setdefault(pid, {"variables": item.entry.get("variables", [])})
        if "when" not in use or facts.get(use["when"]):
            definition["text"] = item.text.strip()
    return {"policy": patch, "definitions": definitions}


def read_editorial(root, key, action, request):
    if not isinstance(request, dict):
        raise FormError("Expected Assistant graph arguments.")
    if action == "prompt-step":
        return _prompt_step(root, key, request)
    config = mapping(local_path(root, "config.yml").read_bytes(), "config.yml")
    graph = config["knowledgeGraph"]["profiles"][key]
    path = resource_name(graph.get("competencyQuestionsFile"), (".md",))
    source = local_path(root, path).read_text(encoding="utf-8-sig")
    questions = [item for item in parse_competency_questions(source) if item.is_suggestion_enabled]
    selected = request.get("questionId")
    if selected is not None and (
        not isinstance(selected, str) or not COMPETENCY_QUESTION_ID_RE.fullmatch(selected)
    ):
        raise FormError("Invalid competency question ID.")
    if action == "question-reference" and set(request) == {"questionId"} and selected:
        return {
            "query": next((item.reference_sparql for item in questions if item.id == selected), "")
        }
    if (
        action != "question-list"
        or set(request) - {"starter", "questionId"}
        or type(request.get("starter")) is not bool
    ):
        raise FormError("Invalid competency question selection.")
    starter = request["starter"]
    eligible = [q for q in questions if not starter or q.is_initial_suggestion]
    rows = []
    for q in sample_suggestion_questions(eligible, selected):
        if starter:
            row = {"id": q.id, "label": q.suggestion_label}
        else:
            row = {"label": q.suggestion_label, "category": q.category}
            if q.reference_sparql:
                row["id"] = q.id
        rows.append(row)
    return {"questions": rows}
