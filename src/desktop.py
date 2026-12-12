"""Local settings and responses for the desktop app's own loopback origin."""

import sys
from base64 import b64encode
from functools import cache
from hashlib import sha256
from html import escape
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import yaml

from .configuration import (
    ConfigError,
    PRIVATE_SETTINGS,
    config_revision,
    package_settings,
    read_manifest,
    resource_paths,
    save_instance,
    update_settings,
)
from . import broker_form
from .broker_views import broker_editor, brokers_view
from .model_views import instance_editor, model_editor, model_overview
from .workspace_ui import (
    AREAS,
    CLOSE_ICON,
    build_information,
    help_button,
    template,
    workspace_dialog,
    workspace_frame,
)
from .home_view import home_view
from .graph_views import graph_overview
from .instance_form import save_sampling
from .folders import open_folder, pick_folder
from .errors import FormError
from .model_form import FIELDS, remove_profile, save_model, values_for
from .profiles import LocalModels

PERSONAL_SECTIONS = {"models": ("modelProfiles", "model"), "brokers": ("modelBrokers", "broker")}


def compiled_ui():
    ui = Path(__file__).resolve().parent
    if not (ui / "desktop-theme.js").is_file() and not getattr(sys, "frozen", False):
        return ui.parent / "build/ui/compiled"
    return ui


@cache
def shell_assets():
    core_config, _ = resource_paths()
    # The desktop archive puts Core's branding next to its core configuration folder.
    resources = core_config.parent.parent
    if not getattr(sys, "frozen", False):
        resources = resources / "resources"
    branding = resources / "branding"

    def svg(name):
        return "data:image/svg+xml;base64," + b64encode((branding / name).read_bytes()).decode(
            "ascii"
        )

    ui = compiled_ui()
    facts = "".join(
        f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in build_information().items()
    )
    script = Path(__file__).with_name("workspace-drafts.js").read_text(encoding="utf-8")
    return dict(
        build_facts=facts,
        theme_script=script + "\n;" + (ui / "desktop-theme.js").read_text(encoding="utf-8"),
        css=(ui / "desktop.css").read_text(encoding="utf-8"),
        logo_light=svg("logo-light.svg"),
        logo_dark=svg("logo-dark.svg"),
        favicon=svg("favicon-light.svg"),
        favicon_dark=svg("favicon-dark.svg"),
    )


def icon(paths):
    return (
        f'<svg class="ld-lucide-icon" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="{paths}"/></svg>'
    )


def instance_controls(server):
    available = not server.folder_warning and (server.data / PRIVATE_SETTINGS).is_file()
    address = server.models.instance if available else ""
    value = escape(address or "", quote=True)
    revision = ""
    if available:
        private = server.data / PRIVATE_SETTINGS
        revision = config_revision(private, private.read_bytes())
    disabled = "" if available else " disabled"
    explanation = (
        "Enter the URL from your LODEON tab, including its deployment path. "
        "Save it here, then choose Settings → Customize Workbench in that tab."
    )
    form = (
        f'<form id="instance-link" class="instance-connection ld-project-switcher" method="post" action="/instance">'
        f'<div class="instance-label"><label for="field-instance">Instance connection</label>'
        f'{help_button("Instance connection", explanation)}<span id="help-instance" hidden>{explanation}</span></div>'
        f'<input class="instance-url" id="field-instance" name="instance" type="url" aria-describedby="help-instance" '
        f'value="{value}" placeholder="https://example.org/lodeon/" required{disabled}>'
        f'<input type="hidden" name="revision" value="{revision}"></form>'
    )
    connected = available and server.grants.connected()
    status = (
        f'<span class="ld-assistant-badge" role="status" data-connection-status data-state="{"ready" if connected else "checking"}" '
        f'data-instance="{value}">{"Connected" if connected else "Disconnected"}</span>'
    )
    disk = icon(
        "M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z M7 3v6h9V3 M7 21v-8h10v8"
    )
    power = icon("M12 2v10 M6 5.5a9 9 0 1 0 12 0")
    actions = (
        f'<div class="ld-action-group ld-project-actions"><button class="ld-button primary" type="submit" '
        f'form="instance-link" aria-label="Save instance connection" title="Save instance connection"{disabled}>{disk}Save</button>'
        f'<button class="ld-button" type="submit" form="quit-customizer" aria-label="Quit Customizer">{power}Quit</button>'
        f'<form id="quit-customizer" method="post" action="/quit" hidden></form></div>'
    )
    return form, status, actions


