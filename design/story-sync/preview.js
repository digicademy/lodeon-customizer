/* Interactive design fixture. A review changes only the open mockup's sample data. */
(() => {
  "use strict";

  const directions = {push: "Push to Git", pull: "Pull into Editor", skip: "Skip"};

  function reviewRows(app, storyId) {
    const rows = [];
    for (const story of app.state.stories) {
      if (!story.target || (storyId && story.id !== storyId)) continue;
      const target = story.target;
      const repository = app.state.repositories.find(repo => repo.id === target.repo);
      if (!repository) continue;
      const action = target.status === "new" ? "push" : target.status;
      rows.push({story, target, repository, action, selected: action === "pull" || action === "push"});
    }
    return rows;
  }

  function files(row) {
    const {action, target} = row;
    if (action === "pull") return "Read project.lodeon.json and its local assets into the Editor. Markdown, HTML and ZIP are exports.";
    if (action !== "push") return "";
    const outputs = ["project.lodeon.json", "story.md", "local assets"];
    if (target.chats && row.story.savedChatCount) outputs.push("saved chat files");
    if (target.html) outputs.push("site/index.html and its website assets");
    if (target.zip) outputs.push("story.lodeon.zip");
    const removed = [];
    if (!target.html && target.previousHtml) removed.push("the previously generated website files");
    if (!target.zip && target.previousZip) removed.push("story.lodeon.zip");
    let summary = outputs.join(" · ");
    if (removed.length) summary += ". This commit removes " + removed.join(" and ") + ".";
    return summary;
  }

  function chatEffect(row) {
    const {target, story, action} = row;
    if (action === "push") {
      let effect;
      if (target.chats) {
        effect = target.zip ? "Saved chats and tool evidence are included in the editable project and its ZIP."
          : "Saved chats and tool evidence are included in the editable project.";
      } else if (target.previousChats) {
        effect = "This commit removes saved chats, chat files and tool evidence from the Git folder. Earlier commits retain them.";
        if (target.zip) effect += " The new ZIP also excludes chats.";
      } else {
        effect = target.zip ? "Saved chats and tool evidence stay in the Editor. The ZIP also excludes them."
          : "Saved chats and tool evidence stay in the Editor.";
      }
      if (target.html) effect += " The website shows only the authored story.";
      return effect;
    }
    if (action === "pull") {
      if (!target.chats) return "The Editor keeps its own saved chats, tool evidence and chat setting.";
      if (target.remoteChatCount === 0 && story.savedChatCount > 0) {
        return "Git has no saved chats. This pull removes the Editor’s saved chats and their tool evidence.";
      }
      return "Git supplies the saved chats and tool evidence. Editor chats missing from this revision will be removed.";
    }
    return "";
  }

  function changes(row) {
    const {target, action} = row;
    if (action === "current") return "The Editor and this Git folder match.";
    if (target.status === "new") return "First push into this folder.";
    if (target.status === "conflict") {
      if (action === "push") return "The Editor version will replace the changed story in Git.";
      if (action === "pull") return "The Git version will replace the changed story in the Editor.";
      return "Both versions have changed since the last sync. Choose which version to keep, or skip this story.";
    }
    if (Array.isArray(target.changes) && target.changes.length) return target.changes.join(" · ");
    return action === "push" ? "Save the Editor’s updated story files to Git." : "Apply the updated story files from Git.";
  }

  function reviewRow(row, index, esc, allowSelection) {
    const {story, target, repository, action} = row;
    const repoPath = repository.name + " · " + target.branch + " / " + (target.folder || "(root)");
    let control = "";
    if (target.status === "conflict") {
      control = `<fieldset class="tools sync-conflict-choices">
        <legend class="small">Version to use ${info("Version to use", "Both copies have edits. Keep Editor version pushes this copy to Git. Use Git version brings the repository copy into the Editor. Skip for now keeps both copies as they are.")}</legend>
        ${[["skip","Skip for now"],["push","Keep Editor version"],["pull","Use Git version"]].map(([value,label]) =>
          `<label class="tools"><input type="radio" name="version-${index}" value="${value}" ${value === "skip" ? "checked" : ""}>${label}</label>`
        ).join("")}</fieldset>`;
    } else if (action !== "current" && allowSelection) {
      const label = directions[action] + " · " + story.title + " · " + repoPath;
      control = `<label class="tools"><input type="checkbox" data-include aria-label="${esc(label)}">Include in sync</label>`;
    }
    return `<li class="sync-review-row" data-review-row="${index}">
      <div class="between"><strong>${esc(story.title)}</strong><strong data-direction></strong></div>
      <p class="sync-review-path">${esc(repoPath)}</p>
      ${target.status === "conflict" && target.editorChange && target.gitChange
        ? `<p><b>Editor:</b> ${esc(target.editorChange)}<br><b>Git:</b> ${esc(target.gitChange)}</p>` : ""}
      <p data-changes></p>
      <p class="small" data-files><strong>Files</strong> <span></span></p>
      <p class="small" data-chat-effect></p>
      ${control}</li>`;
  }

  function apply(rows) {
    for (const {story, target, action, selected} of rows) {
      if (!selected) continue;
      if (action === "push") {
        target.previousChats = Boolean(target.chats);
        target.previousHtml = Boolean(target.html);
        target.previousZip = Boolean(target.zip);
        target.remoteChatCount = target.chats ? story.savedChatCount : 0;
      } else if (target.chats && Number.isInteger(target.remoteChatCount)) {
        story.savedChatCount = target.remoteChatCount;
      }
      const pendingExports = Boolean(target.previousHtml) !== Boolean(target.html)
        || Boolean(target.previousZip) !== Boolean(target.zip)
        || Boolean(target.previousChats) !== Boolean(target.chats);
      delete target.settingsChange;
      target.changes = [];
      target.status = pendingExports ? "push" : "current";
    }
  }

  function open(app, storyId) {
    if (!app.connected()) return;
    const rows = reviewRows(app, storyId);
    const body = `<form data-sync-review>
      <p data-summary class="small" role="status"></p>
      <ul class="sync-review-list">${rows.map((row,index) => reviewRow(row, index, app.esc, rows.length > 1)).join("")}</ul>
      <div data-commit-field><div class="fieldline"><div class="fl"><label for="sync-commit-message">Commit message</label>
        ${info("Commit message", "Describe the changes you are sending to Git. This text appears in the repository’s history when you confirm a push.")}</div>
        <input type="text" id="sync-commit-message" name="message" autocomplete="off"></div></div>
      <div class="dialog-footer sync-review-controls"><button type="button" class="ld-button primary" data-cancel>Cancel</button>
        <button type="submit" class="ld-button primary" data-apply>Confirm sync</button></div>
    </form>`;
    app.modal("Review sync", body, dialog => {
      const form = dialog.querySelector("[data-sync-review]");
      const message = form.elements.message;
      const story = rows[0]?.story;
      message.value = storyId && story ? "Update " + story.title : "Update stories";
      function update() {
        for (const [i,row] of rows.entries()) {
          const element = form.querySelector(`[data-review-row="${i}"]`);
          const direction = directions[row.action] || (row.action === "current" ? "Up to date" : "Review changes");
          element.querySelector("[data-direction]").textContent = direction;
          element.querySelector("[data-changes]").textContent = changes(row);
          const fileList = element.querySelector("[data-files]");
          const fileSummary = files(row);
          fileList.hidden = !fileSummary;
          fileList.querySelector("span").textContent = fileSummary;
          const chat = element.querySelector("[data-chat-effect]");
          chat.textContent = chatEffect(row);
          chat.hidden = !chat.textContent;
          const check = element.querySelector("[data-include]");
          if (check) check.checked = row.selected;
          else for (const radio of element.querySelectorAll("input[type=radio]")) {
            radio.checked = row.selected ? radio.value === row.action : radio.value === "skip";
          }
        }
        const selected = rows.filter(row => row.selected);
        const pushes = selected.filter(row => row.action === "push").length;
        const pulls = selected.length - pushes;
        const current = rows.filter(row => row.action === "current").length;
        const skipped = rows.length - selected.length - current;
        const counts = [];
        if (pushes) counts.push(pushes === 1 ? "1 push" : pushes + " pushes");
        if (pulls) counts.push(pulls === 1 ? "1 pull" : pulls + " pulls");
        if (skipped) counts.push(skipped + " skipped");
        if (current) counts.push(current + " up to date");
        form.querySelector("[data-summary]").textContent = counts.join(" · ") || "No stories have a repository yet.";
        form.querySelector("[data-commit-field]").hidden = !pushes;
        message.disabled = !pushes;
        message.required = Boolean(pushes);
        form.querySelector("[data-apply]").disabled = !selected.length || Boolean(pushes && !message.value.trim());
      }
      form.addEventListener("change", event => {
        const input = event.target;
        const element = input.closest("[data-review-row]");
        if (!element) return;
        const row = rows[Number(element.dataset.reviewRow)];
        if (input.matches("[data-include]")) row.selected = input.checked;
        else if (input.matches("input[type=radio]")) {
          row.action = input.value;
          row.selected = input.value !== "skip";
        }
        update();
      });
      message.addEventListener("input", update);
      form.querySelector("[data-cancel]").addEventListener("click", () => app.close());
      form.addEventListener("submit", event => {
        event.preventDefault();
        if (!app.connected() || form.querySelector("[data-apply]").disabled) return;
        const result = form.querySelector("[data-summary]").textContent;
        apply(rows);
        app.close();
        app.refresh();
        app.notify("Simulated sync complete. " + result + ".");
      });
      update();
    });
  }

  window.StorySyncPreview = {open};
})();
