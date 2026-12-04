/* The Stories design review shares the approved navigation, theme and dialogs. */
(() => {
  "use strict";
  areaNames.stories = "Stories";
  paths.stories = "M3 4.5q5-1.6 9 1q4-2.6 9-1v14q-5-1.6-9 1q-4-2.6-9-1z M12 5.5v14";
  paths.gitSync = "M4 8h15l-4-4 M20 16H5l4 4";
  const demoInstance = instanceUrl;
  let permitted = true;
  const state = {
    repositories: [
      {id: "team", name: "Private team archive", url: "https://gitlab.example.org/research/team-archive", branches: ["main", "review"]},
      {id: "public", name: "Public stories", url: "https://gitlab.example.org/publishing/stories", branches: ["main", "drafts"]}
    ],
    stories: [
      {id: "harbour", title: "Harbour collections", savedChatCount: 2, target:
        {repo: "public", branch: "main", folder: "stories/harbour", chats: false, previousChats: false,
          html: true, zip: true, previousHtml: false, previousZip: false,
          status: "push", changes: ["Updated introduction", "Added harbour-map.jpg"]}},
      {id: "music", title: "Music manuscripts", savedChatCount: 1, target:
        {repo: "public", branch: "main", folder: "stories/manuscripts", chats: false, previousChats: false,
          html: false, zip: false, previousHtml: false, previousZip: false,
          status: "pull", changes: ["Updated catalogue entry", "Added score-cover.jpg"]}},
      {id: "exhibition", title: "Exhibition notes", savedChatCount: 1, target:
        {repo: "team", branch: "review", folder: "stories/exhibition", chats: true, previousChats: true,
          html: false, zip: false, previousHtml: false, previousZip: false, remoteChatCount: 0,
          status: "conflict", editorChange: "Added a curator’s note.", gitChange: "Replaced the opening paragraph."}},
      {id: "artists", title: "Artist registers", savedChatCount: 0, target: null}
    ]
  };
  const statusLabels = {push: "Editor changed", pull: "Git changed", current: "Up to date", new: "First sync", conflict: "Both changed"};
  const available = () => connected && permitted && instanceUrl === demoInstance;

  function button(label, action, attrs = "") {
    return '<button type="button" class="ld-button primary" data-sync-action="' + action + '" ' + attrs + '>' + label + '</button>';
  }

  function rowAction(action, label, symbol) {
    return '<button type="button" class="ld-icon-button" data-sync-action="' + action +
      '" aria-haspopup="dialog" aria-label="' + E(label) + '" title="' + E(label) + '">' + symbol + '</button>';
  }

  function storiesHome() {
    const tile = overviewTile("stories/git-sync", "gitSync", "Git sync", "",
      "Back up stories to Git, bring changes back into the Editor and export a website or ZIP.", "Open Git sync");
    const hub = '<div class="overview-grid" aria-label="Story tools">' + tile + '</div>';
    return ['<div class="story-sync-page">' + lead("Stories", "Choose a tool for the stories you write in the Editor.") + hub +
      '</div>', setFooter('Design preview · Sample data')];
  }

  function storyRow(story) {
    const target = story.target;
    const repo = target && state.repositories.find(item => item.id === target.repo);
    const location = repo ? '<strong>' + E(repo.name) + '</strong> · ' + E(target.branch) + '<small>' + E(target.folder) +
      '</small>' : 'No repository selected';
    const settings = rowAction("destination", "Sync settings for " + story.title, qbUiIcon("settings"));
    const sync = target ? rowAction("review", "Review sync for " + story.title, icon("gitSync")) : '';
    return '<tr class="sync-story" data-story="' + E(story.id) + '"><th scope="row">' + E(story.title) +
      '</th><td class="sync-location">' + location + '</td><td>' + (target ? '<span class="sync-mobile-label">Saved chats </span>' +
      '<span class="sync-chip">' + (target.chats ? 'Included' : 'Off') + '</span>' : '') + '</td><td class="sync-state">' +
      (target ? E(statusLabels[target.status]) : '') + '</td><td><div class="tools sync-row-actions">' + settings + sync + '</div></td></tr>';
  }

  function page() {
    const toolbar = '<div class="tools">' + button('Repositories', 'repositories') +
      button('Sync all stories', 'all', available() && state.stories.some(story => story.target) ? '' : 'disabled') + '</div>';
    let list;
    if (available()) {
      list = '<table class="sync-stories" aria-labelledby="sync-list-title"><thead><tr>' +
        ['Story', 'Repository · Branch / Folder', 'Saved chats', 'Status', 'Actions'].map(label =>
          '<th scope="col">' + label + '</th>').join('') + '</tr></thead><tbody>' +
        state.stories.map(storyRow).join('') + '</tbody></table>';
    } else {
      const disconnected = !connected;
      list = '<div class="sync-empty"><h3>' + (disconnected ? 'Editor disconnected' : 'Story transfer unavailable') + '</h3><p>' +
        (disconnected ? 'Open the Editor and connect through Settings → Customize Workbench to see its stories.' :
        'This connection does not have permission to transfer stories. Your repository settings are available on this computer.') + '</p></div>';
    }
    return ['<div class="story-sync-page">' + lead("Git sync", "Choose a repository for each story. Review what will change before you push to Git or pull into the Editor.") +
      '<section class="setting-box" aria-labelledby="sync-list-title"><header class="ui-section-heading"><div class="titleline"><h2 id="sync-list-title">Editor stories</h2>' +
      info("Editor stories", "The gear sets a story’s repository, branch and folder. The two arrows let you review a push from the Editor to Git or a pull from Git into the Editor. If both copies changed, choose which version to keep. Sync all stories opens the review for every linked story. Confirm sync applies the selected changes.") + '</div>' +
      toolbar + '</header>' + list + '</section></div>',
      setFooter('Design preview · Sample data resets on reload.',
        '<span class="sync-demo-tools"><small>Mockup only</small><button type="button" class="sync-demo-link" data-sync-action="simulate">Simulate connection</button></span>')];
  }

  function modal(title, body, mount) {
    dlg.classList.add("sync-dialog");
    dialog(title, body);
    if (mount) mount(dlg);
  }
  dlg.addEventListener("close", () => dlg.classList.remove("sync-dialog"));

  function simulateConnection() {
    const mode = connected ? (permitted ? "allowed" : "denied") : "offline";
    const examples = [["allowed", "Connected · Story transfer allowed"], ["offline", "Editor disconnected"],
      ["denied", "Connected · Story transfer unavailable"]];
    modal("Simulate connection", '<p>Choose an example to see how the story list responds when the Editor disconnects or the instance withholds story access.</p><form><fieldset><legend>Example Editor connection</legend>' +
      examples.map(([value, name]) => '<label class="sync-setting"><input type="radio" name="mode" value="' + value + '"' +
        (value === mode ? ' checked' : '') + '> ' + name + '</label>').join('') +
      '</fieldset><div class="dialog-footer"><button type="submit" class="ld-button primary">Show example</button></div></form>', dialogEl => {
      dialogEl.querySelector("form").onsubmit = event => {
        event.preventDefault();
        const selected = new FormData(event.currentTarget).get("mode");
        permitted = selected !== "denied";
        instanceUrl = demoInstance;
        $("#field-instance").value = demoInstance;
        dlg.close();
        if (connected !== (selected !== "offline")) $("[data-instance][data-state]").click();
        else render();
      };
    });
  }

  function openFromGit(repoId) {
    if (!available()) return;
    const repo = state.repositories.find(item => item.id === repoId);
    const alreadyOpen = state.stories.some(story => story.id === "reading-room");
    modal("Open story from Git", '<p>' + E(repo.name) + ' · ' + E(repo.branches[0]) + ' / stories/reading-room</p>' +
      '<h3>Reading room catalogue</h3><p>' + (alreadyOpen ? 'This story is already in your Editor.' :
        'Open the example story and its assets in your Editor. Choose a repository later in Sync settings.') + '</p>' +
      (alreadyOpen ? '' : '<div class="fl"><label class="sync-setting"><input type="checkbox" name="importChats"> Include saved chats from this revision</label>' +
        info("Include saved chats from this revision", "Open the saved conversations and their tool evidence with this copy. Sharing chats in future syncs is a separate choice in this story’s sync settings.") + '</div>') +
      '<div class="dialog-footer">' + button('Back to repositories', 'back') + (alreadyOpen ? '' :
        button('Open in Editor', 'open')) + '</div>', dialogEl => {
      dialogEl.querySelector('[data-sync-action="back"]').onclick = () => StorySyncForms.repositories(app);
      const openButton = dialogEl.querySelector('[data-sync-action="open"]');
      if (openButton) openButton.onclick = () => {
        if (!available()) return;
        state.stories.push({id: "reading-room", title: "Reading room catalogue",
          savedChatCount: dialogEl.querySelector('[name="importChats"]').checked ? 1 : 0, target: null});
        dlg.close(); render(); msg("Reading room catalogue opened in the example Editor.");
      };
    });
  }

  const app = {state, esc: E, connected: available, refresh: render, notify: msg, close: () => dlg.close(), modal, openFromGit};
  main.addEventListener("click", event => {
    const control = event.target.closest("[data-sync-action]");
    if (!control || current !== "stories") return;
    const story = state.stories.find(item => item.id === control.closest("[data-story]")?.dataset.story);
    switch (control.dataset.syncAction) {
      case "repositories": StorySyncForms.repositories(app); break;
      case "simulate": simulateConnection(); break;
      case "destination": if (story) StorySyncForms.destination(app, story); break;
      case "review": if (story) StorySyncPreview.open(app, story.id); break;
      case "all": StorySyncPreview.open(app); break;
    }
  });
  window.StorySync = {home: storiesHome, page};
})();
