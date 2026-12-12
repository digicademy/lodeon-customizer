"""Graph cards, connection settings and confirmations for the open package."""

from html import escape
from urllib.parse import quote

from .configuration import config_revision
from .form_fields import workspace_field
from .graph_form import connection_values
from .overview_ui import overview_group, overview_tile
from .workspace_ui import help_button, lead, template, workspace_dialog, workspace_footer


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'


def graph_card(key, profile, *, shared=False):
    address = profile.get("sparql", {}).get("endpoint")
    if address:
        method = profile["sparql"].get("method")
        facts = (
            f'<span class="overview-meta">SPARQL endpoint{(" · " + escape(method)) if method else ""}</span>'
            f'<span class="graph-endpoint">{escape(address)}</span>'
        )
    else:
        facts = (
            '<span class="overview-meta">'
            + ("Shared by the instance" if shared else "No package endpoint configured")
            + "</span>"
        )
    prefix = "/instance-graphs/edit" if shared else "/graphs/edit"
    action = "Open instance graph" if shared else "Open profile"
    return overview_tile(
        "graphs",
        f"{prefix}/{quote(key, safe='')}",
        profile.get("label") or key,
        facts,
        profile.get("description"),
        action,
    )


def graph_overview(server, contents, *, message="", submitted=None, error=""):
    graphs = contents.get("knowledgeGraph", {}).get("profiles", {})
    personal = [graph_card(key, profile) for key, profile in graphs.items()]
    roster = server.grants.visible_graphs()
    shared = [
        graph_card(key, item, shared=True)
        for key, item in sorted(
            (roster or {}).items(), key=lambda pair: pair[1]["label"].casefold()
        )
    ]
    actions = (
        '<a class="ld-button" href="/import/graphs">Import graph…</a>'
        '<button class="kg-primary" type="button" data-dialog-open="add-graph">Add graph</button>'
    )
    empty = (
        "Connect a workbench that permits graph customization to see its shared graphs."
        if roster is None
        else "Your instance has shared no graphs with this user."
    )
    config = server.data / "config.yml"
    revision = config_revision(config, config.read_bytes())
    values = submitted or {}
    reopen = " data-reopen" if error else ""
    error_html = f'<p class="feedback error" role="alert">{escape(error)}</p>' if error else ""
    add_form = (
        f'<form id="new-graph" method="post" action="/graphs/add"{reopen}>'
        '<p class="block">An endpoint is enough to start. You can describe the graph later.</p>'
        + error_html
        + hidden("revision", revision)
        + workspace_field(
            "label",
            "Graph name",
            values.get("label", ""),
            "Shown in the knowledge graph selector.",
            required=True,
        )
        + workspace_field(
            "endpoint",
            "SPARQL endpoint",
            values.get("endpoint", ""),
            "The service URL for this graph.",
            required=True,
            kind="url",
        )
        + "</form>"
    )
    add_dialog = workspace_dialog(
        "add-graph",
        "Add a knowledge graph",
        add_form,
        '<button class="ld-button" type="button" data-dialog-close>Cancel</button>'
        '<button class="ld-button primary" type="submit" form="new-graph">Add graph</button>',
    )
    body = (
        lead(
            "Knowledge Graphs",
            "Edit a graph profile in this package or customize a graph shared by your instance.",
        )
        + '<div class="graph-overview">'
        + overview_group(
            "In this package",
            personal,
            "This package has no knowledge graphs yet.",
            actions=actions,
        )
        + overview_group(
            "Shared by the connected instance",
            shared,
            empty,
            show_count=roster is not None,
            explanation="The instance shares the names and descriptions available to you. Import the owner's package to edit its prompts, ontologies or other files.",
        )
        + "</div>"
        + add_dialog
    )
    return body, workspace_footer(
        message or "Opening a graph keeps the current package as the destination."
    )


def connection_editor(
    key, profile, revision, *, package_default, instance="", submitted=None, message=""
):
    sparql = profile.get("sparql", {})
    values = (
        submitted if submitted is not None else connection_values(key, profile, package_default)
    )
    fields = (
        hidden("id", key)
        + hidden("revision", revision)
        + hidden("instance", instance)
        + workspace_field(
            "label",
            "Graph name",
            values["label"],
            "The name readers choose in the workbench.",
            required=True,
        )
        + workspace_field(
            "description",
            "Description",
            values["description"],
            "What does this graph contain, and who would use it?",
            multiline=True,
        )
    )
    method_options = "".join(
        f'<button type="button" class="ui-segment" data-method="{method}" aria-pressed="{str(method == values["method"]).lower()}">{method}</button>'
        for method in ("GET", "POST")
    )
    address = workspace_field(
        "endpoint",
        "SPARQL endpoint",
        values["endpoint"],
        "Use the full service address where this graph accepts SPARQL queries.",
        kind="url",
        required=bool(sparql.get("endpoint")),
    )
    if not sparql.get("endpoint"):
        address += (
            '<p class="small">Leave the address empty to inherit the endpoint when this package is installed. '
            "Enter an address to test the connection here.</p>"
        )
    form = template("graphs.html").substitute(
        graph_details=fields,
        endpoint=address,
        method=hidden("method", values["method"]),
        choices=method_options,
        method_help=help_button(
            "Request method",
            "GET sends the query in the URL. POST sends it in the request body. An empty selection inherits the installed graph’s method.",
        ),
        checked="checked" if values.get("default") else "",
    )
    if instance:
        actions = '<a class="ld-button" href="/graphs">Cancel</a>'
        status = "Instance graph · save to add its settings to this package."
    else:
        confirm = (
            f'<form id="remove-graph" method="post" action="/graphs/remove">{hidden("id", key)}{hidden("revision", revision)}'
            '<p class="block">Remove the graph definition and its graph-specific Editor settings. Its resource files stay in the folder.</p></form>'
        )
        form += workspace_dialog(
            "remove-definition",
            "Remove graph from this package?",
            confirm,
            '<button class="ld-button" type="button" data-dialog-close>Cancel</button>'
            '<button class="ld-button primary" type="submit" form="remove-graph">Remove definition</button>',
        )
        actions = '<button class="ld-button" type="button" data-dialog-open="remove-definition">Remove graph…</button>'
        status = f"Connection saved · {key}"
    actions += (
        '<button class="kg-primary" type="submit" form="graph-connection">Save connection</button>'
    )
    body = (
        lead(
            "Connection", "Choose the graph LODEON should query. You can save its address offline."
        )
        + form
    )
    return body, workspace_footer(message or status, actions)
