// One reviewed story, one branch and one explicit confirmation.
function showStoryPush(ui, settings, story, reviewId, retry) {
  const view = ui.show("push", "Review sync");
  const find = name => view.querySelector("[" + name + "]");
  const form = find("data-review-form");
  const apply = find("data-apply");
  const again = view.querySelector('[data-action="retry"]');
  const cancel = view.querySelector('[data-action="cancel"]');
  const name = form.elements.namedItem("commit-name");
  const email = form.elements.namedItem("commit-email");
  const message = form.elements.namedItem("commit-message");
  again.hidden = true;
  again.onclick = retry;
  cancel.onclick = ui.close;
  form.onsubmit = event => event.preventDefault();

  function showResult(result) {
    find("data-summary").textContent = result.changed ? "1 push to review" : "No files have changed.";
    view.querySelector(".sync-review-row").hidden = false;
    find("data-title").textContent = story.title;
    find("data-direction").textContent = result.changed ? "Push to Git" : "Up to date";
    find("data-path").textContent = result.repository + " · " + result.branch + " / " + result.folder;
    find("data-host").textContent = result.url;
    if (!result.changed) {
      cancel.textContent = "Close";
      return;
    }

    find("data-files").textContent = "Files in this commit";
    const changes = find("data-changes");
    for (const [action, label] of [["add", "Add"], ["update", "Update"], ["remove", "Remove"]]) {
      for (const path of result.changes[action]) {
        const row = ui.element("li", "");
        row.append(ui.element("span", label, "sync-chip"), ui.element("code", path));
        changes.append(row);
      }
    }
    let chatText;
    if (result.chats) {
      chatText = result.chatCount ? result.chatCount + (result.chatCount === 1 ? " saved chat" : " saved chats") +
        " and the saved tool evidence will be included in the editable project" + (result.zip ? " and its ZIP." : ".")
        : "This story has no saved chats to include.";
    } else {
      chatText = result.previousChats ? "This revision removes the previously shared chats and tool evidence. Earlier commits keep their copies."
        : "Saved chats and their tool evidence stay in the Editor.";
    }
    if (result.html) chatText += " The website contains the authored story.";
    find("data-chat-effect").textContent = chatText;
    find("data-commit").hidden = false;
    message.value = "Update " + story.title;
    if (result.author) {
      name.value = result.author.name;
      email.value = result.author.email;
      find("data-author").textContent = "Commit as " + name.value + " <" + email.value + ">";
      find("data-author-line").hidden = false;
      find("data-identity").hidden = true;
      view.querySelector('[data-action="edit-author"]').onclick = () => {
        find("data-author-line").hidden = true;
        find("data-identity").hidden = false;
        name.focus();
      };
    }
    apply.hidden = false;
    form.onsubmit = event => {
      event.preventDefault();
      if (!form.reportValidity()) return;
      ui.run(view, async () => {
        apply.hidden = true;
        find("data-summary").textContent = "Checking the reviewed story and pushing to GitLab…";
        try {
          return await ui.save("confirm-push", {reviewId, message: message.value, name: name.value, email: email.value});
        } catch (error) {
          find("data-summary").textContent = "Review the current story and branch before trying again.";
          again.hidden = false;
          throw error;
        }
      }, result => {
        ui.close();
        ui.notify("Pushed " + story.title + " to GitLab · " + result.pushedCommit.slice(0, 8));
      });
    };
  }
  ui.run(view, async () => {
    try { return await ui.request("review-push", {storyId: story.id, revision: settings.revision, reviewId}); }
    catch (error) {
      find("data-summary").textContent = "The sync preview could not be prepared.";
      again.hidden = false;
      throw error;
    }
  }, showResult);
}
