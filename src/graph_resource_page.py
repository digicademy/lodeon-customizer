"""Local desktop views for reading instructions and making graph-scoped copies."""

from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from .configuration import ConfigError
from .desktop import layout, notice_html, page, redirect, send_html
from .graph_resources import GraphResources
from .errors import FormError

from .graph_layout import graph_layout
from .graph_resource_views import listing, resource_view


def handle(handler):
    url = urlsplit(handler.path)
    key = url.path.rsplit("/", 1)[-1]
    query = parse_qs(url.query)
    kind = query.get("kind", ["prompts"])[0]
    selected = query.get("id", [None])[0]
    edit = query.get("edit") == ["1"]
    create = query.get("new") == ["1"]
    if kind not in ("prompts", "queries") or "fromRule" in query:
        return handler._reply(404, {"message": "Open this resource in Scenarios."})
    submitted = None
    if handler.command == "POST":
        if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
            raise ValueError("denied")
        lengths = handler.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in handler.headers
            or len(lengths) != 1
            or not lengths[0].isdecimal()
            or not 0 < int(lengths[0]) <= 2_097_152
            or handler.headers.get_content_type() != "application/x-www-form-urlencoded"
        ):
            raise ValueError("invalid_request")
        submitted = parse_qs(
            handler.rfile.read(int(lengths[0])).decode(),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=2,
        )
        if set(submitted) != {"content", "revision"} or not edit or not selected:
            raise ValueError("invalid_request")
    with handler.server.settings_lock:
        if handler.server.folder_warning:
            return page(handler, status=409)
        status, notice, body = 200, "", ""
        label = key
        try:
            state = GraphResources(handler.server.data, key)
            label = state.graph.get("label", key)
            if kind == "prompts" and selected in state.scenario_instructions:
                return handler._reply(404, {"message": "Open this instruction in Scenarios."})
            if selected is not None:
                item = state.items.get(kind, {}).get(selected)
                if item is None:
                    raise FormError(
                        "This resource is unavailable. Reopen the graph’s instructions and rules."
                    )

                draft = None
                if submitted is not None:
                    draft = submitted["content"][0].replace("\r\n", "\n")
                    try:
                        state.save(
                            kind, selected, submitted["revision"][0], draft, handler.server.identity
                        )
                    except FormError as error:
                        status, notice = 400, str(error)
                    else:
                        handler.server.grants.catalog_changed(graphs=True)
                        target = {"kind": kind, "id": selected, "saved": "1"}
                        return redirect(handler, url.path + "?" + urlencode(target))
                elif query.get("saved") == ["1"]:
                    notice = "Saved for this graph."
                body = resource_view(state, kind, item, edit=edit, draft=draft)
            elif create and kind == "prompts":
                body = resource_view(state, kind, None, create=True)
            else:
                body = listing(state)
            if state.issues:
                issues = "".join(
                    f"<li>{escape(issue)}</li>" for issue in dict.fromkeys(state.issues)
                )
                body = (
                    body
                    + f'<details class="kg-issues"><summary>Unresolved resources</summary><ul>{issues}</ul></details>'
                )
        except ConfigError as error:
            stale = str(error) == "config_changed"
            status = 409 if stale else 400
            notice = (
                "The package changed while you were editing. Reopen the resource before saving."
                if stale
                else "Check the selected package configuration."
            )
        except (KeyError, TypeError, AttributeError, ValueError, OSError) as error:
            status = 400
            notice = (
                str(error)
                if isinstance(error, FormError)
                else "Cannot read the selected package resource."
            )
        active = "scenarios" if kind == "queries" else "prompts"
        content = (
            f'<div id="resource-screen" data-kind="{escape(kind)}" data-id="{escape(selected or "")}" data-create="{int(create)}">'
            + notice_html(notice, status)
            + body
            + "</div>"
        )
        script = Path(__file__).with_name("resource-editor.js").read_text(encoding="utf-8")
        frame = graph_layout(key, label, content, active, server=handler.server)
        return send_html(
            handler,
            layout(frame + f"<script>{script}</script>", server=handler.server),
            status,
            script_hash=b64encode(sha256(script.encode()).digest()).decode(),
        )
