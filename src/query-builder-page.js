// The saved widget and the editable path draft meet only on a successful Save.
(() => {
  const page = document.querySelector("#query-builder");
  if (!page) return;
  const state = JSON.parse(page.dataset.state);
  const byId = (id) => document.getElementById(id);
  const make = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  function button(label, action, cls = "ld-button") {
    const btn = make("button", label, cls);
    btn.type = "button";
    btn.addEventListener("click", action);
    return btn;
  }
  const form = byId("qb-save"),
    pending = form.elements.changes;
  const status = byId("footnote"),
    review = byId("qb-review");
  const ask = byId("qb-ask-form"),
    suggestions = byId("qb-proposals");
  let editSequence = 0,
    requestSequence = 0,
    reviewedProfile = null,
    saving = false;
  let proposalReview = null;
  function report(message, error = false) {
    status.textContent = message;
    status.classList.toggle("error", Boolean(error));
  }
  const post = graphAuthoringPost(state.key, () => state.revision);
  const draftKey = "query-builder/" + state.key;
  const drawer = window.workspaceDrafts;
  let reloadSaved = false;
  function revisionConflict() {
    drawer.conflict(() => {
      reloadSaved = true;
      drawer.remove(draftKey);
      location.reload();
    });
  }
  const discardDialog = byId("qb-discard"),
    deleteDialog = byId("qb-delete");
  for (const dialog of [discardDialog, deleteDialog]) {
    dialog.querySelector("[data-qb-confirm]").addEventListener("click", () => dialog.close("confirmed"));
  }
  function confirmAction(dialog) {
    if (dialog.open) return false;
    dialog.returnValue = "";
    dialog.showModal();
    return new Promise((resolve) =>
      dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirmed"), { once: true })
    );
  }
  function confirmDiscard(issue) {
    discardDialog.querySelector("[data-qb-issue]").textContent =
      issue + " Discard the unfinished edits to this path or keep drawing.";
    return confirmAction(discardDialog);
  }
  function confirmDelete(name) {
    deleteDialog.querySelector("[data-qb-delete-name]").textContent = name;
    return confirmAction(deleteDialog);
  }
  let savedSource;
  function dirty(source) {
    editSequence++;
    pending.value = JSON.stringify(source) !== savedSource || designer.issue() ? "edited" : "";
    pending.dispatchEvent(new Event("change", { bubbles: true }));
    report(pending.value ? "Unsaved Query Builder changes." : "The draft matches the saved paths.");
  }
  const author = createGraphAuthoring({
    state: state.authoring,
    post,
    onSelection() {
      requestSequence++;
      dismissSuggestions();
      drawSelection();
    }
  });
  function drawSelection() {
    ask.querySelector("button").textContent = author.selected() ? "Suggest paths" : "Choose a model";
  }
  async function infer(action, fields) {
    const version = editSequence;
    const result = await author.request(action, { profile: designer.getProfile(), ...fields });
    if (version !== editSequence) throw new Error("The draft changed. Request a fresh suggestion.");
    return { ...result, model: result.model.label + " · " + author.sourceLabel(result.model) };
  }
  const designer = createPathDesigner(byId("qb-designer"), {
    profile: state.profile,
    ontology: state.ontology,
    icons: state.icons,
    readonly: state.readonly,
    onChange: dirty,
    report,
    onSelectModel: author.choose,
    confirmDiscard,
    confirmDelete,
    onQuestion: (wording) =>
      location.assign(
        "/graphs/questions/" + encodeURIComponent(state.key) + "?" + new URLSearchParams({ example: wording })
      ),
    onSuggest: (kind, entry) => infer("setting", { kind, entry }),
    onSuggestionUsed: (entry) => removeAddedSuggestions([entry])
  });
  savedSource = JSON.stringify(designer.getProfile());
  function dismissSuggestions() {
    proposalReview = null;
    suggestions.replaceChildren();
  }
  function removeAddedSuggestions(entries) {
    if (!proposalReview) return;
    // A resumed canvas and proposal list have independent copies of the same model response.
    const added = new Set(entries.map((path) => JSON.stringify(path)));
    proposalReview.paths = proposalReview.paths.filter((path) => {
      if (!added.has(JSON.stringify(path))) return true;
      proposalReview.selected.delete(path);
      return false;
    });
    if (!proposalReview.paths.length && !proposalReview.existing.length) dismissSuggestions();
    else showSuggestions();
  }
  function showSuggestions() {
    if (!proposalReview) return;
    const { paths, existing, model, selected } = proposalReview;
    const section = make("div", null, "qb-suggestions"),
      head = make("div", null, "qb-titleline");
    head.append(
      make("h3", paths.length ? "Suggested paths" : "Matching paths"),
      button("Dismiss", dismissSuggestions)
    );
    section.append(head, make("p", "Suggested by " + model, "qb-muted"));
    function diagram(entry) {
      const copy = make("span", null, "qbg-diagram"),
        graphic = make("span");
      copy.append(make("strong", entry.label || entry.id, "qbg-heading"));
      graphic.innerHTML = designer.graphic(entry);
      copy.append(graphic);
      return copy;
    }
    if (paths.length) {
      const list = make("div", null, "qb-suggestion-list");
      const apply = button(
        "",
        async () => {
          const entries = paths.filter((path) => selected.has(path));
          if (await designer.addSuggestions(entries)) {
            removeAddedSuggestions(entries);
            report(
              entries.length === 1
                ? "Added 1 path to the Path designer. Save when ready."
                : `Added ${entries.length} paths to the Path designer. Save when ready.`
            );
          }
        },
        "ld-button kg-primary"
      );
      function updateAction() {
        apply.textContent = selected.size ? `Add selected paths (${selected.size})` : "Add selected paths";
        apply.disabled = !selected.size;
      }
      for (const path of paths) {
        const row = make("div", null, "qbg-row"),
          label = make("label", null, "qbg-choice");
        const check = make("input");
        check.type = "checkbox";
        check.checked = selected.has(path);
        check.setAttribute("aria-label", path.label);
        check.addEventListener("change", () => {
          if (check.checked) selected.add(path);
          else selected.delete(path);
          updateAction();
        });
        label.append(check, diagram(path));
        row.append(
          label,
          button("Open on canvas", () => designer.openSuggestion(path, model), "ld-button qbg-edit")
        );
        list.append(row);
      }
      updateAction();
      section.append(list, apply);
    }
    const properties = new Map(designer.getProfile().properties.map((p) => [p.id, p]));
    const matches = existing.map((id) => properties.get(id)).filter(Boolean);
    if (matches.length) {
      if (paths.length) section.append(make("h4", "Matching paths in the designer"));
      const list = make("div", null, "qb-suggestion-list");
      for (const path of matches) {
        const row = make("div", null, "qbg-row");
        row.append(
          diagram(path),
          button("Edit path", () => designer.openPath(path.id), "ld-button qbg-edit")
        );
        list.append(row);
      }
      section.append(list);
    }
    if (!paths.length && !matches.length)
      section.append(make("p", "No matching path. Try a class or relationship name used in this graph."));
    suggestions.replaceChildren(section);
  }
  ask.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!author.selected()) {
      author.choose();
      return;
    }
    const seq = ++requestSequence,
      btn = ask.querySelector("button");
    btn.disabled = true;
    try {
      const result = await infer("paths", { question: byId("qb-ask").value.trim() });
      if (seq === requestSequence) {
        proposalReview = { ...result, selected: new Set() };
        showSuggestions();
        report(
          result.paths.length ? "Select the paths to add to the Path designer." : "Path search complete."
        );
      }
    } catch (error) {
      if (seq === requestSequence) report(error.message, error.name !== "AbortError");
    } finally {
      btn.disabled = false;
    }
  });
  drawSelection();
  function rememberDraft() {
    if (reloadSaved || state.readonly) return true;
    const board = designer.snapshot();
    const review = proposalReview && {
      ...proposalReview,
      selected: proposalReview.paths
        .map((path, index) => (proposalReview.selected.has(path) ? index : -1))
        .filter((index) => index >= 0)
    };
    return drawer.set(draftKey, {
      revision: state.revision,
      editing: Boolean(board.profile || designer.issue() || board.newClass),
      board,
      question: byId("qb-ask").value,
      model: state.authoring.model,
      review
    });
  }
  window.addEventListener("beforeunload", (event) => {
    if (!rememberDraft()) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  const previous = drawer.get(draftKey);
  if (!state.readonly && previous && (previous.revision === state.revision || previous.editing)) {
    designer.restore(previous.board);
    byId("qb-ask").value = previous.question;
    if (previous.review && previous.model === state.authoring.model) {
      proposalReview = previous.review;
      proposalReview.selected = new Set(proposalReview.selected.map((index) => proposalReview.paths[index]));
      showSuggestions();
    }
    if (previous.editing) {
      dirty(designer.getProfile());
      if (previous.revision !== state.revision) {
        state.revision = previous.revision;
        revisionConflict();
      }
    }
  }
  const question = new URLSearchParams(location.search).get("question");
  if (question) byId("qb-ask").value = question;
  if (state.readonly) {
    for (const field of ask.elements) field.disabled = true;
    page.querySelector("[data-author-choose]").disabled = true;
  } else if (location.hash.startsWith("#term?")) {
    const term = Object.fromEntries(new URLSearchParams(location.hash.slice(6)));
    if (["classes", "properties"].includes(term.type) && term.iri) designer.seed(term);
  }
  if (question || location.hash.startsWith("#term?")) history.replaceState(null, "", location.pathname);
  page.querySelectorAll("[data-qb-file]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try {
        const file = await post("file", { index: Number(btn.dataset.qbFile) });
        const dialog = byId("qb-file-dialog");
        dialog.querySelector("h2").textContent = file.path.split("/").at(-1);
        dialog.querySelector("h2").title = file.path;
        dialog.querySelector("pre").textContent = file.content ?? "This file has not been saved yet.";
        dialog.showModal();
      } catch (error) {
        report(error.message, true);
      }
    })
  );
  function compare(conflicts) {
    const block = byId("qb-comparison");
    block.replaceChildren();
    for (const row of conflicts) {
      block.append(make("h3", row.path));
      for (const [title, text] of [
        ["Saved file", row.existingContent],
        ["Generated from your paths", row.generatedContent]
      ]) {
        block.append(make("h4", title), make("pre", text, "qb-file-content"));
      }
    }
    review.showModal();
  }
  async function save(profile, replace) {
    if (saving) return;
    saving = true;
    const designerHost = byId("qb-designer");
    designerHost.inert = true;
    ask.inert = true;
    suggestions.inert = true;
    byId("qb-confirm").disabled = true;
    try {
      const response = await post("save", { profile, replace });
      if (response.conflicts) {
        reviewedProfile = profile;
        compare(response.conflicts);
        return;
      }
      pending.value = "";
      pending.dispatchEvent(new Event("change", { bubbles: true }));
      state.revision = response.revision;
      designer.acceptSaved();
      savedSource = JSON.stringify(designer.getProfile());
      const refreshed = document.createElement("template");
      refreshed.innerHTML = response.preview;
      const currentPreview = page.querySelector(".qb-live"),
        nextPreview = refreshed.content.querySelector(".qb-live");
      const currentFrame = currentPreview.querySelector("iframe"),
        nextFrame = nextPreview.querySelector("iframe");
      if (
        currentFrame?.dataset.ready &&
        nextFrame?.dataset.configuration &&
        currentFrame.dataset.configuration === nextFrame.dataset.configuration
      ) {
        // The widget still describes these exact saved paths. Only requests need the new revision.
        currentFrame.dataset.src = nextFrame.dataset.src;
      } else {
        currentPreview.replaceWith(nextPreview);
        window.dispatchEvent(new Event("qb-preview-saved"));
      }
      showSuggestions();
      requestSequence++;
      report("Saved to this package.");
    } catch (error) {
      report(error.message, true);
      if (error.status === 409) revisionConflict();
    } finally {
      saving = false;
      designerHost.inert = false;
      ask.inert = false;
      suggestions.inert = false;
      byId("qb-confirm").disabled = false;
      pending.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.readonly) return;
    const issue = designer.issue();
    if (issue) {
      report(issue, true);
      queueMicrotask(() => pending.dispatchEvent(new Event("change", { bubbles: true })));
      return;
    }
    save(designer.getProfile(), false);
  });
  byId("qb-confirm").addEventListener("click", () => {
    const profile = reviewedProfile;
    review.close();
    if (profile) save(profile, true);
  });
  review.addEventListener("close", () => {
    reviewedProfile = null;
  });
})();
