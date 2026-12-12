// Repository credentials are entered in this local dialog and sent only to its own origin.
function showStoryRepositories(ui, settings) {
  const view = ui.show("repositories", "Repositories");
  const list = view.querySelector("ul");
  const back = (updated = settings) => showStoryRepositories(ui, updated);
  for (const repo of settings.repositories) {
    const row = ui.element("li", "", "sync-repo-row between");
    const details = ui.element("div", "");
    details.append(ui.element("strong", repo.name), ui.element("p", repo.url, "kg-note"));
    const edit = ui.element("button", "Edit", "ld-button primary");
    edit.type = "button";
    edit.setAttribute("aria-label", "Edit " + repo.name);
    edit.onclick = () => editStoryRepository(ui, settings, repo, back);
    const open = ui.element("button", "Open story from Git…", "ld-button primary");
    open.type = "button";
    open.dataset.openFromGit = repo.id;
    open.disabled = !ui.connected();
    open.onclick = () => openRepositoryStory(ui, settings, repo, back);
    const actions = ui.element("div", "", "tools");
    actions.append(open, edit);
    row.append(details, actions);
    list.append(row);
  }
  view.querySelector("[data-empty]").hidden = settings.repositories.length > 0;
  view.querySelector('[data-action="add"]').onclick = () => editStoryRepository(ui, settings, null, back);
}

function openRepositoryStory(ui, settings, repo, back, previous = {}) {
  ui.releasePreview();
  const view = ui.show("open", "Open story from Git");
  const form = view.querySelector("form");
  const branch = form.elements.namedItem("open-branch");
  const folder = form.elements.namedItem("open-folder");
  const chats = form.elements.namedItem("open-chats");
  view.querySelector("[data-repository]").textContent = repo.name;
  branch.replaceChildren(...repo.branches.map((value) => new Option(value, value)));
  if (previous.branch) branch.value = previous.branch;
  folder.value = previous.folder || "";
  chats.checked = previous.chats === true;
  branch.onchange = folder.oninput = () => {
    chats.checked = false;
  };
  view.querySelector("[data-branch-note]").hidden = Boolean(branch.value);
  form.querySelector('[type="submit"]').disabled = !branch.value;
  view.querySelector('[data-action="back"]').onclick = () => back();
  form.onsubmit = (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const source = {
      revision: settings.revision,
      repo: repo.id,
      branch: branch.value,
      folder: folder.value.trim(),
      chats: chats.checked
    };
    showStoryReview(ui, source, "", () => openRepositoryStory(ui, settings, repo, back, source));
  };
}

function editStoryRepository(ui, settings, repo, finish) {
  const view = ui.show("repository", repo ? "Edit repository" : "Add repository");
  const form = view.querySelector("form");
  const control = (name) => form.elements.namedItem(name);
  const url = control("repo-url"),
    name = control("repo-name"),
    select = control("repo-credential");
  const label = control("credential-name"),
    token = control("credential-token"),
    remember = control("remember-token");
  const testResult = form.querySelector("[data-test-result]");
  const remove = form.querySelector('[data-action="remove"]');
  url.value = repo?.url || "";
  name.value = repo?.name || "";
  remove.hidden = !repo;
  let lastOrigin, lastCredential;

  function projectOrigin(address) {
    try {
      const parsed = new URL(address);
      if (parsed.protocol === "https:" && !parsed.username && !parsed.password) return parsed.origin;
    } catch {
      /* The address may still be incomplete. */
    }
    return "";
  }
  function updateFields() {
    const origin = projectOrigin(url.value);
    if (origin !== lastOrigin) {
      const credentials = new Map();
      for (const other of settings.repositories) {
        if (origin && origin === projectOrigin(other.url))
          credentials.set(other.credentialId, other.credentialName);
      }
      select.replaceChildren(...Array.from(credentials, ([id, text]) => new Option(text, id)));
      select.add(new Option("Add a local credential…", ""));
      if (repo && credentials.has(repo.credentialId)) select.value = repo.credentialId;
      lastCredential = undefined;
      lastOrigin = origin;
    }
    if (select.value !== lastCredential) {
      label.value = token.value = "";
      remember.checked = false;
      lastCredential = select.value;
    }
    const adding = !select.value;
    form.querySelector("[data-new-credential]").hidden = !adding;
    label.required = token.required = adding;
    token.placeholder = adding ? "" : "Re-enter the same token if needed after restart";
    form.querySelector("[data-remember]").hidden = !adding && !token.value;
    if (!adding && !token.value) remember.checked = false;
    const clean = (address) =>
      address
        .trim()
        .replace(/\/+$/, "")
        .replace(/\.git$/, "");
    form.querySelector("[data-consent-change]").hidden =
      !repo?.linkedStories || (clean(url.value) === clean(repo.url) && select.value === repo.credentialId);
  }
  form.oninput = () => {
    testResult.textContent = "";
    url.setCustomValidity("");
    updateFields();
  };
  form.onchange = updateFields;
  updateFields();

  function fields() {
    const result = { revision: settings.revision, name: name.value.trim(), url: url.value.trim() };
    if (repo) result.id = repo.id;
    if (select.value) result.credentialId = select.value;
    else result.credentialName = label.value.trim();
    if (token.value) Object.assign(result, { token: token.value, remember: remember.checked });
    return result;
  }
  function valid(forTest) {
    url.setCustomValidity(projectOrigin(url.value) ? "" : "Enter the HTTPS address of a GitLab project.");
    // Testing a draft connection is independent of the display name.
    name.required = !forTest;
    const accepted = form.reportValidity();
    name.required = true;
    return accepted;
  }
  form.querySelector('[data-action="test"]').onclick = () => {
    if (!valid(true)) return;
    testResult.textContent = "Reading branches…";
    ui.run(
      view,
      async () => {
        try {
          return await ui.request("test-repository", fields());
        } finally {
          testResult.textContent = "";
        }
      },
      (result) => {
        testResult.textContent = result.branches.length
          ? "Read access confirmed. Branches: " + result.branches.join(", ") + "."
          : "Read access confirmed. This repository has no branches yet.";
      }
    );
  };
  form.querySelector('[data-action="cancel"]').onclick = () => finish(settings);
  if (repo)
    remove.onclick = () => {
      const count = repo.linkedStories;
      const linked = count ? ` This also unlinks ${count} ${count === 1 ? "story" : "stories"}.` : "";
      ui.confirmRemoval(
        "Remove repository?",
        `Remove ${repo.name} from the Customizer?${linked} Stories and files in Git are kept.`,
        () => editStoryRepository(ui, settings, repo, finish),
        () => ui.save("remove-repository", { revision: settings.revision, id: repo.id }),
        (updated) => {
          finish(updated);
          ui.notify(
            ["Repository removed.", updated.credentialWarning].filter(Boolean).join(" "),
            Boolean(updated.credentialWarning)
          );
        }
      );
    };
  form.onsubmit = (event) => {
    event.preventDefault();
    if (!valid(false)) return;
    ui.run(
      view,
      () => ui.save("save-repository", fields()),
      (updated) => {
        token.value = "";
        let message = "Repository saved.";
        if (updated.credentialStorage === "session-only") {
          message +=
            " The system credential store is unavailable. The token is usable for this session only.";
        }
        if (updated.chatConsentReset)
          message += " Review the linked stories to include their saved chats again.";
        if (updated.credentialWarning) message += " " + updated.credentialWarning;
        finish(updated);
        ui.notify(
          message,
          updated.credentialStorage === "session-only" || Boolean(updated.credentialWarning)
        );
      }
    );
  };
}
