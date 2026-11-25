"""Edit graph definitions and their public files in the selected Core package."""

import json
import re
import unicodedata
from email import policy
from email.parser import BytesParser
from http.client import HTTPException
from pathlib import Path, PureWindowsPath
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from resolver.contracts import PACKAGE_EXCLUDED_SOURCE_PARTS
from resolver.errors import ConfigResolverError
from resolver.schema_validation import absolute_url, relative_path

from .configuration import ConfigError, create_if_absent, load_configuration, update_settings
from .model_form import FormError


TEXT_FIELDS = {"original", "revision", "id", "label", "description", "endpoint", "method", "schema", "ontologies"}
FILE_TYPES = {"schemaFile": (".json",), "ontologyFiles": (".ttl", ".rdf", ".owl")}


def read_form(handler):
    """Read a native browser form with optional file attachments."""
    lengths = handler.headers.get_all("Content-Length", [])
    if ("Transfer-Encoding" in handler.headers or len(lengths) != 1 or not lengths[0].isdecimal()
            or handler.headers.get_content_type() != "multipart/form-data"):
        raise ValueError("invalid_request")
    size = int(lengths[0])
    if not 0 < size <= 64 * 1024 * 1024:
        raise FormError("Choose up to 64 MiB per save, or reference files already in the package.")
    header = handler.headers["Content-Type"]
    if "\r" in header or "\n" in header:
        raise ValueError("invalid_request")
    body = handler.rfile.read(size)
    form = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + header.encode("ascii") + b"\r\n\r\n" + body)
    if not form.is_multipart() or form.defects:
        raise ValueError("invalid_request")
    fields = {}
    uploads = {name: [] for name in FILE_TYPES}
    for part in form.iter_parts():
        name = part.get_param("name", header="Content-Disposition")
        if part.get_content_disposition() != "form-data" or part.is_multipart():
            raise ValueError("invalid_request")
        value = part.get_payload(decode=True)
        filename = part.get_filename()
        if name in uploads:
            if filename:
                uploads[name].append((filename, value))
            elif value:
                raise ValueError("invalid_request")
        elif name in TEXT_FIELDS | {"default"} and name not in fields and filename is None:
            fields[name] = value.decode("utf-8")
        else:
            raise ValueError("invalid_request")
    if not TEXT_FIELDS <= fields.keys() or len(uploads["schemaFile"]) > 1 or fields.get("default", "on") != "on":
        raise ValueError("invalid_request")
    return fields, uploads


def package_path(root, name, extensions):
    """Use portable paths that the package assembler can actually deliver."""
    try:
        relative_path(*extensions)(name, "resource")
    except ConfigResolverError:
        raise FormError(f"Choose a package file ending in {', '.join(extensions)}.") from None
    relative = Path(name)
    dest = root / relative
    if (PureWindowsPath(name).drive or "\\" in name
            or any(part.casefold() in PACKAGE_EXCLUDED_SOURCE_PARTS for part in relative.parts)
            or dest.resolve() != root.resolve() / relative):
        raise FormError("Choose a regular file inside the public package folder.")
    return dest


