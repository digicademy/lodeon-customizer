"""Serve local graph editors with the same model choice, input review and revision checks."""

import json
from urllib.parse import unquote, urlsplit

from .authoring_model import claim_review, generate_review, invoke_personal, prepare_review
from .authoring_selection import active_model, authoring_state, choose_model
from .configuration import ConfigError
from .desktop import page
from .model_form import FormError


def submission(handler):
    if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
        raise ValueError("denied")
    lengths = handler.headers.get_all("Content-Length", [])
    if ("Transfer-Encoding" in handler.headers or handler.headers.get_content_type() != "application/json"
            or len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal()
            or not 0 < int(lengths[0]) <= 2_097_152):
        raise ValueError("invalid_request")
    fields = json.loads(handler.rfile.read(int(lengths[0])))
    if not isinstance(fields, dict):
        raise ValueError("invalid_request")
    return fields


def cancel_review(server, token):
    request = server.authoring_requests.pop(token)
    request.cancelled.set()
    if request.model["source"] == "instance":
        server.grants.cancel_authoring(token)


def handle_graph_page(handler, *, title, snapshot, screen, edit, prepare=None):
    server = handler.server
    fields = submission(handler) if handler.command == "POST" else None
    key = unquote(urlsplit(handler.path).path.rsplit("/", 1)[-1])
    try:
        with server.settings_lock:
            if server.folder_warning:
                raise FormError("Choose a local package first.")
            root = server.data
            action = fields.get("action") if fields is not None else None
            if prepare is None and action in {"authoring-models", "choose-model", "prepare", "generate", "cancel"}:
                raise FormError("This page edits graph settings.")
            if action in {"generate", "cancel"}:
                token = fields.get("requestId")
                if set(fields) != {"action", "revision", "requestId"} or not isinstance(token, str) or not token:
                    raise FormError("Choose a reviewed authoring request.")
                if action == "cancel":
                    request = server.authoring_requests.get(token)
                    if request and request.scope[:3] == (root, key, fields["revision"]) and request.scope[-1] == title:
                        cancel_review(server, token)
                    return handler._reply(200, {"cancelled": True})
            state = snapshot(root, key)
            if fields is None:
                return screen(handler, root, key, state)
            if fields.get("revision") != state["revision"]:
                raise ConfigError("config_changed")
            models = server.models
            scope = (root, key, state["revision"], models.revision, title)
            if action == "authoring-models":
                return handler._reply(200, authoring_state(server, root, key))
            if action == "choose-model":
                old = authoring_state(server, root, key)["model"]
                choice = choose_model(server, root, key, fields["model"])
                if choice["model"] != old:
                    for token, review in tuple(server.authoring_requests.items()):
                        if review.scope[:2] == scope[:2]:
                            cancel_review(server, token)
                return handler._reply(200, choice)
            if action == "prepare":
                model = active_model(server, root, key)
                if not model or fields.get("model") != model["id"]:
                    raise FormError("This model is unavailable. Open Authoring model to choose an available model.")
                task = prepare(root, state, fields)
                return handler._reply(200, prepare_review(server.authoring_requests, scope, model, task))
            if action == "generate":
                model = active_model(server, root, key)
                request = claim_review(server.authoring_requests, scope, token, model)
                grants = server.grants
            else:
                result = edit(server, root, key, state, fields)
                if (action == "save" and isinstance(result, dict) and "revision" in result
                        and result["revision"] != state["revision"]):
                    server.grants.catalog_changed(graphs=True)

        if action != "generate":
            # A reference query uses the checked graph connection without holding the package lock during HTTP.
            return handler._reply(200, result() if callable(result) else result)

        def check_current():
            with server.settings_lock:
                if (server.folder_warning or server.data != root or server.models is not models
                        or snapshot(root, key)["revision"] != state["revision"]):
                    raise ConfigError("config_changed")
                if (server.authoring_requests.get(token) is not request
                        or active_model(server, root, key) != request.model):
                    raise FormError("The authoring request was cancelled. The draft was preserved.")

        def invoke(messages):
            if model["source"] == "instance":
                return grants.invoke_authoring(model["connectionId"], model["profileId"], messages, token, request.cancelled)
            return invoke_personal(models, model["id"], messages, token)

        try:
            result = generate_review(request, invoke, check_current)
            return handler._reply(200, result)
        finally:
            with server.settings_lock:
                server.authoring_requests.pop(token, None)
    except (BrokenPipeError, ConnectionResetError):
        return
    except (ConfigError, ValueError, TypeError, KeyError, AttributeError, OSError) as error:
        stale = isinstance(error, ConfigError) and str(error) == "config_changed"
        message = (f"The package changed. Reopen {title} to load its current settings." if stale else
                   str(error) if isinstance(error, FormError) else f"Could not read the {title} settings.")
        if fields is None:
            return page(handler, message, 409 if stale else 400, area="graphs")
        try:
            return handler._reply(409 if stale else 400, {"message": message})
        except (BrokenPipeError, ConnectionResetError):
            return
