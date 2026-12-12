"""Public graph summaries for the current grant and private ownership of instance overrides."""

from urllib.parse import urlsplit

import yaml

from .configuration import ConfigError, instance_origin, package_settings
from .graph_revision import graph_revision
from .import_source import local_path, mapping


SOURCES = "instance-graph-sources.yml"


def deployment(address):
    origin = instance_origin(address)
    path = urlsplit(address).path
    return origin + path + ("" if path.endswith("/") else "/")


def sources(root):
    private = root / ".data"
    if private.is_symlink():
        raise ConfigError("invalid_private_settings")
    path = local_path(private, SOURCES)
    raw = path.read_bytes() if path.exists() else None
    return raw, mapping(raw, SOURCES)


def source_change(root, key, instance):
    raw, items = sources(root)
    if instance:
        items[key] = deployment(instance)
    elif key in items:
        del items[key]
    else:
        return {}
    content = yaml.safe_dump(items, sort_keys=True).encode() if items else None
    return {SOURCES: (raw, content)}


def installed_source(key, graph, bound, roster, instance):
    """Return {} for an independent graph, None for an unavailable installed source."""
    local = graph.get("sparql", {})
    if (
        key not in bound
        and graph.get("label")
        and local.get("endpoint")
        and local.get("method") in ("POST", "GET")
    ):
        return {}
    if key not in roster or (key in bound and bound[key] != deployment(instance)):
        return None
    return roster[key]


def graph_offers(root, models, roster, *, config=None, cache=None, only=None):
    if config is None:
        config = package_settings(local_path(root, "config.yml"))
    nodes = config.get("nodes", {})
    assistant = config.get("assistant", {})
    config = config.get("knowledgeGraph", {})
    if cache is None:
        cache = {}
    _, bound = sources(root)
    result = {"graphs": []}
    for key, graph in config.get("profiles", {}).items():
        if only is not None and key != only:
            continue
        inherited = installed_source(key, graph, bound, roster, models.instance)
        if inherited is None:
            continue
        target = models.target(key)
        instance = deployment(models.instance) if inherited else None
        stamp = graph_revision(root, key, graph, nodes, assistant, instance, cache)
        offer = {
            "target": target,
            "revision": stamp,
            "label": graph.get("label") or inherited["label"],
        }
        if inherited:
            offer["instanceProfileId"] = key
        if description := graph.get("description", inherited.get("description")):
            offer["description"] = description
        result["graphs"].append(offer)
        if key == config.get("defaultProfile"):
            result["defaultTarget"] = target
    return result
