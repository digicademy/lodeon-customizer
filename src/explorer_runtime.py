"""Graph Explorer settings and SPARQL expansion shared by the desktop and connected Editor."""

from copy import deepcopy
import json

from error_handling.contracts import LodeonProblemError
from knowledge_graph.explorer import expand
from mcp.knowledge_graph.sparql.validation import validate_readonly_sparql

from .errors import FormError
from .graph_request import read_result


RDFS_LABEL = "http://www.w3.org/2000/01/rdf-schema#label"
BASIC_SCHEME = {
    "label": "Basic",
    "nodeColors": {"iri": "#0072B2", "blank": "#E69F00", "literal": "#FFFFFF"},
    "edgeColors": {"default": "#666666"},
}
START_SETTINGS = {
    "defaultDirection": "both",
    "defaultDepth": 1,
    "maxDepth": 2,
    "maxNodes": 100,
    "maxEdgesPerNode": 50,
    "includeLiterals": True,
    "includeBlankNodes": True,
    "showTypes": True,
    "showPredicateLabels": True,
    "labelProperties": [RDFS_LABEL],
    "descriptionProperties": [],
    "typeProperties": ["http://www.w3.org/1999/02/22-rdf-syntax-ns#type"],
    "predicateLabelProperties": [RDFS_LABEL],
    "defaultColorScheme": "basic",
    "colorSchemes": {"basic": BASIC_SCHEME},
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
    if not isinstance(schemes, dict) or not all(
        isinstance(scheme, dict) for scheme in schemes.values()
    ):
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


def expand_request(key, settings, connection, payload):
    def execute(call):
        try:
            result = select(connection, call["query"])
        except FormError as error:
            raise LodeonProblemError(
                "graph_explorer.sparql_failed", technical_variables={"externalError": str(error)}
            ) from error
        return {"status": "success", "statusCode": 200, "body": json.dumps(result).encode()}

    try:
        return expand(
            key,
            payload,
            profile_loader=lambda _: {"graphExplorer": {**settings, "enabled": True}},
            sparql_executor=execute,
        )
    except LodeonProblemError as error:
        if error.code in {
            "graph_explorer.iri_invalid",
            "graph_explorer.iris_invalid",
            "graph_explorer.iris_required",
        }:
            raise FormError("Enter one or more valid resource IRIs.") from None
        raise FormError(
            error.technical_variables.get("externalError")
            or "The endpoint returned an unreadable graph."
        ) from None
