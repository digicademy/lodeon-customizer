"""Prepare the question-to-path suggestion and the local comparison of two SPARQL drafts."""

import json

from .authoring_model import AuthoringTask
from .errors import FormError
from .model_review import evaluate_drafts


def prepare_question_authoring(fields):
    action = fields["suggestion"]
    question, vocabulary = (fields[k].strip() for k in ("question", "vocabulary"))
    if not question:
        raise FormError("Enter the working question.")
    text = question + "\n\nVocabulary:\n" + vocabulary
    if action == "suggest-path":
        entries = json.loads(vocabulary)
        ids = {row["id"] for row in entries}

        def decode(replies):
            (answer,) = replies
            try:
                value = json.loads(
                    answer.strip().removeprefix("```json").removeprefix("```").removesuffix("```"),
                    strict=False,
                )
                steps, label, explanation = value["steps"], value["label"], value["guidance"]
                if (
                    not isinstance(steps, list)
                    or not steps
                    or not all(isinstance(s, str) and s in ids for s in steps)
                    or not isinstance(label, str)
                    or not label.strip()
                    or not isinstance(explanation, str)
                    or not explanation.strip()
                ):
                    raise ValueError()
            except (KeyError, TypeError, ValueError):
                raise FormError(
                    "The model could not identify a path from these entries. Choose a connection or revise the question."
                ) from None
            return {"steps": steps, "label": label.strip(), "explanation": explanation.strip()}

        return AuthoringTask(prompt=action, inputs=[("Suggest a connection", text)], decode=decode)
    if action != "model-check":
        raise FormError("Choose a graph authoring action.")
    guidance = fields["guidance"].strip()
    if not guidance:
        raise FormError("Enter the revised guidance.")
    records, reference = fields.get("records", "").strip(), fields.get("reference", "").strip()

    def compare(replies):
        baseline, guided = replies
        drafts = {"baseline": baseline, "guided": guided}
        if records and reference:
            drafts["evaluation"] = evaluate_drafts(records, reference, drafts)
        return drafts

    return AuthoringTask(
        prompt=action,
        inputs=[
            ("Without additional guidance", text),
            ("With revised guidance", text + "\n\nGuidance:\n" + guidance),
        ],
        decode=compare,
    )
