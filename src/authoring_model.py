"""Run a Customizer authoring prompt with the selected personal model and its limits."""

from uuid import uuid4

from .authoring_prompts import authoring_system_prompt
from .execution import execute_model
from .model_form import FormError


def authoring_call(models, model, action):
    if model not in models.profile_ids:
        raise FormError("Choose a model configured in this local package.")
    offer, = models.catalog([model])["models"]
    bounds = {key: offer["limits"][key] for key in ("maxInputCharacters", "maxOutputTokens", "modelRequestTimeoutSeconds")}
    instruction = authoring_system_prompt(action)
    operation = str(uuid4())

    def call(text):
        messages = [{"role": "system", "content": instruction}, {"role": "user", "content": text}]
        result = execute_model(models, model, operation_id=operation, connection_id="local-authoring",
                               call_id=str(uuid4()), messages=messages, tools=[], generation=offer["generation"], bounds=bounds)
        content = result.get("completion", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            code = result.get("error", {}).get("code", "empty response")
            if code == "assistant.model.context_limit_exceeded":
                raise FormError("The graph terms exceed this model’s input limit. Choose a model with a larger input limit.")
            raise FormError(f"The model returned no draft ({code}).")
        return content.strip()

    return call
