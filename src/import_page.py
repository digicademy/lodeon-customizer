"""Local-only three-step import from a read-only folder or ZIP into the open package."""

from html import escape
from pathlib import Path
from urllib.parse import parse_qs

import yaml
from resolver.errors import ConfigResolverError
from ruamel.yaml.error import YAMLError

from .configuration import ConfigError, config_revision, package_settings, resource_paths
from .desktop import layout, notice_html, page, redirect, send_html
from .folders import pick_folder
from .form_fields import workspace_field
from .import_source import local_path, open_source, resource_name
from .errors import FormError
from .package_import import REGISTRIES, choices, make_plan
from .workspace_ui import AREAS, area_icon, lead, workspace_footer


STEPS = ("Choose source", "Select definitions", "Review import")


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'


def path_bar(source, entries, root):
    def item(caption, label, detail=""):
        return (
            f'<div><small>{caption}</small><b title="{escape(detail or label, quote=True)}">'
            f"{escape(label)}</b></div>"
        )

    parts = [
        item("Read from", Path(source).name or source, source)
        if source
        else item("Read from", "Choose a ZIP or folder"),
        item("Copy", ", ".join(entries) or "Choose definitions"),
        item("Save in", root.name or str(root), str(root)),
    ]
    return '<div class="import-path">' + '<span aria-hidden="true">→</span>'.join(parts) + "</div>"


def steps_bar(current):
    steps = [
        f'<b aria-current="step">{n} {title}</b>' if n == current else f"<span>{n} {title}</span>"
        for n, title in enumerate(STEPS, 1)
    ]
    return (
        '<div class="import-steps" aria-label="Import progress">'
        + '<i aria-hidden="true">›</i>'.join(steps)
        + "</div>"
    )


def choose_source(source, kind):
    tiles = []
    for action, name, icon, description in (
        ("zip", "ZIP archive", "files", "Choose a packaged, published copy."),
        ("folder", "Source folder", "folder", "Read a package that is already unpacked."),
    ):
        selected = action == kind
        mark = '<span aria-hidden="true">✓</span>' if selected else ""
        tiles.append(
            f'<button type="submit" class="ui-tile home-tile" name="action" value="{action}" '
            f'form="browse-source" aria-pressed="{str(selected).lower()}">'
            f'<span class="tile-top">{area_icon(icon)}{mark}</span><span class="tile-heading">{name}</span>'
            f'<span class="tile-description">{description}</span></button>'
        )
    return (
        '<h2 class="import-section">Read from</h2><p class="small">Choose a source or enter its path below.</p>'
        '<div class="home-tiles import-source-tiles" role="group" aria-label="Import source">'
        + "".join(tiles)
        + "</div>"
        + workspace_field(
            "source",
            "Package path",
            source,
            "Enter the full path to a local package folder or ZIP.",
            required=True,
        )
    )


def select_definitions(source, area, options, selected, include_runtime):
    result = [f'<h2 class="import-section">Available in {escape(source.manifest.package_id)}</h2>']
    for token, label in options.items():
        checked = " checked" if token in selected else ""
        result.append(
            f'<label class="checkline"><input type="checkbox" name="entry" value="{escape(token)}"{checked}>'
            f"{escape(label)}</label>"
        )
    if not options:
        result.append(
            "<p>This package contains no knowledge graphs.</p>"
            if area == "graphs"
            else "<p>This package contains no model or broker definitions.</p>"
        )
    if options and area == "graphs":
        defaults = package_settings(resource_paths()[0])["assistant"]
        if any(
            source.contains(
                resource_name(
                    source.config.get("assistant", {}).get(key, defaults[key]), (".yml", ".yaml")
                )
            )
            for key in REGISTRIES
        ):
            result.append(
                '<label class="checkline"><input type="checkbox" name="runtime"'
                + (" checked" if include_runtime else "")
                + ">Include source package-wide prompt and rule registries, if supplied</label>"
                '<p class="small">Shared registry edits can affect other graphs. Their scope appears in the review.</p>'
            )
    return "".join(result)


