"""Interactive examples of the desktop components, using the open package's destinations."""

from html import escape
from urllib.parse import quote

import yaml

from .configuration import ConfigError, package_settings
from .desktop import layout, notice_html, script_bundle, send_html, template
from .home_view import package_tile
from .import_source import local_path
from .workspace_ui import CLOSE_ICON, help_button, lead, workspace_dialog, workspace_footer


ACCENTS = (("Coral", "E25A5A", "coral"), ("Amber Gold", "D4A246", "amber-gold"))
DAY = (("Ink", "000000", "ink"), *ACCENTS, ("Cloud", "FAFAFA", "cloud"), ("Stone", "767676", "stone"))
NIGHT = (("Night Ink", "000000", "ink"), *ACCENTS, ("Slate", "1F2328", "slate"), ("Graphite", "2E3238", "graphite"))


def swatches(palette):
    return "".join(
        f'<li><span class="lib-swatch" style="--swatch:var(--lodeon-{token})" aria-hidden="true"></span>'
        f'<span>{name}<code>#{color}</code></span></li>'
        for name, color, token in palette
    )


def library_page(handler):
    server = handler.server
    with server.settings_lock:
        problem = ""
        try:
            config = {} if server.folder_warning else package_settings(local_path(server.data, "config.yml"))
            graphs = config.get("knowledgeGraph", {}).get("profiles", {})
            models = config.get("assistant", {}).get("modelProfiles", {})
        except (AttributeError, OSError, ValueError, ConfigError, yaml.YAMLError):
            graphs, models = {}, {}
            problem = "Reload the package on Home to see its models and knowledge graphs."
        first_graph = quote(next(iter(graphs), ""), safe="")
        connected = server.grants.connected()
        instance = server.models.instance or ""

    def graph_link(title, route):
        return f'<a class="ld-button" href="{route}">{title}</a>' if first_graph else title

    graph_editor = f"/graphs/design/{first_graph}"
    resources = f"/graphs/resources/{first_graph}"
    examples = template("gui-library.html").substitute(
        day_swatches=swatches(DAY), night_swatches=swatches(NIGHT),
        feature_help=help_button("Feature title", "A feature groups related scenarios. Save this title to change the heading in the example list."),
        remove_icon=CLOSE_ICON,
        connection_label="Connected" if connected else "Disconnected",
        connection_state="ready" if connected else "offline", instance=escape(instance, quote=True),
        models_tile=notice_html(problem, 400) if problem else package_tile("models", len(models)),
        graphs_tile="" if problem else package_tile("graphs", len(graphs), description="Configure graph connections and Assistant guidance."),
        query_builder=graph_link("Query Builder", f"/graphs/query-builder/{first_graph}"),
        prompts=graph_link("Prompts", f"/graphs/prompts/{first_graph}"),
        questions=graph_link("Questions", graph_editor + "#questions"),
        scenarios=graph_link("Scenarios", resources + "?kind=rules"),
    )
    dialog = workspace_dialog(
        "library-scenario", "Edit scenario",
        '<div class="fieldline"><div class="fl"><label for="lib-scenario-input">Scenario title</label></div>'
        '<input id="lib-scenario-input" required></div>',
        '<button class="ld-button" type="button" data-dialog-close>Cancel</button>'
        '<button class="ld-button primary" type="button" data-library="save-scenario">Save title</button>',
    )
    script, digest = script_bundle("gui-library.js")
    content = lead("GUI library", "The colours and controls used throughout the Customizer. Switch between day and night in the header to compare them.")
    page = layout(content + examples + dialog + f"<script>{script}</script>", server=server,
                  area="gui-library", title="GUI library",
                  footer=workspace_footer("Changes to these examples last until you leave the GUI library."))
    return send_html(handler, page, script_hash=digest)
