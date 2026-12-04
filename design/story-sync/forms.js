/* Private, in-memory controls for the Story Git sync design review. */
(() => {
  "use strict";

  let sequence = 0;
  const newId = prefix => prefix + "-" + Date.now().toString(36) + "-" + (++sequence);
  const defaultCredential = "Research account";

  function button(label, action, style = "primary") {
    return `<button type="button" class="ld-button ${style}" data-action="${action}">${label}</button>`;
  }

  function field(id, label, control, help) {
    return `<div class="fieldline"><div class="fl"><label for="${id}">${label}</label>${info(label, help)}</div>${control}</div>`;
  }

  function checkbox(id, label, checked, help) {
    return `<div class="sync-check"><input type="checkbox" id="${id}"${checked ? " checked" : ""}>
      <label for="${id}">${label}</label>${info(label, help)}</div>`;
  }

  function options(app, values, active) {
    return values.map(item => `<option value="${app.esc(item)}"${item === active ? " selected" : ""}>${app.esc(item)}</option>`).join("");
  }

  function repositoryAddress(raw) {
    try {
      const url = new URL(raw);
      if (url.protocol !== "https:" || url.username || url.password || url.search || url.hash) return null;
      const path = url.pathname.replace(/\/+$/, "").replace(/\.git$/, "");
      if (path.split("/").filter(Boolean).length < 2) return null;
      return url.origin + path;
    } catch { return null; }
  }

  function repositories(app) {
    const rows = app.state.repositories.map(repo =>
      `<li class="sync-repo-row between"><div><strong>${app.esc(repo.name)}</strong>
        <p class="kg-note">${app.esc(repo.url)}</p></div><div class="tools">
        ${typeof app.openFromGit === "function" ? `<button type="button" class="ld-button primary" data-open="${app.esc(repo.id)}"${app.connected() ? "" : " disabled"}>Open story from Git…</button>` : ""}
        <button type="button" class="ld-button primary" data-edit="${app.esc(repo.id)}" aria-label="Edit ${app.esc(repo.name)}">Edit</button>
        </div></li>`).join("");
    app.modal("Repositories", `<p>Choose the Git repositories you use for stories.</p>
      ${rows ? `<ul class="sync-repo-list">${rows}</ul>` : '<p class="kg-note">Add a repository to use it in a story’s sync settings.</p>'}
      <div class="dialog-footer">${button("Add repository", "add")}</div>`, dialog => {
      dialog.querySelector('[data-action="add"]').onclick = () => editRepository(app);
      for (const item of dialog.querySelectorAll("[data-open]")) {
        item.onclick = () => app.openFromGit(item.dataset.open);
      }
      for (const item of dialog.querySelectorAll("[data-edit]")) {
        item.onclick = () => editRepository(app, app.state.repositories.find(repo => repo.id === item.dataset.edit));
      }
    });
  }

  function usedTargets(app, id) {
    return app.state.stories.map(story => story.target).filter(target => target?.repo === id);
  }

  function confirmRemoval(app, title, explanation, cancel, remove) {
    app.modal(title, `<p>${explanation}</p><div class="dialog-footer">
      ${button("Cancel", "cancel")}${button("Remove", "remove", "ui-danger")}</div>`, dialog => {
      dialog.querySelector('[data-action="cancel"]').onclick = cancel;
      dialog.querySelector('[data-action="remove"]').onclick = remove;
    });
  }

  function editRepository(app, repo, finish = () => repositories(app)) {
    const originalCredential = repo?.credential || defaultCredential;
    const linked = repo ? usedTargets(app, repo.id) : [];
    const controls = field("repo-url", "Repository URL",
      `<input class="ld-metadata-input" id="repo-url" type="url" required placeholder="https://gitlab.example.org/team/stories" value="${app.esc(repo?.url || "")}">`,
      "Paste the HTTPS project address of an existing GitLab repository.")
      + field("repo-name", "Display name",
        `<input class="ld-metadata-input" id="repo-name" required value="${app.esc(repo?.name || "")}" placeholder="Team stories">`,
        "This name appears in each linked story’s sync settings and preview.")
      + field("repo-credential", "Local credential", '<select class="ld-metadata-input" id="repo-credential"></select>',
        "The Customizer uses this credential to read or update the repository directly with GitLab. The token stays on your computer.")
      + `<div id="credential-setup" hidden>
        <div class="fieldline"><label class="fl" for="credential-name">Credential name</label>
        <input class="ld-metadata-input" id="credential-name" placeholder="Research project token"></div>
        <div class="tools">${button("Use sample token", "sample")}<small class="kg-note" id="sample-status" role="status">Use the example token for this preview.</small></div>
        ${checkbox("remember-token", "Remember token on this computer", false,
          "Your system credential store keeps the token for the next time you open the Customizer. Leaving this unchecked keeps it for this session.")}</div>`;
    app.modal(repo ? "Edit repository" : "Add repository", `<form id="repo-editor">${controls}
      <div class="tools">${button("Test access", "test")}<small class="kg-note" id="repo-test" role="status"></small></div>
      <p class="kg-note" id="repo-consent" role="status" hidden>Changing this connection turns off chat sharing for the linked stories. Review their sync settings to include chats again.</p>
      <div class="between sync-form-actions"><div>${repo ? button("Remove repository", "remove", "ui-danger") : ""}</div>
      <div class="dialog-footer">${button("Cancel", "cancel")}<button class="ld-button primary" type="submit">Save repository</button></div></div></form>`, dialog => {
      const form = dialog.querySelector("form#repo-editor");
      const url = form.querySelector("#repo-url"), name = form.querySelector("#repo-name");
      const credential = form.querySelector("#repo-credential"), custom = form.querySelector("#credential-name");
      const sampleStatus = form.querySelector("#sample-status"), result = form.querySelector("#repo-test");
      let lastOrigin, hasSample = false;
      function updateCredentials() {
        let origin = "";
        try { origin = new URL(url.value).origin; } catch { /* The address is still being typed. */ }
        if (lastOrigin !== origin) {
          const existing = new Set();
          for (const other of app.state.repositories) {
            if (new URL(other.url).origin === origin) existing.add(other.credential || defaultCredential);
          }
          credential.innerHTML = options(app, [...existing], originalCredential)
            + '<option value="">Add a local credential…</option>';
          hasSample = false;
          sampleStatus.textContent = "Use the example token for this preview.";
          custom.value = "";
          form.querySelector("#remember-token").checked = false;
          lastOrigin = origin;
        }
        form.querySelector("#credential-setup").hidden = !!credential.value;
        custom.required = !credential.value;
        form.querySelector("#repo-consent").hidden = !linked.length ||
          (repositoryAddress(url.value) === repositoryAddress(repo.url) && credential.value === originalCredential);
      }
      function check() {
        const address = repositoryAddress(url.value);
        url.setCustomValidity(!address ? "Enter the HTTPS address of a GitLab project." :
          app.state.repositories.some(item => item.id !== repo?.id && repositoryAddress(item.url) === address)
            ? "This repository is already in your list." : "");
        name.setCustomValidity(name.value.trim() ? "" : "Enter a display name.");
        custom.setCustomValidity(!credential.value && !custom.value.trim() ? "Give the credential a name." : "");
        if (!form.reportValidity()) return false;
        if (!credential.value && !hasSample) {
          result.textContent = "Choose Use sample token to try a local credential.";
          return false;
        }
        return true;
      }
      function changed() {
        url.setCustomValidity(""); name.setCustomValidity(""); custom.setCustomValidity("");
        result.textContent = "";
        updateCredentials();
      }
      form.oninput = changed;
      form.onchange = changed;
      form.querySelector('[data-action="sample"]').onclick = () => {
        hasSample = true; sampleStatus.textContent = "Sample token selected.";
        if (!custom.value.trim()) custom.value = "Project token";
        changed();
      };
      form.querySelector('[data-action="test"]').onclick = () => {
        if (check()) result.textContent = "Example access check passed. The repository can be read and updated.";
      };
      form.querySelector('[data-action="cancel"]').onclick = finish;
      if (repo) {
        form.querySelector('[data-action="remove"]').onclick = () => {
          const count = linked.length;
          const note = count ? `This also unlinks ${count} ${count === 1 ? "story" : "stories"}. ` : "";
          confirmRemoval(app, "Remove repository?", `Remove <strong>${app.esc(repo.name)}</strong> from the Customizer? ${note}Stories and files in Git are kept.`,
            () => editRepository(app, repo), () => {
              app.state.repositories = app.state.repositories.filter(item => item.id !== repo.id);
              for (const story of app.state.stories) {
                if (story.target?.repo === repo.id) story.target = null;
              }
              app.refresh(); repositories(app);
            });
        };
      }
      form.onsubmit = event => {
        event.preventDefault();
        if (!check()) return;
        const address = repositoryAddress(url.value);
        const account = credential.value || custom.value.trim();
        const moved = repo && address !== repositoryAddress(repo.url);
        for (const target of linked) {
          if (moved) {
            target.chats = false;
            target.previousChats = target.previousHtml = target.previousZip = false;
            target.status = "new";
            delete target.settingsChange;
            delete target.remoteChatCount;
          } else if (!credential.value || account !== originalCredential) {
            setOutputs(target, {chats: false, html: Boolean(target.html), zip: Boolean(target.zip)});
          }
        }
        const item = repo || {id: newId("repo"), branches: ["main", "review"]};
        Object.assign(item, {name: name.value.trim(), url: address, credential: account});
        if (!credential.value) item.rememberToken = form.querySelector("#remember-token").checked;
        if (!repo) app.state.repositories.push(item);
        app.refresh(); finish();
      };
      updateCredentials();
    });
  }

  const cleanFolder = value => value.trim().replace(/\/+$/, "");
  function foldersOverlap(first, second) {
    const a = cleanFolder(first), b = cleanFolder(second);
    return a === "." || b === "." || a === b || a.startsWith(b + "/") || b.startsWith(a + "/");
  }

  function setOutputs(target, values) {
    Object.assign(target, values);
    const changed = target.chats !== Boolean(target.previousChats) || target.html !== Boolean(target.previousHtml)
      || target.zip !== Boolean(target.previousZip);
    if (!changed && target.settingsChange) {
      if (target.status === "push") target.status = "current";
      delete target.settingsChange;
    } else if (changed && target.status === "current") {
      target.settingsChange = true;
      target.status = "push";
    }
  }

  function destination(app, story) {
    const target = story.target;
    if (!app.connected()) { app.close(); app.refresh(); return; }
    if (!app.state.repositories.length) {
      app.modal("Sync settings", `<p><strong>${app.esc(story.title)}</strong></p><p>Add a Git repository, then choose its branch and story folder.</p>
        <div class="dialog-footer">${button("Add repository", "add")}</div>`, dialog => {
        dialog.querySelector('[data-action="add"]').onclick = () => editRepository(app, null, () => destination(app, story));
      });
      return;
    }
    const selected = app.state.repositories.find(item => item.id === target?.repo) || app.state.repositories[0];
    const suggested = story.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "story";
    const repoOptions = app.state.repositories.map(item => `<option value="${app.esc(item.id)}"${item === selected ? " selected" : ""}>${app.esc(item.name)}</option>`).join("");
    app.modal("Sync settings", `<p><strong>${app.esc(story.title)}</strong></p><form id="destination-editor">
      ${field("dest-repo", "Repository", `<select class="ld-metadata-input" id="dest-repo">${repoOptions}</select>`, "Choose the repository for this story. Saving a different repository replaces the current link.")}
      ${field("dest-branch", "Branch", '<select class="ld-metadata-input" id="dest-branch"></select>', "This branch receives your pushes and supplies updates to the Editor.")}
      ${field("dest-folder", "Folder", `<input class="ld-metadata-input" id="dest-folder" required value="${app.esc(target?.folder || "stories/" + suggested)}">`, "Enter a folder relative to the repository root, for example stories/catalogue. Stories sharing a branch need separate folders. Use . to give this story the whole branch.")}
      ${checkbox("dest-chats", "Include saved chats", target?.chats,
        "This choice covers conversations saved in the Editor and their tool evidence. Switching repository, branch or folder requires a fresh opt-in.")}
      <p class="kg-note" id="dest-chat-help" role="status"></p>
      <fieldset><legend>Additional files on push</legend>
        ${checkbox("dest-html", "HTML website", target?.html,
          "Host the site/ folder on your own web server. Its index.html contains the authored story and omits saved chats. Views that require the instance use a saved view where available.")}
        ${checkbox("dest-zip", "Downloadable story ZIP", target?.zip,
          "Push story.lodeon.zip alongside the editable files. Recipients can import this archive into LODEON.")}
      </fieldset>
      <div class="between sync-form-actions"><div>${target ? button("Unlink repository", "remove", "ui-danger") : ""}</div>
      <div class="dialog-footer">${button("Cancel", "cancel")}<button class="ld-button primary" type="submit">Save settings</button></div></div></form>`, dialog => {
      const form = dialog.querySelector("#destination-editor");
      const repo = form.querySelector("#dest-repo"), branch = form.querySelector("#dest-branch");
      const folder = form.querySelector("#dest-folder"), chats = form.querySelector("#dest-chats");
      const help = form.querySelector("#dest-chat-help");
      function fillBranches(preferred) {
        const chosen = app.state.repositories.find(item => item.id === repo.value);
        branch.innerHTML = options(app, chosen.branches, preferred);
      }
      function chatHelp() {
        const zip = form.querySelector("#dest-zip").checked;
        help.textContent = chats.checked
          ? "Pushing shares saved chats with repository readers." + (zip ? " Anyone who receives the ZIP can also read them." : "")
            + " Pulling applies the saved chats from Git."
          : "The next push omits chats. Pulling preserves this Editor’s saved chats.";
      }
      function destinationChanged() {
        folder.setCustomValidity(""); chats.checked = false; chatHelp();
      }
      repo.onchange = () => { fillBranches(); destinationChanged(); };
      branch.onchange = destinationChanged;
      folder.oninput = destinationChanged;
      chats.onchange = chatHelp;
      chats.setAttribute("aria-describedby", "dest-chat-help");
      form.querySelector("#dest-zip").onchange = chatHelp;
      form.querySelector('[data-action="cancel"]').onclick = () => app.close();
      if (target) {
        form.querySelector('[data-action="remove"]').onclick = () => confirmRemoval(app, "Unlink repository?",
          `Unlink <strong>${app.esc(selected.name)} · ${app.esc(target.branch)} · ${app.esc(target.folder)}</strong> from this story? Its files stay in Git.`,
          () => destination(app, story), () => {
            story.target = null;
            app.close(); app.refresh(); app.notify("Repository unlinked.");
          });
      }
      form.onsubmit = event => {
        event.preventDefault();
        if (!app.connected()) { app.close(); app.refresh(); return; }
        const path = cleanFolder(folder.value);
        let invalid = "";
        if (!path || (path !== "." && path.split("/").some(part => !part || part === "." || part === ".." ||
            part.toLowerCase() === ".git" || part.includes("\\")))) {
          invalid = "Enter a relative folder, for example stories/catalogue.";
        } else if (app.state.stories.some(other => other !== story && other.target?.repo === repo.value &&
            other.target.branch === branch.value && foldersOverlap(other.target.folder, path))) {
          invalid = "This folder overlaps another story on this branch. Choose a separate folder.";
        }
        folder.setCustomValidity(invalid);
        if (!form.reportValidity()) return;
        const values = {chats: chats.checked, html: form.querySelector("#dest-html").checked, zip: form.querySelector("#dest-zip").checked};
        const same = target && target.repo === repo.value && target.branch === branch.value && cleanFolder(target.folder) === path;
        if (same) {
          setOutputs(target, values);
        } else {
          story.target = {id: newId("destination"), repo: repo.value, branch: branch.value, folder: path,
            ...values, previousChats: false, previousHtml: false, previousZip: false, status: "new"};
        }
        app.close(); app.refresh(); app.notify("Sync settings saved.");
      };
      fillBranches(target?.branch); chatHelp();
    });
  }

  window.StorySyncForms = {repositories, destination};
})();