def review(plan):
    def conflict_text(key):
        return "".join(
            f' <strong class="import-conflict">{escape(text)}</strong>'
            for text in plan.conflicts.get(key, ())
        )

    files = []
    for path, (old, new) in sorted(plan.files.items()):
        status = ""
        if path not in plan.conflicts and old is not None:
            status = "Already in this package" if old == new else "Shared registration will change"
        files.append(
            f"<div><code>{escape(path)}</code> <small>{status}</small>{conflict_text(path)}</div>"
        )
    existing = sum(old is not None for old, _ in plan.files.values())
    definitions = "".join(
        f'<div class="snug"><code>{escape(".".join(path))}</code>{conflict_text(path)}</div>'
        for path in plan.entries
    )
    notes = "".join(f'<p class="small snug">{escape(note)}</p>' for note in plan.notes)
    scope = (
        '<label class="checkline"><input type="checkbox" name="approveScope" required>'
        "I have reviewed the changes to shared package resources.</label>"
        if plan.shared_scope and not plan.conflicts
        else ""
    )
    summary = (
        f"{len(plan.conflicts)} items need attention"
        if plan.conflicts
        else f"{existing} paths already in this package"
    )
    stamp = "" if plan.conflicts else hidden("stamp", plan.stamp())
    return (
        f"{stamp}<p>{len(files)} associated files · {summary}</p>"
        f'<div class="import-definitions"><b>Definitions in config.yml</b>{definitions}</div>'
        f'<details class="import-files"{" open" if plan.conflicts else ""}><summary>Associated files ({len(files)})</summary>'
        f"<div>{''.join(files) or '<p class=small>No additional files.</p>'}</div></details>{notes}{scope}"
    )


def read_fields(handler):
    if handler.command != "POST":
        return {}
    if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
        raise ValueError("denied")
    sizes = handler.headers.get_all("Content-Length", [])
    if (
        "Transfer-Encoding" in handler.headers
        or len(sizes) != 1
        or not sizes[0].isdecimal()
        or not 0 < int(sizes[0]) <= 65536
        or handler.headers.get_content_type() != "application/x-www-form-urlencoded"
    ):
        raise ValueError("invalid_request")
    fields = parse_qs(
        handler.rfile.read(int(sizes[0])).decode(), keep_blank_values=True, strict_parsing=True
    )
    if set(fields) - {
        "source",
        "selectionSource",
        "action",
        "revision",
        "entry",
        "runtime",
        "approveScope",
        "stamp",
    } or any(len(values) != 1 for key, values in fields.items() if key != "entry"):
        raise ValueError("invalid_request")
    return fields


