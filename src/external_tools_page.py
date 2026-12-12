"""Desktop workspaces offered by the tools assigned to the selected graph."""

from html import escape
from urllib.parse import quote, unquote, urlsplit

import yaml

from . import document_connections
from .configuration import ConfigError, config_revision, package_settings
from .desktop import page, send_editor
from .desktop_submission import submission
from .document_views import document_workspace
from .graph_layout import graph_layout
from .graph_offers import deployment, installed_source, sources
from .errors import FormError
from .overview_ui import overview_tile
from .workspace_ui import lead, workspace_footer


RAGFLOW_ASSIGNMENTS = {("ragflow", name) for name in ("retrieve", "result_set", "list_documents")}


def pairs(assignments):
    return {(entry["server"], entry["tool"]) for entry in assignments}


def graph_tools(server, key, shared):
    roster = server.grants.visible_graphs() or {}
    if shared:
        graph = roster.get(key)
        return (
            graph,
            pairs(graph.get("externalTools", [])) if graph else set(),
            ("instance", deployment(server.models.instance) if graph else "", key),
        )

    config = package_settings(server.data / "config.yml")
    graph = config.get("knowledgeGraph", {}).get("profiles", {}).get(key)
    scope = ("package", "", key)
    if graph is None:
        return None, set(), scope
    _, bound = sources(server.data)
    inherited = installed_source(key, graph, bound, roster, server.models.instance)
    requested = pairs(graph.get("externalMcpTools", []))
    if inherited is None:
        return graph, set(), scope
    if inherited:
        available = pairs(inherited.get("externalTools", []))
        assigned = available & requested if "externalMcpTools" in graph else available
        return graph, assigned, ("package", deployment(server.models.instance), key)
    return graph, requested, scope


def page_context(server, scope):
    return config_revision(server.data, "\0".join(scope).encode("utf-8"))


def handle(handler):
    server = handler.server
    parts = urlsplit(handler.path).path.strip("/").split("/")
    shared = parts[0] == "instance-graphs"
    is_post = handler.command == "POST"
    sync = (
        len(parts) == 5
        and parts[3] == "ragflow"
        and parts[4] in {"preview", "verify", "apply", "continue", "discard"}
    )

    def problem(message, status):
        if is_post:
            return handler._reply(status, {"error": message})
        return page(handler, message, status, area="graphs")

    if is_post:
        fields = submission(handler)
        if not sync and (
            len(parts) != 6
            or parts[3] != "ragflow"
            or parts[4] not in ("ragflow", "zotero")
            or parts[5] not in ("test", "save", "browse", "disconnect")
        ):
            return problem("This document action is unavailable.", 404)
    elif len(parts) not in (3, 4) or len(parts) == 4 and parts[3] != "ragflow":
        return problem("This external tool is unavailable.", 404)
    key = unquote(parts[2])
    hub = f"/{parts[0]}/tools/{quote(key, safe='')}"
    with server.settings_lock:
        if server.folder_warning:
            return problem("Open the package again to use its document connections.", 409)
        try:
            graph, assigned, scope = graph_tools(server, key, shared)
        except (
            AttributeError,
            ConfigError,
            KeyError,
            OSError,
            TypeError,
            ValueError,
            yaml.YAMLError,
        ):
            return problem("Check the external tool assignments in the open package.", 400)
        if graph is None:
            return problem(
                "This graph is unavailable. Reopen Knowledge Graphs to see the current list.", 404
            )
        ragflow = bool(assigned & RAGFLOW_ASSIGNMENTS)
        if len(parts) > 3 and not ragflow:
            return problem("RAGFlow is unavailable for this graph.", 404)
        context = page_context(server, scope)
        if not is_post:
            footer, scripts = "", ()
            title = "External Tools"
            body = lead(title, "Choose a tool to use with this graph.")
            if len(parts) == 4:
                try:
                    summary = document_connections.summary(server, scope)
                    pending = document_connections.pending(server, scope, summary)
                except (FormError, ConfigError, OSError, yaml.YAMLError):
                    return problem("The saved document connections could not be read.", 409)
                title = "RAGFlow"
                body = document_workspace(summary, hub + "/ragflow", context, pending=pending)
                footer = workspace_footer(
                    "",
                    f'<a class="ld-button" href="{escape(hub, quote=True)}">Back to External Tools</a>',
                )
                scripts = ("workspace-icons.js", "document-review.js", "document-sources.js")
            elif ragflow:
                tile = overview_tile(
                    "files",
                    hub + "/ragflow",
                    "RAGFlow",
                    "",
                    "Browse a document dataset and a Zotero library, and review changes before syncing them.",
                    "Open RAGFlow",
                )
                body += f'<div class="overview-grid" aria-label="External tools">{tile}</div>'
            else:
                body += '<p class="overview-empty">No external tools are available to configure for this graph.</p>'
            frame = graph_layout(
                key,
                graph.get("label") or key,
                f'<section class="kg-page">{body}</section>',
                "tools",
                server=server,
                shared=shared,
                footer=footer,
            )
            return send_editor(handler, frame, 200, title=title, area=None, scripts=scripts)
        if fields.pop("context", None) != context:
            return problem("The open graph or package changed. Reopen External Tools.", 409)

    def recheck():
        with server.settings_lock:
            current, assigned, current_scope = graph_tools(server, key, shared)
            if (
                server.folder_warning
                or current is None
                or not assigned & RAGFLOW_ASSIGNMENTS
                or page_context(server, current_scope) != context
            ):
                raise FormError("This graph is no longer available here. Reopen External Tools.")

    try:
        if sync and parts[4] == "verify":
            result = document_connections.preview(server, scope, fields, recheck, verify=True)
        elif sync and parts[4] != "preview":
            result = document_connections.sync(server, scope, parts[4], fields, recheck)
        elif sync:
            result = document_connections.preview(server, scope, fields, recheck)
        else:
            result = document_connections.action(server, scope, parts[4], parts[5], fields, recheck)
        recheck()
    except FormError as error:
        return problem(str(error), 400)
    except (ConfigError, OSError, yaml.YAMLError):
        return problem(
            "The document source could not be opened. Check the connection and try again.", 400
        )
    return handler._reply(200, result)
