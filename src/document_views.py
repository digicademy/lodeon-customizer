"""Graph-scoped source cards and connection dialogs for the local desktop."""

import json
from functools import partial
from html import escape

from .form_fields import form_field
from .workspace_ui import help_button, lead, workspace_dialog


NAMES = {"ragflow": "RAGFlow", "zotero": "Zotero"}
field = partial(form_field, workspace=True)


def button(label, action, attrs=""):
    return f'<button type="button" class="ld-button primary" data-doc-action="{action}" {attrs}>{label}</button>'


def source_card(kind, source):
    name = NAMES[kind]
    rag = kind == "ragflow"
    help_text = (
        "Connect directly to a RAGFlow server with your own API key. Choose the dataset to browse."
        if rag
        else "Browse a whole Zotero library or one collection. Public bibliographic records can be read without a key."
    )
    if source:
        count = source.get("count")
        noun = "document" if rag else "item"
        count_text = f"{count} {noun}{'' if count == 1 else 's'} · " if count is not None else ""
        location = (
            source["server"]
            if rag
            else (
                f"{'Group' if source['libraryType'] == 'groups' else 'Personal'} library {source['libraryId']}"
            )
        )
        detail = f"<strong>{escape(source['label'])}</strong><small>{count_text}{escape(location)}</small>"
        status = "Connected" if source["ready"] else "Saved"
        actions = button(
            "Browse documents" if rag else "Browse library", "browse", 'aria-haspopup="dialog"'
        )
        actions += (
            f'<button type="button" class="ld-icon-button" data-doc-action="configure" aria-haspopup="dialog" '
            f'title="Edit {name} connection" aria-label="Edit {name} connection"><span data-doc-gear></span></button>'
        )
    else:
        status = "Not connected"
        detail = (
            "<p>Choose a dataset to browse its documents and indexing status.</p>"
            if rag
            else "<p>Open a personal or group library to browse references and attachments.</p>"
        )
        actions = button(f"Connect {name}", "configure", 'aria-haspopup="dialog"')
    return (
        f'<section class="setting-box doc-source" data-doc-source="{kind}" aria-label="{name}">'
        f'<header class="ui-section-heading"><div class="titleline"><h2>{name}</h2>{help_button(name, help_text)}</div>'
        f'<span class="doc-chip" data-ready="{str(status == "Connected").lower()}">{status}</span></header>'
        f'<div class="setting-content"><div class="doc-source-detail">{detail}</div><div class="tools">{actions}</div></div></section>'
    )


def connection_dialog(kind, source):
    rag = kind == "ragflow"
    name = NAMES[kind]
    current = source or {}
    if rag:
        address = field(
            "doc-server",
            "Server URL",
            "Enter the RAGFlow server address reachable from this computer.",
            value=current.get("server", ""),
            kind="url",
            attrs='required placeholder="https://ragflow.example.org"',
        )
    else:
        address = field(
            "doc-library-type",
            "Library",
            "Choose whether the library belongs to a person or a group.",
            options={"users": "Personal library", "groups": "Group library"},
            value=current.get("libraryType", "groups"),
        )
        address += field(
            "doc-library-id",
            "Library ID",
            "For a group, use the number in its Zotero group address. For a personal library, use the user ID in your Zotero account’s API settings.",
            value=current.get("libraryId", ""),
            attrs='required inputmode="numeric" pattern="[0-9]+"',
        )
        address += field(
            "doc-public",
            "Read public metadata without a key",
            "Choose this for a publicly readable library. Private libraries require a Zotero API key with library access.",
            kind="checkbox",
            attrs="checked" if current.get("public") else "",
        )
    key_help = (
        f"Enter your personal {name} API key. "
        "When editing the same connection, leave this field empty to keep its key."
    )
    credentials = field(
        f"{kind}-key",
        "API key",
        key_help,
        kind="password",
        attrs='autocomplete="off" spellcheck="false" autocapitalize="none"',
    )
    remember = field(
        f"{kind}-remember",
        "Remember key on this computer",
        "Use the operating system’s credential store to keep this key after quitting. Otherwise it lasts for this app session.",
        kind="checkbox",
        attrs="checked" if current.get("remember") else "",
    )
    target_label = "Dataset" if rag else "Collection"
    target = field(
        f"{kind}-target",
        target_label,
        "Choose the dataset whose documents you want to browse."
        if rag
        else "Choose the whole library or a collection and its direct members.",
        options={},
    )
    form_id = f"doc-form-{kind}"
    content = (
        f'<form id="{form_id}" method="dialog" autocomplete="off">'
        '<p class="feedback error" data-doc-error role="alert" tabindex="-1" hidden></p>'
        f"{address}<div data-private-key>{credentials}{remember}</div>"
        f'<div class="tools doc-test">{button("Test connection", "test")}<small class="kg-note" data-doc-result role="status"></small></div>'
        f"<div data-target hidden>{target}</div></form>"
    )
    actions = button("Disconnect", "disconnect", "hidden" if not source else "") + button(
        "Cancel", "close"
    )
    actions += (
        f'<button class="ld-button primary" type="submit" form="{form_id}" data-doc-action="save" disabled>'
        f"{'Use dataset' if rag else 'Use library'}</button>"
    )
    return workspace_dialog(
        f"doc-settings-{kind}", ("Edit " if source else "Connect ") + name, content, actions
    )