def handle_import(handler):
    server = handler.server
    area = handler.path.rsplit("/", 1)[1]
    title = "Import a knowledge graph" if area == "graphs" else "Import models and brokers"
    fields = read_fields(handler)

    def value(name):
        return fields.get(name, [""])[0]

    with server.settings_lock:
        if server.folder_warning:
            return page(handler, status=409)
        root, identity = server.data, server.identity
        instance_models = server.grants.visible_models()

    step, code = 1, 200
    source_path, action = value("source"), value("action")
    selection_source = value("selectionSource")
    selected = sorted(set(fields.get("entry", [])))
    include_runtime = value("runtime") == "on"
    labels, body, notice, revision, kind = [], "", "", "", ""
    can_continue = True
    try:
        config = local_path(root, "config.yml")
        revision = config_revision(config, config.read_bytes())
        if handler.command == "POST" and value("revision") != revision:
            raise ConfigError("config_changed")
        if action in {"zip", "folder"}:
            picked = pick_folder(archive=action == "zip")
            source_path = picked or source_path
            if picked:
                kind = action
        elif action in {"open", "select", "review", "apply"}:
            with open_source(source_path, root) as source:
                source_path = str(source.path)
                if action == "open" and selection_source != source_path:
                    selected, include_runtime = [], False
                options = choices(source.config, area)
                labels = [options[key].split(" · ", 1)[-1] for key in selected if key in options]
                step = 2
                body = select_definitions(source, area, options, selected, include_runtime)
                can_continue = bool(options)
                if action in {"review", "apply"} and selected:
                    step = 3
                    body = '<h2 class="import-section">Review before copying</h2>'
                    can_continue = False
                    plan = make_plan(
                        source,
                        root,
                        area,
                        selected,
                        include_runtime=include_runtime,
                        instance_models=instance_models,
                    )
                    body += review(plan)
                    if plan.conflicts:
                        raise FormError(
                            "Import blocked. Review the marked items or change your selection."
                        )
                    can_continue = True
                    if action == "apply":
                        with server.settings_lock:
                            if server.data != root or plan.stamp() != value("stamp"):
                                raise ConfigError("config_changed")
                            if plan.shared_scope and value("approveScope") != "on":
                                raise FormError(
                                    "Confirm the shared resource changes before importing."
                                )
                            models = plan.apply(identity)
                            if area != "graphs" or plan.shared_scope:
                                server.set_models(
                                    models, graphs_changed=area == "graphs" or plan.shared_scope
                                )
                            else:
                                server.grants.catalog_changed(graphs=True)
                            return redirect(handler, f"/{area}?imported")
                elif action in {"review", "apply"}:
                    raise FormError("Choose at least one of the listed definitions.")
        elif handler.command == "POST" and action != "source":
            raise FormError("Choose an import action.")
    except FormError as error:
        notice, code = str(error), 400
    except ConfigError as error:
        if str(error) == "config_changed":
            notice, code = (
                "The package or selected source has changed. Review the import again.",
                409,
            )
        elif str(error) == "folder_picker_unavailable":
            notice, code = "Enter the full path to the source in Package path.", 400
        else:
            notice, code = "Check the package configuration and its local settings.", 400
    except (
        ConfigResolverError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        RecursionError,
        yaml.YAMLError,
        YAMLError,
    ):
        notice, code = (
            "Cannot import this package. Check its manifest, selected definitions and referenced files.",
            400,
        )

    carry = hidden("revision", revision)
    selection = "".join(hidden("entry", key) for key in selected)
    if include_runtime:
        selection += hidden("runtime", "on")
    footer = f'<a class="ld-button" href="/{area}">Cancel</a>'
    if step == 1:
        if action == "source":
            selection_source = source_path
        if selection:
            carry += selection + hidden("selectionSource", selection_source)
        if source_path and not kind:
            kind = "zip" if source_path.lower().endswith(".zip") else "folder"
        body = choose_source(source_path, kind)
        browse_form = f'<form id="browse-source" method="post" hidden>{carry}{hidden("source", source_path)}</form>'
    else:
        browse_form = ""
        carry += hidden("source", source_path)
        if step == 3:
            carry += selection
        back_action = "source" if step == 2 else "select"
        footer += (
            f'<button class="ld-button" form="package-import" name="action" value="{back_action}" '
            "formnovalidate>Back</button>"
        )
    next_label = ("Select definitions", "Review import", f"Import into {root.name or str(root)}")[
        step - 1
    ]
    next_action = ("open", "review", "apply")[step - 1]
    footer += (
        f'<button class="kg-primary" form="package-import" name="action" value="{next_action}"'
        f"{'' if can_continue else ' disabled'}>{escape(next_label)}</button>"
    )
    with server.settings_lock:
        if server.data != root:
            return page(handler, "The active package changed. Start the import again.", 409)
        content = (
            lead(
                title,
                "Copy selected definitions into your open package. The source stays in its original folder.",
            )
            + path_bar(source_path, labels, root)
            + steps_bar(step)
            + browse_form
            + f'<form class="package-import" id="package-import" method="post">{carry}{body}{notice_html(notice, code)}</form>'
        )
        label, back = AREAS[area]
        folder = " / ".join(part for part in (root.parent.name, root.name) if part) or root.anchor
        return send_html(
            handler,
            layout(
                content,
                server=server,
                area=area,
                title=title,
                crumbs=((label, back),),
                footer=workspace_footer(f"Destination · {folder}", footer),
            ),
            code,
        )
