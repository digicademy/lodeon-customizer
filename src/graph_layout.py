"""The graph sections share the desktop workspace, breadcrumb and navigation."""

from html import escape
from urllib.parse import quote

from .workspace_ui import workspace_frame


def graph_layout(key, label, content, active, *, server, footer="", shared=False):
    graph = quote(key, safe="")
    sections = (
        ("connection", "Connection", f"/graphs/edit/{graph}"),
        ("ontologies", "Ontologies", f"/graphs/ontologies/{graph}"),
        ("query-builder", "Query Builder", f"/graphs/query-builder/{graph}"),
        ("prompts", "Prompts", f"/graphs/prompts/{graph}"),
        ("questions", "Questions", f"/graphs/questions/{graph}"),
        ("scenarios", "Scenarios", f"/graphs/scenarios/{graph}"),
        ("search", "Search", f"/graphs/search/{graph}"),
        ("explorer", "Graph Explorer", f"/graphs/explorer/{graph}"),
        ("tools", "External Tools", f"/graphs/tools/{graph}"),
    )
    if shared:
        sections = (
            ("connection", "Connection", f"/instance-graphs/edit/{graph}"),
            ("tools", "External Tools", f"/instance-graphs/tools/{graph}"),
        )
    links, options = [], []
    for view, name, address in sections:
        selected = view == active
        href = escape(address, quote=True)
        current = ' aria-current="page"' if selected else ""
        links.append(f'<a href="{href}" data-kg-view="{view}"{current}>{name}</a>')
        options.append(f'<option value="{href}"{" selected" if selected else ""}>{name}</option>')
    nav = (
        f'<div class="graph-nav"><h3>{escape(label)}</h3><nav aria-label="Graph settings">{"".join(links)}</nav>'
        f'<label class="small-nav">Graph settings<select data-graph-nav>{"".join(options)}</select></label></div>'
    )
    symbol = '<span hidden id="kg-file-symbol"><span data-kg-icon="file"></span></span>'
    title = next(name for view, name, _ in sections if view == active)
    return workspace_frame(
        symbol + content,
        server=server,
        area=None,
        title=label,
        section_title=title,
        crumbs=(("Knowledge Graphs", "/graphs"),),
        graph_nav=nav,
        footer=footer,
    )