def layout(content, *, server=None, area=None, title=None, footer="", crumbs=()):
    connection, status, actions = instance_controls(server) if server is not None else ("", "", "")
    if area is not None:
        content = workspace_frame(
            content,
            server=server,
            area=area,
            title=title or AREAS[area][0],
            footer=footer,
            crumbs=crumbs,
        )
    help_dialog = workspace_dialog(
        "context-help",
        "About this setting",
        '<p class="block" data-help-body></p>',
        '<button type="button" class="ld-button" data-dialog-close>Got it</button>',
    )
    help_dialog += workspace_dialog(
        "draft-conflict",
        "Saved settings have changed",
        "<p>Your edits are still here. Keep editing to review or copy them. Reloading opens the current saved settings and discards this draft.</p>",
        '<button type="button" class="ld-button" data-dialog-close autofocus>Keep editing</button>'
        '<button type="button" class="kg-primary" data-reload-saved>Reload saved settings</button>',
    )
    scope = config_revision(server.data, b"") if server and not server.folder_warning else ""
    return template("desktop.html").substitute(
        content=content,
        action=actions,
        connection=connection,
        package_scope=scope,
        connection_status=status,
        context_help=help_dialog,
        close_icon=CLOSE_ICON,
        **shell_assets(),
    )


def message_page(title, explanation):
    return layout(
        f'<section class="panel notice-page"><h1>{escape(title)}</h1><p>{escape(explanation)}</p></section>'
    )


def notice_html(message, status):
    if not message:
        return ""
    role, style = ("alert", "error") if status >= 400 else ("status", "success")
    return f'<p class="feedback {style}" role="{role}">{escape(message)}</p>'


def model_page(handler, key="", *, message="", status=200, submitted=None):
    config = handler.server.data / "config.yml"
    raw = config.read_bytes()
    assistant = (yaml.safe_load(raw) or {}).get("assistant", {})
    profiles = assistant.get("modelProfiles", {})
    if key and key not in profiles:
        return page(handler, "This model no longer exists in the open package.", 404, area="models")
    values = (
        submitted
        if submitted is not None
        else values_for(key, profiles.get(key, {}), assistant.get("defaultModel"))
    )
    if submitted is None and not key and not profiles and not assistant.get("modelBrokers"):
        values["default"] = "on"
    content, footer, title = model_editor(
        config,
        assistant,
        key,
        values,
        config_revision(config, raw),
        submitted=submitted is not None,
        message=message if status < 400 else "",
    )
    return send_editor(
        handler, content, status, title=title, area="models", footer=footer, error=message
    )


def send_editor(
    handler, content, status, *, title, area, footer="", error="", scripts=(), allow_preview=False
):
    script, digest = script_bundle(*scripts, "instance-form.js")
    if status >= 400:
        content = notice_html(error, status) + content
    html = layout(
        content + f"<script>{script}</script>",
        server=handler.server,
        area=area,
        title=title,
        footer=footer,
        crumbs=(AREAS[area],) if area else (),
    )
    return send_html(handler, html, status, script_hash=digest, allow_preview=allow_preview)


@cache
def script_bundle(*filenames):
    """Return shipped view scripts and their matching content-security-policy hash."""
    source = Path(__file__).parent
    paths = (
        compiled_ui() / name if name == "graph-explorer-viewer.js" else source / name
        for name in filenames
    )
    script = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    return script, b64encode(sha256(script.encode()).digest()).decode("ascii")


