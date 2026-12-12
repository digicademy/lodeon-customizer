"""Desktop Stories workspace and Git repository and destination dialogs."""

from functools import partial

from .desktop import layout, send_editor, send_html
from .form_fields import form_field
from .overview_ui import overview_tile
from .workspace_ui import area_icon, help_button, lead, workspace_dialog, workspace_footer


field = partial(form_field, workspace=True)


def checkbox(key, label, explanation):
    return (
        f'<div class="sync-check"><input type="checkbox" id="{key}" name="{key}">'
        f'<label for="{key}">{label}</label>{help_button(label, explanation)}</div>'
    )


def button(action, label, style="primary"):
    return (
        f'<button type="button" class="ld-button {style}" data-action="{action}">{label}</button>'
    )


def form_actions(remove, save):
    return (
        f'<div class="between sync-form-actions"><div>{button("remove", remove, "ui-danger")}</div>'
        f'<div class="dialog-footer">{button("cancel", "Cancel")}'
        f'<button type="submit" class="ld-button primary">{save}</button></div></div>'
    )


def repository_form():
    url = field(
        "repo-url",
        "Repository URL",
        "Paste the HTTPS project address of an existing GitLab repository.",
        kind="url",
        attrs='required placeholder="https://gitlab.example.org/team/stories"',
    )
    name = field(
        "repo-name",
        "Display name",
        "This name appears in each linked story’s sync settings and preview.",
        attrs='required placeholder="Team stories"',
    )
    credentials = field(
        "repo-credential",
        "Local credential",
        "The local app sends the token only to the GitLab host in the repository URL.",
        options={},
    )
    credential_name = field(
        "credential-name",
        "Credential name",
        "Give the token a name you will recognize for this GitLab server.",
        attrs='placeholder="Research project token"',
    )
    token = field(
        "credential-token",
        "GitLab token",
        "Use read_repository access to list branches. A push will need write_repository and branch permission. If the previous token is unavailable, saving a token reconnects this repository and clears its saved chat permissions.",
        kind="password",
        attrs='autocomplete="off" spellcheck="false" autocapitalize="none"',
    )
    remember = checkbox(
        "remember-token",
        "Remember token on this computer",
        "Your system credential store keeps the token for the next time you open the Customizer. Leaving this unchecked keeps the entered token for this session.",
    )
    return (
        f'<form id="repo-editor" method="dialog" autocomplete="off">{url}{name}{credentials}'
        f"<div data-new-credential>{credential_name}</div>{token}<div data-remember>{remember}</div>"
        f'<div class="tools">{button("test", "Test access")}<small class="kg-note" data-test-result role="status"></small></div>'
        '<p class="kg-note" data-consent-change hidden>Changing this connection turns off chat sharing for the linked stories. Review their sync settings to include chats again.</p>'
        f"{form_actions('Remove repository', 'Save repository')}</form>"
    )


def destination_form():
    repository = field(
        "dest-repo",
        "Repository",
        "Choose the repository for this story. Saving a different repository replaces the current link.",
        options={},
    )
    branch = field(
        "dest-branch",
        "Branch",
        "This branch receives your pushes and supplies updates to the Editor.",
        options={},
        attrs="required",
    )
    folder = field(
        "dest-folder",
        "Folder",
        "Enter a folder relative to the repository root, for example stories/catalogue. Stories sharing a branch need separate folders. Use . to give this story the whole branch.",
        attrs="required",
    )
    chats = checkbox(
        "dest-chats",
        "Include saved chats",
        "This choice covers conversations saved in the Editor and their tool evidence. Switching repository, branch or folder requires a fresh opt-in.",
    )
    html = checkbox(
        "dest-html",
        "HTML website",
        "Host the site/ folder on your own web server. Its index.html contains the authored story and omits saved chats. Views that require the instance use a saved view where available.",
    )
    archive = checkbox(
        "dest-zip",
        "Downloadable story ZIP",
        "Push story.lodeon.zip alongside the editable files. Recipients can import this archive into LODEON.",
    )
    return (
        '<p><strong data-story-title></strong></p><form id="destination-editor" method="dialog">'
        f'{repository}{branch}<p class="kg-note" data-branch-note hidden></p>{folder}{chats}'
        '<p class="kg-note" id="dest-chat-help" role="status"></p>'
        f"<fieldset><legend>Additional files on push</legend>{html}{archive}</fieldset>"
        f"{form_actions('Unlink repository', 'Save settings')}</form>"
    )


