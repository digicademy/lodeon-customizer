// Display the file and chat effects of the direction selected for one story.
function storyChatEffect(result, fresh) {
  const count = (n) => n + (n === 1 ? " saved chat" : " saved chats");
  if (result.direction === "pull") {
    if (!result.chats)
      return fresh
        ? "Saved chats and tool evidence are excluded from this copy."
        : "The Editor keeps its saved chats (" + result.localChatCount + "), tool evidence and chat setting.";
    if (fresh) return "Opens " + count(result.incomingChatCount) + " and their tool evidence from Git.";
    return (
      count(result.localChatCount) +
      " in the Editor will be replaced by " +
      count(result.incomingChatCount) +
      " from Git, including their tool evidence."
    );
  }
  let text;
  if (result.chats) {
    text = result.chatCount
      ? count(result.chatCount) +
        " and the saved tool evidence will be included in the editable project" +
        (result.zip ? " and its ZIP." : ".")
      : "This story has no saved chats to include.";
  } else {
    text = result.previousChats
      ? "This revision removes the previously shared chats and tool evidence. Earlier commits keep their copies."
      : "Saved chats and their tool evidence stay in the Editor.";
    if (result.zip) text += " The ZIP also excludes chats.";
  }
  if (result.html) text += " The website contains the authored story.";
  return text;
}

function storyReviewRow(ui, result, index, batch, fresh, changed) {
  const row = ui.clone("review-row");
  const find = (name) => row.querySelector("[" + name + "]");
  row.dataset.story = result.storyId;
  const title = find("data-title");
  title.id = "sync-story-title-" + index;
  title.textContent = result.title;
  if (result.repository)
    find("data-path").textContent = result.repository + " · " + result.branch + " / " + result.folder;
  find("data-host").textContent = [result.url, result.head?.slice(0, 8)].filter(Boolean).join(" · ");
  if (result.existingDestination) {
    const { repository, branch, folder, chats } = result.existingDestination;
    const retained = find("data-retained");
    retained.querySelector("span").textContent =
      repository +
      " · " +
      branch +
      " / " +
      folder +
      " · Saved chats " +
      (chats ? "included" : "off") +
      ". Future syncs use this destination.";
    retained.hidden = false;
  }

  const conflict = result.direction === "conflict";
  const state = { row, result, action: conflict ? "skip" : result.direction };
  const include = find("data-include");
  include.setAttribute("aria-describedby", title.id);
  include.parentElement.hidden = !batch || !["push", "pull"].includes(result.direction);
  include.checked = true;
  include.onchange = () => select(include.checked ? result.direction : "skip");
  const versions = find("data-version");
  versions.setAttribute("aria-describedby", title.id);
  versions.hidden = !conflict;
  for (const radio of versions.querySelectorAll("input")) {
    radio.name = "version-" + index;
    radio.checked = radio.value === "skip";
    radio.disabled = radio.value === "push" && Boolean(result.push?.error);
    radio.onchange = () => select(radio.value);
  }
  function select(action) {
    state.action = action;
    render();
    changed();
  }
  function render() {
    const action = state.action;
    const direction = {
      push: "Push to Git",
      pull: "Pull into Editor",
      current: "Up to date",
      error: "Could not review",
      skip: "Skip"
    };
    find("data-direction").textContent = direction[action];
    const files = find("data-files");
    const changes = find("data-changes");
    const chat = find("data-chat-effect");
    files.hidden = true;
    changes.replaceChildren();
    chat.textContent = "";
    let effect = "";
    if (action === "error") effect = result.error;
    if (action === "current") effect = "The Editor and this Git folder match.";
    if (conflict) {
      effect = result.firstSync
        ? "This Git folder already contains this story. Choose which version to use for the first sync."
        : "Both versions have changed since the last sync. Choose which version to keep, or skip this story.";
      if (action === "push") effect = "The Editor version will replace the story in Git.";
      if (action === "pull") effect = "The Git version will replace the story in the Editor.";
      if (result.push.error && action === "skip")
        effect += " Keep Editor version is unavailable. " + result.push.error;
    }
    find("data-effect").textContent = effect;
    if (action !== "push" && action !== "pull") return;
    const details = conflict ? { ...result, ...result[action], direction: action } : result;
    if (action === "push" && details.changed === false) {
      find("data-direction").textContent = "Link matching versions";
      find("data-effect").textContent =
        "Confirm to record the existing Git revision as the common version. All files and saved chats stay as they are.";
      return;
    }
    files.hidden = false;
    files.textContent = action === "pull" ? "Changes to the Editor copy" : "Files in this commit";
    for (const [key, label] of [
      ["add", "Add"],
      ["update", "Update"],
      ["remove", "Remove"]
    ]) {
      for (const path of details.changes[key]) {
        const item = ui.element("li", "");
        item.append(ui.element("span", label, "sync-chip"), ui.element("code", path));
        changes.append(item);
      }
    }
    if (!changes.childElementCount) files.textContent = "File contents match.";
    chat.textContent = storyChatEffect(details, fresh);
  }
  render();
  return state;
}

// A credential shared by several targets uses one editable commit identity.
function storyAuthorForm(ui, result, index) {
  const form = ui.clone("review-author");
  if (index) {
    for (const key of ["id", "for", "aria-describedby"]) {
      for (const node of form.querySelectorAll("[" + key + "]")) {
        node.setAttribute(key, node.getAttribute(key) + "-" + index);
      }
    }
  }
  form.querySelector("legend").textContent = result.credentialName
    ? "Commit identity · " + result.credentialName
    : "Commit identity";
  const name = form.querySelector('[name="commit-name"]');
  const email = form.querySelector('[name="commit-email"]');
  const author = result.push?.author || result.author;
  if (author) {
    const saved = form.querySelector("[data-author-line]");
    const inputs = form.querySelector("[data-identity]");
    name.value = author.name;
    email.value = author.email;
    saved.querySelector("[data-author]").textContent = "Commit as " + author.name + " <" + author.email + ">";
    saved.hidden = false;
    inputs.hidden = true;
    saved.querySelector("button").onclick = () => {
      saved.hidden = true;
      inputs.hidden = false;
      name.focus();
    };
  }
  return { form, values: () => ({ name: name.value.trim(), email: email.value.trim() }) };
}
