"""Write a standalone reading copy from visible document nodes and saved results."""

import json
from html import escape
from html.parser import HTMLParser
from urllib.parse import quote, urlsplit


_STYLE = b"""html{color-scheme:light}*{box-sizing:border-box}body{margin:0;color:#242424;background:white;font:1rem/1.65 system-ui,sans-serif}
main{max-width:56rem;margin:auto;padding:2rem clamp(1rem,5vw,3rem)}h1,h2,h3{line-height:1.2}h1{font-size:clamp(2rem,6vw,3.2rem)}
figure,blockquote{margin:1.25rem 0}figcaption,dt{font-weight:600}blockquote{padding-left:1rem;border-left:3px solid #ee5553}
img,video,audio{max-width:100%;height:auto}pre,.scroll{overflow:auto}table{border-collapse:collapse}th,td{border:1px solid #aaa;padding:.3rem .6rem;text-align:start}a{overflow-wrap:anywhere}
dd{margin:0 0 .4rem}section,li,td{overflow-wrap:anywhere}.note{font-size:.9em;color:#525252}"""

_BLOCK = {
    "doc": "article",
    "paragraph": "p",
    "blockquote": "blockquote",
    "bulletList": "ul",
    "orderedList": "ol",
    "listItem": "li",
    "table": "table",
    "tableRow": "tr",
    "tableHeader": "th",
    "tableCell": "td",
    "codeBlock": "pre",
}
_MARK = {"bold": "strong", "italic": "em", "underline": "u", "strike": "s", "code": "code"}
_NAMES = {
    "sparqlNode": "SPARQL query",
    "sparnaturalNode": "Visual query",
    "graphExplorerNode": "Graph Explorer",
    "leafletNode": "Map",
    "visualizationNode": "Chart",
    "rawgraphsNode": "RAWGraphs chart",
    "iiifNode": "IIIF viewer",
    "verovioNode": "Score",
    "embedNode": "Embedded content",
    "storyMetadataNode": "Story information",
}


