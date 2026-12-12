"""Shared controls and page frame for the desktop package workspace."""

import json
from functools import cache
from html import escape
from pathlib import Path
from string import Template

from .configuration import ConfigError, read_manifest, resource_paths

AREAS = {
    "home": ("Home", "/"),
    "models": ("Models", "/models"),
    "brokers": ("Brokers", "/brokers"),
    "graphs": ("Knowledge Graphs", "/graphs"),
    "stories": ("Stories", "/stories"),
    "files": ("Files", "/files"),
}
_PATHS = {
    "home": "M2.5 10.5 12 3l9.5 7.5 M5 9v11h5v-6h4v6h5V9",
    "folder": "M3 7V5h6l2 2h10v13H3z",
    "models": "M4 5h16v12H4z M9 20h6 M12 17v3",
    "brokers": "M12 2v2 M12 9v2.5 M12 17v5 M5 4h12l3 2.5L17 9H5z M7 11.5h12V17H7l-3-2.75z",
    "graphs": "M4.5 7l12-3 M4.5 7l5 10 M16.5 4l-7 13 M9.5 17l10 2",
    "stories": "M3 4.5q5-1.6 9 1q4-2.6 9-1v14q-5-1.6-9 1q-4-2.6-9-1z M12 5.5v14",
    "git-sync": "M4 8h15l-4-4 M20 16H5l4 4",
    "files": "M5 3h9l5 5v13H5z M14 3v6h5",
}
CLOSE_ICON = (
    '<svg class="ui-close-mark" width="12" height="12" viewBox="0 0 16 16" fill="none" '
    'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true">'
    '<path d="m3 3 10 10m0-10L3 13"/></svg>'
)


@cache
def template(name):
    return Template(Path(__file__).with_name(name).read_text(encoding="utf-8"))


@cache
def build_information():
    info_path = Path(__file__).with_name("build-info.json")
    if info_path.is_file():
        return json.loads(info_path.read_text(encoding="utf-8"))
    _, package = resource_paths()
    return {
        "App version": read_manifest(package / "lodeon.package.yml").version,
        "Build": "Development checkout",
    }


def package_label(server):
    if server.folder_warning:
        return "No package selected"
    try:
        return read_manifest(server.data / "lodeon.package.yml").package_id
    except (ConfigError, OSError):
        return server.data.name


def area_icon(area):
    vertices = ""
    if area == "graphs":
        vertices = (
            '<g fill="currentColor" stroke="none"><circle cx="4.5" cy="7" r="2.9"/>'
            '<circle cx="16.5" cy="4" r="2.9"/><circle cx="9.5" cy="17" r="3.2"/>'
            '<circle cx="19.5" cy="19" r="2.9"/></g>'
        )
    return (
        f'<svg class="workspace-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.6" aria-hidden="true"><path d="{_PATHS[area]}"/>{vertices}</svg>'
    )


def lead(title, description):
    return f'<h1>{escape(title)}</h1><p class="kg-lead">{escape(description)}</p>'


def help_button(label, explanation):
    caption = escape(label, quote=True)
    return (
        f'<button class="info" type="button" aria-label="Help for {caption}" aria-haspopup="dialog" '
        f'data-help-label="{caption}" data-help-text="{escape(explanation, quote=True)}">i</button>'
    )


def workspace_footer(message, actions=""):
    return f'<footer class="kg-footer"><small id="footnote" role="status">{escape(message)}</small>{actions}</footer>'


def workspace_dialog(dialog_id, title, body, actions="", *, heading_action=None):
    key = escape(dialog_id, quote=True)
    footer = f'<div class="dialog-footer">{actions}</div>' if actions else ""
    close = (
        heading_action
        if heading_action is not None
        else (
            f'<button type="button" class="ld-icon-button ui-close-control" aria-label="Close dialog" title="Close dialog" data-dialog-close>{CLOSE_ICON}</button>'
        )
    )
    return (
        f'<dialog class="workspace-dialog" id="{key}" aria-labelledby="{key}-title">'
        f'<div class="dialog-content"><div class="heading"><h2 id="{key}-title">{escape(title)}</h2>'
        f"{close}"
        f"</div>{body}{footer}</div></dialog>"
    )


def workspace_frame(
    content, *, server, area, title, footer="", crumbs=(), graph_nav="", section_title=""
):
    build = build_information()
    navigation = []
    for key, (label, path) in AREAS.items():
        selected = ' aria-current="page"' if key == area else ""
        navigation.append(f'<a href="{path}"{selected}>{area_icon(key)}{label}</a>')
    trail = [(package_label(server), "/"), *crumbs]
    links = "".join(
        f'<a href="{escape(path, quote=True)}">{escape(label)}</a><span aria-hidden="true">›</span>'
        for label, path in trail
    )
    revision = build.get("Customizer revision")
    if revision and revision != "Source snapshot":
        revision_html = f'<span title="{escape(revision, quote=True)}">Revision <code>{escape(revision[:8])}</code></span>'
    else:
        revision_html = f"<span>{escape(revision or 'Development checkout')}</span>"
    version = escape(build["App version"]) if build.get("App version") else ""
    rail = (
        f'<aside class="kg-rail"><h2>Package workspace</h2><nav aria-label="Package">{"".join(navigation)}</nav>'
        f'{graph_nav}<div class="rail-build"><strong>Customizer {version}</strong>{revision_html}</div></aside>'
    )
    if not graph_nav:
        content = f'<section class="kg-page">{content}</section>'
    section = (
        f'<span aria-hidden="true">›</span><span data-graph-section>{escape(section_title)}</span>'
        if section_title
        else ""
    )
    return (
        f'<div class="kg-shell"><div class="kg-crumb">{links}<strong>{escape(title)}</strong>{section}</div>'
        f'<div class="kg-body">{rail}<div class="kg-work">{content}{footer}</div></div></div>'
    )
