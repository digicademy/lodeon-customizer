"""Personal model definitions and the models shared by the connected workbench."""

from html import escape
from urllib.parse import quote

from .configuration import ConfigError, read_model_environment
from .instance_form import render_instance
from .form_fields import DEFAULT_HELP, TEMPERATURE_HELP, TOP_P_HELP, form_field
from .model_form import LIMITS, PROVIDERS, RATES, key_revision
from .overview_ui import definition_actions, overview_group, overview_tile, removal_dialog
from .workspace_ui import lead, template, workspace_footer


def model_overview(server, contents, *, message=""):
    assistant = contents.get("assistant", {})
    personal = []
    profiles = assistant.get("modelProfiles", {})
    try:
        keys = (
            read_model_environment(server.data / ".env")
            if any(p.get("apiKeyEnv") for p in profiles.values())
            else {}
        )
    except ConfigError:
        keys = {}
    for key, profile in profiles.items():
        label = profile.get("label") or key
        provider = PROVIDERS.get(profile.get("provider"), "")
        facts = " · ".join(str(value) for value in (provider, profile.get("model")) if value)
        needs_key = profile.get("apiKeyEnv") and not keys.get(profile["apiKeyEnv"])
        personal.append(
            overview_tile(
                "models",
                f"/models/edit/{quote(key, safe='')}" + ("#provider-key" if needs_key else ""),
                label,
                f'<p class="overview-meta">{escape(facts)}</p>',
                profile.get("description"),
                "Enter provider API key" if needs_key else "Edit model",
            )
        )
    shared = []
    installed = server.grants.visible_models()
    for key, model in sorted(installed.items(), key=lambda item: item[1]["label"].casefold()):
        detail = (
            '<span class="chip overview-customized">Customized</span> · personal settings in this package'
            if server.models.instance_settings.get(key)
            else "Uses instance settings"
        )
        shared.append(
            overview_tile(
                "models",
                f"/instance-models/edit/{quote(key, safe='')}",
                model["label"],
                f'<p class="overview-meta">{detail}</p>',
                "",
                "Edit settings",
            )
        )
    actions = (
        '<a class="ld-button" href="/import/models">Import model configuration…</a>'
        '<a class="kg-primary" href="/models/new">Add model</a>'
    )
    connected = server.grants.connected()
    empty = (
        "Your instance has shared no models with this user."
        if connected
        else "Connect your workbench to load its authorized models."
    )
    body = (
        lead(
            "Models",
            "Add a personal model or adjust the settings of a model shared by your instance.",
        )
        + '<div class="model-overview">'
        + overview_group(
            "Personal models", personal, "This package has no personal models yet.", actions=actions
        )
        + overview_group(
            "Instance models",
            shared,
            empty,
            show_count=connected,
            explanation="Only models shared with this user appear here. Reset settings restores the published values.",
        )
        + "</div>"
    )
    return body, workspace_footer(
        message or "Personal models use config.yml. Instance overrides are saved privately."
    )


def provider_key_note(path, key, profiles):
    profile = profiles.get(key, {})
    if "apiKey" in profile:
        return "The package supplies a key. Choose Use a personal API key to replace it."
    variable = profile.get("apiKeyEnv")
    if not variable:
        return "Enter a key if your provider requires one."
    try:
        configured = bool(read_model_environment(path).get(variable))
        note = (
            "A key is stored. Enter a new value to replace it."
            if configured
            else "Enter the provider key for this model."
        )
    except ConfigError:
        note = "Check the syntax of your local .env file before saving."
    references = sum(other.get("apiKeyEnv") == variable for other in profiles.values())
    if references > 1:
        note += f" Changing this key affects all {references} models that share it."
    return note


