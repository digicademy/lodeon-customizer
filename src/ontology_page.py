"""Local-only Ontologies workspace for the selected package graph."""

import json
from email import policy
from email.parser import BytesParser
from html import escape
from urllib.parse import quote
from uuid import uuid4

from .configuration import ConfigError, config_revision
from .desktop import page, send_editor
from .graph_layout import graph_layout
from .import_source import local_path, mapping
from .errors import FormError
from .ontology_files import (
    available_ontologies,
    builder_files,
    file_terms,
    prepare_uploads,
    save_ontologies,
)
from .workspace_ui import area_icon, lead, template, workspace_dialog, workspace_footer

RUN_ID = uuid4().hex


def read_submission(handler):
    if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
        raise ValueError("denied")
    sizes = handler.headers.get_all("Content-Length", [])
    if (
        "Transfer-Encoding" in handler.headers
        or len(sizes) != 1
        or not sizes[0].isdecimal()
        or handler.headers.get_content_type() != "multipart/form-data"
    ):
        raise ValueError("invalid_request")
    size = int(sizes[0])
    if not 0 < size <= 64 * 1024 * 1024:
        raise FormError("Choose up to 64 MiB per save, or link files already in the package.")
    header = handler.headers["Content-Type"]
    if "\r" in header or "\n" in header:
        raise ValueError("invalid_request")
    form = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + header.encode("ascii") + b"\r\n\r\n" + handler.rfile.read(size)
    )
    if not form.is_multipart() or form.defects:
        raise ValueError("invalid_request")
    fields, uploads = {}, []
    for part in form.iter_parts():
        name = part.get_param("name", header="Content-Disposition")
        if part.get_content_disposition() != "form-data" or part.is_multipart():
            raise ValueError("invalid_request")
        raw = part.get_payload(decode=True)
        filename = part.get_filename()
        if name == "upload" and filename:
            uploads.append((filename, raw))
        elif name in {"action", "revision", "paths"} and name not in fields and filename is None:
            fields[name] = raw.decode("utf-8")
        else:
            raise ValueError("invalid_request")
    if set(fields) != {"action", "revision", "paths"} or fields["action"] not in {
        "inspect",
        "save",
    }:
        raise ValueError("invalid_request")
    names = json.loads(fields["paths"])
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError("invalid_request")
    return fields["action"], fields["revision"], names, uploads


def drop_zone(empty=False):
    text = (
        "Drop an ontology file here <span>or browse Turtle and RDF/XML files</span>"
        if empty
        else "Drop ontology files here or browse…"
    )
    return (
        f'<label class="ui-drop file-drop{" onto-drop" if empty else ""}">{text}'
        '<input type="file" accept=".ttl,.rdf,.owl" multiple></label>'
    )


def screen(handler, key, label, revision, graph, root, doc):
    linked = graph.get("contextFiles", {}).get("ontologies", [])
    terms = {}
    for name in linked:
        try:
            terms[name] = file_terms(root, name)
        except (FormError, OSError) as error:
            terms[name] = {
                "error": str(error) if isinstance(error, FormError) else f"Cannot read {name}."
            }
    available, issues = available_ontologies(root, doc)
    address = graph.get("sparql", {}).get("endpoint")
    data = {
        "terms": terms,
        "linked": linked,
        "available": available,
        "revision": revision,
        "endpoint": bool(address),
        "designer": "/graphs/query-builder/" + quote(key, safe=""),
        "label": label,
        "run": RUN_ID,
    }
    notice = "".join(f'<p class="small">{escape(issue)}</p>' for issue in issues)
    dialog = workspace_dialog(
        "ontology-picker",
        "Choose an ontology",
        "<h3>From this package</h3>" + notice + '<div class="source-picker"></div>'
        "<h3>From this computer</h3>"
        + drop_zone()
        + '<p class="small">Turtle and RDF/XML files are read locally.</p>'
        '<p class="feedback error" role="alert" hidden></p>',
        '<button class="ld-button" type="button" data-dialog-close>Cancel</button>',
    )
    body = template("ontologies.html").substitute(
        lead=lead(
            "Ontologies", "The Assistant can look up terms from these files when it writes a query."
        ),
        state=escape(json.dumps(data), quote=True),
        linked=escape(json.dumps(linked, separators=(",", ":")), quote=True),
        file_icon=area_icon("files"),
        drop=drop_zone(True),
        dialog=dialog,
    )
    actions = '<button class="ld-button" id="ontology-finish" type="submit" form="ontology-files">Done</button>'
    if not address:
        actions += (
            f'<a class="ld-button" href="/graphs/edit/{quote(key, safe="")}">Open connection</a>'
        )
    footer = workspace_footer("Ontology settings · " + label, actions)
    frame = graph_layout(key, label, body, "ontologies", server=handler.server, footer=footer)
    return send_editor(handler, frame, 200, area=None, title="Ontologies", scripts=("ontology.js",))


def handle(handler):
    server = handler.server
    key = handler.path.rsplit("/", 1)[-1]
    try:
        submission = read_submission(handler) if handler.command == "POST" else None
        with server.settings_lock:
            if server.folder_warning:
                raise ConfigError("config_changed")
            root = server.data
            config = local_path(root, "config.yml")
            raw = config.read_bytes()
            revision = config_revision(config, raw)
            doc = mapping(raw, "config.yml")
            graph = doc.get("knowledgeGraph", {}).get("profiles", {}).get(key)
            if graph is None:
                if submission:
                    raise ConfigError("config_changed")
                return page(
                    handler, "This graph is no longer in the selected package.", 404, area="graphs"
                )
            if submission is None:
                return screen(handler, key, graph.get("label", key), revision, graph, root, doc)
            action, stamp, names, uploads = submission
            if stamp != revision:
                raise ConfigError("config_changed")
            linked = graph.get("contextFiles", {}).get("ontologies", [])
            files = prepare_uploads(root, key, doc, linked, uploads)
            if action == "inspect":
                if set(names).intersection(builder_files(doc)):
                    raise FormError("That file is a registered visual query builder configuration.")
                entries = [
                    {"path": path, "terms": file_terms(root, path, files.get(path))}
                    for path in [*names, *files]
                ]
                return handler._reply(200, {"entries": entries})
            save_ontologies(config, key, revision, names, files, doc)
            server.grants.catalog_changed(graphs=True)
            return handler._reply(200, {"saved": True})
    except (ConfigError, FormError, OSError) as error:
        stale = isinstance(error, ConfigError) and str(error) == "config_changed"
        status = 409 if stale else 400
        message = (
            "The package changed. Reopen Ontologies before saving."
            if stale
            else str(error)
            if isinstance(error, FormError)
            else "Could not read or save the selected package."
        )
        if handler.command == "GET":
            return page(handler, message, status, area="graphs")
        return handler._reply(status, {"message": message})
