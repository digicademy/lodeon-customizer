"""Local canvas and optional detail editor, backed by the same package files."""

import json
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path

import yaml
from ruamel.yaml.error import YAMLError

from .authoring_selection import authoring_state
from .authoring_ui import authoring_dialogs, model_control
from .configuration import ConfigError
from .graph_resources import GraphResources
from .graph_layout import graph_layout
from .errors import FormError
from .profile_discovery import explore, ontology_terms
from .profile_workspace import preview_outputs, save, snapshot
from .question_portfolio import portfolio, public, save_question, section_text


def handle(handler):
    from .desktop import layout, send_html, template

    server = handler.server
    expert = handler.path.startswith("/graphs/details/")
    key = handler.path.rsplit("/", 1)[1]
    fields = {}
    if handler.command == "POST":
        if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
            raise ValueError("denied")
        lengths = handler.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in handler.headers
            or handler.headers.get_content_type() != "application/json"
            or len(lengths) != 1
            or not lengths[0].isdecimal()
            or not 0 < int(lengths[0]) <= 2_097_152
        ):
            raise ValueError("invalid_request")
        fields = json.loads(handler.rfile.read(int(lengths[0])))
    try:
        with server.settings_lock:
            if server.folder_warning:
                raise FormError("Choose a local package first.")
            root = server.data
            config = root / "config.yml"
            raw = config.read_bytes()
            state = snapshot(root, key)
            if handler.command == "GET":
                payload = dict(key=key, revision=state["revision"])
                payload.update({k: state[k] for k in ("profile", "readonly")})
                payload["hasOntologies"] = bool(
                    state["graph"].get("contextFiles", {}).get("ontologies")
                )
                payload["hasSource"] = state["original"][0] is not None
                if not expert:
                    payload["ontologies"] = (
                        state["graph"].get("contextFiles", {}).get("ontologies", [])
                    )
                    payload["sourceFile"] = state["paths"][0].relative_to(root).as_posix()
                    payload["registeredFiles"] = {
                        **state["graph"].get("contextFiles", {}),
                        **{
                            k: state["graph"][k]
                            for k in (
                                "competencyQuestionsFile",
                                "promptRegistryFile",
                                "followupRegistryFile",
                            )
                            if state["graph"].get(k)
                        },
                    }
                    node = (
                        (yaml.safe_load(raw) or {})
                        .get("nodes", {})
                        .get("sparql", {})
                        .get("profiles", {})
                        .get(key, {})
                    )
                    if node.get("configFile"):
                        payload["registeredFiles"]["visualQueryBuilder"] = node["configFile"]
                    payload["authoring"] = authoring_state(server, root, key)
                    try:
                        payload["portfolio"] = public(portfolio(root, key))
                    except (FormError, UnicodeError) as error:
                        payload["questionError"] = str(error)
                name = "profile" if expert else "canvas"
                label = state["graph"].get("label", key)
                content = template(name + ".html").substitute(
                    state=escape(json.dumps(payload), quote=True),
                    label=escape(label),
                    key=escape(key, quote=True),
                    model_control=model_control() if not expert else "",
                    dialogs=authoring_dialogs() if not expert else "",
                )
                content = graph_layout(key, label, content, "query-builder", server=server)
                scripts = ["output-review.js"] + (
                    ["profile-designer.js"]
                    if expert
                    else [
                        "graph-authoring.js",
                        "question-editor.js",
                        "connection-editor.js",
                        "resource-editor.js",
                        "canvas.js",
                    ]
                )
                script = "\n".join(
                    Path(__file__).with_name(name).read_text(encoding="utf-8") for name in scripts
                )
                return send_html(
                    handler,
                    layout(
                        content + f"<script>{script}</script>",
                        server=server,
                        area=None,
                        title=label,
                    ),
                    script_hash=b64encode(sha256(script.encode()).digest()).decode(),
                )
            if fields["revision"] != state["revision"]:
                raise ConfigError("config_changed")
            action = fields["action"]
            graph = state["graph"]
            if action in {"resource-review", "resource-save"}:
                data = fields["resource"]
                resources = GraphResources(root, key)
                if data["kind"] != "prompts" or data["id"] in resources.scenario_instructions:
                    raise FormError("Open this resource in Scenarios.")
                book_revision = fields.get("portfolioRevision")
                if book_revision:
                    try:
                        book_revision = book_revision == portfolio(root, key)["revision"]
                    except (FormError, UnicodeError):
                        book_revision = False
                files = resources.save(
                    data["kind"],
                    data["id"],
                    data["revision"],
                    data["content"],
                    server.identity,
                    create=data["create"],
                    workflow=data.get("workflow"),
                    preview=action == "resource-review",
                )
                if action == "resource-review":
                    return handler._reply(200, {"files": files})
                server.grants.catalog_changed(graphs=True)
                response = {
                    "revision": snapshot(root, key)["revision"],
                    "resourceRevision": GraphResources(root, key).digest.hexdigest(),
                }
                if book_revision:
                    response["portfolioRevision"] = portfolio(root, key)["revision"]
                return handler._reply(200, response)
            if action == "question-markdown":
                return handler._reply(200, {"markdown": section_text("", None, fields["entry"])})
            if action == "question":
                book = save_question(
                    root,
                    key,
                    fields["portfolioRevision"],
                    fields["original"],
                    fields["entry"],
                    server.identity,
                )
                if book["revision"] != fields["portfolioRevision"]:
                    server.grants.catalog_changed(graphs=True)
                return handler._reply(
                    200, {"portfolio": book, "revision": snapshot(root, key)["revision"]}
                )
            if action == "review":
                return handler._reply(200, preview_outputs(root, state, fields["profile"]))
            if action == "save":
                synchronize_book = False
                if fields.get("portfolioRevision"):
                    try:
                        synchronize_book = (
                            portfolio(root, key)["revision"] == fields["portfolioRevision"]
                        )
                    except (FormError, UnicodeError):
                        pass
                updated = save(
                    root,
                    key,
                    state["revision"],
                    fields["profile"],
                    replace_divergent=fields.get("replaceDivergent") is True,
                )
                if updated != state["revision"]:
                    server.grants.catalog_changed(graphs=True)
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
        message = (
            "The package changed. Reopen the graph before saving."
            if stale
            else "Check the selected package configuration."
        )
        return handler._reply(409 if stale else 400, {"message": message})
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        yaml.YAMLError,
        YAMLError,
        SyntaxError,
    ) as error:
        message = (
            str(error)
            if isinstance(error, FormError)
            else "Could not read the graph data or package files."
        )
        return handler._reply(400, {"message": message})
