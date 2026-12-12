"""Local desktop Query Builder. The saved profile is the source for both graph artifacts."""

import json
from html import escape

from .authoring_selection import authoring_state
from .authoring_ui import authoring_dialogs, model_control
from .desktop import send_editor
from .graph_authoring_page import handle_graph_page
from .graph_layout import graph_layout
from .errors import FormError
from .ontology_files import file_terms
from .profile_workspace import DivergentOutputs, save, saved_files, snapshot
from .profile_authoring import prepare_question_authoring
from .query_builder_assistance import prepare_query_authoring
from .sparnatural_preview import icon_names, preview_panel
from .workspace_ui import CLOSE_ICON, lead, template, workspace_dialog, workspace_footer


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
    data = dict(
        key=key,
        profile=state["profile"],
        revision=state["revision"],
        readonly=state["readonly"],
        ontology=ontology,
        icons=icon_names(),
        authoring=authoring_state(handler.server, root, key),
    )
    refs = (None, *state["registered"])
    buttons = "".join(
        f'<button type="button" class="ld-button" data-qb-file="{i}" aria-haspopup="dialog">'
        f"{escape((ref or path.name).rsplit('/', 1)[-1])}</button>"
        for i, (path, ref) in enumerate(zip(state["paths"], refs))
    )
    close = f'<button type="button" class="ld-button" data-dialog-close autofocus>{CLOSE_ICON}Close</button>'
    dialogs = (
        authoring_dialogs()
        + workspace_dialog(
            "qb-file-dialog", "Package file", '<pre tabindex="0"></pre>', heading_action=close
        )
        + workspace_dialog(
            "qb-discard",
            "Leave this unfinished path?",
            "<p data-qb-issue></p>",
            '<button type="button" class="ld-button" data-dialog-close autofocus>Keep editing</button>'
            '<button type="button" class="ld-button" data-qb-confirm>Discard unfinished edits</button>',
        )
        + workspace_dialog(
            "qb-delete",
            "Delete path?",
            "<p><strong data-qb-delete-name></strong> will be removed "
            "from the Path designer. Save to update the package files.</p>",
            '<button type="button" class="ld-button" data-dialog-close autofocus>Cancel</button>'
            '<button type="button" class="ld-button ui-danger" data-qb-confirm>Delete path</button>',
        )
        + workspace_dialog(
            "qb-review",
            "Review generated files",
            "<p>The generated files differ from the saved versions. Compare them before saving.</p>"
            '<div id="qb-comparison"></div>',
            '<button type="button" class="ld-button" data-dialog-close>Keep editing</button>'
            '<button type="button" class="ld-button" id="qb-confirm">Replace reviewed files and save</button>',
        )
    )
    body = template("query-builder.html").substitute(
        lead=lead(
            "Query Builder",
            "Describe your graph once to help the Assistant write better SPARQL queries and let people find their way through your data with the Visual Query Builder.",
        ),
        state=escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")), quote=True),
        notice="".join(f'<p class="feedback">{escape(msg)}</p>' for msg in notices),
        model_control=model_control(),
        buttons=buttons,
        dialogs=dialogs,
        preview=preview_panel(key, state),
        save_context=""
        if state["readonly"]
        else 'data-workspace-save="Save Query Builder" data-tab-draft',
    )
    action = (
        ""
        if state["readonly"]
        else '<button type="submit" class="kg-primary" form="qb-save">Save</button>'
    )
    footer = workspace_footer("Query Builder · " + label, action)
    frame = graph_layout(key, label, body, "query-builder", server=handler.server, footer=footer)
    return send_editor(
        handler,
        frame,
        200,
        title="Query Builder",
        area=None,
        allow_preview=True,
        scripts=(
            "workspace-icons.js",
            "query-drawing.js",
            "query-fields.js",
            "query-gallery.js",
            "query-designer.js",
            "query-results.js",
            "sparnatural-preview.js",
            "graph-authoring.js",
            "query-builder-page.js",
        ),
    )


def prepare(root, state, fields):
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
    return task


def edit(server, root, key, state, fields):
    action = fields.get("action")
    if action == "file":
        index = fields.get("index")
        if type(index) is not int or index not in range(3):
            raise FormError("Choose a Query Builder file.")
        return saved_files(root, state)[index]
    if action == "save":
        if state["readonly"]:
            raise FormError(state["readonly"])
        source = fields["profile"]
        try:
            revision = save(
                root,
                key,
                state["revision"],
                source,
                replace_divergent=fields.get("replace") is True,
            )
        except DivergentOutputs as conflict:
            return {"conflicts": conflict.files}
        updated = snapshot(root, key)
        return {"revision": revision, "preview": preview_panel(key, updated)}
    raise FormError("Choose a Query Builder action.")


def handle(handler):
    return handle_graph_page(
        handler, title="Query Builder", snapshot=snapshot, screen=screen, edit=edit, prepare=prepare
    )
