"""Desktop-only operations on the graph connection shown in the authoring workspace."""

from urllib.parse import parse_qs, quote, urlsplit

from .configuration import ConfigError, config_revision, package_settings
from .graph_form import check_endpoint, graph_key, remove_graph, save_graph
from .graph_layout import graph_layout
from .graph_views import connection_editor, graph_overview
from .errors import FormError
from .profile_workspace import profile_files


def graph_get(handler):
    from .desktop import page, send_editor

    with handler.server.settings_lock:
        if handler.server.folder_warning:
            return page(handler, status=409)
        route = urlsplit(handler.path)
        key = route.path.rsplit("/", 1)[-1]
        shared = route.path.startswith("/instance-graphs/")
        config = handler.server.data / "config.yml"
        raw = config.read_bytes()
        revision = config_revision(config, raw)
        graph = package_settings(config, raw=raw).get("knowledgeGraph", {})
        profiles = graph.get("profiles", {})
        profile = (
            (handler.server.grants.visible_graphs() or {}).get(key) if shared else profiles.get(key)
        )
        if profile is None:
            return page(
                handler,
                "This graph is unavailable. Reopen Knowledge Graphs to see the current list.",
                404,
                area="graphs",
            )
        if shared and key in profiles:
            from .workspace_ui import lead

            body = lead("Connection", profile.get("description") or profile["label"])
            body += (
                f"<p>The open package also contains this graph ID. "
                f'<a class="ld-button" href="/graphs/edit/{quote(key, safe="")}">Open package graph</a></p>'
            )
            content = graph_layout(
                key,
                profile["label"],
                f'<section class="kg-page">{body}</section>',
                "connection",
                server=handler.server,
                shared=True,
            )
            return send_editor(handler, content, 200, title=profile["label"], area=None)
        return render_connection(
            handler,
            key,
            profile,
            graph.get("defaultProfile"),
            revision,
            shared=shared,
            message="Graph saved to the open package." if route.query == "saved" else "",
        )


def render_connection(
    handler,
    key,
    profile,
    default,
    revision,
    *,
    shared=False,
    submitted=None,
    message="",
    status=200,
):
    from .desktop import notice_html, send_editor

    server = handler.server
    label = profile.get("label") or key
    body, footer = connection_editor(
        key,
        profile,
        revision,
        package_default=default,
        submitted=submitted,
        instance=server.models.instance if shared else "",
        message=message if status < 400 else "",
    )
    if status >= 400:
        body = notice_html(message, status) + body
    content = graph_layout(
        key,
        label,
        f'<section class="kg-page">{body}</section>',
        "connection",
        server=server,
        footer=footer,
        shared=shared,
    )
    return send_editor(
        handler, content, status, title=label, area=None, scripts=("graph-connection.js",)
    )


def read_fields(handler, names):
    sizes = handler.headers.get_all("Content-Length", [])
    if (
        "Transfer-Encoding" in handler.headers
        or len(sizes) != 1
        or not sizes[0].isdecimal()
        or not 0 < int(sizes[0]) <= 65536
        or handler.headers.get_content_type() != "application/x-www-form-urlencoded"
    ):
        raise ValueError("invalid_request")
    data = parse_qs(
        handler.rfile.read(int(sizes[0])).decode(),
        strict_parsing=True,
        keep_blank_values=True,
        max_num_fields=len(names),
    )
    if (
        (names - {"default"}) - data.keys()
        or data.keys() - names
        or any(len(values) != 1 for values in data.values())
        or data.get("default", ["on"])[0] != "on"
    ):
        raise ValueError("invalid_request")
    return {key: values[0] for key, values in data.items()}


def graph_post(handler):
    from .desktop import page, redirect, send_editor

    server = handler.server
    action = handler.path.rsplit("/", 1)[-1]
    keys = {
        "add": {"label", "endpoint"},
        "remove": {"id"},
        "test": {"id", "instance", "method", "endpoint"},
        "save": {"id", "instance", "method", "endpoint", "label", "description", "default"},
    }
    fields = read_fields(handler, keys[action] | {"revision"})

    def failure(message, status):
        if action == "test":
            return handler._reply(status, {"message": message})
        return page(handler, message, status, area="graphs")

    with server.settings_lock:
        config = server.data / "config.yml"
        if server.folder_warning:
            return failure("Choose a local package first.", 409)
        raw = config.read_bytes()
        if fields["revision"] != config_revision(config, raw):
            return failure("The package changed. Reopen the graph before continuing.", 409)
        contents = package_settings(config, raw=raw)
        graph = contents.get("knowledgeGraph", {})
        profiles = graph.get("profiles", {})
        key = fields.get("id", "")
        shared = bool(fields.get("instance"))
        if shared:
            profile = (server.grants.visible_graphs() or {}).get(key)
            if fields["instance"] != server.models.instance or profile is None:
                return failure("Your connected workbench no longer shares this graph.", 403)
            if key in profiles:
                return failure(
                    "This graph is already in the package. Open its local settings.", 409
                )
        else:
            profile = profiles.get(key)
            if action != "add" and profile is None:
                return failure("This graph is no longer in the open package.", 404)
        try:
            if action == "add":
                if any(
                    path.exists()
                    for path in profile_files(config.parent, graph_key(fields["label"]), ())
                ):
                    raise FormError(
                        "This graph folder already contains Query Builder files. Choose a different name or import the graph."
                    )
                fields.update(
                    method="GET",
                    description="",
                    default=not profiles and not graph.get("defaultProfile"),
                )
                key = save_graph(config, fields, creating=True)
            elif action == "save":
                save_graph(
                    config,
                    fields,
                    key=key,
                    creating=shared,
                    shared=shared,
                    inherited=profile if shared else None,
                )
            elif action == "remove":
                remove_graph(config, key, fields["revision"])
                server.grants.catalog_changed(graphs=True)
                return redirect(handler, "/graphs?removed")
        except ConfigError as error:
            if str(error) == "config_changed":
                return failure("The package changed. Reopen the graph before continuing.", 409)
            return failure("Check the graph settings in this package.", 400)
        except (FormError, OSError) as error:
            message = (
                str(error)
                if isinstance(error, FormError)
                else "Could not read or write the selected package files."
            )
            if action == "add":
                body, footer = graph_overview(server, contents, submitted=fields, error=message)
                return send_editor(
                    handler,
                    body,
                    400,
                    area="graphs",
                    title="Knowledge Graphs",
                    footer=footer,
                    scripts=("graph-connection.js",),
                )
            return render_connection(
                handler,
                key,
                profile,
                graph.get("defaultProfile"),
                fields["revision"],
                submitted=fields if action == "save" else None,
                shared=shared,
                message=message,
                status=400,
            )
        if action != "test":
            server.grants.catalog_changed(graphs=True)
            return redirect(handler, f"/graphs/edit/{quote(key, safe='')}?saved")
    # A test uses the draft address and leaves the package free for concurrent edits.
    try:
        check_endpoint({"endpoint": fields["endpoint"], "method": fields["method"]})
    except FormError as error:
        return failure(str(error), 400)
    return handler._reply(200, {"message": "The endpoint returned a SPARQL result."})