def document_workspace(sources, address, context, pending=None):
    # Only public form values belong in the local DOM. Credentials stay in the app.
    keys = ("revision", "server", "libraryType", "libraryId", "public", "target", "label")
    settings = {
        kind: {k: entry[k] for k in keys if k in entry} if entry else None
        for kind, entry in sources.items()
    }
    cards = "".join(source_card(kind, sources[kind]) for kind in NAMES)
    dialogs = "".join(connection_dialog(kind, sources[kind]) for kind in NAMES)
    dialogs += workspace_dialog(
        "doc-browse",
        "Documents",
        '<p class="feedback error" data-doc-error role="alert" tabindex="-1" hidden></p>'
        '<p class="kg-note" data-doc-result role="status"></p><div data-doc-records></div>',
        button("Done", "close"),
    )
    dialogs += workspace_dialog(
        "doc-review",
        "Review sync",
        '<p class="feedback error" data-doc-error role="alert" tabindex="-1" hidden></p>'
        '<dl class="policy-facts"><div><dt>RAGFlow dataset</dt><dd data-doc-target="ragflow"></dd></div>'
        '<div><dt>Zotero library or collection</dt><dd data-doc-target="zotero"></dd></div></dl>'
        '<p class="doc-review-summary" data-doc-result role="status" aria-live="polite" tabindex="-1"></p>'
        '<progress class="doc-sync-progress" data-doc-progress aria-label="Entries completed" hidden></progress>'
        '<ul class="doc-review-list" data-doc-rows></ul>',
        button("Cancel", "close")
        + button("Review again", "review-again", "hidden")
        + button("Apply selected changes", "review-apply", "disabled hidden"),
    )
    ready = pending or all(source and source["ready"] for source in sources.values())
    preview_attrs = 'aria-describedby="doc-preview-hint" aria-haspopup="dialog"' + (
        "" if ready else " disabled"
    )
    sync = (
        '<section class="setting-box"><header class="ui-section-heading"><h2>Sync</h2>'
        + help_button(
            "Sync",
            "Review changes by entry. You can update its catalogue fields independently of its file. Choose Check original to read that entry’s file when its contents need verification. Closing the dialog pauses a sync after the current entry. Choose Resume sync to continue.",
        )
        + '</header><div class="setting-content doc-sync-action"><p id="doc-preview-hint">Compare the selected dataset and library.</p>'
        + button("Resume sync" if pending else "Preview sync", "preview", preview_attrs)
        + "</div></section>"
    )
    heading = lead(
        "RAGFlow",
        "Browse RAGFlow documents or Zotero references. Connect both to review changes between them.",
    )
    return (
        f'{heading}<div class="doc-workspace" data-doc-url="{escape(address, quote=True)}" data-context="{escape(context, quote=True)}" '
        f'data-sources="{escape(json.dumps(settings), quote=True)}" data-pending="{str(bool(pending)).lower()}">'
        '<p class="feedback" data-doc-notice role="status" hidden></p>'
        f'<div class="doc-sources">{cards}</div>{sync}{dialogs}</div>'
    )
