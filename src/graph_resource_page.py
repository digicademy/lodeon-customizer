"""Local desktop views for reading instructions and making graph-scoped copies."""

from html import escape
from urllib.parse import parse_qs, urlencode, urlsplit

from .configuration import ConfigError
from .desktop import build_information, layout, notice_html, page, redirect, send_html
from .graph_resources import GraphResources
from .model_form import FormError


LABELS = {"rules": "Follow-up rules", "prompts": "Instructions", "queries": "Query templates"}


def link(kind, key, *, edit=False):
    query = {"kind": kind, "id": key}
    if edit:
        query["edit"] = "1"
    return "?" + escape(urlencode(query))


def resource_title(item, kind):
    first = (item.text or "").lstrip().partition("\n")[0]
    prefix = "# " if kind == "prompts" else "Feature: "
    if first.startswith(prefix) and first[len(prefix):].strip():
        return first[len(prefix):].strip()
    return item.key.replace("-", " ").replace("_", " ") if kind != "queries" else item.key


def listing(state):
    sections = []
    for kind in ("rules", "prompts"):
        items = state.items[kind]
        keys = sorted(items)
        if kind == "rules":
            ordered = [key for key in state.chain if isinstance(key, str) and key in items]
            keys = dict.fromkeys(ordered + keys)
        rows = "".join(f'<li><a href="{link(kind, key)}">{escape(resource_title(items[key], kind))}</a><small>{items[key].origin}</small></li>'
                       for key in keys)
        description = ("Read what happens after a tool returns and follow the instructions a rule selects."
                       if kind == "rules" else "Read what the Assistant is told and see which workflows use it.")
        sections.append(f'<section class="panel profile-editor"><h2>{LABELS[kind]}</h2><p>{description}</p>'
                        f'<ul class="resource-list">{rows}</ul></section>')
    return '<div class="resource-columns">' + "".join(sections) + '</div>'


def detail(state, kind, item, edit, draft=None):
    title = escape(resource_title(item, kind))
    facts = (f'<p><strong>{item.origin}</strong> · <code>{escape(item.path)}</code></p>'
             f'<p>Registration · {item.registration} · <code>{escape(item.registry)}</code></p>')
    if kind == "queries":
        facts = f'<p><strong>{item.origin}</strong> · <code>{escape(item.path)}</code></p>'
    if edit and state.can_customize(kind, item):
        variables = item.entry.get("variables", [])
        hint = ("Available variables: " + ", ".join(variables)) if variables else ""
        body = (f'<p>Save a copy for <strong>{escape(state.graph.get("label", state.key))}</strong>. '
                f'Other graphs keep their current text.</p><p>{escape(hint)}</p>'
                f'<form method="post"><input type="hidden" name="revision" value="{state.digest.hexdigest()}">'
                f'<label for="resource-text">{"Instruction text" if kind == "prompts" else "Rule text"}</label>'
                f'<textarea id="resource-text" name="content" rows="18" required>'
                f'\n{escape(draft if draft is not None else item.text)}</textarea>'
                f'<footer><button class="ld-button">Save for this graph</button>'
                f'<a href="{link(kind, item.key)}">Cancel</a></footer></form>')
    else:
        body = f'<pre>{escape(item.text)}</pre>' if item.text is not None else ""
        if kind == "rules" and state.registries[kind][-1] and item.key not in state.chain:
            body += "<p>This rule is registered. The current follow-up order skips it.</p>"
        if state.can_customize(kind, item):
            body += f'<a class="ld-button" href="{link(kind, item.key, edit=True)}">Customize for this graph</a>'
    uses = "".join(f'<li>{escape(use)}</li>' for use in item.uses)
    refs = []
    for group, key in item.references:
        name = escape(key)
        if key in state.items[group]:
            name = f'<a href="{link(group, key)}">{name}</a>'
        else:
            name += " · Unresolved"
        refs.append(f'<li>{LABELS[group]} · {name}</li>')
    return (f'<section class="panel profile-editor resource-detail"><h2>{title}</h2><p><code>{escape(item.key)}</code></p>{facts}{body}'
            + (f'<h3>Used by</h3><ul>{uses}</ul>' if uses else "")
            + (f'<h3>Resources used by this rule</h3><ul>{"".join(refs)}</ul>' if refs else "") + '</section>')


def handle(handler):
    url = urlsplit(handler.path)
    key = url.path.rsplit("/", 1)[-1]
    query = parse_qs(url.query)
    kind = query.get("kind", ["prompts"])[0]
    selected = query.get("id", [None])[0]
    edit = query.get("edit") == ["1"]
    submitted = None
    if handler.command == "POST":
        if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
            raise ValueError("denied")
        lengths = handler.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in handler.headers or len(lengths) != 1 or not lengths[0].isdecimal()
                or not 0 < int(lengths[0]) <= 2_097_152
                or handler.headers.get_content_type() != "application/x-www-form-urlencoded"):
            raise ValueError("invalid_request")
        submitted = parse_qs(handler.rfile.read(int(lengths[0])).decode(), keep_blank_values=True,
                             strict_parsing=True, max_num_fields=2)
        if set(submitted) != {"content", "revision"} or not edit or not selected:
            raise ValueError("invalid_request")
    with handler.server.settings_lock:
        if handler.server.folder_warning:
            return page(handler, status=409)
        status, notice, body = 200, "", ""
        back = '<a href="/graphs">Knowledge Graphs</a>'
        title = "Instructions and rules"
        try:
            state = GraphResources(handler.server.data, key)
            title += " · " + state.graph.get("label", key)
            if selected is not None:
                item = state.items.get(kind, {}).get(selected)
                if item is None:
                    raise FormError("This resource is unavailable. Reopen the graph’s instructions and rules.")
                back += f' / <a href="{escape(url.path)}">Instructions and rules</a>'
                draft = None
                if submitted is not None:
                    draft = submitted["content"][0].replace("\r\n", "\n")
                    try:
                        state.save(kind, selected, submitted["revision"][0], draft, handler.server.identity)
                    except FormError as error:
                        status, notice = 400, str(error)
                    else:
                        return redirect(handler, url.path + "?" + urlencode({"kind": kind, "id": selected, "saved": "1"}))
                elif query.get("saved") == ["1"]:
                    notice = "Saved for this graph."
                body = detail(state, kind, item, edit, draft)
            else:
                body = listing(state)
            if state.issues:
                issues = "".join(f"<li>{escape(issue)}</li>" for issue in dict.fromkeys(state.issues))
                body = f'<details open class="panel profile-editor"><summary>Unresolved resources</summary><ul>{issues}</ul></details>' + body
        except ConfigError as error:
            stale = str(error) == "config_changed"
            status = 409 if stale else 400
            notice = ("The package changed while you were editing. Reopen the resource before saving." if stale else
                      "Check the selected package configuration.")
        except (KeyError, TypeError, AttributeError, ValueError, OSError) as error:
            status = 400
            notice = str(error) if isinstance(error, FormError) else "Cannot read the selected package resource."
        revision = escape(build_information().get("Core revision", "Development checkout"))
        header = (f'<header class="page-title"><nav>{back}</nav><h1>{escape(title)}</h1>'
                  f'<p>Offline preview of this package with Core <code>{revision}</code>. '
                  'Your instance may use a different Core build or additional packages.</p></header>')
        return send_html(handler, layout(header + notice_html(notice, status) + body, server=handler.server), status)
