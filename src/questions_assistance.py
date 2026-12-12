"""Prepare reviewed suggestions for a graph's competency questions and answer expectations."""

import json
import re

from .authoring_model import AuthoringTask
from .errors import FormError
from .profile_discovery import ontology_terms
from .profile_workspace import snapshot
from .query_builder_assistance import select_fields


def question_key(text):
    return tuple(re.findall(r"\w+", text.casefold()))


def suggestion_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError()
    return value.strip()


def questions_context(root, state):
    profile = snapshot(root, state["key"])["profile"]
    context = {
        "graph": select_fields(state["graph"], ("label", "description")),
        "classes": [
            select_fields(row, ("id", "label", "role")) for row in profile.get("classes", [])
        ],
        "paths": [
            select_fields(row, ("source", "label", "target", "datatype", "description"))
            for row in profile.get("properties", [])
        ],
        "existingQuestions": [entry["wording"] for entry in state["questions"]],
    }
    if not context["paths"] and state["graph"].get("contextFiles", {}).get("ontologies"):
        terms = ontology_terms(root, state["graph"])
        context["ontology"] = {
            "classes": [select_fields(row, ("iri", "label")) for row in terms["classes"]],
            "properties": [
                select_fields(row, ("iri", "label", "domain", "range"))
                for row in terms["properties"]
            ],
        }
    return context


def prepare_questions_assistance(root, state, fields):
    action = fields.get("suggestion")
    if action == "questions":
        payload = questions_context(root, state)
        prompt, label, result_key = "suggest-competency-questions", "Suggest questions", "questions"
    elif action == "expectation":
        wording, guidance = fields.get("wording"), fields.get("guidance", "")
        if not isinstance(wording, str) or not wording.strip() or not isinstance(guidance, str):
            raise FormError("Enter a question before asking for an expectation.")
        payload = {
            "graph": select_fields(state["graph"], ("label", "description")),
            "wording": wording,
            "guidance": guidance,
        }
        prompt, label, result_key = (
            "suggest-answer-expectations",
            "Suggest an expectation",
            "expectations",
        )
    else:
        raise FormError("Choose a question authoring action.")

    def decode(replies):
        (reply,) = replies
        try:
            response = json.loads(
                reply.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
            )
            rows = response[result_key]
            if not isinstance(rows, list):
                raise ValueError()
            result = []
            seen = {question_key(text) for text in payload.get("existingQuestions", [])}
            for row in rows:
                if action == "questions":
                    wording = suggestion_text(row["wording"])
                    suggestion = {"wording": wording, "guidance": suggestion_text(row["guidance"])}
                else:
                    wording = suggestion = suggestion_text(row)
                key = question_key(wording)
                if key and key not in seen:
                    seen.add(key)
                    result.append(suggestion)
        except (ValueError, KeyError, TypeError):
            raise FormError(
                "The model returned an unreadable suggestion. Try again or edit the question directly."
            ) from None
        return {result_key: result}

    return AuthoringTask(
        prompt, [(label, json.dumps(payload, ensure_ascii=False, indent=2))], decode
    )
