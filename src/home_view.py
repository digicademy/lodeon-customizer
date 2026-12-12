"""Home for the single package selected in the desktop app."""

from html import escape

from .configuration import ConfigError, config_revision, read_manifest
from .form_fields import workspace_field
from .workspace_ui import AREAS, area_icon, help_button, lead, workspace_dialog, workspace_footer


TILES = {
    "models": ("model", "Configure personal models and adjust instance settings."),
    "brokers": ("broker", "Assign models to Assistant tasks."),
    "graphs": ("knowledge graph", "Configure endpoints, graph profiles and Assistant guidance."),
}


def package_tile(area, count, *, override_count=0, description=None):
    noun, default_description = TILES[area]
    if description is None and area == "models" and override_count:
        description = f"Personal models · {override_count} instance override{'s' if override_count != 1 else ''}"
    return (
        f'<a class="home-tile ui-tile" href="{AREAS[area][1]}">'
        f'<span class="tile-top">{area_icon(area)}<span class="tile-arrow" aria-hidden="true">→</span></span>'
        f'<span class="tile-heading"><strong>{count}</strong> {noun}{"s" if count != 1 else ""}</span>'
        f'<span class="tile-description">{escape(description or default_description)}</span></a>'
    )


def folder_dialog(current, available):
    form = (
        f'<form id="select-package-folder" method="post" action="/folder">'
        f'<input type="hidden" name="current" value="{current}">'
        "<p>Choose a local LODEON package. Select an empty folder to start a new one.</p>"
        '<div class="fieldline"><label for="package-folder-path">Package folder</label>'
        '<input id="package-folder-path" name="folder" type="text" autocomplete="off" '
        f'value="{current if available else ""}" required></div></form>'
    )
    actions = (
        '<button class="ld-button" type="submit" form="select-package-folder" name="method" '
        'value="browse" formnovalidate>Browse…</button>'
        '<button class="kg-primary" type="submit" form="select-package-folder" name="method" '
        'value="load">Open folder</button>'
    )
    return workspace_dialog("choose-package-folder", "Choose a package folder", form, actions)


def home_view(server, contents, message="", *, status=200, submitted=None, details_saved=False):
    root = server.data
    current = escape(str(root), quote=True)
    available = not server.folder_warning
    package = None
    revision = ""
    if available:
        try:
            manifest = root / "lodeon.package.yml"
            package = read_manifest(manifest)
            revision = config_revision(manifest, manifest.read_bytes())
        except (OSError, ConfigError):
            message, status = "Check lodeon.package.yml and reload the configuration.", 400
    if submitted and submitted.get("revision") == revision:
        identity, version = submitted["packageId"], submitted["version"]
    else:
        identity, version = (package.package_id, package.version) if package else ("", "")
    introduction = lead(
        "LODEON Customizer",
        "Personalize models, knowledge graphs, and other settings of a LODEON instance. "
        "Choose a local package to edit its configuration.",
    )
    help_text = help_button(
        "Package folder",
        "Every edit and import goes into this folder. "
        "Choose folder opens another package. Reload configuration reads the same folder again.",
    )
    files = '<a href="/files" class="home-files-link">View package files →</a>' if available else ""
    folder_label = " / ".join(part for part in (root.parent.name, root.name) if part) or root.anchor
    folder_display = (
        f'<b class="folder-value" title="{current}">{escape(folder_label)}</b>'
        if available
        else '<b class="folder-value">Choose a local package</b>'
    )
    content = (
        introduction + '<section class="home-package" aria-labelledby="home-folder">'
        '<div class="home-folder-head ui-section-heading"><div class="titleline">'
        + area_icon("folder")
        + '<h2 id="home-folder">Package folder</h2>'
        + help_text
        + "</div>"
        + files
        + "</div>"
        '<div class="home-folder-row">'
        + folder_display
        + '<div class="tools"><button type="button" class="ld-button" '
        'data-dialog-open="choose-package-folder">Choose folder…</button>'
    )
    if available:
        content += (
            f'<form method="post" action="/folder"><input type="hidden" name="current" value="{current}">'
            f'<input type="hidden" name="folder" value="{current}">'
            '<button class="ld-button" type="submit" name="method" value="load">Reload configuration</button></form>'
        )
    content += "</div></div>"
    if package:
        marker = ' data-saved-draft="home"' if details_saved else ""
        content += (
            f'<form class="editor-grid home-package-fields" id="package-details" data-workspace-save data-tab-draft'
            f' data-draft-key="home" data-draft-fields="packageId version" data-draft-reload="/"{marker} method="post" action="/package">'
            f'<input type="hidden" name="revision" value="{revision}">'
            + workspace_field(
                "packageId",
                "Package ID",
                identity,
                "The stable identifier declared in lodeon.package.yml.",
                required=True,
            )
            + workspace_field(
                "version",
                "Package version",
                version,
                "The version written to the package manifest.",
                required=True,
            )
            + "</form>"
        )
    content += "</section>"
    if available:
        assistant = contents.get("assistant", {})
        tiles = (
            package_tile(
                "models",
                len(assistant.get("modelProfiles", {})),
                override_count=len(server.models.instance_settings),
            )
            + package_tile("brokers", len(assistant.get("modelBrokers", {})))
            + package_tile("graphs", len(contents.get("knowledgeGraph", {}).get("profiles", {})))
        )
        content += (
            '<section class="home-areas" aria-labelledby="home-configure"><h2 id="home-configure">'
            'Configure this package</h2><div class="home-tiles">' + tiles + "</div></section>"
        )
    content += folder_dialog(current, available)
    action = (
        '<button class="kg-primary" type="submit" form="package-details">Save package details</button>'
        if package
        else ""
    )
    note = (
        message
        or server.folder_warning
        or ("Writes lodeon.package.yml" if available else "Choose a package folder.")
    )
    return content, workspace_footer(note, action), status
