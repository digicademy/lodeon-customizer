"""Read individual ontology files and save the graph's ordered references."""

from pathlib import PurePosixPath

from .configuration import ConfigError, load_configuration
from .import_source import local_path, resource_name
from .errors import FormError
from .package_inventory import public_files
from .package_write import publish_files
from .profile_discovery import ONTOLOGY_SUFFIXES, declared_terms, parse_ontology
from .profile_workspace import profile_directory


def ontology_file(root, name):
    return local_path(root, resource_name(name, ONTOLOGY_SUFFIXES))


def builder_files(doc):
    profiles = doc.get("nodes", {}).get("sparql", {}).get("profiles", {})
    return {profile.get("configFile") for profile in profiles.values()}


def available_ontologies(root, doc):
    issues = []
    available = []
    for name in sorted(public_files(root, issues) - builder_files(doc)):
        if PurePosixPath(name).suffix.lower() in ONTOLOGY_SUFFIXES:
            try:
                ontology_file(root, name)
            except FormError:
                continue
            available.append(name)
    return available, issues


def file_terms(root, name, content=None):
    path = ontology_file(root, name)
    if content is None:
        if not path.is_file():
            raise FormError(f"File missing from this package: {name}")
        content = path.read_bytes()
    terms = declared_terms(parse_ontology(path, content))
    return {
        kind: sorted(terms[kind], key=lambda term: (term["label"] or term["iri"]).casefold())
        for kind in ("classes", "properties")
    }


def prepare_uploads(root, key, doc, linked, uploads):
    graph = doc["knowledgeGraph"]["profiles"][key]
    builder = (
        doc.get("nodes", {}).get("sparql", {}).get("profiles", {}).get(key, {}).get("configFile")
    )
    base = profile_directory(key, (graph.get("contextFiles", {}).get("assistantSchema"), builder))
    files = {}
    for filename, content in uploads:
        if PurePosixPath(filename).name != filename:
            raise FormError("Choose an ontology with a portable filename.")
        default = f"{base}/ontologies/{resource_name(filename, ONTOLOGY_SUFFIXES)}"
        missing = [
            name
            for name in linked
            if PurePosixPath(name).name == filename and not ontology_file(root, name).exists()
        ]
        if len(missing) > 1:
            raise FormError(
                f"Several missing files are named {filename}. Unlink the extra references first."
            )
        name = missing[0] if missing else default
        if name in files or ontology_file(root, name).exists():
            raise FormError(
                f"{name} already exists. Choose the package file or rename your upload."
            )
        files[name] = content
    return files


def save_ontologies(config, key, revision, names, uploads, doc):
    if len(names) != len(set(names)) or not uploads.keys() <= set(names):
        raise FormError(
            "Each ontology may be linked only once. Upload only files in the linked list."
        )
    original = doc["knowledgeGraph"]["profiles"][key].get("contextFiles", {}).get("ontologies", [])
    builders = builder_files(doc)
    for name in names:
        ontology_file(config.parent, name)
        if name not in original or name in uploads:
            if name in builders:
                raise FormError("That file is a registered visual query builder configuration.")
            file_terms(config.parent, name, uploads.get(name))

    def edit(settings):
        graph = settings.get("knowledgeGraph", {}).get("profiles", {}).get(key)
        if graph is None:
            raise ConfigError("config_changed")
        graph.setdefault("contextFiles", {})["ontologies"] = names

    publish_files(
        config,
        revision,
        {name: (None, raw) for name, raw in uploads.items()},
        edit,
        load_configuration,
    )
