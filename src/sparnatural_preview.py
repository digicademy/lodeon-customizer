"""Run the bundled Sparnatural widget against the graph's saved package configuration."""

import json
import re
from functools import cache
from hashlib import sha256
from html import escape
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import parse_qs, quote, unquote, urlsplit

import yaml

from .desktop import compiled_ui, icon
from .import_source import local_path, resource_name
from .errors import FormError
from .profile_compiler import compile_profile
from .profile_discovery import query_endpoint
from .profile_workspace import equivalent_output, snapshot


@cache
def asset(name):
    return (compiled_ui() / "sparnatural" / name).read_text(encoding="utf-8")


@cache
def icon_names():
    return json.loads(asset("icon-names.json"))


def is_empty_designer_output(state):
    source, _, turtle = state["original"]
    if (
        source is None
        or turtle is None
        or state["readonly"]
        or state["profile"].get("properties") != []
    ):
        return False
    # An independently edited Turtle file can still offer paths of its own.
    try:
        _, generated = compile_profile(state["profile"])
    except FormError:
        return False
    return equivalent_output(2, turtle, generated.encode())


def preview_panel(key, state):
    url = "/graphs/sparnatural/" + quote(key, safe="") + "?revision=" + state["revision"]
    sparql = state["graph"].get("sparql", {})
    address = sparql.get("endpoint")
    endpoint = (
        (sparql.get("method") or "POST") + " · " + address
        if address
        else "Enter a local endpoint under Connection to try this query."
    )
    if (state["registered"][1] or state["paths"][2].is_file()) and not is_empty_designer_output(
        state
    ):
        turtle = state["original"][2]
        signature = sha256(turtle).hexdigest() if turtle is not None else ""
        host = (
            f'<iframe title="Sparnatural query builder" class="qb-sparnatural-frame" '
            f'data-src="{escape(url, quote=True)}" data-configuration="{signature}" '
            'sandbox="allow-scripts" referrerpolicy="no-referrer"></iframe>'
            '<p class="qb-preview-status" role="status">Loading the saved paths…</p>'
        )
    else:
        host = '<p class="qb-preview-status">Save a path to try it in Sparnatural.</p>'
    return (
        f'<link rel="stylesheet" href="/assets/query-builder/icons.css">'
        '<section class="qb-live" aria-labelledby="qb-live-heading"><header class="ui-section-heading">'
        '<h2 id="qb-live-heading">Try the Visual Query Builder</h2>'
        "<p>Try the saved paths in Sparnatural. Choose a starting class, a target and their relationship. "
        "Select a value or <strong>Any</strong> to generate the SPARQL.</p></header>"
        f'<div data-qb-live-host>{host}</div><div class="qb-preview-query" hidden><h3>Generated SPARQL</h3>'
        '<pre tabindex="0" data-qb-sparql></pre><div class="qb-preview-actions">'
        f'<button type="button" class="ld-button primary" data-qb-run-query>{icon("m7 4 13 8-13 8z")}Run query</button>'
        f'<span data-qb-query-endpoint>{escape(endpoint)}</span></div><p role="status" data-qb-query-status></p>'
        "<div data-qb-query-results></div></div></section>"
    )