def save_graph(config, fields, uploads):
    key = fields["id"].strip()
    if not key:
        ascii_label = unicodedata.normalize("NFKD", fields["label"]).encode("ascii", "ignore").decode()
        key = re.sub(r"[^a-z0-9]+", "-", ascii_label.lower()).strip("-") or "graph"
        if not key[0].isalpha():
            key = "graph-" + key
    original = fields["original"]
    created = []
    imports = {}

    def import_file(upload, field):
        filename, content = upload
        if (not filename or Path(filename).name != filename or filename.startswith(".")
                or PureWindowsPath(filename).is_reserved()
                or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in filename)):
            raise FormError("Choose a file with a portable filename.")
        relative = f"profiles/{key}/{filename}"
        dest = package_path(config.parent, relative, FILE_TYPES[field])
        if dest in imports and imports[dest] != content:
            raise FormError(f"Two different files are named {filename}. Give them distinct names.")
        imports[dest] = content
        return relative

    def edit(doc):
        graph = doc.setdefault("knowledgeGraph", {})
        profiles = graph.setdefault("profiles", {})
        if original and (key != original or original not in profiles):
            raise ConfigError("config_changed")
        if not original and key in profiles:
            raise FormError("This graph ID is already in use in the package.")
        if not key.isascii() or not key[:1].isalpha() or not all(c.isalnum() or c in "_-" for c in key):
            raise FormError("Start the graph ID with a letter and use letters, digits, hyphens or underscores.")
        if any(other_id != key and other.get("label") == fields["label"].strip() for other_id, other in profiles.items()):
            raise FormError("Another graph in this package already uses that name.")
        if not fields["label"].strip():
            raise FormError("Enter a name for this graph.")
        try:
            absolute_url()(fields["endpoint"].strip(), "endpoint")
        except (ConfigResolverError, ValueError):
            raise FormError("Enter an HTTP or HTTPS endpoint URL without credentials or a fragment.") from None
        if fields["method"] not in {"GET", "POST"}:
            raise FormError("Choose GET or POST.")
        schema = fields["schema"].strip()
        if uploads["schemaFile"]:
            schema = import_file(uploads["schemaFile"][0], "schemaFile")
        ontologies = [line.strip() for line in fields["ontologies"].splitlines() if line.strip()]
        ontologies.extend(import_file(item, "ontologyFiles") for item in uploads["ontologyFiles"])
        if len(ontologies) != len(set(ontologies)):
            raise FormError("Each ontology path may appear only once.")
        if schema:
            schema_path = package_path(config.parent, schema, FILE_TYPES["schemaFile"])
            try:
                schema_bytes = imports[schema_path] if schema_path in imports else schema_path.read_bytes()
                json.loads(schema_bytes.decode("utf-8"))
            except OSError:
                raise FormError(f"Cannot read the Assistant schema from the package: {schema}") from None
            except (ValueError, RecursionError):
                raise FormError("The Assistant schema must contain valid UTF-8 JSON.") from None
        for name in ontologies:
            path = package_path(config.parent, name, FILE_TYPES["ontologyFiles"])
            if path not in imports and not path.is_file():
                raise FormError(f"Ontology missing from the package: {name}")
        profile = profiles.setdefault(key, {})
        profile["label"] = fields["label"].strip()
        if description := fields["description"].strip():
            profile["description"] = description
        else:
            profile.pop("description", None)
        profile.setdefault("sparql", {}).update(endpoint=fields["endpoint"].strip(), method=fields["method"])
        if schema or ontologies or "contextFiles" in profile:
            context = profile.setdefault("contextFiles", {})
            if schema:
                context["assistantSchema"] = schema
            else:
                context.pop("assistantSchema", None)
            if ontologies or "ontologies" in context:
                context["ontologies"] = ontologies
            if not context:
                del profile["contextFiles"]
        if fields.get("default"):
            graph["defaultProfile"] = key
        elif graph.get("defaultProfile") == key:
            graph.pop("defaultProfile")

    def check(candidate):
        load_configuration(candidate)
        for dest, content in imports.items():
            dest.parent.mkdir(parents=True, exist_ok=True)
            if create_if_absent(dest, content):
                created.append(dest)
            elif not dest.is_file() or dest.read_bytes() != content:
                raise FormError(f"A different file named {dest.name} already exists. Choose a different filename.")

    try:
        update_settings(config, fields["revision"], check, edit)
    except BaseException:
        for dest in created:
            dest.unlink(missing_ok=True)
        raise
    return key


def remove_graph(config, key, revision):
    def edit(doc):
        graph = doc.get("knowledgeGraph", {})
        profiles = graph.get("profiles", {})
        if key not in profiles:
            raise ConfigError("config_changed")
        if any(vm.get("knowledgeGraphProfile") == key for vm in doc.get("virtualModels", {}).get("models", {}).values()):
            raise FormError("A virtual model in this package uses this graph. Change its graph before removing it.")
        if graph.get("defaultProfile") == key:
            if len(profiles) > 1:
                raise FormError("Choose another package default or clear the default in this graph's settings first.")
            graph.pop("defaultProfile")
        del profiles[key]
        for node in ("sparql", "graphExplorer"):
            doc.get("nodes", {}).get(node, {}).get("profiles", {}).pop(key, None)
    update_settings(config, revision, load_configuration, edit)


def endpoint_url(sparql):
    endpoint = sparql["endpoint"]
    try:
        absolute_url()(endpoint, "endpoint")
    except (ConfigResolverError, ValueError):
        raise FormError("Check the saved SPARQL endpoint URL.") from None
    return endpoint


def check_endpoint(profile):
    sparql = profile["sparql"]
    endpoint = endpoint_url(sparql)
    query = urlencode({"query": "ASK WHERE { ?s ?p ?o }"})
    body = None
    if sparql["method"] == "GET":
        parts = urlsplit(endpoint)
        endpoint = urlunsplit(parts._replace(query="&".join(filter(None, (parts.query, query)))))
    else:
        body = query.encode("ascii")
    request = Request(endpoint, data=body, headers={"Accept": "application/sparql-results+json"})
    try:
        with urlopen(request, timeout=5) as response:
            result = json.loads(response.read(65536))
        if isinstance(result, dict) and isinstance(result.get("boolean"), bool):
            return
    except (OSError, ValueError, HTTPException):
        pass
    raise FormError("The endpoint did not return a SPARQL ASK result. Check the address and request method.")
