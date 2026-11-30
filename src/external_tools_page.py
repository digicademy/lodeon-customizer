"""Read the selected graph's external tool requests from the open package."""

import json
from html import escape
from urllib.parse import unquote, urlsplit

import yaml

from .configuration import ConfigError, package_settings
from .desktop import page, send_editor
from .graph_layout import graph_layout
from .workspace_ui import lead, workspace_dialog, workspace_footer


def fixed_values(values, heading):
    if not values:
        return ""
    source = json.dumps(values, ensure_ascii=False, indent=2)
    return f'<h3>{heading}</h3><pre class="pf-source">{escape(source)}</pre>'


def tool_card(assignment, definition, index, key, connected):
    server, tool = assignment["server"], assignment["tool"]
    title = escape(definition.get("description") or tool.replace("_", " ").replace("-", " ").capitalize())
    graph_values = assignment.get("fixedArguments", {})
    tool_values = definition.get("fixedArguments", {})
    values = {**tool_values, **graph_values}
    summary = []
    for name, value in values.items():
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            value = ", ".join(value)
        if isinstance(value, str) and value:
            summary.append(f'<p>{escape(name.replace("_", " ").capitalize())} · {escape(value)}</p>')
    dialog_id = f"tool-details-{index}"
    location = f"knowledgeGraph.profiles.{key}.externalMcpTools[{index}]"
    details = (f'<p>Requested in <strong>config.yml</strong> at <code>{escape(location)}</code>.</p>'
               f'<dl><dt>Server</dt><dd>{escape(server)}</dd><dt>Tool</dt><dd>{escape(tool)}</dd></dl>')
    if values:
        details += ('<p>LODEON supplies these values when the Assistant uses the tool. '
                    'The graph’s settings take precedence over the tool’s settings.</p>'
                    + fixed_values(tool_values, "Fixed by the tool in this package")
                    + fixed_values(graph_values, "Fixed for this graph"))
    else:
        details += '<p>This package supplies no fixed arguments for this tool.</p>'
    status = "Availability not reported" if connected else "Unknown while disconnected"
    return (f'<article class="setting-box"><header class="ui-section-heading"><h2>{title}</h2></header>'
            f'<div class="setting-content">{"".join(summary)}<dl class="policy-facts">'
            f'<div><dt>Requested by this graph</dt><dd>{escape(server)} / {escape(tool)}</dd></div>'
            f'<div><dt>Instance availability</dt><dd>{status}</dd></div></dl>'
            f'<button type="button" class="ld-button" aria-haspopup="dialog" data-dialog-open="{dialog_id}">'
            'Technical details</button></div></article>' + workspace_dialog(dialog_id, "Technical details", details))


def tools_get(handler):
    server = handler.server
    if server.folder_warning:
        return page(handler, status=409)
    key = unquote(urlsplit(handler.path).path.removeprefix("/graphs/tools/"))
    try:
        settings = package_settings(server.data / "config.yml")
        profile = settings.get("knowledgeGraph", {}).get("profiles", {}).get(key)
        if profile is None:
            return page(handler, "This graph is not in the open package.", 404, area="graphs")
        servers = settings.get("assistant", {}).get("externalMcp", {}).get("servers", {})
        assignments = profile.get("externalMcpTools", [])
        cards = []
        for index, assignment in enumerate(assignments):
            definition = servers.get(assignment["server"], {}).get("tools", {}).get(assignment["tool"], {})
            cards.append(tool_card(assignment, definition, index, key, server.grants.connected()))
        if not cards:
            cards.append('<section class="setting-box"><header class="ui-section-heading"><h2>Graph endpoint</h2></header>'
                         '<div class="setting-content"><p>This package requests no external tools for this graph.</p></div></section>')
        content = lead("External Tools", "See which additional sources the Assistant can use while working with this graph.")
        body = '<section class="kg-page">' + content + "".join(cards) + '</section>'
        footer = workspace_footer("Package requests · authorization is checked by the instance",
                                  '<a class="ld-button" href="/graphs">Done</a>')
        frame = graph_layout(key, profile.get("label", key), body, "tools", server=server, footer=footer)
        return send_editor(handler, frame, 200, title="External Tools", area=None)
    except (AttributeError, ConfigError, KeyError, OSError, TypeError, ValueError, yaml.YAMLError):
        return page(handler, "Check this graph’s external tool requests in config.yml.", 400, area="graphs")
