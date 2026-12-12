"""Render the selected graph's local, interactive Graph Explorer settings."""

import json
from html import escape

from .desktop import send_editor
from .graph_layout import graph_layout
from .workspace_ui import lead, workspace_dialog, workspace_footer


def screen(handler, root, key, state):
    encoded = escape(json.dumps(state, ensure_ascii=False, separators=(",", ":")), quote=True)
    body = (
        f'<section class="kg-page graph-settings" id="explorer-workbench" data-state="{encoded}">'
        + lead(
            "Graph Explorer",
            "Choose how readers explore connected records. Save your settings to try them on a resource from this graph.",
        )
        + '<div id="explorer-settings"></div><div id="explorer-live"></div>'
        '<form id="explorer-save" data-tab-draft data-workspace-save="Save Explorer settings">'
        '<input type="hidden" name="changes" value=""></form></section>'
        + workspace_dialog(
            "explorer-dialog",
            "Graph Explorer",
            '<div class="graph-settings" data-explorer-fields></div>',
            "<span data-explorer-actions></span>",
        )
    )
    frame = graph_layout(
        key,
        state["label"],
        body,
        "explorer",
        server=handler.server,
        footer=workspace_footer("config.yml", '<span id="explorer-footer" class="tools"></span>'),
    )
    return send_editor(
        handler,
        frame,
        200,
        title="Graph Explorer",
        area=None,
        scripts=(
            "workspace-icons.js",
            "graph-settings-ui.js",
            "graph-authoring.js",
            "graph-explorer-viewer.js",
            "explorer-live.js",
            "explorer-dialogs.js",
            "explorer.js",
        ),
    )
