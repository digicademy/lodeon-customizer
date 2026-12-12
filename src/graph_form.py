"""Save and test knowledge graph connections in the selected local package."""

import re
import unicodedata
from pathlib import Path, PureWindowsPath

from resolver.contracts import PACKAGE_EXCLUDED_SOURCE_PARTS
from resolver.errors import ConfigResolverError
from resolver.schema_validation import relative_path

from .configuration import ConfigError, load_configuration, update_settings
from .errors import FormError
from .graph_request import endpoint_url, read_result
from .graph_offers import source_change
from .package_write import publish_files


def package_path(root, name, extensions):
    """Use portable paths that the package assembler can actually deliver."""
    try:
        relative_path(*extensions)(name, "resource")
    except ConfigResolverError:
        raise FormError(f"Choose a package file ending in {', '.join(extensions)}.") from None
    relative = Path(name)
    dest = root / relative
    if (
        PureWindowsPath(name).drive
        or "\\" in name
        or any(part.casefold() in PACKAGE_EXCLUDED_SOURCE_PARTS for part in relative.parts)
        or dest.resolve() != root.resolve() / relative
    ):
        raise FormError("Choose a regular file inside the public package folder.")
    return dest


def graph_key(label):
    ascii_label = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    key = re.sub(r"[^a-z0-9]+", "-", ascii_label.lower()).strip("-") or "graph"
    return key if key[0].isalpha() else "graph-" + key


def connection_values(key, profile, package_default):
    sparql = profile.get("sparql", {})
    return dict(
        label=profile.get("label", key),
        description=profile.get("description", ""),
        endpoint=sparql.get("endpoint", ""),
        method=sparql.get("method", ""),
        default=key == package_default,
    )


def save_graph(config, fields, *, key="", creating=False, shared=False, inherited=None):
    """Update connection settings in the open package, preserving every resource registration."""
    label = fields["label"].strip()
    if not label:
        raise FormError("Enter a name for this graph.")
    key = key or graph_key(label)
    address = fields["endpoint"].strip()
    if address:
        endpoint_url({"endpoint": address})
    method = fields["method"]
    if method not in {"", "GET", "POST"}:
        raise FormError("Choose GET or POST.")

    def edit(doc):
        graph = doc.setdefault("knowledgeGraph", {})
        profiles = graph.setdefault("profiles", {})
        if creating and key in profiles:
            raise FormError(
                "A graph with this ID already exists in the package. Choose a different name."
            )
        if not creating and key not in profiles:
            raise ConfigError("config_changed")
        profile = profiles.setdefault(key, {})
        before = connection_values(
            key,
            inherited if shared and inherited is not None else profile,
            graph.get("defaultProfile"),
        )
        changes = {
            name: fields.get(name, "").strip()
            for name in ("label", "description", "endpoint", "method")
            if fields.get(name, "").strip().replace("\r\n", "\n")
            != before[name].strip().replace("\r\n", "\n")
        }
        if creating and not shared:
            changes["label"] = label
        if not creating and not changes and bool(fields.get("default")) == before["default"]:
            return False
        if "label" in changes and any(
            name != key and other.get("label") == label for name, other in profiles.items()
        ):
            raise FormError("Another graph in this package already uses that name.")
        if not address and (creating and not shared or profile.get("sparql", {}).get("endpoint")):
            raise FormError("Enter the SPARQL endpoint URL.")
        for name in ("label", "description"):
            if name in changes:
                if changes[name]:
                    profile[name] = changes[name]
                else:
                    profile.pop(name, None)
        for name in ("endpoint", "method"):
            if changes.get(name):
                profile.setdefault("sparql", {})[name] = changes[name]
            elif name in changes and "sparql" in profile:
                profile["sparql"].pop(name, None)
                if not profile["sparql"]:
                    profile.pop("sparql")
        if fields.get("default"):
            graph["defaultProfile"] = key
        elif graph.get("defaultProfile") == key:
            graph.pop("defaultProfile")

    if shared:
        publish_files(
            config,
            fields["revision"],
            {},
            edit,
            load_configuration,
            private_files=source_change(config.parent, key, fields["instance"]),
        )
    else:
        update_settings(config, fields["revision"], load_configuration, edit)
    return key


def remove_graph(config, key, revision):
    def edit(doc):
        graph = doc.get("knowledgeGraph", {})
        profiles = graph.get("profiles", {})
        if key not in profiles:
            raise ConfigError("config_changed")
        if any(
            vm.get("knowledgeGraphProfile") == key
            for vm in doc.get("virtualModels", {}).get("models", {}).values()
        ):
            raise FormError(
                "A virtual model in this package uses this graph. Change its graph before removing it."
            )
        if graph.get("defaultProfile") == key:
            if len(profiles) > 1:
                raise FormError(
                    "Choose another package default or clear the default in this graph's settings first."
                )
            graph.pop("defaultProfile")
        del profiles[key]
        for node in ("sparql", "graphExplorer"):
            doc.get("nodes", {}).get(node, {}).get("profiles", {}).pop(key, None)

    publish_files(
        config,
        revision,
        {},
        edit,
        load_configuration,
        private_files=source_change(config.parent, key, None),
    )


def check_endpoint(sparql):
    result = read_result(sparql, "ASK WHERE { ?s ?p ?o }")
    if "boolean" not in result:
        raise FormError("The endpoint returned an unexpected response to the connection test.")
