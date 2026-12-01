// The saved widget and the editable path draft meet only on a successful Save.
(() => {
  const page = document.querySelector("#query-builder");
  if (!page) return;
  const state = JSON.parse(page.dataset.state);
  const byId = id => document.getElementById(id);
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
  const form = byId("qb-save"), pending = form.elements.changes;
  const status = byId("footnote"), review = byId("qb-review");
  const ask = byId("qb-ask-form"), suggestions = byId("qb-proposals");
  let editSequence = 0, requestSequence = 0, reviewedProfile = null, saving = false;
  let proposalReview = null;
  function report(message, error = false) {
    status.textContent = message;
    status.classList.toggle("error", Boolean(error));
  }
  const post = graphAuthoringPost(state.key, () => state.revision);
  let savedSource;
  function dirty(source) {
    editSequence++;
    pending.value = JSON.stringify(source) !== savedSource || designer.issue() ? "edited" : "";
    pending.dispatchEvent(new Event("change", {bubbles:true}));
    report(pending.value ? "Unsaved Query Builder changes." : "The draft matches the saved paths.");
  }
  const author = createGraphAuthoring({
    state: state.authoring, post,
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
    const result = await author.request(action, {profile:designer.getProfile(), ...fields});
    if (version !== editSequence) throw new Error("The draft changed. Request a fresh suggestion.");
    return {...result, model:result.model.label + " · " + author.sourceLabel(result.model)};
  }
  const designer = createPathDesigner(byId("qb-designer"), {
    profile:state.profile, ontology:state.ontology, icons:state.icons, readonly:state.readonly,
    onChange:dirty, report, onSelectModel:author.choose,
    onQuestion: wording => window.open("/graphs/questions/" + encodeURIComponent(state.key) + "?" +
      new URLSearchParams({example:wording}), "_blank", "noopener"),
    onSuggest: (kind, entry) => infer("setting", {kind, entry}),
    onSuggestionUsed: entry => removeAddedSuggestions([entry])
  });
  savedSource = JSON.stringify(designer.getProfile());
  function dismissSuggestions() {
    proposalReview = null;
    suggestions.replaceChildren();
  }
  function removeAddedSuggestions(entries) {
    if (!proposalReview) return;
    const added = new Set(entries);
    proposalReview.paths = proposalReview.paths.filter(path => !added.has(path));
    for (const entry of added) proposalReview.selected.delete(entry);
    if (!proposalReview.paths.length && !proposalReview.existing.length) dismissSuggestions();
    else showSuggestions();
  }
  function showSuggestions() {
    if (!proposalReview) return;
    const {paths, existing, model, selected} = proposalReview;
    const section = make("div", null, "qb-suggestions"), head = make("div", null, "qb-titleline");
    head.append(make("h3", paths.length ? "Suggested paths" : "Matching paths"), button("Dismiss", dismissSuggestions));
    section.append(head, make("p", "Suggested by " + model, "qb-muted"));
    function diagram(entry) {
      const copy = make("span", null, "qbg-diagram"), graphic = make("span");
      copy.append(make("strong", entry.label || entry.id, "qbg-heading"));
      graphic.innerHTML = designer.graphic(entry);
      copy.append(graphic);
      return copy;
    }
    if (paths.length) {
      const list = make("div", null, "qb-suggestion-list");
      const apply = button("", () => {
        const entries = paths.filter(path => selected.has(path));
        if (designer.addSuggestions(entries)) {
          removeAddedSuggestions(entries);
          report(entries.length === 1 ? "Added 1 path to the Path designer. Save when ready."
            : `Added ${entries.length} paths to the Path designer. Save when ready.`);
        }
      }, "ld-button kg-primary");
      function updateAction() {
        apply.textContent = selected.size ? `Add selected paths (${selected.size})` : "Add selected paths";
        apply.disabled = !selected.size;
      }
      for (const path of paths) {
        const row = make("div", null, "qbg-row"), label = make("label", null, "qbg-choice");
        const check = make("input");
        check.type = "checkbox"; check.checked = selected.has(path);
        check.setAttribute("aria-label", path.label);
        check.addEventListener("change", () => {
          if (check.checked) selected.add(path);
          else selected.delete(path);
          updateAction();
        });
        label.append(check, diagram(path));
        row.append(label, button("Open on canvas", () => designer.openSuggestion(path, model), "ld-button qbg-edit"));
        list.append(row);
      }
      updateAction();
      section.append(list, apply);
    }
    const properties = new Map(designer.getProfile().properties.map(p => [p.id, p]));
    const matches = existing.map(id => properties.get(id)).filter(Boolean);
    if (matches.length) {
      if (paths.length) section.append(make("h4", "Matching paths in the designer"));
      const list = make("div", null, "qb-suggestion-list");
      for (const path of matches) {
        const row = make("div", null, "qbg-row");
        row.append(diagram(path), button("Edit path", () => designer.openPath(path.id), "ld-button qbg-edit"));
        list.append(row);
      }
      section.append(list);
    }
    if (!paths.length && !matches.length) section.append(make("p", "No matching path. Try a class or relationship name used in this graph."));
    suggestions.replaceChildren(section);
  }
  ask.addEventListener("submit", async event => {
    event.preventDefault();
    if (!author.selected()) { author.choose(); return; }
    const seq = ++requestSequence, btn = ask.querySelector("button");
    btn.disabled = true;
    try {
      const result = await infer("paths", {question:byId("qb-ask").value.trim()});
      if (seq === requestSequence) {
        proposalReview = {...result, selected:new Set()};
        showSuggestions();
        report(result.paths.length ? "Select the paths to add to the Path designer." : "Path search complete.");
      }
    } catch (error) { if (seq === requestSequence) report(error.message, error.name !== "AbortError"); }
    finally { btn.disabled = false; }
  });
  drawSelection();
  const question = new URLSearchParams(location.search).get("question");
  if (question) byId("qb-ask").value = question;
  if (state.readonly) {
    for (const field of ask.elements) field.disabled = true;
    page.querySelector("[data-author-choose]").disabled = true;
  } else if (location.hash.startsWith("#term?")) {
    const term = Object.fromEntries(new URLSearchParams(location.hash.slice(6)));
    if (["classes","properties"].includes(term.type) && term.iri) designer.seed(term);
    history.replaceState(null, "", location.pathname);
  }
  page.querySelectorAll("[data-qb-file]").forEach(btn => btn.addEventListener("click", async () => {
    try {
      const file = await post("file", {index:Number(btn.dataset.qbFile)});
      const dialog = byId("qb-file-dialog");
      dialog.querySelector("h2").textContent = file.path;
      dialog.querySelector("code").textContent = file.content ?? "This file has not been saved yet.";
      dialog.showModal();
    } catch (error) { report(error.message, true); }
  }));
  function compare(conflicts) {
    const block = byId("qb-comparison"); block.replaceChildren();
    for (const row of conflicts) {
      block.append(make("h3", row.path));
      for (const [title, text] of [["Saved file", row.existingContent], ["Generated from your paths", row.generatedContent]]) {
        block.append(make("h4", title), make("pre", text, "qb-file-content"));
      }
    }
    review.showModal();
  }
  async function save(profile, replace) {
    if (saving) return;
    saving = true;
    const designerHost = byId("qb-designer");
    designerHost.inert = true; ask.inert = true; suggestions.inert = true; byId("qb-confirm").disabled = true;
    try {
      const response = await post("save", {profile, replace});
      if (response.conflicts) { reviewedProfile = profile; compare(response.conflicts); return; }
      pending.value = ""; pending.dispatchEvent(new Event("change", {bubbles:true}));
      state.revision = response.revision;
      designer.acceptSaved();
      savedSource = JSON.stringify(designer.getProfile());
      const refreshed = document.createElement("template");
      refreshed.innerHTML = response.preview;
      page.querySelector(".qb-live").replaceWith(refreshed.content.querySelector(".qb-live"));
      window.dispatchEvent(new Event("qb-preview-saved"));
      showSuggestions();
      requestSequence++;
      report("Saved to this package.");
    } catch (error) { report(error.message, true); }
    finally {
      saving = false; designerHost.inert = false; ask.inert = false; suggestions.inert = false; byId("qb-confirm").disabled = false;
      pending.dispatchEvent(new Event("change", {bubbles:true}));
    }
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    if (state.readonly) return;
    const issue = designer.issue();
    if (issue) { report(issue, true); queueMicrotask(() => pending.dispatchEvent(new Event("change", {bubbles:true}))); return; }
    save(designer.getProfile(), false);
  });
  byId("qb-confirm").addEventListener("click", () => {
    const profile = reviewedProfile;
    review.close();
    if (profile) save(profile, true);
  });
  review.addEventListener("close", () => { reviewedProfile = null; });
})();