def render_fields(values, profile, key_note):
    """Render the same editable values for a fresh profile, a saved profile or a rejected edit."""

    def field(name, label, help_text, **options):
        return form_field(
            name, label, help_text, value=values.get(name, ""), workspace=True, **options
        )

    def choices(items):
        return {x: x for x in items}

    limit_help = {
        "maxOutputTokens": "Maximum tokens a single completion may generate.",
        "maxInputCharacters": "Maximum input size in characters for a model call.",
        "modelRequestTimeoutSeconds": "How long to wait for one provider request.",
        "maxToolCallsPerTurn": "Maximum number of tool calls allowed in one Assistant turn.",
        "maxUserMessageCharacters": "Maximum length of a single user message in characters.",
        "maxChatRequestsPerMinute": "Maximum chat requests per minute for this profile.",
    }
    rate_help = {
        "inputPerMillionTokens": "Price for one million ordinary input tokens.",
        "outputPerMillionTokens": "Price for one million generated output tokens.",
        "cachedInputPerMillionTokens": "Price for reading one million cached input tokens.",
        "cacheWritePerMillionTokens": "Price for writing one million tokens to the prompt cache.",
    }
    credentials = {
        "auto": "Use provider default",
        "personal": "Use a personal API key",
        "none": "No API key",
    }
    if values.get("credential") == "inline":
        credentials["inline"] = "Keep the configured key"
    return {
        "basic": field(
            "label",
            "Display name",
            "Name shown in the Assistant model selector.",
            attrs='required placeholder="My Ollama"',
        )
        + field(
            "provider", "Provider", "Choose the API used by the model server.", options=PROVIDERS
        )
        + field(
            "model",
            "Provider model name",
            "Enter the exact identifier used by the provider or the name from ollama list.",
            attrs='required placeholder="gemma4:12b"',
        )
        + field(
            "endpoint",
            "Endpoint URL",
            "Enter the provider’s base URL. Ollama, OpenAI and Anthropic have a default address. OpenAI-compatible providers need an address.",
            kind="url",
            attrs=(
                'placeholder="Use package setting"'
                if profile.get("baseURLEnv")
                else 'placeholder="Provider default"'
            ),
            note="This package supplies the endpoint. Enter a URL to replace that setting."
            if profile.get("baseURLEnv")
            else "",
        )
        + field(
            "description",
            "Description",
            "Describe the tasks this model handles well. This text appears in Model information.",
            kind="textarea",
            wide=True,
            attrs='rows="4"',
        ),
        "authentication": field(
            "credential",
            "Authentication method",
            "OpenAI and Anthropic use a personal API key. For other providers, the default uses a key if you enter one.",
            options=credentials,
        )
        + form_field(
            "secret",
            "Provider API key",
            "Save model stores this key in the open package’s private .env file. Leave the field empty to keep a saved key.",
            workspace=True,
            kind="password",
            attrs='autocomplete="new-password"',
            note=key_note,
        ),
        "default_field": field(
            "default",
            "Use as my default model",
            DEFAULT_HELP,
            kind="checkbox",
            attrs="checked" if values.get("default") == "on" else "",
        ),
        "generation": field(
            "temperature",
            "Temperature",
            TEMPERATURE_HELP,
            kind="number",
            attrs='min="0" max="2" step="any"',
        )
        + field(
            "topP", "Top P", TOP_P_HELP, kind="number", attrs='min="0.000001" max="1" step="any"'
        )
        + field(
            "reasoningEffort",
            "Reasoning effort",
            "Request a reasoning level on models that support it. Leave at provider default otherwise.",
            options={
                "": "Provider default",
                **choices(("none", "minimal", "low", "medium", "high", "xhigh", "max")),
            },
        )
        + field(
            "cache",
            "Prompt cache retention",
            "Choose how long the provider may keep reusable prompt input when it supports caching.",
            options={"off": "Caching disabled", **choices(("default", "5m", "1h", "24h"))},
        )
        + field(
            "keepAlive",
            "Ollama keep-alive",
            "How long Ollama should keep the model loaded after a request, for example 5m.",
            attrs='placeholder="e.g. 5m"',
        ),
        "limits": "".join(
            field(k, label, limit_help[k], kind="number", attrs='min="1" step="1"')
            for k, label in LIMITS.items()
        ),
        "pricing": field(
            "currency",
            "Currency",
            "Three-letter currency code for the rates below, for example USD.",
            attrs='maxlength="3" placeholder="USD"',
        )
        + "".join(
            field(k, label, rate_help[k], kind="number", attrs='min="0" step="any"')
            for k, label in RATES.items()
        ),
        "identifiers": field(
            "id",
            "Profile ID",
            "Stable identifier used in configuration and broker assignments. Leave blank when creating a model to derive it from the display name.",
            attrs="readonly"
            if values.get("original")
            else 'placeholder="Generated from display name"',
        ),
    }


def model_editor(config, assistant, key, values, revision, *, submitted=False, message=""):
    profiles = assistant.get("modelProfiles", {})
    title = (profiles[key].get("label") or key) if key else "Add a model"
    env = config.parent / ".env"
    form = template("edit_model.html").substitute(
        original=escape(key, quote=True),
        revision=revision,
        key_revision=key_revision(env),
        advanced_open="open" if submitted else "",
        **render_fields(values, profiles.get(key, {}), provider_key_note(env, key, profiles)),
    )
    body = (
        lead(
            title,
            "Configure the provider connection, generation settings and limits for this model.",
        )
        + '<div class="native-form">'
        + form
        + "</div>"
    )
    if key:
        body += removal_dialog("models", key, assistant, revision)
    actions = definition_actions("model", "personal-model", saved=bool(key))
    return body, workspace_footer(message or "config.yml · assistant.modelProfiles", actions), title


def instance_editor(model, overrides, revision, *, submitted=None, message=""):
    title = model["label"]
    form = render_instance(model, overrides, revision, submitted=submitted)
    body = (
        lead(
            title,
            "Override the sampling settings for your own use. Reset restores both values from the instance.",
        )
        + '<div class="native-form">'
        + form
        + "</div>"
    )
    actions = (
        '<button class="ld-button" type="submit" form="instance-sampling" name="reset" value="1" formnovalidate>Reset settings</button>'
        '<button class="kg-primary" type="submit" form="instance-sampling">Save settings</button>'
    )
    return (
        body,
        workspace_footer(message or ".data/customizer.yml · instanceModelSettings", actions),
        title,
    )
