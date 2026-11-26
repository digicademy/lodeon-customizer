"""Local canvas and optional detail editor, backed by the same package files."""

import json
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path

import yaml
from ruamel.yaml.error import YAMLError

from .configuration import ConfigError, config_revision
from .graph_form import save_graph
from .graph_request import endpoint_url
from .graph_sample import graph_name, sample_profile, unique_id
from .model_form import FormError
from .profile_discovery import explore, ontology_terms
from .profile_workspace import save, snapshot


def handle(handler):
    from .desktop import layout, send_html, template
    server = handler.server
    new = handler.path == "/graphs/new"
    expert = handler.path.startswith("/graphs/details/")
    key = "" if new else handler.path.rsplit("/", 1)[1]
    fields = {}
    if handler.command == "POST":
        if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
            raise ValueError("denied")
        lengths = handler.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in handler.headers or handler.headers.get_content_type() != "application/json"
                or len(lengths) != 1 or not lengths[0].isdecimal() or not 0 < int(lengths[0]) <= 2_097_152):
            raise ValueError("invalid_request")
        fields = json.loads(handler.rfile.read(int(lengths[0])))
    try:
        with server.settings_lock:
            if server.folder_warning:
                raise FormError("Choose a local package first.")
            root = server.data
            config = root / "config.yml"
            raw = config.read_bytes()
            revision = config_revision(config, raw)
            state = {} if new else snapshot(root, key)
            if handler.command == "GET":
                payload = dict(key=key, revision=revision if new else state["revision"],
                               storage=sha256(str(root).encode()).hexdigest()[:16])
                if not new:
                    payload.update({k: state[k] for k in ("profile", "readonly")})
                    payload["hasSource"] = state["original"][0] is not None
                    payload["hasOntologies"] = bool(state["graph"].get("contextFiles", {}).get("ontologies"))
                name = "profile" if expert else "canvas"
                label = state["graph"].get("label", key) if state else "Add a knowledge graph"
                content = template(name + ".html").substitute(state=escape(json.dumps(payload), quote=True),
                         label=escape(label), key=escape(key, quote=True))
                script_name = "profile-designer.js" if expert else "canvas.js"
                script = Path(__file__).with_name(script_name).read_text(encoding="utf-8")
                return send_html(handler, layout(content + f"<script>{script}</script>", server=server),
                                 script_hash=b64encode(sha256(script.encode()).digest()).decode())
            if fields["revision"] != (revision if new else state["revision"]):
                raise ConfigError("config_changed")
            action = fields["action"]
            if new:
                address = endpoint_url({"endpoint": fields["endpoint"]})
                names = (yaml.safe_load(raw) or {}).get("knowledgeGraph", {}).get("profiles", {})
                for existing, configured in names.items():
                    if configured.get("sparql", {}).get("endpoint") == address:
                        return handler._reply(200, {"existing": existing})
                label = fields.get("label", "").strip() or graph_name(address)
                key = unique_id(label, set(names))
                if label in {p.get("label") for p in names.values()}:
                    label = key
                graph = dict(label=label, sparql={"endpoint": address, "method": fields.get("method", "POST")})
                if graph["sparql"]["method"] not in ("GET", "POST"):
                    raise FormError("Choose GET or POST.")
                state = snapshot(root, key, new_graph=graph)
                if action == "address":
                    save_graph(config, dict(original="", id=key, label=label, description="", revision=revision,
                               endpoint=address, method=graph["sparql"]["method"], schema="", ontologies="",
                               default=not names), {"schemaFile": [], "ontologyFiles": []})
                    return handler._reply(200, {"key": key})
            else:
                graph = state["graph"]
            if action == "save":
                source = fields["profile"]
                if new:
                    source["title"] = graph["label"]
                updated = save(root, key, fields["draftRevision"] if new else fields["revision"],
                               source, new_graph=graph if new else None)
                return handler._reply(200, {"key": key, "revision": updated})
        # Network I/O happens after releasing the local settings lock.
        if action == "discover" and not expert:
            result = sample_profile(key, graph, detect_method=new)
            result.update(draftRevision=state["revision"], label=graph["label"], key=key)
        elif not new and action == "ontology":
            result = ontology_terms(root, graph)
        elif not new and action in {"query", "sample", "preview"}:
            result = explore(graph, fields)
        else:
            raise FormError("Unknown graph action.")
        return handler._reply(200, result)
    except ConfigError as error:
        stale = str(error) == "config_changed"
        message = "The package changed. Reopen the graph before saving." if stale else "Check the selected package configuration."
        return handler._reply(409 if stale else 400, {"message": message})
    except (ValueError, KeyError, TypeError, AttributeError, OSError, yaml.YAMLError, YAMLError, SyntaxError) as error:
        message = str(error) if isinstance(error, FormError) else "Could not read the graph data or package files."
        return handler._reply(400, {"message": message})
