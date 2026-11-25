"""Desktop-only profile designer and its same-origin actions."""

import json
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path

import yaml
from ruamel.yaml.error import YAMLError

from .configuration import ConfigError
from .model_form import FormError
from .profile_discovery import explore, ontology_terms
from .profile_workspace import save, snapshot


def handle(handler):
    from .desktop import layout, send_html, template
    server = handler.server
    key = handler.path.removeprefix("/graphs/design/")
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
            state = snapshot(root, key)
            if handler.command == "GET":
                payload = {k: state[k] for k in ("profile", "revision", "readonly")}
                payload["hasSource"] = state["original"][0] is not None
                content = template("profile.html").substitute(state=escape(json.dumps(payload), quote=True),
                         label=escape(state["graph"]["label"]), key=escape(key, quote=True))
                script = Path(__file__).with_name("profile-designer.js").read_text(encoding="utf-8")
                return send_html(handler, layout(content + f"<script>{script}</script>", server=server),
                                 script_hash=b64encode(sha256(script.encode()).digest()).decode())
            if fields["revision"] != state["revision"]:
                raise ConfigError("config_changed")
            action = fields["action"]
            if action == "save":
                return handler._reply(200, {"revision": save(root, key, state["revision"], fields["profile"])})
        if action == "ontology":
            result = ontology_terms(root, state["graph"])
        elif action in {"query", "sample", "preview"}:
            result = explore(state["graph"], fields)
        else:
            raise FormError("Unknown profile action.")
        return handler._reply(200, result)
    except ConfigError as error:
        stale = str(error) == "config_changed"
        message = "The package changed. Reopen the profile before saving." if stale else "Check the package configuration."
        return handler._reply(409 if stale else 400, {"message": message})
    except (ValueError, KeyError, TypeError, AttributeError, OSError, yaml.YAMLError, YAMLError, SyntaxError) as error:
        message = str(error) if isinstance(error, FormError) else "Check the profile fields and referenced files."
        return handler._reply(400, {"message": message})
