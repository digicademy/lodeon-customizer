"""Local-only source selection, review and confirmation for package imports."""

from html import escape
from urllib.parse import parse_qs

import yaml
from resolver.errors import ConfigResolverError
from ruamel.yaml.error import YAMLError

from .configuration import ConfigError, config_revision, package_settings, read_manifest, resource_paths
from .desktop import layout, notice_html, page, send_html
from .folders import pick_folder
from .form_fields import form_field
from .import_source import local_path, open_source, resource_name
from .model_form import FormError
from .package_import import REGISTRIES, choices, make_plan


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{escape(value, quote=True)}">'


def source_form():
    field = form_field("source", "Package folder or ZIP path", "Choose a source below or enter its absolute path.")
    return (f'{field}<footer><button class="ld-button" name="action" value="folder">Choose folder…</button>'
            '<button class="ld-button" name="action" value="zip">Choose ZIP…</button>'
            '<button class="ld-button" name="action" value="open">Open source</button></footer>')


def selection_form(source, area, options, selected, include_runtime):
    if not options:
        raise FormError(f"This source has no {('knowledge graphs' if area == 'graphs' else 'models or brokers')} to import.")
    fields = "".join(f'<label class="check"><input type="checkbox" name="entry" value="{escape(token)}"'
                     f'{" checked" if token in selected else ""}>{escape(label)}</label>' for token, label in options.items())
    scope = ""
    if area == "graphs":
        defaults = package_settings(resource_paths()[0])["assistant"]
        if any(source.contains(resource_name(source.config.get("assistant", {}).get(key, defaults[key]), (".yml", ".yaml"))) for key in REGISTRIES):
            scope = form_field("runtime", "Include source package-wide prompts and rules",
                "These registries also apply to other graphs in the destination. Leave clear to use its current defaults.",
                kind="checkbox", attrs="checked" if include_runtime else "")
    return (f'<fieldset><legend>Select configurations</legend>{fields}</fieldset>{scope}'
            '<footer><button class="ld-button" name="action" value="review">Review import</button></footer>')


def review_form(plan, selected, include_runtime):
    def listing(title, items, *, fold=False):
        items = list(items)
        if not items:
            return ""
        rows = "".join(f'<li class="model-title">{escape(item)}</li>' for item in items)
        if fold:
            return f'<details class="disclosure"><summary>{title} ({len(items)})</summary><ul>{rows}</ul></details>'
        return f'<section><h2>{title}</h2><ul>{rows}</ul></section>'

    fields = hidden("stamp", plan.stamp()) + "".join(hidden("entry", token) for token in selected)
    if include_runtime:
        fields += hidden("runtime", "on")
    names = {"modelProfiles": "Model", "modelBrokers": "Broker", "knowledgeGraph": "Knowledge graph",
             "sparql": "Visual query builder", "graphExplorer": "Graph Explorer settings"}
    definitions = []
    for path, entry in plan.entries.items():
        kind = names[path[0] if path[0] == "knowledgeGraph" else path[1]]
        label = entry.get("label")
        definitions.append(f"{kind} · {label} ({path[-1]})" if label else f"{kind} · {path[-1]}")
    content = listing("Definitions to add", definitions)
    for title, predicate in (("Files to add", lambda old, new: old is None),
                             ("Files to reuse", lambda old, new: old == new),
                             ("Registries to update", lambda old, new: old is not None and old != new)):
        content += listing(title, (name for name, change in sorted(plan.files.items()) if predicate(*change)), fold=True)
    content += listing("Dependencies and settings", plan.notes)
    if plan.shared_scope:
        content += form_field("approveScope", "Allow the listed changes to shared package resources",
                              "Other configurations using these files or registrations will see the changes too.", kind="checkbox", attrs="required")
    return (fields + '<div class="model-sections">' + content + '</div><footer><button class="ld-button" name="action" value="apply">Import into this package</button>'
            '<button class="ld-button" name="action" value="select" formnovalidate>Change selection</button></footer>')


