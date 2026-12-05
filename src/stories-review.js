// One common review for a story, every linked story, or a fresh copy from Git.
function showStoryReview(ui, source, storyTitle, retry) {
  const fresh = Boolean(source.repo);
  const batch = !fresh && !source.storyId;
  const reviewId = ui.beginReview();
  const view = ui.show("review", fresh ? "Open story from Git" : "Review sync");
  const find = name => view.querySelector("[" + name + "]");
  const form = find("data-review-form");
  const summary = find("data-summary");
  const list = find("data-review-rows");
  const apply = find("data-apply");
  const again = view.querySelector('[data-action="retry"]');
  const cancel = view.querySelector('[data-action="cancel"]');
  const message = form.elements.namedItem("commit-message");
  const authors = new Map();
  let rows = [];
  again.hidden = true;
  again.onclick = retry;
  cancel.textContent = fresh ? "Back" : "Cancel";
  cancel.onclick = fresh ? retry : ui.close;
  form.onsubmit = event => event.preventDefault();

  function addsCommit(row) {
    return row.action === "push" && (row.result.push || row.result).changed !== false;
  }
  function transferLabel(selected) {
    if (selected.length > 1) return "Syncing " + selected.length + " stories…";
    if (fresh) return "Opening story in the Editor…";
    if (selected[0].action === "pull") return "Pulling story into the Editor…";
    return addsCommit(selected[0]) ? "Pushing story to GitLab…" : "Linking matching versions…";
  }
  function update() {
    const activeCredentials = new Set();
    const counts = {push: 0, pull: 0, link: 0, skip: 0, current: 0, error: 0};
    for (const row of rows) {
      counts[row.action === "push" && !addsCommit(row) ? "link" : row.action]++;
      if (!addsCommit(row)) continue;
      const key = row.result.credentialId;
      activeCredentials.add(key);
      if (!authors.has(key)) {
        const author = storyAuthorForm(ui, row.result, authors.size);
        authors.set(key, author);
        find("data-authors").append(author.form);
      }
    }
    for (const [key, author] of authors) {
      author.form.disabled = author.form.hidden = !activeCredentials.has(key);
    }
    const pushes = Boolean(counts.push);
    find("data-commit").hidden = message.disabled = !pushes;
    if (fresh) {
      summary.textContent = rows[0].result.existingDestination ? "This story will reopen with its existing sync destination."
        : "This story will open in your Editor. You can link it to a repository later in Sync settings.";
    } else {
      const labels = {push: counts.push === 1 ? "push" : "pushes", pull: counts.pull === 1 ? "pull" : "pulls",
        link: counts.link === 1 ? "matching version to link" : "matching versions to link",
        skip: "skipped", current: "up to date", error: "could not be reviewed"};
      summary.textContent = Object.entries(counts).filter(([, n]) => n)
        .map(([key, n]) => n + " " + labels[key]).join(" · ") || "No stories have a repository yet.";
    }
    apply.disabled = !(counts.push || counts.pull || counts.link) || (pushes && !message.value.trim());
    apply.hidden = !rows.some(row => ["conflict", "push", "pull"].includes(row.result.direction));
    if (!fresh) cancel.textContent = apply.hidden ? "Close" : "Cancel";
    again.hidden = !counts.error;
  }

  function showResults(results) {
    ui.releasePreview();
    const labels = {pushed: "Pushed", pulled: "Updated in Editor", failed: "Failed", skipped: "Skipped", current: "Up to date"};
    const items = results.map(result => {
      const row = rows.find(row => row.result.storyId === result.storyId);
      const linked = row?.action === "push" && !addsCommit(row) && result.status === "current";
      const label = linked ? "Linked matching versions" : labels[result.status];
      const item = ui.element("li", "", "sync-review-row");
      item.dataset.story = result.storyId;
      item.dataset.outcome = result.status;
      const heading = ui.element("div", "", "between");
      heading.append(ui.element("strong", result.title), ui.element("strong", label));
      item.append(heading);
      if (result.commit) item.append(ui.element("p", result.commit.slice(0, 8), "small kg-note"));
      return item;
    });
    list.replaceChildren(...items);
    summary.textContent = "Sync results";
    const failed = results.filter(result => result.status === "failed");
    again.hidden = !failed.length;
    cancel.textContent = "Close";
    cancel.disabled = false;
    apply.hidden = find("data-commit").hidden = true;
    form.onsubmit = event => event.preventDefault();
    if (failed.length) ui.reportError(failed.map(result => result.title + " — " + result.error).join("\n"));
    else {
      summary.tabIndex = -1;
      summary.focus();
    }
  }

  async function confirm(selected) {
    if (batch) {
      const choices = selected.map(row => ({storyId: row.result.storyId, action: row.action}));
      const activeAuthors = Object.fromEntries([...authors].filter(([, a]) => !a.form.disabled).map(([id, a]) => [id, a.values()]));
      return ui.save("confirm-all", {reviewId, choices, message: message.disabled ? "" : message.value.trim(), authors: activeAuthors});
    }
    const [row] = selected;
    if (row.action === "push") {
      const fields = addsCommit(row) ? {message: message.value.trim(), ...authors.get(row.result.credentialId).values()} : {};
      return ui.save("confirm-push", {reviewId, ...fields});
    }
    const approval = row.result.direction === "conflict" ? {useGitVersion: true} : {};
    return ui.save("confirm-pull", {reviewId, ...approval});
  }

  const endpoint = fresh ? "review-open" : batch ? "review-all" : "review-sync";
  ui.run(view, async () => {
    try { return await ui.request(endpoint, {...source, reviewId}); }
    catch (error) {
      summary.textContent = "The sync preview could not be prepared.";
      again.hidden = fresh;
      throw error;
    }
  }, result => {
    const entries = batch ? result.rows : [{storyId: source.storyId, title: storyTitle, ...result}];
    rows = entries.map((entry, index) => storyReviewRow(ui, entry, index, batch, fresh, update));
    list.replaceChildren(...rows.map(row => row.row));
    apply.textContent = fresh ? "Open in Editor" : "Confirm sync";
    message.value = batch ? "Update stories" : "Update " + storyTitle;
    message.oninput = update;
    update();
    form.onsubmit = event => {
      event.preventDefault();
      if (apply.hidden || apply.disabled || !form.reportValidity()) return;
      const selected = rows.filter(row => row.action === "push" || row.action === "pull");
      const label = transferLabel(selected);
      apply.disabled = cancel.disabled = true;
      apply.textContent = label;
      ui.applyReviewed(view, label, async () => {
        try { return await confirm(selected); }
        catch (error) {
          apply.hidden = find("data-commit").hidden = true;
          cancel.disabled = false;
          cancel.textContent = fresh ? "Back" : "Close";
          again.hidden = fresh || error.status === 409;
          summary.textContent = "Review the latest versions before trying again.";
          form.onsubmit = event => event.preventDefault();
          for (const input of form.querySelectorAll("input")) input.disabled = true;
          throw error;
        }
      }, result => {
        if (batch) { showResults(result.results); return; }
        const [row] = selected;
        const title = row.result.title;
        ui.close();
        if (row.action === "push") {
          ui.notify((addsCommit(row) ? "Pushed " + title + " to GitLab" : "Linked " + title + " to GitLab") + " · " + result.pushedCommit.slice(0, 8));
        } else {
          ui.notify((fresh ? "Opened " : "Updated ") + title + " in the Editor · " + row.result.head.slice(0, 8));
        }
      });
    };
  }, {allowCancel: true});
}
