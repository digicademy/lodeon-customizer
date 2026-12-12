// Join the live picker rows with settings kept on this computer.
(() => {
  const list = document.querySelector("[data-editor-stories]");
  const table = list.querySelector("table");
  const empty = list.querySelector(".sync-empty");
  const rowTemplate = list.querySelector("template");
  rowTemplate.content.querySelector("button").innerHTML = workspaceUiIcon("settings");
  const repositoriesButton = document.querySelector("[data-repositories]");
  const syncAll = document.querySelector("[data-sync-all]");
  const dialog = document.getElementById("sync-dialog");
  const body = dialog.querySelector("[data-sync-body]");
  const errorNote = dialog.querySelector("[data-sync-error]");
  const progress = dialog.querySelector("[data-sync-progress]");
  const reload = dialog.querySelector("[data-reload-settings]");
  const closeButton = dialog.querySelector("[data-dialog-close]");
  const instance = document.querySelector("[data-connection-status]").dataset.instance;
  const messages = {
    disconnected: [
      "Editor disconnected",
      "Open the Editor and connect through Settings → Customize Workbench to see its stories."
    ],
    unavailable: [
      "Editor story list unavailable",
      "The saved stories could not be read from the connected Editor."
    ],
    ready: ["No saved stories", "Save a story in the connected Editor to see it here."]
  };
  let status = "disconnected",
    stories = [],
    snapshot,
    lastRoster,
    settingsRead = 0;
  let launchId = 0,
    selectedStory,
    rowsShown,
    settingsProblem = false,
    reviewing = false,
    reviewId;

  function element(tag, text, className = "") {
    const node = document.createElement(tag);
    node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function notify(message, alsoInDialog = false) {
    document.getElementById("footnote").textContent = message;
    if (alsoInDialog && dialog.open) {
      const notice = element("p", message, "kg-note");
      notice.setAttribute("role", "status");
      body.prepend(notice);
    }
  }
  function storyButton(id) {
    return Array.from(table.tBodies[0].rows)
      .find((row) => row.dataset.story === id)
      ?.querySelector("button");
  }
  function render() {
    const view = JSON.stringify([
      status,
      stories,
      snapshot?.repositories,
      snapshot?.destinations,
      settingsProblem
    ]);
    if (rowsShown === view) return;
    rowsShown = view;
    const focused = document.activeElement?.closest("tr[data-story]")?.dataset.story;
    const rows = stories.map((story) => {
      const row = rowTemplate.content.firstElementChild.cloneNode(true);
      row.dataset.story = story.id;
      row.cells[0].textContent = story.title;
      const target =
        snapshot && Object.hasOwn(snapshot.destinations, story.id) ? snapshot.destinations[story.id] : null;
      const repo = target && snapshot.repositories.find((item) => item.id === target.repo);
      if (repo) {
        row.cells[1].append(
          element("strong", repo.name),
          " · " + target.branch,
          element("small", target.folder)
        );
        row.cells[2].append(
          element("span", "Saved chats ", "sync-mobile-label"),
          element("span", target.chats ? "Included" : "Off", "sync-chip")
        );
        row.cells[3].textContent = target.pending
          ? "Check last push"
          : target.lastCommit
            ? "Last sync " + target.lastCommit.slice(0, 8)
            : "First sync";
        const sync = row.querySelector("[data-review]");
        sync.hidden = false;
        sync.title = "Review sync for " + story.title;
        sync.setAttribute("aria-label", sync.title);
        sync.onclick = () => openWorkspace(story.id, true);
      } else {
        row.cells[1].textContent = settingsProblem
          ? "Settings unavailable"
          : snapshot
            ? "No repository selected"
            : "Loading settings…";
      }
      const gear = row.querySelector("button");
      gear.title = "Sync settings for " + story.title;
      gear.setAttribute("aria-label", gear.title);
      gear.onclick = () => openWorkspace(story.id);
      return row;
    });
    table.tBodies[0].replaceChildren(...rows);
    syncAll.disabled = !rows.some((row) => !row.querySelector("[data-review]").hidden);
    table.hidden = rows.length === 0;
    empty.hidden = !table.hidden;
    if (table.hidden) {
      const [heading, explanation] = messages[status];
      empty.querySelector("h3").textContent = heading;
      empty.querySelector("p").textContent = explanation;
    }
    if (focused) storyButton(focused)?.focus();
  }
  async function request(path, fields) {
    const options = { mode: "same-origin", redirect: "error", cache: "no-store" };
    if (fields)
      Object.assign(options, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(fields)
      });
    let response, result;
    try {
      response = await fetch("/stories/" + path, options);
      result = await response.json();
    } catch {
      throw new Error("The local Customizer could not be reached. Try again after checking the connection.");
    }
    if (!response.ok)
      throw Object.assign(new Error(result.error || "The settings could not be read or saved."), {
        status: response.status
      });
    return result;
  }
  function checkInstance(result) {
    if (result.instance !== instance)
      throw new Error("The selected Editor instance changed. Reload this page to open its settings.");
  }
  function useSnapshot(result) {
    snapshot = result;
    settingsProblem = false;
    render();
  }
  async function readSettings() {
    const sequence = ++settingsRead;
    try {
      const result = await request("settings");
      checkInstance(result);
      if (sequence === settingsRead) useSnapshot(result);
      return snapshot || result;
    } catch (error) {
      if (sequence === settingsRead) {
        settingsProblem = true;
        snapshot = undefined;
        render();
      }
      throw error;
    }
  }
  async function save(path, fields) {
    const result = await request(path, fields);
    checkInstance(result);
    if (path === "confirm-all" && !result.revision) {
      readSettings().catch(() => {});
    } else {
      ++settingsRead;
      useSnapshot(result);
    }
    return result;
  }
  function clone(template) {
    const view = document.getElementById("sync-" + template).content.firstElementChild.cloneNode(true);
    for (const tip of view.querySelectorAll("[data-help-text]")) {
      tip.removeAttribute("aria-haspopup");
      tip.setAttribute("aria-expanded", "false");
    }
    return view;
  }
  function show(template, title) {
    const view = clone(template);
    body.replaceChildren(view);
    dialog.querySelector("h2").textContent = title;
    errorNote.hidden = true;
    errorNote.textContent = "";
    reload.hidden = true;
    if (!dialog.open) dialog.showModal();
    else dialog.querySelector("[data-dialog-close]").focus();
    return view;
  }
  function showFeedback(node) {
    node.hidden = false;
    node.focus({ preventScroll: true });
    dialog.scrollTop = 0;
  }
  function reportError(message) {
    errorNote.textContent = message;
    showFeedback(errorNote);
  }
  async function run(view, operation, done, { allowCancel = false } = {}) {
    if (view.inert || view.hasAttribute("aria-busy")) return;
    view.inert = !allowCancel;
    view.setAttribute("aria-busy", "true");
    errorNote.hidden = true;
    let stale = false;
    try {
      const result = await operation();
      if (dialog.open && view.isConnected) {
        view.inert = false;
        done(result);
      }
    } catch (error) {
      if (dialog.open && view.isConnected) {
        stale = error.status === 409;
        reload.hidden = !stale;
        reportError(error.message);
      }
    } finally {
      view.inert = stale;
      view.removeAttribute("aria-busy");
    }
  }
  async function applyReviewed(view, label, operation, done) {
    // Keep the outcome visible after the user has authorized the transfers.
    closeButton.disabled = true;
    progress.querySelector("strong").textContent = label;
    showFeedback(progress);
    try {
      await run(view, operation, done);
    } finally {
      progress.hidden = true;
      closeButton.disabled = false;
    }
  }
  dialog.addEventListener("cancel", (event) => {
    if (closeButton.disabled) event.preventDefault();
  });
  dialog.addEventListener(
    "click",
    (event) => {
      if (closeButton.disabled && event.target === dialog) event.stopImmediatePropagation();
    },
    true
  );
  function confirmRemoval(title, explanation, back, operation, done) {
    const view = show("confirm", title);
    view.querySelector("[data-confirm]").textContent = explanation;
    view.querySelector('[data-action="cancel"]').onclick = back;
    view.querySelector('[data-action="confirm"]').onclick = () => run(view, operation, done);
  }
  const ui = {
    element,
    clone,
    show,
    run,
    applyReviewed,
    request,
    save,
    confirmRemoval,
    notify,
    reportError,
    close: () => dialog.close(),
    connected: () => status === "ready",
    beginReview() {
      releasePreview();
      reviewId = crypto.randomUUID();
      return reviewId;
    },
    releasePreview
  };

  function releasePreview() {
    if (reviewId) request("cancel-review", { reviewId }).catch(() => {});
    reviewId = undefined;
  }
  async function openWorkspace(storyId, preview = false) {
    releasePreview();
    const sequence = ++launchId;
    selectedStory = storyId;
    reviewing = preview;
    try {
      const settings = await readSettings();
      if (sequence !== launchId) return;
      if (storyId === undefined && preview) {
        showStoryReview(ui, { revision: settings.revision }, "", () => openWorkspace(undefined, true));
      } else if (storyId === undefined) showStoryRepositories(ui, settings);
      else {
        const story = stories.find((item) => item.id === storyId);
        if (story && preview) {
          showStoryReview(ui, { storyId: story.id, revision: settings.revision }, story.title, () =>
            openWorkspace(story.id, true)
          );
        } else if (story) showStoryDestination(ui, settings, story);
      }
    } catch (error) {
      if (sequence !== launchId) return;
      if (dialog.open) reportError(error.message);
      else notify(error.message);
    }
  }
  repositoriesButton.onclick = () => openWorkspace();
  syncAll.onclick = () => openWorkspace(undefined, true);
  reload.querySelector("button").onclick = () => openWorkspace(selectedStory, reviewing);
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    ++launchId;
    releasePreview();
    body.replaceChildren(); // Release unsaved password fields as soon as the dialog closes.
    const gear = storyButton(selectedStory);
    (
      (reviewing &&
        (gear?.parentNode.querySelector("[data-review]:not([hidden])") || (!syncAll.disabled && syncAll))) ||
      gear ||
      repositoriesButton
    ).focus();
    selectedStory = undefined;
    reviewing = false;
  });
  window.addEventListener("pagehide", releasePreview);
  list.addEventListener("stories-status", (event) => {
    const state = event.detail;
    status = state && Object.hasOwn(messages, state.status) ? state.status : "unavailable";
    stories = status === "ready" ? state.stories : [];
    for (const open of body.querySelectorAll("[data-open-from-git]")) open.disabled = !ui.connected();
    if (reviewId && !ui.connected() && dialog.open && !closeButton.disabled) dialog.close();
    if (selectedStory !== undefined && !stories.some((story) => story.id === selectedStory)) {
      ++launchId;
      if (dialog.open && !closeButton.disabled) dialog.close();
      selectedStory = undefined;
    }
    render();
    const ids = JSON.stringify([status, stories.map((story) => story.id)]);
    if (lastRoster === ids) return;
    lastRoster = ids;
    // readSettings marks rows unavailable on failure. Opening the gear retries the read.
    readSettings().catch(() => {});
  });
})();