def response(handler, status, content, mime, policy=None):
    body = content.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", mime + "; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    if policy:
        handler.send_header("Content-Security-Policy", policy)
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def frame(handler, turtle="", signature="", *, error="", status=200):
    nonce = token_urlsafe(20)
    policy = (
        f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; img-src data:; "
        "font-src data:; connect-src 'none'; frame-ancestors 'self'; form-action 'none'; base-uri 'none'; "
        "sandbox allow-scripts"
    )

    def script(source):
        # HTML parses script end tags even inside JS string literals.
        safe = re.sub(r"</script", lambda _: r"<\/script", source, flags=re.I)
        return f'<script nonce="{nonce}">{safe}</script>'

    if error:
        code = (
            "parent.postMessage({owner:'sparnatural',type:'error',value:"
            + json.dumps(error)
            + "}, new URL(document.URL).origin)"
        )
        return response(
            handler,
            status,
            '<!doctype html><meta charset="utf-8">' + script(code),
            "text/html",
            policy,
        )
    icon_classes = set(re.findall(r"\bfa-[a-z0-9-]+\b", turtle)) - {"fa-solid", "fa-regular"}
    icon_rules = (
        row
        for row in asset("icons.css").splitlines()
        if any(name in icon_classes for name in re.findall(r"\)\.(fa-[a-z0-9-]+)::before", row))
    )
    style = (
        asset("sparnatural.css")
        + """
      html, body {margin:0; font:14px/1.45 system-ui,sans-serif; background:var(--qb-panel); color:var(--qb-text)}
      body {padding:8px 5px 15px; box-sizing:border-box}
      spar-natural {display:block}
      .qb-idle .ClassTypeId .htmlSelectUiUx {display:none!important}
      .qb-idle .ClassTypeId .current {cursor:pointer}
    """
        + "\n".join(icon_rules)
    )
    boot = Path(__file__).with_name("sparnatural-frame.js").read_text(encoding="utf-8")
    document = (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + style
        + "</style>"
        + script(asset("sparnatural.js"))
        + "</head><body>"
        + script(
            boot + "\nstartSparnatural(" + json.dumps(turtle) + "," + json.dumps(signature) + ");"
        )
        + "</body></html>"
    )
    return response(handler, 200, document, "text/html", policy)


def handle(handler):
    url = urlsplit(handler.path)
    if url.path == "/assets/query-builder/icons.css":
        return response(handler, 200, asset("icons.css"), "text/css")
    key = unquote(url.path.rsplit("/", 1)[-1])
    fields = parse_qs(url.query)
    posted = handler.command == "POST"
    if posted:
        if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
            raise ValueError("denied")
        lengths = handler.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in handler.headers
            or len(lengths) != 1
            or not lengths[0].isdecimal()
            or not 0 < int(lengths[0]) <= 2_097_152
            or handler.headers.get_content_type() != "application/json"
        ):
            raise ValueError("invalid_request")
        body = json.loads(handler.rfile.read(int(lengths[0])))
        if (
            not isinstance(body, dict)
            or set(body) != {"query", "configuration"}
            or not all(isinstance(v, str) for v in body.values())
        ):
            raise ValueError("invalid_request")
    try:
        with handler.server.settings_lock:
            root = handler.server.data
            if handler.server.folder_warning:
                raise FormError("Reopen the selected package to try this query.")
            state = snapshot(root, key)
            registered = state["registered"][1]
            name = registered or state["paths"][2].relative_to(root).as_posix()
            raw = local_path(root, resource_name(name, (".ttl",))).read_bytes()
            signature = sha256(raw).hexdigest()
            if fields.get("revision") != [state["revision"]] or (
                posted and body["configuration"] != signature
            ):
                msg = (
                    "The saved package changed. Reopen the Query Builder to use its current paths."
                )
                return (
                    handler._reply(409, {"message": msg})
                    if posted
                    else frame(handler, error=msg, status=409)
                )
            graph = state["graph"]
        if not posted:
            return frame(handler, raw.decode("utf-8"), signature)
        connection = graph.get("sparql", {})
        if not connection.get("endpoint"):
            raise FormError("Enter a local endpoint under Connection to try this query.")
        graph = {**graph, "sparql": {"method": "POST", **connection}}
        data = query_endpoint(graph, body["query"], row_limit=None)
        value = (
            {"head": {}, "boolean": data["boolean"]}
            if "boolean" in data
            else {"head": {"vars": data["variables"]}, "results": {"bindings": data["rows"]}}
        )
        return handler._reply(200, value)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as error:
        message = (
            str(error)
            if isinstance(error, FormError)
            else "Could not read the saved Sparnatural configuration."
        )
        return (
            handler._reply(400, {"message": message})
            if posted
            else frame(handler, error=message, status=400)
        )
