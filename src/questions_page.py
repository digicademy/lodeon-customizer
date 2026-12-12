"""Edit and test competency questions in the open package."""

import json
from functools import partial
from html import escape

from .authoring_selection import authoring_state
from .authoring_ui import authoring_dialogs, model_control
from .desktop import send_editor
from .graph_authoring_page import handle_graph_page
from .graph_layout import graph_layout
from .errors import FormError
from .profile_discovery import query_endpoint
from .question_portfolio import portfolio, public, save_questions
from .questions_assistance import prepare_questions_assistance
from .workspace_ui import workspace_dialog, workspace_footer


def snapshot(root, key):
    book = portfolio(root, key)
    graph = book["graph"]
    connection = graph.get("sparql", {})
    return {
        **public(book),
        "key": key,
        "label": graph.get("label", key),
        "graph": graph,
        "description": graph.get("description", ""),
        "endpoint": connection.get("endpoint", ""),
        "method": connection.get("method", "POST"),
    }


def screen(handler, root, key, state):
    data = {k: v for k, v in state.items() if k != "graph"}
    data["authoring"] = authoring_state(handler.server, root, key)
    encoded = escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")), quote=True)
    close = '<button type="button" class="ld-button" data-dialog-close>Close</button>'
    body = (
        f'<section class="kg-page" id="questions-workbench" data-state="{encoded}">'
        '<div id="cq-screen"></div>'
        f'<template id="cq-model-control">{model_control()}</template>'
        '<form id="cq-save" data-tab-draft data-workspace-save="Save questions"><input type="hidden" name="changes" value=""></form>'
        + workspace_dialog(
            "cq-help",
            "How the Assistant uses these questions",
            "<div data-cq-help-body></div>",
            close,
        )
        + authoring_dialogs()
        + "</section>"
    )
    footer = workspace_footer(state["target"], '<span id="cq-footer-actions"></span>')
    frame = graph_layout(
        key, state["label"], body, "questions", server=handler.server, footer=footer
    )
    return send_editor(
        handler,
        frame,
        200,
        title="Competency Questions",
        area=None,
        scripts=(
            "graph-authoring.js",
            "query-results.js",
            "questions-workbench-view.js",
            "questions-workbench.js",
        ),
    )


def edit(server, root, key, state, fields):
    if fields.get("action") == "save":
        return save_questions(root, key, state["revision"], fields["changes"], server.identity)
    if fields.get("action") == "run-reference":
        if not state["endpoint"]:
            raise FormError("Set the endpoint under Connection before running the reference query.")
        if not isinstance(fields.get("query"), str) or not fields["query"].strip():
            raise FormError("Enter a reference query to run.")
        graph = {"sparql": {"endpoint": state["endpoint"], "method": state["method"]}}
        return partial(query_endpoint, graph, fields["query"], row_limit=None, allow_graph=True)
    raise FormError("Choose a question to edit or test.")


def handle(handler):
    return handle_graph_page(
        handler,
        title="Questions",
        snapshot=snapshot,
        screen=screen,
        edit=edit,
        prepare=prepare_questions_assistance,
    )
