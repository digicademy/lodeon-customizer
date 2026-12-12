"""Use the bundled Gherkin grammar for model drafts and local example results."""

import json
from dataclasses import replace
from functools import cache
from importlib.resources import files
from textwrap import dedent, indent

from assistant.followups.contracts import FollowupContext, FollowupToolEvent
from assistant.followups.evaluation import match_followup_rule
from models.contracts import MODEL_TASKS
from resolver.configuration_schema import MODEL_WORKER_TASKS

from .authoring_model import AuthoringTask
from .graph_resources import scenarios_in
from .errors import FormError


@cache
def scenario_grammar():
    return json.loads(
        files(__package__).joinpath("scenario-grammar.json").read_text(encoding="utf-8")
    )


def read_scenario(source):
    if not isinstance(source, str):
        raise FormError("Enter one scenario with a title, conditions, a trigger and an action.")
    snippet = dedent(source).strip()
    if not snippet.startswith("Scenario:"):
        raise FormError("Start the scenario with ‘Scenario:’ and a title.")
    rules = scenarios_in("Feature: Preview\n" + indent(snippet, "  "), "scenario.feature")
    if len(rules) != 1 or not rules[0].scenario_name or rules[0].rule_name:
        raise FormError("Enter one complete scenario.")
    return rules[0]


def example_result(source, example):
    if example not in ("empty", "rows", "error"):
        raise FormError("Choose an example tool result.")
    rule = read_scenario(source)
    tool = next((str(c.value) for c in rule.conditions if c.type == "lastToolCallIs"), "run_sparql")
    rows = {"empty": 0, "rows": 3}.get(example)
    event = FollowupToolEvent(
        tool,
        "error" if rows is None else "success",
        result={"rowCount": rows} if rows is not None else None,
    )
    context = FollowupContext(user_message="", tool_events=(event,))
    # These are the only facts the example establishes. An endpoint error supplies no row count.
    facts = {
        "lastToolCallIs",
        "lastToolStatusIs",
        "lastToolCallIsEvidenceTool",
        "lastToolCallIsProposalTool",
        "lastToolResultIsSuccessfulEvidence",
        "storyProposalsEnabled",
        "storyProposalsDisabled",
        "currentToolCallsExist",
        "currentToolCallsDoNotExist",
    }
    if rows is not None:
        facts.update(("lastToolResultRowsEquals", "lastToolResultRowsAtLeast"))
    known = tuple(c for c in rule.conditions if c.type in facts)
    matched = match_followup_rule(replace(rule, conditions=known), context).matched
    if not matched:
        message = "No match. This scenario skips its actions."
    elif len(known) < len(rule.conditions):
        matched = None
        message = "This example lacks some of the turn facts required by this scenario."
    else:
        message = "The example matches every condition. The actions would run in the order shown."
    return {"match": matched, "tool": tool, "message": message}


def prepare_scenario_assistance(root, state, fields):
    goal = fields.get("goal", "")
    source = fields.get("source", "")
    creating = fields.get("creating", False)
    if (
        fields.get("suggestion") != "scenario"
        or not isinstance(goal, str)
        or not isinstance(source, str)
        or not isinstance(creating, bool)
    ):
        raise FormError("Choose a scenario to draft.")
    available = sorted(state["templates"])
    grammar = scenario_grammar()
    payload = {
        "graph": state["label"],
        "goal": goal,
        "currentScenario": source,
        "request": "new scenarios" if creating else "alternatives for this scenario",
        "conditions": [row["pattern"] for row in grammar if row["lane"] == "conditions"],
        "actions": [row["pattern"] for row in grammar if row["lane"] == "actions"],
        "modelTasks": list(MODEL_TASKS),
        "workers": list(MODEL_WORKER_TASKS),
        "queryTemplates": available,
    }

    def decode(replies):
        (reply,) = replies
        try:
            proposals = json.loads(
                reply.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
            )["suggestions"]
            if not isinstance(proposals, list):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            raise FormError("The model did not return a list of scenario suggestions.") from None
        results = []
        seen = set()
        for candidate in proposals:
            if not isinstance(candidate, dict) or not isinstance(candidate.get("source"), str):
                continue
            source_text = dedent(candidate["source"]).strip()
            try:
                rule = read_scenario(source_text)
            except FormError:
                continue
            if source_text in seen or any(
                action.template and action.template not in available for action in rule.actions
            ):
                continue
            summary = candidate.get("summary")
            results.append(
                {
                    "title": rule.scenario_name,
                    "source": source_text,
                    "summary": summary.strip() if isinstance(summary, str) else "",
                }
            )
            seen.add(source_text)
        if proposals and not results:
            raise FormError(
                "None of the suggested scenarios passed the Core Gherkin checks. Edit your goal or try again."
            )
        return {"suggestions": results}

    return AuthoringTask(
        "suggest-scenarios",
        [("Suggest scenarios", json.dumps(payload, ensure_ascii=False, indent=2))],
        decode,
    )
