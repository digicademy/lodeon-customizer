"""Grant- and revision-bound use of the saved graph in a connected Editor."""

from functools import partial
from hashlib import sha256
import json

import yaml
from mcp.contracts.errors import CodedMcpError
from mcp.knowledge_graph.inspection.shacl import ONTOLOGY_PREFIX_TOOLS, query_tool_schema
from mcp.knowledge_graph.query_context import QueryContext, active_query
from mcp.knowledge_graph.tool_execution import public_graph_evidence
from mcp.knowledge_graph.tool_registry import call_tool
from resolver.configuration_schema import _graph_explorer_profile, validate_graph_fulltext_settings

from .configuration import package_settings
from .explorer_runtime import complete_settings, expand_request, fill_missing
from .graph_offers import graph_offers
from .graph_scenarios import editorial_capabilities, scenario_contribution
from .import_source import local_path, resource_name
from .profile_discovery import query_endpoint


EXPLORER_INPUT = {
    "direction",
    "depth",
    "maxNodes",
    "maxEdgesPerNode",
    "includeLiterals",
    "includeBlankNodes",
}
HYBRID_TOOLS = {
    "get_predicates",
    "get_class_profile",
    "search_entities",
    "search_literals",
    "search_identifiers",
}
SEARCH_TOOLS = {"search_entities", "search_literals"}


def fields(value, required, optional=()):
    if not isinstance(value, dict) or not required <= value.keys() <= required.union(optional):
        raise ValueError("invalid_request")


def registered_path(root, name, suffixes):
    path = local_path(root, resource_name(name, suffixes))
    if not path.is_file():
        raise ValueError("graph_resource_unavailable")
    return path


def query(connection, text):
    result = query_endpoint({"sparql": connection}, text, row_limit=None, max_bytes=None)
    if "boolean" in result:
        return {"head": {}, "boolean": result["boolean"]}
    return {"head": {"vars": result["variables"]}, "results": {"bindings": result["rows"]}}


def execute_tool(name, arguments, inherited_prefixes):
    token = (
        active_query.set(QueryContext({"prefixes": inherited_prefixes}))
        if inherited_prefixes is not None
        else None
    )
    try:
        result = call_tool(name, arguments)
    except CodedMcpError as error:
        return {"status": "error", "code": error.code}
    finally:
        if token is not None:
            active_query.reset(token)
    return public_graph_evidence(name, result)


def tool_request(root, graph, connection, data, overlay):
    fields(
        data, {"name", "arguments", "maxResponseBytes"}, {"schemaPrefixes"} if overlay else set()
    )
    name, args, maximum = data["name"], data["arguments"], data["maxResponseBytes"]
    if (
        not isinstance(name, str)
        or not isinstance(args, dict)
        or any(k.startswith("__") or k == "endpoint" for k in args)
        or type(maximum) is not int
        or maximum <= 0
    ):
        raise ValueError("invalid_request")
    arguments = {**args, "__maxResponseBytes": maximum}
    if connection:
        arguments.update(
            __serverEndpoint=connection["endpoint"], __sparqlMethod=connection["method"]
        )
    context = graph.get("contextFiles", {})
    prefixes = data.get("schemaPrefixes")
    if "schemaPrefixes" in data and (
        name not in ONTOLOGY_PREFIX_TOOLS
        or "assistantSchema" in context
        or not context.get("ontologies")
        or not isinstance(prefixes, dict)
        or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in prefixes.items()
        )
    ):
        raise ValueError("invalid_request")
    if schema := context.get("assistantSchema"):
        arguments["__assistantSchemaPath"] = str(registered_path(root, schema, (".json",)))
    arguments["__ontologyPaths"] = [
        str(registered_path(root, path, (".ttl", ".rdf", ".owl")))
        for path in context.get("ontologies", [])
    ]
    if fulltext := graph.get("search", {}).get("fullText"):
        arguments["__fulltextSearch"] = fulltext
    return partial(execute_tool, name, arguments, prefixes)


def tool_inputs(root, graph, data):
    fields(data, {"name", "arguments"})
    name, args = data["name"], data["arguments"]
    if (
        not isinstance(name, str)
        or name not in HYBRID_TOOLS | ONTOLOGY_PREFIX_TOOLS
        or not isinstance(args, dict)
        or any(k.startswith("__") or k == "endpoint" for k in args)
    ):
        raise ValueError("invalid_request")
    result = {}
    if schema := graph.get("contextFiles", {}).get("assistantSchema"):
        raw = registered_path(root, schema, (".json",)).read_text(encoding="utf-8-sig")
        result["schema"] = query_tool_schema(json.loads(raw), name, args)
    if name in SEARCH_TOOLS and "fullText" in graph.get("search", {}):
        stored = graph["search"]["fullText"]
        # A partial overlay is only fully validated after merging with its installed
        # counterpart. Keep unknown fields out of the selected Tool projection.
        validate_graph_fulltext_settings(stored, partial=True)
        result["fullText"] = stored
    return result


