"""Desktop editor for the selected graph's Assistant follow-up scenarios."""

import json
from html import escape

from models.contracts import MODEL_TASKS
from resolver.configuration_schema import MODEL_WORKER_TASKS

from .authoring_selection import authoring_state
from .authoring_ui import authoring_dialogs, model_control
from .desktop import send_editor
from .graph_authoring_page import handle_graph_page
from .graph_layout import graph_layout
from .errors import FormError
from .scenario_workspace import save_scenarios, scenario_state
from .scenarios_assistance import example_result, prepare_scenario_assistance, scenario_grammar
from .workspace_ui import workspace_dialog, workspace_footer


def screen(handler, root, key, state):
    data = {
        **state,
        "grammar": scenario_grammar(),
        "tasks": MODEL_TASKS,
        "workerTasks": MODEL_WORKER_TASKS,
        "authoring": authoring_state(handler.server, root, key),
    }
    encoded = escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")), quote=True)
    body = (
        f'<section class="kg-page" id="scenario-workbench" data-state="{encoded}">'
        '<div id="rw-screen"></div>'
        f'<template id="rw-model-control">{model_control()}</template>'
        '<form id="rw-save" data-tab-draft data-workspace-save="Save scenario">'
        '<input type="hidden" name="changes" value=""></form>'
        + workspace_dialog(
            "rw-dialog",
            "Scenarios",
            "<div data-rw-dialog-body></div>",
            "<span data-rw-dialog-actions></span>",
        )
        + authoring_dialogs()
        + "</section>"
    )
    footer = workspace_footer("", '<span id="rw-footer-actions"></span>')
    frame = graph_layout(
        key, state["label"], body, "scenarios", server=handler.server, footer=footer
    )
    return send_editor(
        handler,
        frame,
        200,
        title="Scenarios",
        area=None,
        scripts=(
            "graph-authoring.js",
            "scenario-features.js",
            "scenario-board.js",
            "scenario-assistance.js",
            "scenario-editor.js",
            "scenario-workbench.js",
        ),
    )


def edit(server, root, key, state, fields):
    if fields.get("action") == "save":
        saved = save_scenarios(root, key, state["revision"], fields["changes"], server.identity)
        return saved
    if fields.get("action") == "try-example":
        return example_result(fields.get("source"), fields.get("example"))
    raise FormError("Choose a scenario to edit or try.")


def handle(handler):
    return handle_graph_page(
        handler,
        title="Scenarios",
        snapshot=scenario_state,
        screen=screen,
        edit=edit,
        prepare=prepare_scenario_assistance,
    )
