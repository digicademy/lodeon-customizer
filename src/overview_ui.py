"""One card per package definition and the shared removal confirmation."""

from html import escape
from urllib.parse import quote

from .model_form import dependent_brokers
from .workspace_ui import area_icon, help_button, workspace_dialog


def overview_tile(area, url, title, metadata, description, action):
    summary = (
        f'<span class="overview-description">{escape(description)}</span>' if description else ""
    )
    return (
        f'<a class="overview-tile ui-tile" href="{escape(url, quote=True)}">'
        f'<div class="overview-identity"><span class="overview-icon">{area_icon(area)}</span>'
        f"<h3>{escape(title)}</h3></div>{summary}{metadata}"
        f'<span class="overview-edit">{escape(action)} <span aria-hidden="true">→</span></span></a>'
    )


def overview_group(title, cards, empty, *, actions="", explanation="", show_count=True):
    count = f' <span class="overview-count">({len(cards)})</span>' if show_count else ""
    help_control = help_button(title, explanation) if explanation else ""
    body = (
        f'<div class="overview-grid">{"".join(cards)}</div>'
        if cards
        else f'<p class="overview-empty">{escape(empty)}</p>'
    )
    buttons = f'<div class="overview-actions">{actions}</div>' if actions else ""
    return (
        f'<section class="overview-group{" instance-group" if explanation else ""}" aria-label="{escape(title, quote=True)}">'
        f'<header class="overview-heading"><h2>{escape(title)}{count}</h2>{help_control}</header>{body}{buttons}</section>'
    )


def definition_actions(noun: str, form_id: str, *, saved: bool) -> str:
    """Footer controls for personal model and broker definitions."""
    label = escape(noun)
    remove = (
        f'<button type="button" class="ld-button ui-danger" data-dialog-open="remove-definition">Remove {label}</button>'
        if saved
        else ""
    )
    return (
        remove
        + f'<button type="submit" class="kg-primary" form="{escape(form_id, quote=True)}">Save {label}</button>'
    )


def removal_dialog(area, key, assistant, revision):
    """The form posts the version seen in this editor; a model used by a broker cannot be removed."""
    section = "modelProfiles" if area == "models" else "modelBrokers"
    label = assistant.get(section, {}).get(key, {}).get("label") or key
    cancel = '<button class="ld-button" type="button" data-dialog-close>Cancel</button>'
    dependencies = dependent_brokers(assistant, key) if area == "models" else []
    if dependencies:
        links = "".join(
            f'<li><a href="/brokers/edit/{quote(name, safe="")}">'
            f"{escape(assistant['modelBrokers'][name].get('label') or name)}</a></li>"
            for name in dependencies
        )
        body = f'<p class="block">Remove this model from the following brokers first.</p><ul>{links}</ul>'
        return workspace_dialog("remove-definition", "Remove from this package?", body, cancel)
    tip = " This also clears your personal default." if assistant.get("defaultModel") == key else ""
    retained = (
        "Provider keys stay in the local keys file."
        if area == "models"
        else "Routing prompt files stay in this folder."
    )
    body = (
        f'<form method="post" action="/{area}/remove" id="confirm-remove"><p class="block">'
        f"<strong>{escape(label)}</strong> will be removed from the open package.{tip} {retained}</p>"
        f'<input type="hidden" name="profile" value="{escape(key, quote=True)}">'
        f'<input type="hidden" name="revision" value="{escape(revision, quote=True)}"></form>'
    )
    return workspace_dialog(
        "remove-definition",
        "Remove from this package?",
        body,
        cancel
        + '<button class="ld-button ui-danger" type="submit" form="confirm-remove">Remove</button>',
    )
