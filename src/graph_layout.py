"""Shared navigation and page frame for the graph authoring workspace."""

from html import escape
from urllib.parse import quote

from .workspace_ui import workspace_frame


def graph_layout(key, label, content, active="overview", *, server):
    graph = quote(key, safe="")
    design = f"/graphs/design/{graph}"
    resources = f"/graphs/resources/{graph}"
    config = f"/graphs/edit/{graph}"
    details = f"/graphs/details/{graph}"

    def menu(items, numbered=False):
        links = []
        for position, (view, title, href, icon) in enumerate(items, 1):
            current = ' aria-current="page"' if view == active else ""
            mark = (f'<span class="kg-number">{position}</span>' if numbered else
                    f'<span data-kg-icon="{icon}" aria-hidden="true"></span>' if icon else "")
            links.append(f'<a href="{href}" data-kg-view="{view}"{current}>{mark}{title}</a>')
        return "".join(links)

    steps = menu([
        ("overview", "Open the profile", design + "#overview", ""),
        ("start", "Question and path", design + "#start", ""),
        ("model", "Try a model", design + "#model", ""),
        ("review", "Review package", design + "#review", ""),
    ], numbered=True)
    entire = menu([
        ("access", "Connection &amp; sources", config + "#sources", "link"),
        ("vocabulary", "Classes &amp; terms", details + "#classes", "grid"),
        ("edit", "Properties &amp; paths", design + "#paths", "route"),
        ("search", "Search fields", details + "#search", "search"),
        ("rules", "Prompts &amp; rules", resources + "?kind=rules", "book"),
    ])
    authoring = menu([
        ("questions", "Questions people ask", design + "#questions", "book"),
        ("connections", "Explore connections", design + "#connections", "route"),
        ("rules", "Follow-up behavior", resources + "?kind=rules", "bulb"),
        ("instructions", "Instructions", resources + "?kind=prompts", "file"),
        ("model", "Try a model", design + "#model", "check"),
        ("review", "Review changes", design + "#review", "grid"),
    ])
    config_links = menu([
        ("access", "Connection &amp; access", config, ""),
        ("vocabulary", "Vocabulary &amp; search", details, ""),
        ("visual", "Visual tools", design + "#visual", ""),
        ("files", "Registered files", design + "#files", ""),
    ])
    guided = active in {"overview", "start", "edit", "search"}
    def group(name, items, secondary, links, hint=""):
        shown = "" if (name == "guided") == guided else " hidden"
        return (f'<div data-kg-menu="{name}"{shown}><p class="kg-menu-caption">'
                f'{"Guided setup" if name == "guided" else "Authoring"}</p>{items}'
                f'<hr><h3>{secondary}</h3><div class="kg-secondary">{links}</div>{hint}</div>')
    nav = (group("guided", steps, "Entire profile", entire, "<p>You can edit any section from the start.</p>") +
           group("authoring", authoring, "Entire configuration", config_links))
    section = f'<nav aria-label="Graph profile"><h3>Graph profile</h3>{nav}</nav>'
    symbol = '<span hidden id="kg-file-symbol"><span data-kg-icon="file"></span></span>'
    return workspace_frame(symbol + content, server=server, area=None, title=label,
                           crumbs=(("Knowledge Graphs", "/graphs"),), graph_nav=section)
