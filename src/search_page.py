"""Configure index-backed graph searches and try the selected endpoint's native index."""

import json
from copy import deepcopy
from functools import partial
from html import escape

from mcp.knowledge_graph.fulltext.contracts import FulltextSearchRequest
from mcp.knowledge_graph.fulltext.qlever import (
    build_qlever_entity_query,
    build_qlever_literal_query,
)
from mcp.knowledge_graph.fulltext.virtuoso import (
    build_virtuoso_entity_query,
    build_virtuoso_literal_query,
)
from resolver.configuration_schema import validate_configuration
from resolver.errors import ConfigResolverError

from .configuration import load_configuration, package_settings, resource_paths, update_settings
from .desktop import send_editor
from .graph_authoring_page import handle_graph_page
from .graph_layout import graph_layout
from .graph_settings import graph_settings_config
from .errors import FormError
from .profile_discovery import query_endpoint
from .profile_workspace import merge_edit
from .workspace_ui import lead, workspace_dialog, workspace_footer

PROBES = {
    "qlever": {
        "search_entities": build_qlever_entity_query,
        "search_literals": build_qlever_literal_query,
    },
    "virtuoso": {
        "search_entities": build_virtuoso_entity_query,
        "search_literals": build_virtuoso_literal_query,
    },
}
PROBE_LIMIT = 5


def snapshot(root, key):
    _, graph, revision = graph_settings_config(root, key)
    connection = graph.get("sparql", {})
    return {
        "key": key,
        "label": graph.get("label", key),
        "revision": revision,
        "fullText": graph.get("search", {}).get("fullText"),
        "endpoint": connection.get("endpoint", ""),
        "method": connection.get("method", ""),
        "schema": bool(graph.get("contextFiles", {}).get("assistantSchema")),
    }


def screen(handler, root, key, state):
    encoded = escape(json.dumps(state, ensure_ascii=False, separators=(",", ":")), quote=True)
    dialog = workspace_dialog(
        "search-dialog",
        "Search settings",
        "<div data-search-dialog-content></div>",
        "<span data-search-dialog-actions></span>",
    )
    body = (
        f'<section class="kg-page graph-settings" id="search-workbench" data-state="{encoded}">'
        + lead(
            "Search",
            "The Assistant can look up records by name and find words in their text. "
            "Choose whether it uses the graph’s full-text index for these searches.",
        )
        + '<div data-search-settings></div><form id="search-save" data-tab-draft data-workspace-save="Save search settings">'
        '<input type="hidden" name="changes" value=""></form>' + dialog + "</section>"
    )
    footer = workspace_footer(
        "config.yml",
        '<button type="submit" form="search-save" class="ld-button kg-primary">Save search settings</button>',
    )
    frame = graph_layout(key, state["label"], body, "search", server=handler.server, footer=footer)
    return send_editor(
        handler,
        frame,
        200,
        title="Search",
        area=None,
        scripts=(
            "workspace-icons.js",
            "graph-settings-ui.js",
            "graph-authoring.js",
            "query-results.js",
            "search-workbench.js",
        ),
    )


def save_search(root, key, state, fulltext):
    if fulltext == state["fullText"]:
        return state
    if not isinstance(fulltext, dict):
        raise FormError("Check the full-text search settings.")
    # Validate this subtree even for package overlays whose endpoint comes from another package.
    # This isolated schema check cannot contact an endpoint or write its placeholder.
    base = package_settings(resource_paths()[0])
    base["knowledgeGraph"]["profiles"] = {
        key: {
            "label": key,
            "sparql": {"endpoint": "https://example.invalid", "method": "POST"},
            "search": {"fullText": fulltext},
        }
    }
    base["knowledgeGraph"]["defaultProfile"] = key
    try:
        validate_configuration(base)
    except ConfigResolverError as error:
        field = error.variables.get("path", "").partition(".search.fullText")[2].strip(".")
        raise FormError(
            f"Check the search setting {field or 'fullText'} ({error.variables.get('reason')})."
        ) from None

    def assign(config):
        graphs = config["knowledgeGraph"]["profiles"]
        graph = deepcopy(graphs[key])
        search = graph.setdefault("search", {})
        search["fullText"] = merge_edit(search.get("fullText"), fulltext)
        graphs[key] = graph

    update_settings(root / "config.yml", state["revision"], load_configuration, assign)
    return snapshot(root, key)


def edit(server, root, key, state, fields):
    if fields.get("action") == "save":
        return save_search(root, key, state, fields["fullText"])
    if fields.get("action") != "test":
        raise FormError("Choose a search setting to save or test.")
    provider, tool, term = fields.get("provider"), fields.get("tool"), fields.get("term")
    if (
        not isinstance(provider, str)
        or not isinstance(tool, str)
        or tool not in PROBES.get(provider, {})
    ):
        raise FormError("Choose a supported index provider and search tool.")
    if not isinstance(term, str) or not term.strip():
        raise FormError("Enter a word or name.")
    if not state["endpoint"] or state["method"] not in ("GET", "POST"):
        raise FormError(
            "Set the endpoint and request method under Connection before testing the index."
        )
    # The probe uses the selected provider and search tool. Wording, query fragments and
    # credentials from the package are never inserted into this read-only index test.
    request = FulltextSearchRequest(
        tool, term.strip(), PROBE_LIMIT, state["endpoint"], state["method"], {}
    )
    query = PROBES[provider][tool](request)
    graph = {"sparql": {"endpoint": state["endpoint"], "method": state["method"]}}
    return partial(query_endpoint, graph, query, row_limit=PROBE_LIMIT)


def handle(handler):
    return handle_graph_page(handler, title="Search", snapshot=snapshot, screen=screen, edit=edit)
