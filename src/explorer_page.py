"""Edit graph-local Explorer settings and try them with the bundled Core traversal."""

from copy import deepcopy
from functools import partial
import json

from error_handling.contracts import LodeonProblemError
from knowledge_graph.explorer import expand
from mcp.knowledge_graph.sparql.validation import validate_readonly_sparql
from resolver.configuration_schema import _graph_explorer_profile
from resolver.errors import ConfigResolverError

from .configuration import load_configuration, update_settings
from .graph_authoring_page import handle_graph_page
from .graph_request import read_result
from .graph_settings import graph_settings_config
from .model_form import FormError
from .profile_discovery import ontology_terms
from .profile_workspace import merge_edit


RDFS_LABEL = "http://www.w3.org/2000/01/rdf-schema#label"
BASIC_SCHEME = {"label": "Basic", "nodeColors": {"iri": "#0072B2", "blank": "#E69F00", "literal": "#FFFFFF"},
                "edgeColors": {"default": "#666666"}}
START_SETTINGS = {
    "defaultDirection": "both", "defaultDepth": 1, "maxDepth": 2, "maxNodes": 100, "maxEdgesPerNode": 50,
    "includeLiterals": True, "includeBlankNodes": True, "showTypes": True, "showPredicateLabels": True,
    "labelProperties": [RDFS_LABEL], "descriptionProperties": [],
    "typeProperties": ["http://www.w3.org/1999/02/22-rdf-syntax-ns#type"], "predicateLabelProperties": [RDFS_LABEL],
    "defaultColorScheme": "basic", "colorSchemes": {"basic": BASIC_SCHEME},
    "nodePopup": {"enabled": True, "typeLabelProperties": [RDFS_LABEL], "properties": []},
}


def fill_missing(target, defaults):
    for name, value in defaults.items():
        if name not in target:
            target[name] = deepcopy(value)
        elif isinstance(target[name], dict) and isinstance(value, dict):
            fill_missing(target[name], value)


def complete_settings(stored):
    """Offer explicit starting values for gaps, retaining the package's colors, limits and lists."""
    result = deepcopy(stored) if stored is not None else {}
    if not isinstance(result, dict):
        raise FormError("The Explorer settings in config.yml must be a mapping.")
    defaults = deepcopy(START_SETTINGS)
    if isinstance(result.get("defaultDepth"), int):
        defaults["maxDepth"] = max(defaults["maxDepth"], result["defaultDepth"])
    schemes = result.get("colorSchemes", {})
    if not isinstance(schemes, dict) or not all(isinstance(scheme, dict) for scheme in schemes.values()):
        raise FormError("Each Explorer color scheme must be a mapping.")
    selected = result.get("defaultColorScheme") or next(iter(schemes), "basic")
    if not isinstance(selected, str):
        raise FormError("Enter the name of the default Explorer color scheme.")
    defaults["defaultColorScheme"] = selected
    labels = [scheme.get("label") for scheme in schemes.values()]
    defaults["colorSchemes"] = {}
    for key in dict.fromkeys([*schemes, selected]):
        scheme = deepcopy(BASIC_SCHEME)
        if key != "basic":
            scheme["label"] = key
        if not schemes.get(key, {}).get("label"):
            base = scheme["label"]
            suffix = 2
            while scheme["label"] in labels:
                scheme["label"] = f"{base}-{suffix}"
                suffix += 1
            labels.append(scheme["label"])
        defaults["colorSchemes"][key] = scheme
    fill_missing(result, defaults)
    return result


def snapshot(root, key):
    config, graph, revision = graph_settings_config(root, key)
    connection = graph.get("sparql", {})
    value = config.get("nodes", {}).get("graphExplorer", {}).get("profiles", {}).get(key)
    completed = complete_settings(value)
    return {"key": key, "label": graph.get("label", key), "revision": revision,
            "settings": value, "completeSettings": completed, "complete": completed == value,
            "endpoint": connection.get("endpoint", ""), "method": connection.get("method", "")}


def validate_settings(value, key):
    path = f"config.nodes.graphExplorer.profiles.{key}"
    try:
        _graph_explorer_profile(value, path)
    except ConfigResolverError as error:
        field = error.variables.get("path", path).removeprefix(path).strip(".") or "settings"
        reason = error.variables.get("reason", "invalid value").replace("_", " ")
        raise FormError(f"Check the Explorer settings for {field} ({reason}).") from None


def save_settings(root, key, revision, value):
    def edit(config):
        profiles = config.get("nodes", {}).get("graphExplorer", {}).get("profiles", {})
        if value == profiles.get(key):
            return False
        if value is None:
            del profiles[key]
            return
        validate_settings(value, key)
        profiles = config.setdefault("nodes", {}).setdefault("graphExplorer", {}).setdefault("profiles", {})
        profiles[key] = merge_edit(deepcopy(profiles.get(key)), value)

    update_settings(root / "config.yml", revision, load_configuration, edit)
    return snapshot(root, key)


def select(connection, query):
    if not isinstance(query, str) or not query.strip():
        raise FormError("Enter a SELECT query.")
    check = validate_readonly_sparql(query)
    if not check["readonly"] or check["queryType"] != "SELECT":
        raise FormError("Enter a read-only SELECT query.")
    result = read_result(connection, query)
    if "rows" not in result:
        raise FormError("The endpoint did not return a SELECT result.")
    return {"head": {"vars": result["variables"]}, "results": {"bindings": result["rows"]}}


def expand_saved(key, settings, connection, iris):
    return expand_request(key, settings, connection, {"iris": iris})


def expand_request(key, settings, connection, payload):
    def execute(call):
        try:
            result = select(connection, call["query"])
        except FormError as error:
            raise LodeonProblemError("graph_explorer.sparql_failed",
                                     technical_variables={"externalError": str(error)}) from error
        return {"status": "success", "statusCode": 200, "body": json.dumps(result).encode()}

    try:
        return expand(key, payload, profile_loader=lambda _: {"graphExplorer": {**settings, "enabled": True}},
                      sparql_executor=execute)
    except LodeonProblemError as error:
        if error.code in {"graph_explorer.iri_invalid", "graph_explorer.iris_invalid", "graph_explorer.iris_required"}:
            raise FormError("Enter one or more valid resource IRIs.") from None
        raise FormError(error.technical_variables.get("externalError") or "The endpoint returned an unreadable graph.") from None


def edit(server, root, key, state, fields):
    action = fields.get("action")
    if action == "save":
        return save_settings(root, key, state["revision"], fields["settings"])
    if action == "ontology-properties":
        _, graph, _ = graph_settings_config(root, key)
        terms = ontology_terms(root, graph)
        return {"properties": [{"iri": row["iri"], "label": row["label"]} for row in terms["properties"]]}
    if action not in {"query", "expand"}:
        raise FormError("Choose an Explorer action.")
    if not state["complete"]:
        raise FormError("Save the complete Explorer settings before opening the graph.")
    validate_settings(state["settings"], key)
    if not state["endpoint"] or state["method"] not in ("GET", "POST"):
        raise FormError("Set the endpoint and request method under Connection.")
    connection = {"endpoint": state["endpoint"], "method": state["method"]}
    if action == "query":
        return partial(select, connection, fields["query"])
    return partial(expand_saved, key, state["settings"], connection, fields["iris"])


def handle(handler):
    from .explorer_views import screen
    return handle_graph_page(handler, title="Graph Explorer", snapshot=snapshot, screen=screen, edit=edit)