def broker_page(handler, key="", *, message="", status=200, submitted=None):
    try:
        title, content, footer = broker_editor(
            handler.server, key, submitted=submitted, message=message if status < 400 else ""
        )
    except FormError as error:
        return page(handler, str(error), 404, area="brokers")
    return send_editor(
        handler,
        content,
        status,
        title=title,
        area="brokers",
        footer=footer,
        error=message,
        scripts=("broker-policy.js", "broker-routing.js"),
    )


def instance_page(handler, key, message="", status=200, *, submitted=None):
    server = handler.server
    model = server.grants.visible_models().get(key)
    if not model:
        return page(
            handler,
            "Open the connected LODEON workbench to share its available models.",
            409,
            area="models",
        )
    private = server.data / PRIVATE_SETTINGS
    content, footer, title = instance_editor(
        model,
        server.models.instance_settings.get(key, {}),
        config_revision(private, private.read_bytes()),
        submitted=submitted,
        message=message if status < 400 else "",
    )
    return send_editor(
        handler, content, status, title=title, area="models", footer=footer, error=message
    )


def model_get(handler):
    if handler.server.folder_warning:
        return page(handler, status=409)
    url = urlsplit(handler.path)
    if url.path == "/brokers/new":
        return broker_page(handler)
    if url.path.startswith("/brokers/edit/"):
        return broker_page(handler, url.path.removeprefix("/brokers/edit/"))
    if url.path.startswith("/instance-models/edit/"):
        return instance_page(handler, url.path.removeprefix("/instance-models/edit/"))
    if url.path == "/models/new":
        return model_page(handler)
    if url.path.startswith("/models/edit/"):
        return model_page(handler, url.path.removeprefix("/models/edit/"))
    return page(handler, "Model page not found.", 404)


def send_html(handler, html, status=200, *, script_hash=None, allow_preview=False):
    body = html.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-LODEON-Customizer", "desktop")
    theme_hash = b64encode(sha256(shell_assets()["theme_script"].encode()).digest()).decode("ascii")
    script_policy = f"; script-src 'sha256-{theme_hash}'"
    if script_hash:
        script_policy += f" 'sha256-{script_hash}'"
    preview_policy = "; frame-src 'self'" if allow_preview else ""
    styles = "'unsafe-inline' 'self'" if allow_preview else "'unsafe-inline'"
    handler.send_header(
        "Content-Security-Policy",
        f"default-src 'none'; img-src data:; style-src {styles}; connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        + script_policy
        + preview_policy,
    )
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def page(handler, message="", status=200, *, area="home", submitted=None):
    server = handler.server
    if server.folder_warning:
        area, status = "home", 409
    try:
        contents = {} if server.folder_warning else package_settings(server.data / "config.yml")
        if area != "home":
            if area == "models":
                content, footer = model_overview(
                    server, contents, message=message if status < 400 else ""
                )
            elif area == "brokers":
                content, footer = brokers_view(
                    server, contents, message=message if status < 400 else ""
                )
            else:
                content, footer = graph_overview(
                    server, contents, message=message if status < 400 else ""
                )
            if status >= 400:
                content = notice_html(message, status) + content
            return send_html(
                handler,
                layout(content, server=server, area=area, title=AREAS[area][0], footer=footer),
                status,
            )
        content, footer, status = home_view(
            server,
            contents,
            message,
            submitted=submitted,
            status=status,
            details_saved=handler.path == "/package" and handler.command == "POST" and status < 400,
        )
    except (OSError, ValueError, AttributeError, TypeError, yaml.YAMLError):
        content, footer, status = home_view(
            server, {}, "Check the structure of the local config.yml file.", status=400
        )
    return send_html(
        handler, layout(content, server=server, area="home", title="Home", footer=footer), status
    )