def external_tools(assignments):
    allowed = []
    for entry in assignments:
        row = {"server": entry["server"], "tool": entry["tool"]}
        if "fixedArguments" in entry:
            data = json.dumps(
                entry["fixedArguments"],
                separators=(",", ":"),
                sort_keys=True,
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
            row["fixedArgumentsHash"] = sha256(data).hexdigest()
        allowed.append(row)
    return allowed


def graph_action(root, offer, config, action, data, base_method=None):
    key = offer["target"]["profileId"]
    graph = config["knowledgeGraph"]["profiles"][key]
    overlay = "instanceProfileId" in offer
    connection = dict(graph.get("sparql", {}))
    if base_method is not None and (not overlay or base_method not in ("GET", "POST")):
        raise ValueError("invalid_request")
    local = bool(connection.get("endpoint"))
    method_only = {"method": connection["method"]} if not local and "method" in connection else {}
    needs_method = local and not connection.get("method")
    if needs_method and base_method:
        connection["method"] = base_method
    if (
        local
        and action in {"query", "tool", "expand"}
        and connection.get("method") not in ("GET", "POST")
    ):
        raise ValueError("graph_resource_unavailable")
    nodes = config.get("nodes", {})
    turtle = nodes.get("sparql", {}).get("profiles", {}).get(key, {}).get("configFile")
    explorer = nodes.get("graphExplorer", {}).get("profiles", {}).get(key)

    if action == "settings":
        fields(data, set())
        return {
            "connection": "personal" if local else "instance",
            **method_only,
            "hasTurtle": bool(turtle),
            "sparql": {},
            "graphExplorer": (explorer if overlay else complete_settings(explorer))
            if explorer is not None
            else {},
        }
    if action == "turtle":
        fields(data, set())
        if not turtle:
            raise ValueError("graph_resource_unavailable")
        return {"turtle": registered_path(root, turtle, (".ttl",)).read_text(encoding="utf-8-sig")}
    if action == "query":
        fields(data, {"query"})
        if not local:
            raise ValueError("graph_resource_unavailable")
        return partial(query, connection, data["query"])
    if action == "expand":
        fields(data, {"iris"}, EXPLORER_INPUT | ({"baseSettings"} if overlay else set()))
        base = data.get("baseSettings")
        if not local or explorer is None and base is None:
            raise ValueError("graph_resource_unavailable")
        settings = dict(explorer or {})
        if base is not None:
            _graph_explorer_profile(base, "graphExplorer")
            fill_missing(settings, base)
        settings = complete_settings(settings)
        _graph_explorer_profile(settings, "graphExplorer")
        return partial(
            expand_request,
            key,
            settings,
            connection,
            {k: v for k, v in data.items() if k != "baseSettings"},
        )
    if action == "tool":
        return tool_request(root, graph, connection if local else None, data, overlay)
    if action == "tool-inputs" and overlay:
        return tool_inputs(root, graph, data)
    if action == "assistant":
        fields(data, set())
        context = graph.get("contextFiles", {})
        result = {"hasLocalEndpoint": local, **method_only, **editorial_capabilities(root, key)}
        if needs_method:
            result["needsInstanceMethod"] = True
        if overlay and "externalMcpTools" in graph:
            result["externalTools"] = external_tools(graph["externalMcpTools"])
        if "assistantSchema" in context:
            result["hasSchema"] = bool(context["assistantSchema"])
        if "ontologies" in context:
            result["hasOntologies"] = bool(context["ontologies"])
        if "fullText" in graph.get("search", {}):
            result["hasLocalSearch"] = True
        return result
    if action in {"prompt-step", "question-list", "question-reference"}:
        from .graph_editorial import read_editorial

        return read_editorial(root, key, action, data)
    if action in {"scenarios", "scenario-query"}:
        return scenario_contribution(root, key, action, data)
    raise ValueError("invalid_request")


def authorize(server, grants, origin, token, body):
    grant = grants.get(origin, token)
    if not grant.graphs_allowed or server.grants is not grants or server.folder_warning:
        raise ValueError("denied")
    if not isinstance(body["target"], dict) or not isinstance(body["target"].get("profileId"), str):
        raise ValueError("invalid_request")
    root = server.data
    config = package_settings(local_path(root, "config.yml"))
    catalog = graph_offers(
        root,
        server.models,
        grant.instance_graphs or {},
        config=config,
        cache=server.graph_revisions,
        only=body["target"]["profileId"],
    )
    offer = next((row for row in catalog["graphs"] if row["target"] == body["target"]), None)
    if offer is None:
        raise ValueError("denied")
    if offer["revision"] != body["revision"]:
        raise ValueError("conflict")
    return root, offer, config


def run(server, grants, origin, token, body):
    fields(body, {"target", "revision", "action", "input"}, {"baseMethod"})
    if not isinstance(body["action"], str) or not isinstance(body["input"], dict):
        raise ValueError("invalid_request")
    try:
        with server.settings_lock:
            root, offer, config = authorize(server, grants, origin, token, body)
            result = graph_action(
                root, offer, config, body["action"], body["input"], body.get("baseMethod")
            )
        # A slow endpoint must not block a package save, change of folder or disconnect.
        if callable(result):
            result = result()
        with server.settings_lock:
            authorize(server, grants, origin, token, body)
        return result
    except (OSError, KeyError, UnicodeError, yaml.YAMLError):
        raise ValueError("graph_resource_unavailable") from None
