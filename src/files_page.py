"""Local package file inventory, source views and edits to standalone text files."""

from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import yaml

from .configuration import ConfigError, config_revision, package_settings
from .files_catalog import CATEGORIES, EDITABLE, KINDS, catalog
from .errors import FormError
from .package_write import replace_bytes
from .workspace_ui import area_icon, lead, workspace_footer

PUBLIC_NOTE = (
    "Provider keys and private Customizer settings stay outside the public package inventory."
)


def url(path="", *, edit=False, query="", category=""):
    args = {
        key: value
        for key, value in (
            ("path", path),
            ("edit", "1" if edit else ""),
            ("q", query),
            ("category", category),
        )
        if value
    }
    return "/files" + ("?" + urlencode(args) if args else "")


def link(label, target, css="ld-button"):
    return f'<a class="{css}" href="{escape(target, quote=True)}">{escape(label)}</a>'


def listing(folder, items, references, issues, query, category):
    groups = {}
    icon = area_icon("files")
    for path, item in items.items():
        group = KINDS[item.kind]
        directory, _, name = path.rpartition("/")
        terms = " ".join([path, item.kind, group, *sorted(item.owners)]).lower()
        row = (
            f'<li data-pf-find="{escape(terms)}"><a class="ui-list-row" '
            f'href="{escape(url(path, query=query, category=category))}">'
            f"<span>{icon}<span><b>{escape(name)}</b>"
            + (f"<small>{escape(directory)}</small>" if directory else "")
            + "</span></span>"
            f'<span class="pf-kind">{escape(item.kind)}</span><span class="pf-open" aria-hidden="true">›</span></a></li>'
        )
        groups.setdefault(group, []).append(row)
    selected = category if category in groups else ""
    chips = ""
    if len(groups) > 1:
        choices = [("", "All files"), *((name, name) for name in CATEGORIES if name in groups)]
        chips = (
            '<div class="pf-filters" role="group" aria-label="File categories">'
            + "".join(
                f'<button type="button" class="chip ui-filter" data-category="{escape(key)}" '
                f'aria-pressed="{str(key == selected).lower()}">{escape(label)}</button>'
                for key, label in choices
            )
            + "</div>"
        )
    sections = []
    for index, (name, rows) in enumerate(
        (name, groups[name]) for name in CATEGORIES if name in groups
    ):
        count = f"{len(rows)} file" + ("" if len(rows) == 1 else "s")
        sections.append(
            f'<section class="setting-box pf-group" data-pf-category="{escape(name)}" aria-labelledby="pf-heading-{index}">'
            f'<header class="ui-section-heading"><h2 id="pf-heading-{index}">{escape(name)}</h2><span class="pf-total">{count}</span></header>'
            + '<ul class="pf-list">'
            + "".join(rows)
            + "</ul></section>"
        )
    missing = sorted(references.keys() - items.keys())
    warnings = [*issues, *(f"{name} · {', '.join(sorted(references[name]))}" for name in missing)]
    if warnings:
        sections.append(
            '<section class="setting-box"><header class="ui-section-heading"><h2>Package dependencies</h2>'
            "</header><ul>"
            + "".join(f"<li>{escape(message)}</li>" for message in warnings)
            + "</ul></section>"
        )
    content = (
        lead(
            "Files",
            f"Browse the files in {folder}. Open a file to see what it controls and where to edit it.",
        )
        + '<div class="pf-search"><label for="pf-search">Find a file</label><input type="search" id="pf-search" '
        f'placeholder="Name, folder or purpose" value="{escape(query)}"><span id="pf-count" role="status">{len(items)} files</span></div>'
        + chips
        + "".join(sections)
        + '<p class="small" id="pf-empty" hidden>No matching files.</p>'
    )
    return content


def public_file(root, path):
    # Call only with a name from this request's inventory. Recheck symlinks
    # before each read or write, including parents of the selected file.
    target = root / path
    if target.resolve() != root.resolve() / path or not target.is_file():
        raise FormError("This file is unavailable in the open package.")
    return target