def open_story_form():
    branch = field(
        "open-branch",
        "Branch",
        "Choose the branch containing the saved story.",
        options={},
        attrs="required",
    )
    folder = field(
        "open-folder",
        "Story folder",
        "Use the folder that contains project.lodeon.json. Enter . for the repository root.",
        attrs='required placeholder="stories/catalogue"',
    )
    chats = checkbox(
        "open-chats",
        "Include saved chats from this revision",
        "Open the saved conversations and their tool evidence with this copy. Future syncs use the separate choice in Sync settings.",
    )
    return (
        "<form data-open-story><p><strong data-repository></strong></p>"
        f'{branch}{folder}{chats}<p class="kg-note" data-branch-note hidden>This repository has no listed branches.</p>'
        f'<div class="dialog-footer">{button("back", "Back to repositories")}'
        '<button type="submit" class="ld-button primary">Review story</button></div></form>'
    )


def review_row():
    choices = (
        ("skip", "Skip for now"),
        ("push", "Keep Editor version"),
        ("pull", "Use Git version"),
    )
    radios = "".join(
        f'<label><input type="radio" value="{value}">{label}</label>' for value, label in choices
    )
    return (
        '<li class="sync-review-row" data-review-row><div class="between"><strong data-title></strong><strong data-direction></strong></div>'
        '<p class="sync-review-path" data-path></p><p data-host class="small kg-note"></p><p data-effect></p>'
        '<p data-files hidden></p><ul data-changes class="sync-file-changes"></ul><p data-chat-effect></p>'
        "<p data-retained hidden><strong>Existing sync destination</strong><br><span></span></p>"
        '<label class="sync-include" hidden><input type="checkbox" data-include>Include in sync</label>'
        f"<fieldset data-version hidden><legend>Version to use {help_button('Version to use', 'Keep Editor version replaces the story in Git. Use Git version replaces the Editor copy. Skip for now keeps both copies.')}</legend>{radios}</fieldset></li>"
    )


def author_fields():
    name = field(
        "commit-name",
        "Commit name",
        "Readers of this Git repository see this name in its history. The Customizer remembers it for this Git credential.",
        attrs="required",
    )
    email = field(
        "commit-email",
        "Commit email",
        "Use the address you want readers to see. You can use your GitLab private commit email address.",
        kind="email",
        attrs="required",
    )
    return (
        '<fieldset class="sync-author-fields"><legend></legend><div class="between" data-author-line hidden><span data-author></span>'
        f"{button('edit-author', 'Edit commit identity')}</div><div data-identity>{name}{email}</div></fieldset>"
    )


def review_form():
    message = field(
        "commit-message",
        "Commit message",
        "This message appears in Git for every push you confirm here.",
        attrs="required disabled",
    )
    return (
        '<form data-review-form><p class="small kg-note" data-summary role="status">Reading the Editor and Git…</p>'
        f"{button('retry', 'Review again')}"
        '<ul class="sync-review-list" data-review-rows></ul>'
        f"<div data-commit hidden>{message}<div data-authors></div></div>"
        f'<div class="dialog-footer">{button("cancel", "Cancel")}'
        '<button type="submit" class="ld-button primary" data-apply hidden>Confirm sync</button></div></form>'
    )


