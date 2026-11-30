"""Local desktop Query Builder. The saved profile is the source for both graph artifacts."""

import json
from html import escape
from urllib.parse import unquote, urlsplit

from .configuration import ConfigError
from .desktop import icon, page, send_editor
from .graph_layout import graph_layout
from .model_form import FormError
from .ontology_files import file_terms
from .profile_workspace import DivergentOutputs, save, saved_files, snapshot
from .query_builder_assistance import propose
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
    models = handler.server.models
    roster = sorted(({"id": m["target"]["profileId"], "label": m["label"]} for m in models.catalog(models.profile_ids)["models"]),
                    key=lambda row: row["label"].casefold())
    ontology, notices = linked_terms(root, state["graph"])
    if state["readonly"]:
        notices.insert(0, state["readonly"])
    label = state["graph"].get("label", key)
    data = dict(key=key, profile=state["profile"], revision=state["revision"], readonly=state["readonly"],
                ontology=ontology, icons=icon_names(), models=roster, defaultModel=models.default_model)
    refs = (None, *state["registered"])
    buttons = "".join(f'<button type="button" class="ld-button" data-qb-file="{i}" aria-haspopup="dialog">'
                      f'{escape((ref or path.name).rsplit("/", 1)[-1])}</button>'
                      for i, (path, ref) in enumerate(zip(state["paths"], refs)))
    close = '<button type="button" class="ld-button" data-dialog-close>Close</button>'
    dialogs = (workspace_dialog("qb-model-dialog", "Authoring model", '<div class="author-model-list"></div>', close)
               + workspace_dialog("qb-file-dialog", "Package file", '<pre class="qb-file-content"><code></code></pre>', close)
               + workspace_dialog("qb-review", "Review generated files",
                   '<p>These files contain independent edits. Compare the saved and generated versions before replacing them.</p>'
                   '<div id="qb-comparison"></div>', '<button type="button" class="ld-button" data-dialog-close>Keep editing</button>'
                   '<button type="button" class="ld-button" id="qb-confirm">Replace reviewed files and save</button>'))
    body = template("query-builder.html").substitute(
        lead=lead("Query Builder", "Describe your graph once to help the Assistant write better SPARQL queries and let people find their way through your data with the Visual Query Builder."),
        state=escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")), quote=True),
        notice="".join(f'<p class="feedback">{escape(msg)}</p>' for msg in notices),
        spark=icon("M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z"),
        buttons=buttons, dialogs=dialogs, preview=preview_panel(key, state),
        save_context='' if state["readonly"] else 'data-workspace-save="Save Query Builder"')
    action = '' if state["readonly"] else '<button type="submit" class="kg-primary" form="qb-save">Save</button>'
    footer = workspace_footer("Query Builder · " + label, action)
    frame = graph_layout(key, label, body, "query-builder", server=handler.server, footer=footer)
    return send_editor(handler, frame, 200, title="Query Builder", area=None, allow_preview=True,
                       scripts=("query-drawing.js", "query-fields.js", "query-gallery.js", "query-designer.js",
                                "sparnatural-preview.js", "query-builder-page.js"))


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


def handle(handler):
    server = handler.server
    fields = submission(handler) if handler.command == "POST" else None
    key = unquote(urlsplit(handler.path).path.rsplit("/", 1)[-1])
    try:
        with server.settings_lock:
            if server.folder_warning:
                raise FormError("Choose a local package first.")
            root = server.data
            state = snapshot(root, key)
            if fields is None:
                return screen(handler, root, key, state)
            if fields.get("revision") != state["revision"]:
                raise ConfigError("config_changed")
            action = fields.get("action")
            if action == "file":
                index = fields.get("index")
                if type(index) is not int or index not in range(3):
                    raise FormError("Choose a Query Builder file.")
                return handler._reply(200, saved_files(root, state)[index])
            if state["readonly"]:
                raise FormError(state["readonly"])
            if action == "save":
                source = fields["profile"]
                try:
                    revision = save(root, key, state["revision"], source, replace_divergent=fields.get("replace") is True)
                except DivergentOutputs as conflict:
                    return handler._reply(200, {"conflicts": conflict.files})
                updated = snapshot(root, key)
                return handler._reply(200, {"revision": revision, "preview": preview_panel(key, updated)})
            if action not in {"suggest", "inspect"} or (action == "inspect" and not fields.get("kind")):
                raise FormError("Unknown Query Builder action.")
            models = server.models
            terms, _ = linked_terms(root, state["graph"])
        result = propose(models, fields, terms)
        with server.settings_lock:
            if server.folder_warning or server.data != root or snapshot(root, key)["revision"] != state["revision"]:
                raise ConfigError("config_changed")
        return handler._reply(200, result)
    except (ConfigError, ValueError, TypeError, KeyError, AttributeError, OSError) as error:
        stale = isinstance(error, ConfigError) and str(error) == "config_changed"
        message = ("The package changed. Reopen Query Builder to load its current settings." if stale else
                   str(error) if isinstance(error, FormError) else "Could not read the Query Builder settings.")
        if fields is None:
            return page(handler, message, 409 if stale else 400, area="graphs")
        return handler._reply(409 if stale else 400, {"message": message})
