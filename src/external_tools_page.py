"""Desktop workspaces offered by the tools assigned to the selected graph."""

from html import escape
from urllib.parse import quote, unquote, urlsplit

import yaml

from .configuration import ConfigError, package_settings
from .desktop import page, send_editor
from .graph_layout import graph_layout
from .graph_offers import installed_source, sources
from .overview_ui import overview_tile
from .workspace_ui import lead


RAGFLOW_ASSIGNMENTS = {("ragflow", name) for name in ("retrieve", "result_set", "list_documents")}


def pairs(assignments):
    return {(entry["server"], entry["tool"]) for entry in assignments}


def graph_tools(server, key, shared):
    roster = server.grants.visible_graphs() or {}
    if shared:
        graph = roster.get(key)
        return graph, pairs(graph.get("externalTools", [])) if graph else set()

    config = package_settings(server.data / "config.yml")
    graph = config.get("knowledgeGraph", {}).get("profiles", {}).get(key)
    if graph is None:
        return None, set()
    _, bound = sources(server.data)
    inherited = installed_source(key, graph, bound, roster, server.models.instance)
    requested = pairs(graph.get("externalMcpTools", []))
    if inherited is None:
        return graph, set()
    if inherited:
        available = pairs(inherited.get("externalTools", []))
        return graph, available & requested if "externalMcpTools" in graph else available
    return graph, requested


def tools_get(handler):
    server = handler.server
    parts = urlsplit(handler.path).path.strip("/").split("/")
    shared = parts[0] == "instance-graphs"
    if len(parts) not in (3, 4) or len(parts) == 4 and parts[3] != "ragflow":
        return page(handler, "This external tool is unavailable.", 404, area="graphs")
    key = unquote(parts[2])
    with server.settings_lock:
        if server.folder_warning:
            return page(handler, status=409)
        try:
            graph, assigned = graph_tools(server, key, shared)
        except (AttributeError, ConfigError, KeyError, OSError, TypeError, ValueError, yaml.YAMLError):
            return page(handler, "Check the external tool assignments in the open package.", 400, area="graphs")
        if graph is None:
            return page(handler, "This graph is unavailable. Reopen Knowledge Graphs to see the current list.", 404, area="graphs")
        ragflow = bool(assigned & RAGFLOW_ASSIGNMENTS)
        hub = f'/{parts[0]}/tools/{quote(key, safe="")}'
        if len(parts) == 4:
            if not ragflow:
                return page(handler, "RAGFlow is unavailable for this graph.", 404, area="graphs")
            title = "RAGFlow"
            body = lead(title, "RAGFlow is assigned to this graph. Dataset and Zotero library connections will be available in a later release.")
            body += f'<a class="ld-button" href="{escape(hub, quote=True)}">Back to External Tools</a>'
        else:
            title = "External Tools"
            body = lead(title, "Choose a tool to use with this graph.")
            if ragflow:
                tile = overview_tile("files", hub + "/ragflow", "RAGFlow", "",
                                     "Browse a document dataset and a Zotero library, and review changes before syncing them.",
                                     "Open RAGFlow")
                body += f'<div class="overview-grid" aria-label="External tools">{tile}</div>'
            else:
                body += '<p class="overview-empty">No external tools are available to configure for this graph.</p>'
        frame = graph_layout(key, graph.get("label") or key, f'<section class="kg-page">{body}</section>',
                             "tools", server=server, shared=shared)
        return send_editor(handler, frame, 200, title=title, area=None)
