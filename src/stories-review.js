// One reviewed story, one branch and one explicit confirmation.
function showStoryReview(ui, source, storyTitle, retry) {
  const fresh = !source.storyId;
  const reviewId = ui.beginReview();
  const view = ui.show("review", fresh ? "Open story from Git" : "Review sync");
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
  cancel.textContent = fresh ? "Back" : "Cancel";
  cancel.onclick = fresh ? retry : ui.close;
  form.onsubmit = event => event.preventDefault();

  function showResult(result) {
    const pulling = result.direction === "pull";
    const summary = find("data-summary");
    if (fresh) {
      summary.textContent = result.existingDestination ? "This story will reopen with its existing sync destination."
        : "This story will open in your Editor. You can link it to a repository later in Sync settings.";
    } else if (pulling) {
      summary.textContent = result.requiresChoice ? "Choose whether to replace the Editor copy with the Git version." : "1 pull to review";
    } else {
      summary.textContent = result.changed ? "1 push to review" : "No files have changed.";
    }
    view.querySelector(".sync-review-row").hidden = false;
    find("data-title").textContent = result.title || storyTitle;
    find("data-direction").textContent = pulling ? "Pull into Editor" : result.changed ? "Push to Git" : "Up to date";
    find("data-path").textContent = result.repository + " · " + result.branch + " / " + result.folder;
    find("data-host").textContent = pulling ? result.url + " · " + result.head.slice(0, 8) : result.url;
    if (!result.changed) {
      cancel.textContent = "Close";
      return;
    }

    find("data-files").textContent = pulling ? "Changes to the Editor copy" : "Files in this commit";
    const changes = find("data-changes");
    for (const [action, label] of [["add", "Add"], ["update", "Update"], ["remove", "Remove"]]) {
      for (const path of result.changes[action]) {
        const row = ui.element("li", "");
        row.append(ui.element("span", label, "sync-chip"), ui.element("code", path));
        changes.append(row);
      }
    }
    if (pulling) {
      showPull(result);
      return;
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
    message.value = "Update " + storyTitle;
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
        ui.notify("Pushed " + storyTitle + " to GitLab · " + result.pushedCommit.slice(0, 8));
      });
    };
  }

  function showPull(result) {
    // Hidden commit fields belong to a push and must not block a pull's native form submission.
    for (const input of [name, email, message]) input.disabled = true;
    const count = n => n + (n === 1 ? " saved chat" : " saved chats");
    const local = result.localChatCount, incoming = result.incomingChatCount;
    let effect = fresh ? "Saved chats and tool evidence are excluded from this copy."
      : "The Editor keeps its saved chats (" + local + "), tool evidence and chat setting.";
    if (result.chats) {
      effect = fresh ? "Opens " + count(incoming) + " and their tool evidence from Git."
        : count(local) + " in the Editor will be replaced by " + count(incoming) + " from Git, including their tool evidence.";
    }
    find("data-chat-effect").textContent = effect;
    if (result.existingDestination) {
      const {repository, branch, folder, chats} = result.existingDestination;
      const retained = find("data-retained");
      retained.querySelector("span").textContent = repository + " · " + branch + " / " + folder +
        " · Saved chats " + (chats ? "included" : "off") + ". Future syncs use this destination.";
      retained.hidden = false;
    }
    const choice = find("data-version");
    choice.hidden = !result.requiresChoice;
    apply.hidden = false;
    apply.textContent = fresh ? "Open in Editor" : "Confirm sync";
    apply.disabled = Boolean(result.requiresChoice);
    choice.onchange = () => { apply.disabled = form.elements.version.value !== "pull"; };
    form.onsubmit = event => {
      event.preventDefault();
      if (apply.disabled) return;
      const approval = result.requiresChoice ? {useGitVersion: form.elements.version.value === "pull"} : {};
      ui.run(view, async () => {
        apply.hidden = true;
        find("data-summary").textContent = "Checking the Git revision and the Editor copy…";
        try {
          return await ui.save("confirm-pull", {reviewId, ...approval});
        } catch (error) {
          find("data-summary").textContent = "Review the story again before applying it.";
          again.hidden = fresh;
          throw error;
        }
      }, () => {
        ui.close();
        ui.notify((fresh ? "Opened " : "Updated ") + result.title + " in the Editor · " + result.head.slice(0, 8));
      });
    };
  }
  ui.run(view, async () => {
    try { return await ui.request(fresh ? "review-open" : "review-sync", {...source, reviewId}); }
    catch (error) {
      find("data-summary").textContent = "The sync preview could not be prepared.";
      again.hidden = fresh;
      throw error;
    }
  }, showResult);
}
