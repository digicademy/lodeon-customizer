"""Prepare graph-authoring messages for review and run the confirmed personal model."""

from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

from .authoring_prompts import authoring_system_prompt
from .execution import execute_model
from .model_form import FormError

REVIEW_LIFETIME = 60 * 60


@dataclass
class AuthoringTask:
    prompt: str
    inputs: list[tuple[str, str]]
    decode: Callable[[list[str]], dict]


@dataclass
class AuthoringRequest:
    scope: tuple
    model: dict
    calls: list[dict]
    decode: Callable[[list[str]], dict]
    created: float
    started: bool = False


def prepare_review(requests, scope, offer, task):
    # Normally the dialog releases its draft on send, close or navigation. Reclaim
    # abandoned, unsent previews too if the browser was killed while reviewing one.
    now = monotonic()
    for key, draft in tuple(requests.items()):
        if not draft.started and now - draft.created >= REVIEW_LIFETIME:
            del requests[key]
    instruction = authoring_system_prompt(task.prompt)
    calls = [{"label": label, "messages": [{"role": "system", "content": instruction},
                                           {"role": "user", "content": text}]} for label, text in task.inputs]
    model = {"source": "personal", "id": offer["target"]["profileId"], "label": offer["label"], "provider": offer["provider"]}
    request_id = uuid4().hex
    requests[request_id] = AuthoringRequest(scope, model, calls, task.decode, now)
    return {"requestId": request_id, "model": model, "calls": calls}


def claim_review(requests, scope, request_id, selected_model):
    request = requests.get(request_id)
    if request is None or request.scope != scope or request.model["id"] != selected_model or request.started:
        raise FormError("This request is no longer available. Review a new suggestion request.")
    if monotonic() - request.created >= REVIEW_LIFETIME:
        del requests[request_id]
        raise FormError("The input review expired. Review a new suggestion request.")
    request.started = True
    return request


def invoke_personal(models, model, messages, operation_id):
    offer, = models.catalog([model])["models"]
    bounds = {key: offer["limits"][key] for key in ("maxInputCharacters", "maxOutputTokens", "modelRequestTimeoutSeconds")}
    result = execute_model(models, model, operation_id=operation_id, connection_id="local-authoring",
                           call_id=uuid4().hex, messages=messages, tools=[], generation=offer["generation"], bounds=bounds)
    content = result.get("completion", {}).get("content")
    if not isinstance(content, str) or not content.strip():
        code = result.get("error", {}).get("code", "empty response")
        if code == "assistant.model.context_limit_exceeded":
            raise FormError("The graph terms exceed this model’s input limit. Choose a model with a larger input limit.")
        raise FormError(f"The model returned no draft ({code}).")
    return content.strip()


def generate_review(models, request_id, request, check_current):
    replies = []
    for call in request.calls:
        check_current()
        replies.append(invoke_personal(models, request.model["id"], call["messages"], request_id))
    result = request.decode(replies)
    check_current()
    return {**result, "model": request.model}