def _text(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return escape(str(value)) if isinstance(value, (str, int, float)) else ""


def _url(value):
    if (
        not isinstance(value, str)
        or not value
        or any(ch.isspace() or ord(ch) < 32 for ch in value)
        or "\\" in value
    ):
        return ""
    if value.startswith("#"):
        return escape(value, quote=True)
    try:
        parsed = urlsplit(value)
        hostname = parsed.hostname
    except ValueError:
        return ""
    if (
        parsed.scheme in {"http", "https"}
        and hostname
        and parsed.username is None
        and parsed.password is None
    ):
        return escape(value, quote=True)
    if parsed.scheme == "mailto" and parsed.path and not parsed.netloc:
        return escape(value, quote=True)
    return ""


def _link(value, label):
    url = _url(value)
    return f'<a href="{url}" rel="noreferrer">{label}</a>' if url else label


def _table(headers, rows):
    head = "".join(f'<th scope="col">{cell}</th>' for cell in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return (
        f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'
        if head
        else ""
    )


def _query_result(result):
    if result.get("status") != "success":
        return ""
    if isinstance(result.get("boolean"), bool):
        return "<p>" + _text(result["boolean"]) + "</p>"
    columns = result.get("variables", [])

    def cell(binding):
        if not isinstance(binding, dict):
            return ""
        value = binding.get("value")
        return _link(value, _text(value)) if binding.get("type") == "uri" else _text(value)

    return _table(
        map(_text, columns),
        ([cell(row.get(key)) for key in columns] for row in result.get("rows", [])),
    )


def _list(items):
    return "<ul>" + "".join("<li>" + value + "</li>" for value in items) + "</ul>" if items else ""


def _saved_view(kind, attrs):
    view = attrs.get("viewConfig") or {}
    if kind == "graphExplorerNode":
        graph = attrs.get("graphData") or view.get("graphData") or {}
        labels = {n["id"]: n.get("label") or n["id"] for n in graph.get("nodes", [])}
        if graph.get("edges"):
            return _table(
                ["From", "Relationship", "To"],
                (
                    [
                        _text(labels.get(e["source"], e["source"])),
                        _text(e.get("label") or e.get("predicate")),
                        _text(labels.get(e["target"], e["target"])),
                    ]
                    for e in graph["edges"]
                ),
            )
        return _list(
            [_text(name) for name in labels.values()]
            or [_link(iri, _text(iri)) for iri in attrs.get("iris", [])]
        )
    if kind == "visualizationNode":
        data = attrs.get("data") or {}
        columns = [column["name"] for column in data.get("columns", [])]
        if columns:
            return _table(
                map(_text, columns),
                ([_text(row.get(key)) for key in columns] for row in data.get("rows", [])),
            )
    if kind == "leafletNode":
        features = (view.get("featureCollection") or {}).get("features") or []
        if features:
            return _table(
                ["Place", "Geometry", "Coordinates"],
                (
                    [
                        _text((feature.get("properties") or {}).get("label") or feature.get("id")),
                        _text((feature.get("geometry") or {}).get("type")),
                        _text(
                            json.dumps(
                                (feature.get("geometry") or {}).get("coordinates", []),
                                ensure_ascii=False,
                            )
                        ),
                    ]
                    for feature in features
                ),
            )
    if kind in {"embedNode", "iiifNode"}:
        rows = view.get("items") or [attrs]
        return _list(
            [
                _link(row["url"], _text(row.get("label") or row["url"]))
                for row in rows
                if _url(row.get("url"))
            ]
        )
    if kind == "verovioNode":
        return _list(
            [
                _link(
                    item.get("resource"),
                    _text(item.get("label") or item.get("resourceLabel") or "Score"),
                )
                for item in attrs.get("items") or view.get("items", [])
            ]
        )
    if kind == "rawgraphsNode":
        summary = attrs.get("summary") or {}
        if summary:
            return _table(
                ["Chart", "Rows", "Columns"],
                [[_text(summary.get(key)) for key in ("chartName", "rowCount", "columnCount")]],
            )
    return ""


class _MetadataRows(HTMLParser):
    """Keep only the label and text of metadata rows the Editor rendered for publication."""

    def __init__(self, markdown):
        super().__init__()
        self.sections = []
        self.rows = None
        self.cell = ""
        self.feed(markdown)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "section" and "lodeon-story-metadata" in (dict(attrs).get("class") or "").split():
            self.rows = []
        if self.rows is not None and tag in {"dt", "dd"}:
            self.rows.append([tag, ""])
            self.cell = tag

    def handle_data(self, data):
        if self.cell:
            self.rows[-1][1] += data

    def handle_endtag(self, tag):
        if self.rows is not None and tag == "section":
            self.sections.append(
                "<dl>"
                + "".join(f"<{key}>{_text(value)}</{key}>" for key, value in self.rows)
                + "</dl>"
            )
            self.rows = None
            self.cell = ""
        if tag == self.cell:
            self.cell = ""


class _ReadingCopy:
    def __init__(self, project, files):
        self.assets = {a["assetId"]: a for a in project["assets"]}
        self.files = files
        self.site = {}
        self.metadata = iter(_MetadataRows(files["story.md"].decode("utf-8")).sections)

    def media(self, attrs):
        items = attrs.get("items") or []
        if attrs.get("viewMode") != "gallery":
            index = attrs.get("selectedItem", 0)
            items = items[index : index + 1] if isinstance(index, int) and index >= 0 else []
        figures = []
        for item in items:
            asset = self.assets.get(item.get("assetId")) if item.get("source") == "local" else None
            meta = asset or item.get("metadata") or {}
            label = _text(
                meta.get("alt")
                or meta.get("title")
                or attrs.get("title")
                or meta.get("originalName")
                or "Image"
            )
            if asset:
                body = self.asset(asset, label)
            elif item.get("source") == "remote":
                body = _link(item.get("url"), label)
            else:
                continue
            rights = meta.get("rights") or {}
            credit = [
                meta.get("caption") or meta.get("description"),
                meta.get("creator") or meta.get("credit") or rights.get("attributionName"),
                meta.get("license") or rights.get("license") or rights.get("usageTerms"),
                meta.get("source"),
            ]
            caption = " · ".join(_text(part) for part in credit if part)
            figures.append(
                "<figure>"
                + body
                + (f"<figcaption>{caption}</figcaption>" if caption else "")
                + "</figure>"
            )
        return "".join(figures)

    def asset(self, asset, label):
        path = asset["path"]
        self.site["site/" + path] = self.files[path]
        src = quote(path)
        if asset["kind"] == "image":
            return f'<img src="{src}" alt="{label}" loading="lazy">'
        tag = asset["kind"]
        return f'<{tag} src="{src}" controls preload="metadata">{label}</{tag}>'

    def render(self, node):
        kind = node["type"]
        attrs = node.get("attrs") or {}
        if attrs.get("excludeFromRender") is True:
            return ""
        if kind == "text":
            value = _text(node["text"])
            for mark in node.get("marks", []):
                tag = _MARK.get(mark["type"])
                if tag:
                    value = f"<{tag}>{value}</{tag}>"
                elif mark["type"] == "link":
                    value = _link((mark.get("attrs") or {}).get("href"), value)
            return value
        if kind == "mediaAssetNode":
            return self.media(attrs)
        if kind == "image":
            src = attrs.get("src")
            label = _text(attrs.get("alt") or attrs.get("title") or "Image")
            for asset in self.assets.values():
                if src == asset["path"]:
                    return self.asset(asset, label)
            return _link(src, label)
        if kind in {"hardBreak", "horizontalRule"}:
            return "<br>" if kind == "hardBreak" else "<hr>"
        content = "".join(self.render(child) for child in node.get("content", []))
        if kind in _BLOCK:
            tag = _BLOCK[kind]
            start = attrs.get("start")
            extra = f' start="{start}"' if tag == "ol" and type(start) is int else ""
            return f"<{tag}{extra}>{content}</{tag}>"
        if kind == "heading":
            level = attrs.get("level", 2)
            level = level if type(level) is int and 1 <= level <= 6 else 2
            return f"<h{level}>{content}</h{level}>"
        if kind == "semanticContainer":
            summary = _text(attrs.get("summary") or attrs.get("title"))
            if attrs.get("semanticContainer") == "details":
                opened = " open" if attrs.get("open") else ""
                return f"<details{opened}><summary>{summary}</summary>{content}</details>"
            return "<section>" + (f"<h2>{summary}</h2>" if summary else "") + content + "</section>"
        if kind in _NAMES or kind.endswith("Node"):
            title = _text(attrs.get("title") or _NAMES.get(kind) or "Story component")
            if kind == "storyMetadataNode":
                body = next(self.metadata, "")
            else:
                body = _saved_view(kind, attrs) or _query_result(attrs.get("result") or {})
            note = (
                "Interactive controls are available in LODEON."
                if body
                else "This component has no saved reading view. Open the editable story in LODEON to use it."
            )
            if kind in {"sparqlNode", "sparnaturalNode"} and attrs.get("source"):
                body += (
                    "<details><summary>SPARQL query</summary><pre>"
                    + _text(attrs["source"])
                    + "</pre></details>"
                )
            caption = _text(attrs.get("caption"))
            return f'<figure><figcaption>{title}</figcaption>{body}{("<p>" + caption + "</p>") if caption else ""}<p class="note">{note}</p></figure>'
        return content


def portable_site(project, files):
    """Return one relative HTML page and only the local resources used on that page."""
    reader = _ReadingCopy(project, files)
    body = reader.render(project["document"])
    title = _text(project.get("title") or "Untitled story")
    language = _text((project.get("metadata") or {}).get("language") or "en")
    policy = "default-src 'none'; img-src 'self'; media-src 'self'; style-src 'self'; base-uri 'none'; form-action 'none'"
    page = (
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}"><meta name="referrer" content="no-referrer">'
        f'<title>{title}</title><link rel="stylesheet" href="style.css"></head><body><main>{body}</main></body></html>\n'
    )
    return {**reader.site, "site/index.html": page.encode(), "site/style.css": _STYLE}
