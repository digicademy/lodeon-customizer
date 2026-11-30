"""Local desktop Query Builder. The saved profile is the source for both graph artifacts."""

import json
from html import escape
from urllib.parse import unquote, urlsplit

from .authoring_model import claim_review, generate_review, invoke_personal, prepare_review
from .authoring_selection import active_model, authoring_state, choose_model
from .configuration import ConfigError
from .authoring_ui import authoring_dialogs, model_control
from .desktop import page, send_editor
from .graph_layout import graph_layout
from .model_form import FormError
from .ontology_files import file_terms
from .profile_workspace import DivergentOutputs, save, saved_files, snapshot
from .profile_authoring import prepare_question_authoring
from .query_builder_assistance import prepare_query_authoring
from .sparnatural_preview import icon_names, preview_panel
from .workspace_ui import lead, template, workspace_dialog, workspace_footer


def linked_terms(root, graph):
    indexed = {"classes": {}, "properties": {}}
    issues = []
    for name in graph.get("contextFiles", {}).get("ontologies", []):
        try:
            terms = file_terms(root, name)
            for kind, entries in indexed.items():
                for term in terms[kind]:
                    entries.setdefault(term["iri"], term)
        except (FormError, OSError) as error:
            issues.append(str(error) if isinstance(error, FormError) else f"Cannot read {name}.")
    return {k: list(v.values()) for k, v in indexed.items()}, issues


def screen(handler, root, key, state):
    ontology, notices = linked_terms(root, state["graph"])
    if state["readonly"]:
        notices.insert(0, state["readonly"])
    label = state["graph"].get("label", key)
    data = dict(key=key, profile=state["profile"], revision=state["revision"], readonly=state["readonly"],
                ontology=ontology, icons=icon_names(), authoring=authoring_state(handler.server, root, key))
    refs = (None, *state["registered"])
    buttons = "".join(f'<button type="button" class="ld-button" data-qb-file="{i}" aria-haspopup="dialog">'
                      f'{escape((ref or path.name).rsplit("/", 1)[-1])}</button>'
                      for i, (path, ref) in enumerate(zip(state["paths"], refs)))
    close = '<button type="button" class="ld-button" data-dialog-close>Close</button>'
    dialogs = (authoring_dialogs()
               + workspace_dialog("qb-file-dialog", "Package file", '<pre class="qb-file-content"><code></code></pre>', close)
               + workspace_dialog("qb-review", "Review generated files",
                   '<p>These files contain independent edits. Compare the saved and generated versions before replacing them.</p>'
                   '<div id="qb-comparison"></div>', '<button type="button" class="ld-button" data-dialog-close>Keep editing</button>'
                   '<button type="button" class="ld-button" id="qb-confirm">Replace reviewed files and save</button>'))
    body = template("query-builder.html").substitute(
        lead=lead("Query Builder", "Describe your graph once to help the Assistant write better SPARQL queries and let people find their way through your data with the Visual Query Builder."),
        state=escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")), quote=True),
        notice="".join(f'<p class="feedback">{escape(msg)}</p>' for msg in notices),
        model_control=model_control(),
        buttons=buttons, dialogs=dialogs, preview=preview_panel(key, state),
        save_context='' if state["readonly"] else 'data-workspace-save="Save Query Builder"')
    action = '' if state["readonly"] else '<button type="submit" class="kg-primary" form="qb-save">Save</button>'
    footer = workspace_footer("Query Builder · " + label, action)
    frame = graph_layout(key, label, body, "query-builder", server=handler.server, footer=footer)
    return send_editor(handler, frame, 200, title="Query Builder", area=None, allow_preview=True,
                       scripts=("query-drawing.js", "query-fields.js", "query-gallery.js", "query-designer.js",
                                "sparnatural-preview.js", "graph-authoring.js", "query-builder-page.js"))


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


def prepare_request(server, root, key, state, scope, fields):
    model = active_model(server, root, key)
    if not model or fields.get("model") != model["id"]:
        raise FormError("This model is unavailable. Open Authoring model to choose an available model.")
    suggestion = fields.get("suggestion")
    if suggestion in {"suggest-path", "model-check"}:
        task = prepare_question_authoring(fields)
    elif suggestion in {"paths", "setting"}:
        if state["readonly"]:
            raise FormError(state["readonly"])
        if suggestion == "setting" and not fields.get("kind"):
            raise FormError("Choose a Query Builder setting.")
        terms, _ = linked_terms(root, state["graph"])
        task = prepare_query_authoring(fields, terms)
    else:
        raise FormError("Choose a graph authoring action.")
    return prepare_review(server.authoring_requests, scope, model, task)


def cancel_review(server, token):
    request = server.authoring_requests.pop(token)
    request.cancelled.set()
    if request.model["source"] == "instance":
        server.grants.cancel_authoring(token)


def handle(handler):
    server = handler.server
    fields = submission(handler) if handler.command == "POST" else None
    key = unquote(urlsplit(handler.path).path.rsplit("/", 1)[-1])
    try:
        with server.settings_lock:
            if server.folder_warning:
                raise FormError("Choose a local package first.")
            root = server.data
            action = fields.get("action") if fields is not None else None
            if action in {"generate", "cancel"}:
                token = fields.get("requestId")
                if set(fields) != {"action", "revision", "requestId"} or not isinstance(token, str) or not token:
                    raise FormError("Choose a reviewed authoring request.")
                if action == "cancel":
                    request = server.authoring_requests.get(token)
                    if request and request.scope[:3] == (root, key, fields["revision"]):
                        cancel_review(server, token)
                    return handler._reply(200, {"cancelled": True})
            state = snapshot(root, key)
            if fields is None:
                return screen(handler, root, key, state)
            if fields.get("revision") != state["revision"]:
                raise ConfigError("config_changed")
            if action == "file":
                index = fields.get("index")
                if type(index) is not int or index not in range(3):
                    raise FormError("Choose a Query Builder file.")
                return handler._reply(200, saved_files(root, state)[index])
            models = server.models
            scope = (root, key, state["revision"], models.revision)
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
            if action == "save":
                if state["readonly"]:
                    raise FormError(state["readonly"])
                source = fields["profile"]
                try:
                    revision = save(root, key, state["revision"], source, replace_divergent=fields.get("replace") is True)
                except DivergentOutputs as conflict:
                    return handler._reply(200, {"conflicts": conflict.files})
                updated = snapshot(root, key)
                return handler._reply(200, {"revision": revision, "preview": preview_panel(key, updated)})
            if action == "prepare":
                return handler._reply(200, prepare_request(server, root, key, state, scope, fields))
            if action != "generate":
                raise FormError("Choose a reviewed authoring request.")
            model = active_model(server, root, key)
            request = claim_review(server.authoring_requests, scope, token, model)
            grants = server.grants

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
        message = ("The package changed. Reopen Query Builder to load its current settings." if stale else
                   str(error) if isinstance(error, FormError) else "Could not read the Query Builder settings.")
        if fields is None:
            return page(handler, message, 409 if stale else 400, area="graphs")
        try:
            return handler._reply(409 if stale else 400, {"message": message})
        except (BrokenPipeError, ConnectionResetError):
            return