def local_action(handler):
    server = handler.server
    if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
        raise ValueError("denied")
    if handler.path == "/quit":
        if "text/html" in handler.headers.get("Accept", ""):
            send_html(
                handler,
                message_page(
                    "Customizer stopped",
                    "You can close this tab. Reopen the app to use your personal models again.",
                ),
            )
        else:
            handler._reply(200, {"status": "stopped"})
        Thread(target=server.shutdown, daemon=True).start()
        return
    if server.folder_warning and handler.path != "/folder":
        return page(handler, status=409)
    if (
        handler.headers.get_content_type() != "application/x-www-form-urlencoded"
        or "Transfer-Encoding" in handler.headers
        or len(handler.headers.get_all("Content-Length", [])) != 1
    ):
        raise ValueError("invalid_request")
    size = int(handler.headers["Content-Length"])
    is_model = handler.path == "/model"
    if not 0 < size <= (65536 if handler.path in {"/model", "/broker"} else 8192):
        raise ValueError("invalid_request")
    expected = {
        "/models/remove": {"profile", "revision"},
        "/brokers/remove": {"profile", "revision"},
        "/broker": broker_form.FIELDS,
        "/instance-model": {"profile", "revision", "temperature", "topP", "reset"},
        "/folder": {"folder", "method", "current"},
        "/package": {"packageId", "version", "revision"},
        "/instance": {"instance", "revision"},
        "/model": FIELDS,
    }[handler.path]
    parsed = parse_qs(
        handler.rfile.read(size).decode("utf-8"),
        strict_parsing=True,
        keep_blank_values=True,
        max_num_fields=None if handler.path == "/broker" else len(expected),
    )
    if handler.path == "/broker":
        # The field names are public profile IDs. The resolver validates every submitted member.
        members = []
        for field in list(parsed):
            prefix, _, key = field.partition(".")
            if prefix == "member" and broker_form.ID.fullmatch(key):
                if parsed.pop(field) != ["on"]:
                    raise ValueError("invalid_request")
                hint = parsed.get("hint." + key, [""])[0].strip()
                if "\r" in hint or "\n" in hint:
                    raise ValueError("invalid_request")
                members.append(f"{key} | {hint}")
        for field in list(parsed):
            if (
                field.startswith("hint.")
                and broker_form.ID.fullmatch(field[5:])
                and len(parsed[field]) == 1
            ):
                del parsed[field]
        if members and len(parsed.get("members", [])) == 1:
            parsed["members"] = ["\n".join([*members, parsed["members"][0]])]
    if handler.path == "/instance-model" and "reset" in parsed and parsed["reset"] != ["1"]:
        raise ValueError("invalid_request")
    required = expected - {"default", "reset"}
    if not required <= parsed.keys() <= expected or any(len(v) != 1 for v in parsed.values()):
        raise ValueError("invalid_request")
    fields = {name: values[0] for name, values in parsed.items()}
    if handler.path == "/folder" and fields["method"] not in {"browse", "load"}:
        raise ValueError("invalid_request")
    if handler.path == "/folder" and fields["method"] == "browse":
        try:
            fields["folder"] = pick_folder()
        except (OSError, ConfigError):
            return page(handler, "Choose folder… and enter the absolute path to your package.", 400)
        if not fields["folder"]:
            return handler._reply(204)
    with server.settings_lock:
        config = server.data / "config.yml"
        private = server.data / PRIVATE_SETTINGS

        def check_private(candidate):
            return LocalModels.load(config, server.identity, private_path=candidate)

        def check(path):
            return LocalModels.load(path, server.identity)

        try:
            if handler.path in {"/model", "/broker", "/instance-model"}:
                target = private if handler.path == "/instance-model" else config
                if config_revision(target, target.read_bytes()) != fields["revision"]:
                    raise ConfigError("config_changed")
            if handler.path == "/folder":
                if str(server.data) != fields["current"]:
                    raise ConfigError("config_changed")
                reloaded = open_folder(server, fields["folder"])
                message = (
                    "Configuration reloaded from disk." if reloaded else "Package folder selected."
                )
                return page(handler, message)
            if handler.path == "/package":
                update_settings(
                    server.data / "lodeon.package.yml",
                    fields["revision"],
                    read_manifest,
                    lambda doc: doc.update(
                        id=fields["packageId"].strip(), version=fields["version"].strip()
                    ),
                )
                return page(handler, "Package details saved.")
            if handler.path == "/instance":
                server.set_models(
                    save_instance(
                        private, fields["instance"].strip(), fields["revision"], check_private
                    )
                )
                return page(handler, "Instance saved.")
            if handler.path in ("/models/remove", "/brokers/remove"):
                group = handler.path.split("/")[1]
                section, noun = PERSONAL_SECTIONS[group]
                server.set_models(
                    remove_profile(config, section, fields["profile"], fields["revision"], check)
                )
                location = f"/{group}?removed"
            elif handler.path == "/instance-model":
                key = fields["profile"]
                if key not in server.grants.visible_models():
                    return page(
                        handler,
                        "Open the connected LODEON workbench to share its available models.",
                        409,
                    )
                saved = save_sampling(private, fields, server.models, check_private)
                server.models.instance_settings = saved.instance_settings
                server.grants.catalog_changed(models=True)
                location = (
                    "/models?reset" if fields.get("reset") == "1" else "/models?saved=settings"
                )
            elif handler.path == "/broker":
                _, models = broker_form.save_broker(config, fields, check)
                server.set_models(models)
                location = "/brokers?saved"
            else:
                _, models = save_model(config, fields, check)
                server.set_models(models)
                location = "/models?saved"
        except (ValueError, OSError) as error:
            if handler.path.startswith("/graphs/"):
                if str(error) == "config_changed":
                    return page(
                        handler,
                        "The package changed. Reopen the graph before continuing.",
                        409,
                        area="graphs",
                    )
                return page(
                    handler,
                    str(error) if isinstance(error, FormError) else "Check the graph settings.",
                    400,
                    area="graphs",
                )
            if handler.path == "/package":
                if str(error) == "config_changed":
                    return page(
                        handler,
                        "The package changed on disk. Review its current details before saving again.",
                        409,
                    )
                return page(
                    handler,
                    "Check the package ID and version before saving.",
                    400,
                    submitted=fields,
                )
            if handler.path == "/folder":
                if str(error) == "config_changed":
                    return page(handler, "The open package changed. Choose the folder again.", 409)
                return page(
                    handler,
                    "Choose an accessible folder containing a LODEON package, or an empty folder to start a new one.",
                    400,
                )
            if isinstance(error, ConfigError) and str(error) == "config_changed":
                return page(
                    handler,
                    "The configuration changed. Reopen the model or instance settings before saving again.",
                    409,
                )
            if isinstance(error, ConfigError) and str(error) == "invalid_instance":
                return page(
                    handler,
                    "Enter an HTTPS instance URL, or use HTTP on localhost, "
                    "127.0.0.1 or [::1]. Include the deployment path and omit credentials, "
                    "query parameters and fragments.",
                    400,
                )
            message = (
                str(error)
                if isinstance(error, FormError)
                else "Check the submitted settings and the local configuration."
            )
            if handler.path == "/broker":
                return broker_page(
                    handler, fields["original"], message=message, status=400, submitted=fields
                )
            if handler.path == "/instance-model":
                return instance_page(handler, fields["profile"], message, 400, submitted=fields)
            if is_model:
                if fields.pop("secret", ""):
                    message += " Re-enter the API key before saving."
                return model_page(
                    handler, fields["original"], message=message, status=400, submitted=fields
                )
            return page(handler, message, 400)
    return redirect(handler, location)


def redirect(handler, location):
    handler.send_response(303)
    handler.send_header("Location", location)
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", "0")
    handler.end_headers()