def dialogs():
    repository_list = (
        '<p>Choose the Git repositories you use for stories.</p><ul class="sync-repo-list"></ul>'
        '<p class="kg-note" data-empty>Add a repository to use it in a story’s sync settings.</p>'
        f'<div class="dialog-footer">{button("add", "Add repository")}</div>'
    )
    needs_repo = (
        "<p><strong data-story-title></strong></p><p>Add a Git repository, then choose its branch and story folder.</p>"
        f'<div class="dialog-footer">{button("add", "Add repository")}</div>'
    )
    confirm = (
        f'<p data-confirm></p><div class="dialog-footer">{button("cancel", "Cancel")}'
        f"{button('confirm', 'Remove', 'ui-danger')}</div>"
    )
    views = {
        "repositories": repository_list,
        "repository": repository_form(),
        "needs-repository": needs_repo,
        "destination": destination_form(),
        "confirm": confirm,
        "open": open_story_form(),
        "review": review_form(),
    }
    templates = "".join(
        f'<template id="sync-{key}"><div>{body}</div></template>' for key, body in views.items()
    )
    dialog = workspace_dialog(
        "sync-dialog",
        "Repositories",
        '<div class="feedback sync-progress" data-sync-progress role="status" tabindex="-1" hidden>'
        '<progress aria-hidden="true"></progress><strong></strong></div>'
        '<p class="feedback error" data-sync-error role="alert" tabindex="-1" hidden></p>'
        f"<div data-reload-settings hidden>{button('reload', 'Reload settings')}</div>"
        "<div data-sync-body></div>",
    )
    return (
        templates + f'<template id="sync-review-row">{review_row()}</template>'
        f'<template id="sync-review-author">{author_fields()}</template>' + dialog
    )


def stories_page(handler):
    if handler.path == "/stories":
        tile = overview_tile(
            "git-sync",
            "/stories/git-sync",
            "Git sync",
            "",
            "Back up stories to Git, bring changes back into the Editor and export a website or ZIP.",
            "Open Git sync",
        )
        heading = lead("Stories", "Choose a tool for the stories you write in the Editor.")
        body = f'<div class="story-sync-page">{heading}<div class="overview-grid" aria-label="Story tools">{tile}</div></div>'
        return send_html(
            handler, layout(body, server=handler.server, area="stories", title="Stories")
        )

    heading = lead(
        "Git sync",
        "Choose a repository for each story. Review what will change before you push to Git or pull into the Editor.",
    )
    help_control = help_button(
        "Story list",
        "The gear sets a story’s repository, branch and folder. Use the two arrows to review one story, or Sync all stories to choose among all linked stories. Review the files and saved chats before confirming. To open a story for the first time, choose Repositories.",
    )
    body = (
        f'<div class="story-sync-page">{heading}<section class="setting-box" aria-labelledby="sync-list-title">'
        f'<header class="ui-section-heading"><div class="titleline"><h2 id="sync-list-title">Story list</h2>{help_control}</div>'
        '<div class="tools"><button type="button" class="ld-button primary" data-repositories aria-haspopup="dialog">Repositories</button>'
        '<button type="button" class="ld-button primary" data-sync-all aria-haspopup="dialog" disabled>Sync all stories</button></div></header>'
        '<div data-editor-stories><div class="sync-empty" role="status"><h3>Loading Editor stories…</h3><p></p></div>'
        '<table class="sync-stories" aria-labelledby="sync-list-title" hidden><thead><tr>'
        '<th scope="col">Story</th><th scope="col">Repository · Branch / Folder</th><th scope="col">Saved chats</th>'
        '<th scope="col">Status</th><th scope="col">Actions</th></tr></thead><tbody></tbody></table>'
        '<template><tr class="sync-story"><th scope="row"></th><td class="sync-location"></td><td></td><td class="sync-state"></td>'
        '<td><div class="tools sync-row-actions"><button type="button" class="ld-icon-button" aria-haspopup="dialog"></button>'
        f'<button type="button" data-review class="ld-icon-button" aria-haspopup="dialog" hidden>{area_icon("git-sync")}</button></div></td></tr></template>'
        f"</div></section>{dialogs()}</div>"
    )
    scripts = (
        "workspace-icons.js",
        "stories-repositories.js",
        "stories-destinations.js",
        "stories-review-rows.js",
        "stories-confirmation.js",
        "stories-review.js",
        "stories-list.js",
    )
    return send_editor(
        handler,
        body,
        200,
        area="stories",
        title="Git sync",
        footer=workspace_footer(""),
        scripts=scripts,
    )
