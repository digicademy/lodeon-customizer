"""Personal model definitions and the models shared by the connected workbench."""

from html import escape
from urllib.parse import quote

from .configuration import ConfigError, read_model_environment
from .form_fields import form_field
from .instance_form import render_instance
from .model_form import PROVIDERS, key_revision, render_fields
from .overview_ui import overview_group, overview_tile, removal_dialog
from .workspace_ui import lead, template, workspace_footer


def model_overview(server, contents, *, message=""):
    assistant = contents.get("assistant", {})
    personal = []
    profiles = assistant.get("modelProfiles", {})
    try:
        keys = read_model_environment(server.data / ".env") if any(p.get("apiKeyEnv") for p in profiles.values()) else {}
    except ConfigError:
        keys = {}
    for key, profile in profiles.items():
        label = profile.get("label") or key
        provider = PROVIDERS.get(profile.get("provider"), "")
        facts = " · ".join(str(value) for value in (provider, profile.get("model")) if value)
        needs_key = profile.get("apiKeyEnv") and not keys.get(profile["apiKeyEnv"])
        personal.append(overview_tile("models", f'/models/edit/{quote(key, safe="")}' + ("#provider-key" if needs_key else ""), label,
                                      f'<p class="overview-meta">{escape(facts)}</p>',
                                      profile.get("description"), "Enter provider API key" if needs_key else "Edit model"))
    shared = []
    installed = server.grants.visible_models()
    for key, model in sorted(installed.items(), key=lambda item: item[1]["label"].casefold()):
        detail = ('<span class="chip overview-customized">Customized</span> · personal settings in this package'
                  if server.models.instance_settings.get(key) else "Uses instance settings")
        shared.append(overview_tile("models", f'/instance-models/edit/{quote(key, safe="")}', model["label"],
                                    f'<p class="overview-meta">{detail}</p>', "", "Edit settings"))
    actions = ('<a class="ld-button" href="/import/models">Import model configuration…</a>'
               '<a class="kg-primary" href="/models/new">Add model</a>')
    connected = server.grants.connected()
    empty = ("Your instance has shared no models with this user." if connected else
             "Connect your workbench to load its authorized models.")
    body = (lead("Models", "Add a personal model or adjust the settings of a model shared by your instance.")
            + '<div class="model-overview">'
            + overview_group("Personal models", personal, "This package has no personal models yet.", actions=actions)
            + overview_group("Instance models", shared, empty, show_count=connected,
                             explanation="Only models shared with this user appear here. Reset settings restores the published values.")
            + '</div>')
    return body, workspace_footer(message or "Personal models use config.yml. Instance overrides are saved privately.")


def provider_key_form(config, key, profiles, revision):
    variable = profiles.get(key, {}).get("apiKeyEnv")
    if not variable:
        return ""
    path = config.parent / ".env"
    try:
        configured = bool(read_model_environment(path).get(variable))
        note = "A key is stored. Enter a new value to replace it." if configured else "Enter the provider key for this model."
    except ConfigError:
        note = "Check the syntax of your local .env file before saving."
    references = sum(other.get("apiKeyEnv") == variable for other in profiles.values())
    if references > 1:
        note += f" This variable is shared by {references} models."
    field = form_field("secret", "Provider API key", "Stored in the local .env file. A saved key can be replaced here.",
                       workspace=True, kind="password", attrs='autocomplete="new-password" required', note=note)
    return (f'<form id="provider-key" class="panel profile-editor key-entry" data-workspace-save method="post" action="/model-key">'
            f'<input type="hidden" name="revision" value="{revision}">'
            f'<input type="hidden" name="keyRevision" value="{key_revision(path)}">'
            f'<input type="hidden" name="profile" value="{escape(key, quote=True)}">{field}'
            '<button class="ld-button" type="submit">Save API key</button></form>')


def model_editor(config, assistant, key, values, revision, *, submitted=False, message=""):
    profiles = assistant.get("modelProfiles", {})
    title = (profiles[key].get("label") or key) if key else "Add a model"
    form = template("edit_model.html").substitute(original=escape(key, quote=True), revision=revision,
                                                 advanced_open="open" if submitted else "", **render_fields(values))
    body = (lead(title, "Configure the provider connection, generation settings and limits for this model.")
            + '<div class="native-form">' + form + provider_key_form(config, key, profiles, revision) + '</div>')
    actions = ""
    if key:
        body += removal_dialog("models", key, assistant, revision)
        actions = '<button class="ld-button ui-danger" type="button" data-dialog-open="remove-definition">Remove model</button>'
    actions += '<button class="kg-primary" type="submit" form="personal-model">Save model</button>'
    return body, workspace_footer(message or "config.yml · assistant.modelProfiles", actions), title


def instance_editor(model, overrides, revision, *, submitted=None, message=""):
    title = model["label"]
    form = render_instance(model, overrides, revision, submitted=submitted)
    body = (lead(title, "Override the sampling settings for your own use. Reset restores both values from the instance.")
            + '<div class="native-form">' + form + '</div>')
    actions = ('<button class="ld-button" type="submit" form="instance-sampling" name="reset" value="1" formnovalidate>Reset settings</button>'
               '<button class="kg-primary" type="submit" form="instance-sampling">Save settings</button>')
    return body, workspace_footer(message or ".data/customizer.yml · instanceModelSettings", actions), title