def source_text(root, path, item):
    if path == "config.yml":
        # As in the reference, expose the Explorer excerpt. A package config can
        # also contain literal provider keys; it is never a general source viewer.
        profiles = (
            package_settings(root / path).get("nodes", {}).get("graphExplorer", {}).get("profiles")
        )
        if profiles:
            return yaml.safe_dump(
                {"nodes": {"graphExplorer": {"profiles": profiles}}},
                sort_keys=False,
                allow_unicode=True,
            )
        return None
    if item.kind == "Package file":
        return None
    raw = public_file(root, path).read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def detail(path, item, content, editing, revision, query, category, notice="", *, conflict=False):
    list_url = url(query=query, category=category)
    controls = [link(caption, target) for target, caption in item.editors.items()]
    if item.kind in EDITABLE and content is not None and not editing:
        controls.append(link("Edit file", url(path, edit=True, query=query, category=category)))
    body = (
        link("← All files", list_url, "kg-link")
        + f"<h1>{escape(Path(path).name)}</h1><code>{escape(path)}</code>"
        f'<div class="pf-meta"><b>{escape(item.kind)}</b><span>{escape(" · ".join(sorted(item.owners)))}</span></div>'
        '<div class="pf-actions">' + "".join(controls) + "</div>"
    )
    actions = ""
    if editing:
        edit_url = escape(url(path, edit=True, query=query, category=category), quote=True)
        conflict_attr = " data-draft-conflict" if conflict else ""
        body += (
            f'<form method="post" id="pf-form" data-workspace-save="Save file" data-tab-draft data-draft-fields="content"'
            f' data-draft-key="file:{escape(path, quote=True)}" data-draft-reload="{edit_url}"{conflict_attr} action="{edit_url}">'
            f'<input type="hidden" name="revision" value="{escape(revision)}">'
            '<label class="pf-text-label" for="pf-text">File contents</label>'
            f'<textarea id="pf-text" name="content" class="pf-text" spellcheck="false" autofocus>\n{escape(content)}</textarea></form>'
        )
        actions = f'<a class="ld-button" data-discard-draft href="{escape(url(path, query=query, category=category))}">Cancel</a><button class="kg-primary" form="pf-form">Save file</button>'
    else:
        if path == "config.yml" and content is not None:
            source = (
                '<section class="setting-box"><header class="ui-section-heading"><h2 id="graph-explorer-settings">Graph Explorer settings</h2></header>'
                '<p class="small snug">Saved excerpt from this package’s config.yml.</p>'
                f"<pre>{escape(content)}</pre></section>"
            )
        elif content is not None:
            source = f"<pre>{escape(content)}</pre>"
        elif path == "config.yml":
            source = (
                '<p class="small">Open an editor above to view or change this configuration.</p>'
            )
        else:
            source = '<p class="small">Source preview is unavailable for this file.</p>'
        body += f'<div class="pf-source">{source}</div>'
    return body, workspace_footer(notice or "Changes are saved to the open package.", actions)


def submitted_form(handler):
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
    fields = parse_qs(
        handler.rfile.read(int(lengths[0])).decode("utf-8"),
        keep_blank_values=True,
        strict_parsing=True,
        max_num_fields=2,
    )
    if fields.keys() != {"content", "revision"} or any(
        len(values) != 1 for values in fields.values()
    ):
        raise ValueError("invalid_request")
    return fields["content"][0], fields["revision"][0]


def edited_bytes(raw, submitted):
    old = raw.decode("utf-8-sig")
    text = submitted.replace("\r\n", "\n").replace("\r", "\n")
    if text == old.replace("\r\n", "\n").replace("\r", "\n"):
        return raw
    if "\r\n" in old and "\n" not in old.replace("\r\n", ""):
        text = text.replace("\n", "\r\n")
    elif "\r" in old and "\n" not in old:
        text = text.replace("\n", "\r")
    return text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")


def handle(handler):
    from .desktop import layout, page, redirect, script_bundle, send_html

    params = parse_qs(urlsplit(handler.path).query, max_num_fields=6)
    path, query, category = (params.get(k, [""])[0] for k in ("path", "q", "category"))
    editing = params.get("edit") == ["1"]
    fields = submitted_form(handler) if handler.command == "POST" else None
    if fields is not None and (not path or not editing):
        raise ValueError("invalid_request")
    server = handler.server
    with server.settings_lock:
        if server.folder_warning:
            return page(handler, status=409)
        root = server.data
        status, title, footer, digest = 200, "Files", workspace_footer(PUBLIC_NOTE), None
        try:
            items, references, issues = catalog(root)
            if not path:
                body = listing(root.name, items, references, issues, query, category)
                script, digest = script_bundle("files.js")
                body += f"<script>{script}</script>"
            elif path not in items:
                status = 404
                body = lead("File unavailable", "This path is outside the open package inventory.")
                footer = workspace_footer("", link("All files", url()))
            else:
                title = Path(path).name
                item = items[path]
                revision = ""
                file_saved = not editing and params.get("saved") == ["1"]
                notice = "File saved." if file_saved else ""
                if editing:
                    if item.kind not in EDITABLE:
                        raise FormError("Use the responsible editor to change this file.")
                    target = public_file(root, path)
                    raw = target.read_bytes()
                    revision = config_revision(target, raw)
                    if fields is not None:
                        submitted, original = fields
                        if revision != original:
                            status, notice, content, revision = (
                                409,
                                "The file changed on disk. Your draft is still open.",
                                submitted,
                                original,
                            )
                        else:
                            updated = edited_bytes(raw, submitted)
                            if updated != raw:
                                replace_bytes(target, updated)
                                if path in references or item.owners:
                                    server.grants.catalog_changed(graphs=True)
                            return redirect(
                                handler, url(path, query=query, category=category) + "&saved=1"
                            )
                    else:
                        content = raw.decode("utf-8-sig")
                else:
                    content = source_text(root, path, item)
                body, footer = detail(
                    path,
                    item,
                    content,
                    editing,
                    revision,
                    query,
                    category,
                    notice,
                    conflict=status == 409,
                )
                if file_saved:
                    body += (
                        f'<span hidden data-saved-draft="file:{escape(path, quote=True)}"></span>'
                    )
        except (
            OSError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            ConfigError,
            yaml.YAMLError,
        ) as error:
            status = 400
            explanation = (
                str(error)
                if isinstance(error, FormError)
                else "Check the selected package folder and reload its files."
            )
            body = lead("File unavailable", explanation)
            footer = workspace_footer("", link("All files", url()))
        crumbs = (("Files", url(query=query, category=category)),) if path else ()
        return send_html(
            handler,
            layout(body, server=server, area="files", title=title, footer=footer, crumbs=crumbs),
            status,
            script_hash=digest,
        )
