"""Read one graph and its package settings at the same file revision."""

from .configuration import config_revision, package_settings
from .import_source import local_path
from .model_form import FormError


def graph_settings_config(root, key):
    path = local_path(root, "config.yml")
    raw = path.read_bytes()
    config = package_settings(path, raw=raw)
    graph = config.get("knowledgeGraph", {}).get("profiles", {}).get(key)
    if not isinstance(graph, dict):
        raise FormError("This graph is no longer in the open package. Reopen Knowledge Graphs.")
    return config, graph, config_revision(path, raw)
