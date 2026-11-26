"""Local canvas and optional detail editor, backed by the same package files."""

import json
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from ruamel.yaml.error import YAMLError

from .configuration import ConfigError, config_revision
from .graph_form import graph_key, save_graph
from .graph_request import endpoint_url
from .model_form import FormError
from .profile_discovery import explore, ontology_terms
from .profile_workspace import preview_outputs, profile_files, save, snapshot
from .question_portfolio import portfolio, public, save_question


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
                payload = dict(key=key, revision=revision if new else state["revision"])
                if not new:
                    payload.update({k: state[k] for k in ("profile", "readonly")})
                    payload["hasOntologies"] = bool(state["graph"].get("contextFiles", {}).get("ontologies"))
                    if expert:
                        payload["hasSource"] = state["original"][0] is not None
                    else:
                        try:
                            payload["portfolio"] = public(portfolio(root, key))
                        except (FormError, UnicodeError) as error:
                            payload["questionError"] = str(error)
                name = "profile" if expert else "canvas"
                label = state["graph"].get("label", key) if state else "Add a knowledge graph"
                content = template(name + ".html").substitute(state=escape(json.dumps(payload), quote=True),
                         label=escape(label), key=escape(key, quote=True))
                scripts = ["output-review.js"] + (["profile-designer.js"] if expert else ["question-editor.js", "connection-editor.js", "canvas.js"])
                script = "\n".join(Path(__file__).with_name(name).read_text(encoding="utf-8") for name in scripts)
                return send_html(handler, layout(content + f"<script>{script}</script>", server=server),
                                 script_hash=b64encode(sha256(script.encode()).digest()).decode())
            if fields["revision"] != (revision if new else state["revision"]):
                raise ConfigError("config_changed")
            action = fields["action"]
            if new:
                address = endpoint_url({"endpoint": fields["endpoint"]})
                names = (yaml.safe_load(raw) or {}).get("knowledgeGraph", {}).get("profiles", {})
                if action != "address":
                    raise FormError("Save the graph connection first.")
                label = fields.get("label", "").strip()
                for existing, configured in names.items():
                    if configured.get("sparql", {}).get("endpoint") == address and (not label or configured.get("label") == label):
                        return handler._reply(200, {"existing": existing})
                if not label:
                    parts = urlsplit(address)
                    last = parts.path.rstrip("/").rsplit("/", 1)[-1]
                    brief = last.isascii() and last.isalnum() and 1 < len(last) <= 6 and last.lower() not in {"api", "query", "sparql"}
                    base = last.upper() if brief else parts.hostname
                    label = base
                    number = 1
                    labels = {p.get("label") for p in names.values()}
                    while graph_key(label) in names or label in labels:
                        number += 1
                        label = f"{base} {number}"
                key = graph_key(label)
                if any(path.exists() for path in profile_files(root, key, ())):
                    raise FormError("This graph folder already contains vocabulary files. Choose a different graph name.")
                key = save_graph(config, dict(original="", id=key, label=label, description="", revision=revision,
                                 endpoint=address, method=fields.get("method", "POST"), schema="", ontologies="",
                                 default=not names), {"schemaFile": [], "ontologyFiles": []})
                return handler._reply(200, {"key": key})
            graph = state["graph"]
            if action == "question":
                book = save_question(root, key, fields["portfolioRevision"], fields["original"], fields["entry"], server.identity)
                return handler._reply(200, {"portfolio": book, "revision": snapshot(root, key)["revision"]})
            if action == "review":
                return handler._reply(200, preview_outputs(root, state, fields["profile"]))
            if action == "save":
                synchronize_book = False
                if fields.get("portfolioRevision"):
                    try:
                        synchronize_book = portfolio(root, key)["revision"] == fields["portfolioRevision"]
                    except (FormError, UnicodeError):
                        pass
                updated = save(root, key, state["revision"], fields["profile"],
                               replace_divergent=fields.get("replaceDivergent") is True)
                response = {"key": key, "revision": updated}
                if synchronize_book:
                    try:
                        response["portfolioRevision"] = portfolio(root, key)["revision"]
                    except (FormError, UnicodeError):
                        pass
                return handler._reply(200, response)
        if action == "ontology":
            result = ontology_terms(root, graph)
        elif expert and action in {"query", "preview"}:
            result = explore(graph, fields)
        else:
            raise FormError("Unknown graph action.")
        return handler._reply(200, result)
    except (BrokenPipeError, ConnectionResetError):
        return
    except ConfigError as error:
        stale = str(error) == "config_changed"
        message = "The package changed. Reopen the graph before saving." if stale else "Check the selected package configuration."
        return handler._reply(409 if stale else 400, {"message": message})
    except (ValueError, KeyError, TypeError, AttributeError, OSError, yaml.YAMLError, YAMLError, SyntaxError) as error:
        message = str(error) if isinstance(error, FormError) else "Could not read the graph data or package files."
        return handler._reply(400, {"message": message})
