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
  const status = byId("footnote"), modelDialog = byId("qb-model-dialog"), review = byId("qb-review");
  const ask = byId("qb-ask-form"), suggestions = byId("qb-proposals");
  let model = state.models.some(row => row.id === state.defaultModel) ? state.defaultModel : state.models[0]?.id || "";
  if (!state.models.some(row => row.id === model)) model = "";
  let editSequence = 0, requestSequence = 0, reviewedProfile = null, saving = false;
  function report(message, error = false) {
    status.textContent = message;
    status.classList.toggle("error", Boolean(error));
  }
  async function post(action, fields = {}) {
    const response = await fetch(location.pathname, {method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action, revision:state.revision, ...fields})});
    const value = await response.json();
    if (!response.ok) throw new Error(value.message || "The operation could not be completed.");
    return value;
  }
  let savedSource;
  function dirty(source) {
    editSequence++;
    pending.value = JSON.stringify(source) !== savedSource || designer.issue() ? "edited" : "";
    pending.dispatchEvent(new Event("change", {bubbles:true}));
    report(pending.value ? "Unsaved Query Builder changes." : "The draft matches the saved paths.");
  }
  const selected = () => state.models.find(row => row.id === model);
  function chooseModel() {
    const list = modelDialog.querySelector(".author-model-list");
    list.replaceChildren();
    for (const row of [...state.models, {id:"", label:"Manual editing"}]) {
      const btn = button("", () => {
        model = row.id;
        requestSequence++; suggestions.replaceChildren(); modelDialog.close(); drawSelection();
      }, "ui-list-row author-choice");
      btn.setAttribute("aria-pressed", String(row.id === model));
      const copy = make("span", null, "rowcopy");
      copy.append(make("strong", row.label), make("small", row.id ? "Personal model in this package" : "Draw and write directly"));
      btn.append(copy, make("span", row.id === model ? "✓" : ""));
      list.append(btn);
    }
    if (!state.models.length) list.prepend(make("p", "Add a personal model under Models to request suggestions."));
    modelDialog.showModal();
  }
  function drawSelection() {
    byId("qb-model").querySelector("strong").textContent = selected()?.label || "Manual editing";
    ask.querySelector("button").textContent = model ? "Suggest paths" : "Choose a model";
  }
  async function infer(action, fields) {
    const choice = selected();
    if (!choice) { chooseModel(); throw new Error("Choose an authoring model, then request a suggestion."); }
    const version = editSequence;
    const result = await post(action, {model:choice.id, profile:designer.getProfile(), ...fields});
    if (choice.id !== model || version !== editSequence) throw new Error("The draft or model changed. Request a fresh suggestion.");
    return {model:choice.label, ...result};
  }
  const designer = createPathDesigner(byId("qb-designer"), {
    profile:state.profile, ontology:state.ontology, icons:state.icons, readonly:state.readonly,
    onChange:dirty, report, onSelectModel:chooseModel,
    onQuestion: wording => window.open("/graphs/design/" + encodeURIComponent(state.key) + "#question//" +
      new URLSearchParams({wording}), "_blank", "noopener"),
    onSuggest: (kind, entry) => infer("inspect", {kind, entry})
  });
  savedSource = JSON.stringify(designer.getProfile());
  function showSuggestions(result) {
    const section = make("div", null, "qb-suggestions"), head = make("div", null, "qb-titleline");
    head.append(make("h3", result.paths.length ? "Suggested paths" : "Matching paths"),
      button("Dismiss", () => suggestions.replaceChildren()));
    section.append(head);
    const list = make("div", null, "qb-suggestion-list");
    function add(entry, candidate) {
      const row = make("div", null, "qbg-row"), copy = make("div");
      copy.append(make("strong", entry.label || entry.id, "qbg-heading"));
      const graph = make("div");
      graph.innerHTML = designer.graphic(entry);
      copy.append(graph);
      const open = () => candidate ? designer.openSuggestion(entry, result.model) : designer.openPath(entry.id);
      row.append(copy, button(candidate ? "Open on canvas" : "Edit path", open, "ld-button qbg-edit"));
      list.append(row);
    }
    for (const candidate of result.paths) add(candidate, true);
    const properties = designer.getProfile().properties;
    for (const id of result.existing) {
      const path = properties.find(p => p.id === id);
      if (path) add(path, false);
    }
    if (!list.childElementCount) section.append(make("p", "No matching path. Try a class or relationship name used in this graph."));
    section.append(list); suggestions.replaceChildren(section);
  }
  ask.addEventListener("submit", async event => {
    event.preventDefault();
    if (!model) { chooseModel(); return; }
    const seq = ++requestSequence, btn = ask.querySelector("button");
    btn.disabled = true; suggestions.replaceChildren(); report("Asking " + selected().label + " for paths…");
    try {
      const result = await infer("suggest", {question:byId("qb-ask").value.trim()});
      if (seq === requestSequence) { showSuggestions(result); report("Review the proposed paths before saving."); }
    } catch (error) { report(error.message, true); }
    finally { btn.disabled = false; }
  });
  byId("qb-model").addEventListener("click", chooseModel);
  drawSelection();
  if (state.readonly) {
    for (const field of ask.elements) field.disabled = true;
    byId("qb-model").disabled = true;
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
    designerHost.inert = true; ask.inert = true; byId("qb-confirm").disabled = true;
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
      suggestions.replaceChildren();
      requestSequence++;
      report("Saved to this package.");
    } catch (error) { report(error.message, true); }
    finally {
      saving = false; designerHost.inert = false; ask.inert = false; byId("qb-confirm").disabled = false;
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
