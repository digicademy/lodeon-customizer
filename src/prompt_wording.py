"""Prepare additions to a graph prompt for the author to select and edit."""

import json

from resolver.resource_schemas import PROMPT_VARIABLE_PATTERN

from .authoring_model import AuthoringTask
from .errors import FormError


def prepare_prompt_wording(fields):
    payload = {key: fields.get(key, "") for key in ("title", "wording", "passage", "goal")}
    if not all(isinstance(value, str) for value in payload.values()):
        raise FormError("Check the prompt wording and optional editing goal.")
    if payload["passage"] not in payload["wording"]:
        raise FormError("Select the passage again in the current wording.")
    for key in ("variables", "uses"):
        values = fields.get(key, [])
        if not isinstance(values, list) or not all(isinstance(value, str) for value in values):
            raise FormError("Reopen the prompt to load its uses and variables.")
        payload[key] = values

    def decode(replies):
        (reply,) = replies
        try:
            response = json.loads(
                reply.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
            )
            additions = response["additions"]
            if not isinstance(additions, list) or not all(
                isinstance(item, str) and item.strip() for item in additions
            ):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            raise FormError(
                "The model returned no usable wording. Try again or edit the prompt directly."
            ) from None
        for addition in additions:
            for name in PROMPT_VARIABLE_PATTERN.findall(addition):
                if name not in payload["variables"]:
                    raise FormError(
                        f"The model used a variable unavailable here: {name}. Request another suggestion."
                    )
        return {"additions": list(dict.fromkeys(item.strip() for item in additions))}

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    return AuthoringTask("suggest-prompt-wording", [("Suggest wording", text)], decode)
