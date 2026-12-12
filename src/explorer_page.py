"""Edit graph-local Explorer settings and try them with the bundled Core traversal."""

from copy import deepcopy
from functools import partial

from resolver.configuration_schema import _graph_explorer_profile
from resolver.errors import ConfigResolverError

from .configuration import load_configuration, update_settings
from .explorer_runtime import complete_settings, expand_request, select
from .graph_authoring_page import handle_graph_page
from .graph_settings import graph_settings_config
from .errors import FormError
from .profile_discovery import ontology_terms
from .profile_workspace import merge_edit


def snapshot(root, key):
    config, graph, revision = graph_settings_config(root, key)
    connection = graph.get("sparql", {})
    value = config.get("nodes", {}).get("graphExplorer", {}).get("profiles", {}).get(key)
    completed = complete_settings(value)
    return {
        "key": key,
        "label": graph.get("label", key),
        "revision": revision,
        "settings": value,
        "completeSettings": completed,
        "complete": completed == value,
        "endpoint": connection.get("endpoint", ""),
        "method": connection.get("method", ""),
    }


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
        profiles = (
            config.setdefault("nodes", {})
            .setdefault("graphExplorer", {})
            .setdefault("profiles", {})
        )
        profiles[key] = merge_edit(deepcopy(profiles.get(key)), value)

    update_settings(root / "config.yml", revision, load_configuration, edit)
    return snapshot(root, key)


def edit(server, root, key, state, fields):
    action = fields.get("action")
    if action == "save":
        return save_settings(root, key, state["revision"], fields["settings"])
    if action == "ontology-properties":
        _, graph, _ = graph_settings_config(root, key)
        terms = ontology_terms(root, graph)
        return {
            "properties": [
                {"iri": row["iri"], "label": row["label"]} for row in terms["properties"]
            ]
        }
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
    return partial(expand_request, key, state["settings"], connection, {"iris": fields["iris"]})


def handle(handler):
    from .explorer_views import screen

    return handle_graph_page(
        handler, title="Graph Explorer", snapshot=snapshot, screen=screen, edit=edit
    )
