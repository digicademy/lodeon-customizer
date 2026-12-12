"""Edit the open graph's prompt policy and Markdown through the local desktop."""

import json
from html import escape
from urllib.parse import parse_qs, urlsplit

from .authoring_selection import authoring_state
from .authoring_ui import authoring_dialogs, model_control
from .desktop import send_editor
from .graph_authoring_page import handle_graph_page
from .graph_layout import graph_layout
from .errors import FormError
from .prompt_wording import prepare_prompt_wording
from .prompt_workbench import prompt_state, save_prompts
from .workspace_ui import help_button, workspace_dialog, workspace_footer


def screen(handler, root, key, state):
    data = {**state, "authoring": authoring_state(handler.server, root, key)}
    selected = parse_qs(urlsplit(handler.path).query).get("id", [""])[0]
    if selected in state["items"]:
        data["initialPrompt"] = selected
    encoded = escape(json.dumps(data, ensure_ascii=False, separators=(",", ":")), quote=True)
    save_context = "" if state["readOnly"] else ' data-tab-draft data-workspace-save="Save prompts"'
    body = (
        f'<section class="kg-page" id="prompt-workbench" data-state="{encoded}"><div id="pw-screen"></div>'
        f'<template id="pw-model-control">{model_control()}</template>'
        f'<form id="pw-save"{save_context}><input type="hidden" name="changes" value=""></form>'
        + workspace_dialog(
            "pw-dialog",
            "Prompts",
            "<div data-pw-dialog-body></div>",
            "<span data-pw-dialog-actions></span>",
        )
        + authoring_dialogs()
        + "</section>"
    )
    actions = (
        '<span class="pw-help-label"><button form="pw-save" type="submit" class="kg-primary" disabled>'
        "Save prompts</button>"
        + help_button(
            "Save prompts",
            "Write the edited Markdown and prompt registry to the open package for this graph.",
        )
        + "</span>"
    )
    footer = workspace_footer("Edits apply to this graph", actions)
    frame = graph_layout(key, state["label"], body, "prompts", server=handler.server, footer=footer)
    return send_editor(
        handler,
        frame,
        200,
        title="Prompts",
        area=None,
        scripts=(
            "graph-authoring.js",
            "prompt-wording.js",
            "prompt-workbench-variables.js",
            "prompt-workbench-library.js",
            "prompt-workbench-view.js",
            "prompt-workbench-page.js",
        ),
    )


def edit(server, root, key, state, fields):
    if fields.get("action") != "save":
        raise FormError("Choose a prompt editing action.")
    updated = save_prompts(root, key, state["revision"], fields["changes"], server.identity)
    return {**updated, "authoring": authoring_state(server, root, key)}


def prepare(root, state, fields):
    if fields.get("suggestion") != "prompt-wording" or state["readOnly"]:
        raise FormError("Open an editable prompt to suggest wording.")
    return prepare_prompt_wording(fields)


def handle(handler):
    return handle_graph_page(
        handler, title="Prompts", snapshot=prompt_state, screen=screen, edit=edit, prepare=prepare
    )
