// Render the live picker rows delivered by the desktop connection-status refresh.
(() => {
  const list = document.querySelector("[data-editor-stories]");
  const table = list.querySelector("table");
  const empty = list.querySelector(".sync-empty");
  const template = list.querySelector("template");
  template.content.querySelector("button").innerHTML = workspaceUiIcon("settings");
  const messages = {
    disconnected: ["Editor disconnected", "Open the Editor and connect through Settings → Customize Workbench to see its stories."],
    unavailable: ["Editor story list unavailable", "The saved stories could not be read from the connected Editor."],
    ready: ["No saved stories", "Save a story in the connected Editor to see it here."]
  };
  let previous;
  list.addEventListener("stories-status", event => {
    const state = event.detail;
    const status = state && Object.hasOwn(messages, state.status) ? state.status : "unavailable";
    const stories = status === "ready" ? state.stories : [];
    const snapshot = JSON.stringify([status, stories]);
    if (snapshot === previous) return;
    previous = snapshot;
    const rows = stories.map(story => {
      const row = template.content.firstElementChild.cloneNode(true);
      row.dataset.story = story.id;
      row.querySelector("th").textContent = story.title;
      const settings = row.querySelector("button");
      settings.setAttribute("aria-label", "Sync settings for " + story.title);
      settings.title = "Sync settings for " + story.title + " will be available in a later step.";
      return row;
    });
    table.tBodies[0].replaceChildren(...rows);
    table.hidden = rows.length === 0;
    empty.hidden = !table.hidden;
    if (table.hidden) {
      const [heading, explanation] = messages[status];
      empty.querySelector("h3").textContent = heading;
      empty.querySelector("p").textContent = explanation;
    }
  });
})();