def handle_import(handler):
    server = handler.server
    area = handler.path.rsplit("/", 1)[1]
    back = "/" + area
    title = "Import graph" if area == "graphs" else "Import model configuration"
    fields = {}
    if handler.command == "POST":
        if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
            raise ValueError("denied")
        sizes = handler.headers.get_all("Content-Length", [])
        if ("Transfer-Encoding" in handler.headers or len(sizes) != 1 or not sizes[0].isdecimal()
                or not 0 < int(sizes[0]) <= 65536 or handler.headers.get_content_type() != "application/x-www-form-urlencoded"):
            raise ValueError("invalid_request")
        fields = parse_qs(handler.rfile.read(int(sizes[0])).decode(), keep_blank_values=True, strict_parsing=True)
        if (set(fields) - {"source", "action", "revision", "entry", "runtime", "approveScope", "stamp"}
                or any(len(values) != 1 for key, values in fields.items() if key != "entry")):
            raise ValueError("invalid_request")

    def value(name):
        return fields.get(name, [""])[0]

    with server.settings_lock:
        if server.folder_warning:
            return page(handler, status=409)
        root, identity = server.data, server.identity

    body, notice, code = source_form(), "", 200
    source_label, revision, destination = "", "", str(root)
    try:
        config = local_path(root, "config.yml")
        revision = config_revision(config, config.read_bytes())
        manifest = read_manifest(local_path(root, "lodeon.package.yml"))
        destination = f"{manifest.package_id} · {root}"
        if handler.command == "POST":
            if value("revision") != revision:
                raise ConfigError("config_changed")
            action = value("action")
            if action not in {"open", "folder", "zip", "select", "review", "apply"}:
                raise FormError("Choose an import action.")
            source_path = pick_folder(archive=action == "zip") if action in {"folder", "zip"} else value("source")
            if source_path or action not in {"folder", "zip"}:
                with open_source(source_path, root) as source:
                    source_label = f"{source.manifest.package_id} · {source.path}"
                    keep = hidden("source", str(source.path))
                    selected = sorted(set(fields.get("entry", [])))
                    options = choices(source.config, area)
                    if not selected and len(options) == 1 and action in {"open", "folder", "zip"}:
                        selected = list(options)
                        action = "review"
                    include_runtime = value("runtime") == "on"
                    body = keep + selection_form(source, area, options, selected, include_runtime)
                    if action in {"review", "apply"}:
                        plan = make_plan(source, root, area, selected, include_runtime=include_runtime)
                        if action == "apply":
                            with server.settings_lock:
                                if server.data != root or plan.stamp() != value("stamp"):
                                    raise ConfigError("config_changed")
                                if plan.shared_scope and value("approveScope") != "on":
                                    raise FormError("Confirm the shared resource changes before importing.")
                                models = plan.apply(identity)
                                if area == "models" or plan.shared_scope:
                                    server.set_models(models)
                                return page(handler, f"Imported into {manifest.package_id}.", area=area)
                        body = keep + review_form(plan, selected, include_runtime)
    except FormError as error:
        notice, code = str(error), 400
    except ConfigError as error:
        stale = str(error) == "config_changed"
        notice = ("The package or selected source has changed. Review the import again." if stale else
                  "Check the package configuration and its local settings.")
        code = 409 if stale else 400
    except (ConfigResolverError, OSError, KeyError, TypeError, ValueError, AttributeError, RecursionError, yaml.YAMLError, YAMLError):
        notice, code = "Cannot import this package. Check its manifest, selected definitions and referenced files.", 400
    with server.settings_lock:
        if server.data != root:
            return page(handler, "The active package changed. Start the import again.", 409)
        source_info = f'<p>Source <strong>{escape(source_label)}</strong></p>' if source_label else ""
        content = (f'<header class="page-title"><h1>{title}</h1><p>Destination <strong>{escape(destination)}</strong></p>'
                   f'{source_info}</header>{notice_html(notice, code)}'
                   f'<form class="panel profile-editor" method="post">{hidden("revision", revision)}{body}'
                   f'<footer><a href="{back}">Cancel</a></footer></form>')
        return send_html(handler, layout(content, server=server, area=area, title=title,
                                         crumbs=(("Knowledge Graphs" if area == "graphs" else "Models", back),)), code)
