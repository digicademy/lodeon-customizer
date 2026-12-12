// One scenario draft for the selected graph in this tab, including its optional instruction.
const rwRoot = document.getElementById("scenario-workbench");
const rwScreen = document.getElementById("rw-screen");
const rwFooter = document.getElementById("rw-footer-actions");
const rwForm = document.getElementById("rw-save");
const rwModal = document.getElementById("rw-dialog");
const rwState = JSON.parse(rwRoot.dataset.state);
const rwPost = graphAuthoringPost(rwState.key, () => rwState.revision, "scenarios");
const rwDraftKey = "scenarios/" + rwState.key;
const rwUi = { selection: null, search: "", featureForm: null, busy: false, dirty: false, leaving: null };
const rwAuthor = createGraphAuthoring({
  state: rwState.authoring,
  post: rwPost,
  onSelection() {
    rwEditor.modelChanged?.();
    rwDraw();
  }
});
function rwNote(text, error = false) {
  const note = document.getElementById("footnote");
  note.textContent = text;
  note.classList.toggle("error", error);
}
function rwDialog(title, body, buttons = rwButton("Close", "close")) {
  rwModal.querySelector(".heading h2").textContent = title;
  rwModal.querySelector("[data-rw-dialog-body]").innerHTML =
    body + '<p data-rw-error role="alert" hidden></p>';
  rwModal.querySelector(".dialog-footer").innerHTML = buttons;
  if (!rwModal.open) rwModal.showModal();
}
function rwRemember() {
  const assistance = rwUi.selection && rwEditor.draftAssistance?.();
  if (!rwUi.dirty && !rwUi.featureForm?.changed && !assistance) {
    window.workspaceDrafts.remove(rwDraftKey);
    return;
  }
  window.workspaceDrafts.set(rwDraftKey, {
    revision: rwState.revision,
    selection: rwUi.selection,
    dirty: rwUi.dirty,
    featureForm: rwUi.featureForm,
    search: rwUi.search,
    assistance
  });
}
function rwChanged() {
  rwUi.dirty = true;
  rwSetFooter();
  rwRemember();
}
function rwConflict() {
  window.workspaceDrafts.conflict(() => {
    window.removeEventListener("pagehide", rwRemember);
    window.workspaceDrafts.remove(rwDraftKey);
    location.reload();
  });
}
function rwError(error) {
  if (error.name === "AbortError") return;
  rwNote(error.message, true);
  const message = rwModal.open && rwModal.querySelector("[data-rw-error]");
  if (message) {
    message.textContent = error.message;
    message.hidden = false;
  }
  if (error.status === 409) rwConflict();
}
function rwSetFooter() {
  const sel = rwUi.selection;
  const title = sel?.newFeature ? "Save feature and scenario" : "Save scenario";
  rwFooter.innerHTML = sel?.editable ? rwButton(title, "save", "", "kg-primary") : "";
  rwFooter.inert = rwUi.busy;
  const mark = rwForm.elements.changes;
  const value = rwUi.dirty || rwUi.featureForm?.changed ? "changed" : "";
  if (mark.value !== value) {
    mark.value = value;
    mark.dispatchEvent(new Event("change", { bubbles: true }));
  }
}
function rwDraw() {
  rwScreen.innerHTML = rwUi.selection
    ? rwEditor.html()
    : rwOverview(rwState, rwUi.search, (scene) => rwEditor.summary(scene));
  if (rwUi.selection) rwEditor.attach(rwScreen);
  rwSetFooter();
}
function rwAddress(feature, index, instruction) {
  const url = new URL(location.href);
  for (const key of ["feature", "scenario", "instruction", "new"]) url.searchParams.delete(key);
  if (feature) url.searchParams.set("feature", feature);
  if (Number.isInteger(index)) url.searchParams.set("scenario", String(index));
  if (instruction) url.searchParams.set("instruction", instruction);
  if (rwUi.selection?.creating) url.searchParams.set("new", "1");
  history.replaceState(null, "", url);
}
function rwFeatureId(title) {
  const base = rwSlug(title);
  let id = base;
  for (let i = 2; rwState.features.some((feature) => feature.id === id); i++) id = base + "-" + i;
  return id;
}
function rwBlankScene() {
  return {
    id: "",
    title: "",
    group: "",
    source: "  Scenario: \n    When follow-ups are evaluated",
    instruction: null,
    inheritedInstruction: null
  };
}
function rwOpen(id = "", index = null, creating = false, instructionId = null) {
  const saved = rwState.features.find((f) => f.id === id);
  if (id && !saved) throw Error("The selected feature is no longer available.");
  rwUi.selection = null;
  rwUi.dirty = false;
  rwUi.featureForm = null;
  if (creating || Number.isInteger(index)) {
    const feature = saved
      ? structuredClone(saved)
      : {
          id: "",
          title: "",
          description: "",
          path: "",
          origin: "Package",
          local: true,
          text: "",
          scenarios: []
        };
    const scene = creating ? rwBlankScene() : feature.scenarios[index];
    if (!scene) throw Error("The selected scenario is no longer available.");
    const retained = instructionId && scene.retainedInstructions?.find((item) => item.id === instructionId);
    if (retained) scene.instruction = structuredClone(retained);
    rwUi.selection = {
      feature,
      scenario: scene,
      index,
      creating,
      newFeature: !saved,
      editable: creating || scene.editable,
      inherited: !creating && scene.inherited,
      requestedInstructionId: retained?.id,
      appended: []
    };
  }
  rwAddress(id, index, instructionId);
  rwRemember();
  rwDraw();
  rwNote(
    rwUi.selection?.creating ? "New scenario in this graph" : saved?.path || "Scenarios for " + rwState.label
  );
  window.scrollTo(0, 0);
}
function rwNavigate(id, index, creating, instructionId) {
  if (!rwUi.dirty) return rwOpen(id, index, creating, instructionId);
  rwUi.leaving = [id, index, creating, instructionId];
  rwDialog(
    "Leave this scenario without saving?",
    "<p>Your edits are still in the scenario designer.</p>",
    rwButton("Keep editing", "close") + rwButton("Discard edits", "discard-and-leave", "", "kg-primary")
  );
}
function rwAppendScenarios(scenarios) {
  if (!rwUi.selection?.creating || !scenarios.length) return;
  for (const scene of scenarios)
    rwUi.selection.appended.push({ ...scene, group: rwUi.selection.scenario.group || "" });
  rwChanged();
}
const rwEditor = createScenarioEditor({
  root: rwScreen,
  author: rwAuthor,
  post: rwPost,
  changed: rwChanged,
  draw: rwDraw,
  note: rwNote,
  dialog: rwDialog,
  close: () => rwModal.close(),
  button: rwButton,
  escape: rwEscape,
  getState: () => rwState,
  getSelection: () => rwUi.selection,
  appendScenarios: rwAppendScenarios,
  openList: () => rwNavigate(),
  save: () => rwSaveScenario(),
  remove: () => rwConfirmLifecycle(false),
  restore: () => rwConfirmLifecycle(true)
});
async function rwSave(changes) {
  if (rwUi.busy) return false;
  rwUi.busy = true;
  rwScreen.inert = rwModal.inert = rwFooter.inert = true;
  try {
    Object.assign(rwState, await rwPost("save", { changes }));
    rwUi.dirty = false;
    rwUi.featureForm = null;
    window.workspaceDrafts.remove(rwDraftKey);
    if (rwModal.open) rwModal.close();
    return true;
  } finally {
    rwUi.busy = false;
    rwScreen.inert = rwModal.inert = rwFooter.inert = false;
  }
}
async function rwSaveScenario() {
  const sel = rwUi.selection;
  if (!sel?.editable || rwUi.busy) return;
  const invalid = rwScreen.querySelector("input:invalid,textarea:invalid,select:invalid");
  if (invalid) {
    invalid.focus();
    invalid.reportValidity();
    return;
  }
  if (!rwUi.dirty) return rwNote("No scenario changes to save.");
  const { feature, scenario, creating, newFeature } = sel;
  if (!scenario.title.trim()) throw Error("Give the scenario a title.");
  const id = newFeature ? rwFeatureId(feature.title) : feature.id;
  const changes = { features: {}, instructions: {} };
  const known = rwState.features.find((f) => f.id === id);
  let source = known?.text ?? "";
  if (newFeature) {
    rwCheckFeatureHeader(feature.title, feature.description);
    source =
      "Feature: " +
      feature.title.trim() +
      "\n" +
      (feature.description.trim()
        ? "  " + feature.description.trimEnd().split(/\r?\n/).join("\n  ") + "\n"
        : "");
    changes.order = [...rwState.order, id];
  }
  const key = rwScenarioId(feature, scenario);
  if (!creating) {
    const original = known.scenarios[sel.index];
    source = rwReplaceSource(source, original, scenario.source);
    if (original.id !== key) changes.renames = { [original.id]: key };
  } else source = rwAppendSource(source, scenario);
  if (Object.hasOwn(scenario, "instructionEdit")) changes.instructions[key] = scenario.instructionEdit;
  for (const extra of sel.appended) {
    source = rwAppendSource(source, extra);
    if (extra.instruction || extra.instructionEdit)
      changes.instructions[rwScenarioId(feature, extra)] = extra.instructionEdit || extra.instruction;
  }
  if (!known || source !== known.text) changes.features[id] = source;
  if (!Object.keys(changes.features).length) delete changes.features;
  if (!Object.keys(changes.instructions).length) delete changes.instructions;
  if (!Object.keys(changes).length) {
    rwUi.dirty = false;
    rwSetFooter();
    rwRemember();
    return rwNote("No scenario changes to save.");
  }
  if (!(await rwSave(changes))) return;
  const index = rwState.features.find((f) => f.id === id)?.scenarios.findIndex((s) => s.id === key);
  if (index >= 0) rwOpen(id, index, false, sel.requestedInstructionId);
  else rwOpen();
  rwNote(sel.appended.length ? `Saved ${sel.appended.length + 1} scenarios.` : "Saved scenario.");
}
function rwConfirmLifecycle(reset) {
  const sel = rwUi.selection;
  if (!sel?.editable || sel.creating || Boolean(sel.inherited) !== reset) return;
  const label = reset ? "Restore inherited scenario" : "Delete scenario";
  const detail = reset
    ? "Use the inherited conditions, actions and instruction for this scenario."
    : sel.feature.scenarios.length === 1
      ? "Deleting the only scenario also removes this feature from the graph."
      : "Remove this scenario and its instruction. The other scenarios in the feature stay in place.";
  rwDialog(
    label + "?",
    `<p>${rwEscape(sel.scenario.title)}</p><p>${detail}</p>`,
    rwButton("Cancel", "close") +
      rwButton(label, reset ? "confirm-restore" : "confirm-delete", "", "kg-primary")
  );
}
async function rwApplyLifecycle(reset) {
  const sel = rwUi.selection;
  if (!sel?.editable || sel.creating || Boolean(sel.inherited) !== reset) return;
  const feature = rwState.features.find((row) => row.id === sel.feature.id);
  const old = feature.scenarios[sel.index];
  const removingFile = !reset && feature.scenarios.length === 1;
  const text = removingFile ? null : rwReplaceSource(feature.text, old, reset ? sel.inherited.source : null);
  const changes = { features: { [feature.id]: text } };
  if (reset) {
    const id = rwScenarioId(feature, { ...old, title: sel.inherited.title });
    if (old.id !== id) changes.renames = { [old.id]: id };
    if (old.instruction || old.inheritedInstruction) changes.instructions = { [id]: "inherit" };
  } else if (removingFile) changes.order = rwState.order.filter((id) => id !== feature.id);
  if (await rwSave(changes)) {
    rwOpen();
    rwNote(reset ? "Restored inherited scenario." : "Deleted scenario.");
  }
}
function rwOpenFeature(id) {
  const file = rwState.features.find((feature) => feature.id === id);
  if (!file) return;
  rwAddress(id);
  const pos = rwState.order.indexOf(id);
  rwUi.featureForm = {
    id,
    title: file.title,
    description: file.description || "",
    enabled: file.enabled,
    source: file.text || "",
    position: pos < 0 ? rwState.order.length : pos,
    limits: { ...rwState.limits },
    changed: false,
    page: "header"
  };
  rwFeatureDialog();
}
function rwFeatureDialog() {
  const form = rwUi.featureForm,
    feature = rwState.features.find((f) => f.id === form.id);
  if (!feature) return;
  const back = rwButton("Back to feature", "feature-header");
  const save = rwButton("Save feature", "feature-save", "", "kg-primary");
  if (form.page === "evaluation")
    return rwDialog("Evaluation settings", rwEvaluation(form, rwState), back + save);
  if (form.page === "source") {
    const source = rwField(
      "sf-source",
      "Gherkin source",
      "Edit the complete file, including its Rule groups, comments and data tables.",
      `<textarea spellcheck="false" rows="16" id="sf-source" data-sf="source">${rwEscape(form.source)}</textarea>`
    );
    return rwDialog(
      "Edit Gherkin source",
      `<div class="pw-editor">${source}<small>${rwEscape(feature.path)}</small></div>`,
      back + save
    );
  }
  rwDialog("Edit feature", rwFeatureModal(form, feature), rwButton("Cancel", "close") + save);
}
function rwFeatureInput(el) {
  const form = rwUi.featureForm,
    name = el.dataset.sf;
  if (!form || !name) return;
  if (name === "maxMatchesPerTurn") form.limits[name] = el.value === "" ? "" : Number(el.value);
  else if (name === "oncePerRulePerTurn") form.limits[name] = el.checked;
  else if (name === "position") form.position = Number(el.value);
  else if (name === "enabled") {
    form.enabled = el.checked;
    rwModal.querySelector("#sf-position").disabled = !el.checked;
  } else form[name] = el.value;
  form.changed = true;
  rwSetFooter();
  rwRemember();
}
function rwFromRaw(form, feature) {
  if (form.source === (feature.text || "")) return;
  const lines = form.source.split(/\r?\n/);
  const at = lines.findIndex((line) => /^\s*Feature:/.test(line));
  if (at < 0) throw Error("The feature file needs a Feature heading.");
  const body = [];
  for (const line of lines.slice(at + 1)) {
    if (rwChildHeading.test(line)) break;
    if (!/^\s*#/.test(line)) body.push(line);
  }
  form.title = lines[at].split(/Feature:\s*/)[1].trim();
  const content = body.filter((line) => line.trim());
  const indent = content.length ? Math.min(...content.map((line) => line.match(/^[ \t]*/)[0].length)) : 0;
  form.description = body
    .map((line) => line.slice(indent))
    .join("\n")
    .trim();
}
function rwFeaturePage(next) {
  const form = rwUi.featureForm,
    feature = rwState.features.find((f) => f.id === form.id);
  if (form.page === "source") rwFromRaw(form, feature);
  if (next === "source") {
    // Apply edits already made in the title/description fields to the editable source first.
    const current = { ...feature, text: form.source };
    const parsed = { ...form };
    rwFromRaw(parsed, feature);
    if (form.source !== (feature.text || ""))
      Object.assign(current, { title: parsed.title, description: parsed.description });
    if (current.title !== form.title || current.description !== form.description)
      form.source = rwFeatureText(current, form.title.trim(), form.description.trimEnd());
  }
  form.page = next;
  rwFeatureDialog();
}
async function rwSaveFeature() {
  const form = rwUi.featureForm,
    feature = rwState.features.find((f) => f.id === form.id);
  const current = { ...feature, text: form.source };
  if (form.source !== (feature.text || "")) {
    const parsed = { ...form };
    rwFromRaw(parsed, feature);
    current.title = parsed.title;
    current.description = parsed.description;
    if (form.page === "source") {
      form.title = parsed.title;
      form.description = parsed.description;
    }
  }
  const text = rwFeatureText(current, form.title.trim(), form.description.trimEnd());
  const changes = {};
  if (text !== feature.text) changes.features = { [feature.id]: text };
  const order = rwState.order.filter((id) => id !== feature.id);
  if (form.enabled) order.splice(form.position, 0, feature.id);
  if (JSON.stringify(order) !== JSON.stringify(rwState.order)) changes.order = order;
  if (JSON.stringify(rwState.limits) !== JSON.stringify(form.limits)) {
    if (!Number.isInteger(form.limits.maxMatchesPerTurn) || form.limits.maxMatchesPerTurn < 1)
      throw Error("Enter a positive whole number for maximum matches per turn.");
    changes.limits = form.limits;
  }
  if (!Object.keys(changes).length) {
    rwModal.close();
    return;
  }
  if (await rwSave(changes)) {
    rwOpen();
    rwNote("Saved feature.");
  }
}
async function rwAction(action, value, el) {
  if (rwUi.busy) return;
  if (action === "close") return rwModal.close();
  if (action === "all") return rwNavigate();
  if (action === "discard-and-leave") {
    rwModal.close();
    const [id, index, creating, instruction] = rwUi.leaving;
    if (id && index === null && !creating) {
      rwOpen();
      rwOpenFeature(id);
      return;
    }
    return rwOpen(id, index, creating, instruction);
  }
  if (action === "pick") return rwNavigate(...JSON.parse(value));
  if (action === "open-instruction" && rwUi.selection)
    return rwNavigate(rwUi.selection.feature.id, rwUi.selection.index, false, value);
  if (action === "new-feature" || action === "new-in-feature") return rwNavigate(value, null, true);
  if (action === "feature-edit") return rwOpenFeature(value);
  if (action === "feature-header") return rwFeaturePage("header");
  if (action === "feature-source") return rwFeaturePage("source");
  if (action === "evaluation") return rwFeaturePage("evaluation");
  if (action === "feature-save") return rwSaveFeature();
  if (action === "save") return rwSaveScenario();
  if (action === "customize" && rwUi.selection) {
    rwUi.selection.editable = true;
    rwDraw();
    return;
  }
  if (action === "restore" || action === "delete") return rwConfirmLifecycle(action === "restore");
  if (action === "confirm-restore" || action === "confirm-delete")
    return rwApplyLifecycle(action === "confirm-restore");
  if (rwUi.selection) return rwEditor.click(action, value, el);
}
function rwClick(event) {
  const button = event.target.closest("button[data-rw-action]");
  if (button && !button.disabled)
    rwAction(button.dataset.rwAction, button.dataset.rwValue, button).catch(rwError);
}
rwRoot.addEventListener("click", rwClick);
rwFooter.addEventListener("click", rwClick);
rwModal.addEventListener("close", () => {
  if (!rwUi.featureForm || rwModal.open) return;
  rwUi.featureForm = null;
  rwAddress();
  rwSetFooter();
  rwRemember();
});
rwScreen.addEventListener("input", (event) => {
  if (event.target.id === "rw-overview-search") {
    rwUi.search = event.target.value;
    const rows = rwFeatureList(rwState, rwUi.search, (scene) => rwEditor.summary(scene));
    rwScreen.querySelector(".sf-feature-list").innerHTML = rows.html;
    rwScreen.querySelector("[data-rw-count]").textContent = rows.count;
  } else if (rwUi.selection) {
    try {
      rwEditor.input(event.target);
    } catch (error) {
      rwError(error);
    }
  }
});
rwModal.addEventListener("input", (event) => rwFeatureInput(event.target));
rwForm.addEventListener("submit", (event) => {
  event.preventDefault();
  (rwUi.featureForm ? rwSaveFeature() : rwSaveScenario()).catch(rwError);
});
window.addEventListener("pagehide", rwRemember);
const rwParams = new URLSearchParams(location.search);
const rwPrevious = window.workspaceDrafts.get(rwDraftKey);
const rwLatestRevision = rwState.revision;
function rwInitial() {
  const id = rwParams.get("feature") || "";
  const number = rwParams.get("scenario");
  const index = number !== null && /^\d+$/.test(number) ? Number(number) : null;
  const creating = rwParams.get("new") === "1";
  const instruction = rwParams.get("instruction");
  if (rwPrevious) {
    rwState.revision = rwPrevious.revision;
    Object.assign(rwUi, {
      selection: rwPrevious.selection,
      featureForm: rwPrevious.featureForm,
      dirty: rwPrevious.dirty,
      search: rwPrevious.search
    });
    if (rwUi.selection && rwPrevious.assistance && rwLatestRevision === rwPrevious.revision)
      rwEditor.restoreAssistance?.(rwPrevious.assistance);
    rwDraw();
    if (rwUi.featureForm && rwLatestRevision === rwPrevious.revision) rwFeatureDialog();
    rwNote("Restored your unsaved scenario edits.");
    if (rwLatestRevision !== rwPrevious.revision) rwConflict();
    else if (
      rwUi.selection &&
      id &&
      (rwUi.selection.feature.id !== id ||
        rwUi.selection.index !== index ||
        creating !== rwUi.selection.creating ||
        (instruction && instruction !== rwUi.selection.scenario.instruction?.id))
    ) {
      rwNavigate(id, index, creating, instruction);
    }
    return;
  }
  if (creating) return rwOpen(id, null, true);
  if (index !== null) {
    rwOpen(id, index, false, instruction);
    if (rwParams.has("instruction")) {
      const field = rwScreen.querySelector("#rw-wording");
      if (field && rwUi.selection?.scenario.instruction?.id === rwParams.get("instruction")) {
        field.scrollIntoView({ block: "center" });
        field.focus({ preventScroll: true });
      }
    }
  } else {
    rwOpen();
    if (id) rwOpenFeature(id);
  }
  if (rwState.issues?.length) rwNote(rwState.issues.join(" "), true);
}
try {
  rwInitial();
} catch (error) {
  rwOpen();
  rwError(error);
}
