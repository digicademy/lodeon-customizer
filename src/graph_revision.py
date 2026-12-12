"""Identify the saved graph inputs, including registered files edited outside the app."""

import hashlib
import json

from .graph_resources import GraphResources
from .import_source import local_path, resource_name


def file_stamps(root, names):
    result = []
    for name in names:
        try:
            info = local_path(root, name).stat()
            result.append((name, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        except FileNotFoundError:
            result.append((name, None))
    return result


def graph_revision(root, key, graph, nodes, assistant, instance, cache):
    node_profiles = {
        name: nodes.get(name, {}).get("profiles", {}).get(key)
        for name in ("sparql", "graphExplorer")
    }
    registry_paths = [
        assistant.get(name) for name in ("promptRegistryFile", "followupRegistryFile")
    ]
    # A model-only config.yml edit does not invalidate a graph-only grant.
    inputs = json.dumps([key, instance, graph, node_profiles, registry_paths], sort_keys=True)
    cached = cache.get(key)
    if cached and cached[0] == inputs and cached[2] == file_stamps(root, cached[1]):
        return cached[3]

    # Reuse the same registry resolution as the editor. Record absent registered
    # files too: adding a package override of a bundled file changes this graph.
    resources = GraphResources(root, key, instance_rule_references=True)
    names = {"lodeon.package.yml", *resources.files}
    context = graph.get("contextFiles", {})
    for path in context.get("ontologies", []):
        names.add(resource_name(path, (".ttl", ".rdf", ".owl")))
    for path, suffix in (
        (context.get("assistantSchema"), ".json"),
        (graph.get("competencyQuestionsFile"), ".md"),
        (nodes.get("sparql", {}).get("profiles", {}).get(key, {}).get("configFile"), ".ttl"),
    ):
        if path:
            names.add(resource_name(path, (suffix,)))
    ordered = tuple(sorted(names))
    stamps = file_stamps(root, ordered)
    revision = hashlib.sha256((inputs + repr(stamps)).encode()).hexdigest()
    cache[key] = inputs, ordered, stamps, revision
    return revision
