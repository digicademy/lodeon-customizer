"""Accessible controls shared by the local settings forms."""

from html import escape


def select_options(options, *, selected=None):
    rows = []
    for value, label in options:
        state = " selected" if value == selected else ""
        rows.append(f'<option value="{escape(value, quote=True)}"{state}>{escape(label)}</option>')
    return "".join(rows)


def field_help(name, label, explanation):
    return (
        f'<details class="field-help"><summary aria-label="Help for {escape(label, quote=True)}">'
        '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="2" stroke-linecap="round">'
        '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.1"/></svg></summary>'
        f'<p id="help-{escape(name, quote=True)}">{escape(explanation)}</p></details>'
    )


def form_field(
    name,
    label,
    explanation,
    *,
    value="",
    kind="text",
    options=None,
    attrs="",
    wide=False,
    note="",
    workspace=False,
):
    key = escape(name, quote=True)
    caption = escape(label)
    descriptions = f"help-{key} note-{key}" if note else f"help-{key}"
    control = f'id="field-{key}" name="{key}" aria-describedby="{descriptions}"'
    current = str(value)
    if kind == "checkbox":
        check = f'<input type="checkbox" {control} {attrs}>'
        heading = f'<label class="check" for="field-{key}">{check}{caption}</label>'
        element = ""
    else:
        heading = f'<label for="field-{key}">{caption}</label>'
        if options is not None:
            choices = select_options(options.items(), selected=current)
            element = f'<select class="ld-metadata-input" {control} {attrs}>{choices}</select>'
        elif kind == "textarea":
            element = f'<textarea class="ld-metadata-input ld-metadata-textarea" {control} {attrs}>{escape(current)}</textarea>'
        else:
            element = f'<input class="ld-metadata-input" type="{kind}" {control} value="{escape(current, quote=True)}" {attrs}>'
    hint = f'<small id="note-{key}">{escape(note)}</small>' if note else ""
    if workspace:
        from .workspace_ui import help_button

        help_markup = (
            help_button(label, explanation)
            + f'<span hidden id="help-{key}">{escape(explanation)}</span>'
        )
    else:
        help_markup = field_help(name, label, explanation)
    layout = " fieldline" if workspace and kind != "checkbox" else ""
    return (
        f'<div class="field{" wide" if wide else ""}{layout}"><div class="field-caption{" fl" if workspace else ""}">{heading}'
        f"{help_markup}</div>{element}{hint}</div>"
    )


DEFAULT_HELP = "Select this target when connecting and when installing this package. The first target is preselected. A package without a default needs an instance package that supplies one."
TEMPERATURE_HELP = (
    "Lower values favour more predictable wording. Higher values allow more variation."
)
TOP_P_HELP = "Limit selection to the most likely tokens whose cumulative probability reaches this value. A value of 1 keeps the full distribution."


def workspace_field(
    name, label, value, explanation, *, required=False, multiline=False, readonly=False, kind="text"
):
    from .workspace_ui import help_button

    key = escape(name, quote=True)
    caption = escape(label)
    control_id = f"f-{key}"
    attrs = (" required" if required else "") + (" readonly" if readonly else "")
    if multiline:
        control = (
            f'<textarea id="{control_id}" name="{key}" rows="4"{attrs}>{escape(value)}</textarea>'
        )
    else:
        control = f'<input id="{control_id}" name="{key}" value="{escape(value, quote=True)}" type="{kind}"{attrs}>'
    return (
        f'<div class="fieldline"><div class="fl"><label for="{control_id}">{caption}</label>'
        f"{help_button(label, explanation)}</div>{control}</div>"
    )
