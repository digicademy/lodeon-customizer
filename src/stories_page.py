"""Desktop Stories workspace and Git sync list view."""

from .desktop import layout, send_editor, send_html
from .overview_ui import overview_tile
from .workspace_ui import help_button, lead


def stories_page(handler):
    if handler.path == "/stories":
        tile = overview_tile("git-sync", "/stories/git-sync", "Git sync", "",
                             "Back up stories to Git, bring changes back into the Editor and export a website or ZIP.",
                             "Open Git sync")
        heading = lead("Stories", "Choose a tool for the stories you write in the Editor.")
        body = f'<div class="story-sync-page">{heading}<div class="overview-grid" aria-label="Story tools">{tile}</div></div>'
        return send_html(handler, layout(body, server=handler.server, area="stories", title="Stories"))

    heading = lead("Git sync", "Choose a repository for each story. Review what will change before you push to Git or pull into the Editor.")
    help_control = help_button("Editor stories", "This list shows the saved stories in the connected Editor’s story picker, including closed stories. Repository settings and transfers will be available in a later step.")
    body = (f'<div class="story-sync-page">{heading}<section class="setting-box" aria-labelledby="sync-list-title">'
            f'<header class="ui-section-heading"><div class="titleline"><h2 id="sync-list-title">Editor stories</h2>{help_control}</div>'
            '<div class="tools"><button type="button" class="ld-button primary" disabled title="Repository management will be available in a later step.">Repositories</button>'
            '<button type="button" class="ld-button primary" disabled title="Batch sync will be available in a later step.">Sync all stories</button></div></header>'
            '<div data-editor-stories><div class="sync-empty" role="status"><h3>Loading Editor stories…</h3><p></p></div>'
            '<table class="sync-stories" aria-labelledby="sync-list-title" hidden><thead><tr>'
            '<th scope="col">Story</th><th scope="col">Repository · Branch / Folder</th><th scope="col">Saved chats</th>'
            '<th scope="col">Status</th><th scope="col">Actions</th></tr></thead><tbody></tbody></table>'
            '<template><tr class="sync-story"><th scope="row"></th><td class="sync-location">No repository selected</td>'
            '<td></td><td class="sync-state"></td><td><div class="tools sync-row-actions">'
            '<button type="button" class="ld-icon-button" disabled></button></div></td></tr></template>'
            '</div></section></div>')
    return send_editor(handler, body, 200, area="stories", title="Git sync", scripts=("workspace-icons.js", "stories-list.js"))
