const cqRoot = document.getElementById("questions-workbench");
const cqScreen = document.getElementById("cq-screen");
const cqForm = document.getElementById("cq-save");
const cqState = JSON.parse(cqRoot.dataset.state);
const cqPost = graphAuthoringPost(cqState.key, () => cqState.revision, "questions");
const cqView = {
  current: null,
  fresh: null,
  edits: new Map(),
  find: "",
  filters: new Set(),
  folds: new Set(),
  proposals: null,
  expectations: null,
  seeded: false,
  saving: false,
  referenceRun: null
};
const cqDraftKey = "questions/" + cqState.key;
function cqRemember(event) {
  const changes = cqChanges();
  if (!changes.length && !cqView.proposals && !cqView.expectations) {
    window.workspaceDrafts.remove(cqDraftKey);
    return;
  }
  const editedIds = new Set(changes.map(([id]) => id));
  if (cqView.current) editedIds.add(cqView.current);
  const saved = window.workspaceDrafts.set(cqDraftKey, {
    revision: cqState.revision,
    originals: cqState.questions.filter((q) => editedIds.has(q.metadata.id)),
    edits: changes.filter(([id]) => id),
    current: cqView.current,
    fresh: cqView.fresh,
    seeded: cqView.seeded,
    filters: [...cqView.filters],
    folds: [...cqView.folds],
    find: cqView.find,
    model: cqAuthor.selected()?.id,
    proposals: cqView.proposals,
    expectations: cqView.expectations
  });
  if (!saved && event?.type === "beforeunload") {
    event.preventDefault();
    event.returnValue = "";
  }
}
function cqConflict() {
  window.workspaceDrafts.conflict(() => {
    window.removeEventListener("pagehide", cqRemember);
    window.removeEventListener("beforeunload", cqRemember);
    window.workspaceDrafts.remove(cqDraftKey);
    location.reload();
  });
}
const cqAuthor = createGraphAuthoring({
  state: cqState.authoring,
  post: cqPost,
  onSelection() {
    cqView.proposals = cqView.expectations = null;
    cqDraw();
  }
});
function cqNote(message, error = false) {
  const note = document.getElementById("footnote");
  note.textContent = message;
  note.classList.toggle("error", error);
}
function cqBlank(wording = "", guidance = "") {
  return {
    title: "",
    wording,
    guidance,
    reference: "",
    metadata: {
      id: "",
      category: "general",
      enabled: true,
      suggestion: { enabled: false, initial: false },
      benchmark: { enabled: false }
    }
  };
}
function cqCurrent() {
  return cqView.current === "" ? cqView.fresh : cqView.edits.get(cqView.current);
}
function cqEntries() {
  return cqState.questions.map((q) => cqView.edits.get(q.metadata.id) || q);
}
function cqChanges() {
  const saved = new Map(cqState.questions.map((q) => [q.metadata.id, q]));
  const changes = [...cqView.edits].filter(([id, q]) => JSON.stringify(q) !== JSON.stringify(saved.get(id)));
  if (cqView.fresh && JSON.stringify(cqView.fresh) !== JSON.stringify(cqBlank()))
    changes.push(["", cqView.fresh]);
  return changes;
}
function cqDirty() {
  const changes = cqChanges();
  cqForm.elements.changes.value = changes.length ? "changed" : "";
  cqForm.elements.changes.dispatchEvent(new Event("change", { bubbles: true }));
  document.getElementById("cq-footer-actions").innerHTML =
    cqView.current === null
      ? changes.length
        ? cqButton("Save questions", "save", "kg-primary")
        : ""
      : (cqView.current === "" ? cqButton("Discard draft", "discard") : "") +
        cqButton("Save question", "save", "kg-primary");
  if (cqView.saving) document.getElementById("cq-footer-actions").inert = true;
}
function cqBuilderLink(wording) {
  return (
    "/graphs/query-builder/" +
    encodeURIComponent(cqState.key) +
    "?" +
    new URLSearchParams({ question: wording })
  );
}
function cqAddress() {
  const url = new URL(location.href);
  url.searchParams.delete("example");
  if (cqView.current) url.searchParams.set("id", cqView.current);
  else url.searchParams.delete("id");
  history.replaceState(null, "", url);
}
function cqAbortReference() {
  cqView.referenceRun?.abort();
  cqView.referenceRun = null;
}
function cqReferenceReady(q) {
  return Boolean(q.reference.trim() && cqState.endpoint && ["GET", "POST"].includes(cqState.method));
}
function cqDraw() {
  cqAbortReference();
  const model = cqAuthor.selected();
  const url = "/graphs/prompts/" + encodeURIComponent(cqState.key);
  cqScreen.innerHTML = `<div class="cq-heading"><h1>Competency Questions</h1>
    ${cqButton("i", "help", "info", 'aria-haspopup="dialog" aria-label="How the Assistant uses these questions"')}</div>
    <p class="kg-lead">Choose questions to suggest to readers or to ask in a benchmark. In <a class="kg-link" href="${cqEscape(url)}">Prompts</a>, you set the instructions the model follows when it answers.</p>
    ${cqState.sharedWith.length ? `<p class="feedback">This portfolio is also used by ${cqEscape(cqState.sharedWith.join(", "))}. Saving a change creates a separate copy for ${cqEscape(cqState.label)}.</p>` : ""}
    ${document.getElementById("cq-model-control").innerHTML}${cqView.current === null ? cqList(cqEntries(), cqView, model) : cqDetail(cqCurrent(), cqView, cqState, model)}`;
  cqScreen.querySelector("[data-author-name]").textContent =
    model?.label || (cqState.authoring.model ? "Model unavailable" : "Manual editing");
  cqUpdateAccept();
  cqDirty();
}
function cqOpen(id) {
  cqView.expectations = null;
  cqView.folds.clear();
  if (id === "") cqView.fresh ??= cqBlank();
  else if (id !== null && !cqView.edits.has(id)) {
    const saved = cqState.questions.find((q) => q.metadata.id === id);
    if (!saved) return;
    cqView.edits.set(id, structuredClone(saved));
  }
  cqView.current = id;
  cqAddress();
  cqDraw();
  cqNote(cqState.target);
  if (id !== null) cqScreen.querySelector("#cq-wording")?.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}
function cqUpdateUses(q) {
  const m = q.metadata;
  for (const [key, value] of Object.entries({
    starter: m.suggestion.enabled && m.suggestion.initial,
    suggestion: m.suggestion.enabled,
    benchmark: m.benchmark.enabled
  })) {
    const input = cqScreen.querySelector(`[data-cq-field="${key}"]`);
    input.checked = m.enabled && value;
    input.disabled = !m.enabled;
  }
}
function cqInvalidateWording() {
  cqView.expectations = null;
  cqScreen.querySelector(".cq-proposals")?.remove();
}
function cqInput(el) {
  const key = el.dataset.cqField;
  if (key === "filter") {
    cqView.find = el.value;
    cqScreen.querySelector("#cq-list").innerHTML = cqCards(cqEntries(), cqView.filters, el.value);
    return;
  }
  const q = cqCurrent();
  if (!q) return;
  const m = q.metadata,
    b = m.benchmark,
    s = m.suggestion;
  if (["title", "wording", "reference", "guidance"].includes(key)) {
    q[key] = el.value;
    if (key === "wording" || key === "guidance") {
      cqInvalidateWording();
      cqScreen.querySelector('[data-cq-action="expectation"]').disabled =
        !q.wording.trim() || !cqAuthor.selected();
      cqScreen.querySelector("#cq-to-builder").href = cqBuilderLink(q.wording);
    }
    if (key === "reference") {
      cqAbortReference();
      const panel = el.closest(".cq-reference");
      panel.querySelector("[data-qb-query-status]").textContent = "";
      panel.querySelector("[data-qb-query-results]").replaceChildren();
      panel.querySelector('[data-cq-action="run"]').disabled = !cqReferenceReady(q);
    }
  } else if (key === "id" || key === "category") m[key] = el.value;
  else if (key === "starter" || key === "suggestion" || key === "enabled" || key === "benchmark") {
    if (key === "starter") {
      s.initial = el.checked;
      if (s.initial) s.enabled = true;
    } else if (key === "suggestion") {
      s.enabled = el.checked;
      if (!s.enabled) s.initial = false;
    } else if (key === "benchmark") b.enabled = el.checked;
    else m.enabled = el.checked;
    cqUpdateUses(q);
  } else if (key === "slabel") {
    if (el.value || s.enabled) s.label = el.value;
    else delete s.label;
  } else if (key === "evaluate" || key === "ordered") {
    const evaluation = (m.evaluation ??= {});
    const checks = (evaluation.textToSparql ??= { enabled: false });
    checks[key === "evaluate" ? "enabled" : "orderMatters"] = el.checked;
  } else if (key === "type") {
    if (el.value) b.type = el.value;
    else delete b.type;
  } else {
    const field =
      key === "mentions" ? ["expectedMention", "", "list"] : cqBenchmarkFields.find(([id]) => id === key);
    if (!field) return;
    const [name, , kind] = field;
    if (kind === "list") {
      const values = el.value
        .split("\n")
        .map((v) => v.trim())
        .filter(Boolean);
      if (values.length) b[name] = values;
      else delete b[name];
    } else if (kind === "flag") b[name] = el.checked;
    else if (el.value === "") delete b[name];
    else b[name] = el.valueAsNumber;
  }
  cqDirty();
}
function cqPrepareEntry(q, used) {
  const entry = structuredClone(q),
    meta = entry.metadata;
  for (const key of ["wording", "guidance", "reference", "title"]) entry[key] = entry[key].trim();
  if (!entry.wording) throw Error("Enter the question as a reader would ask it.");
  if (!entry.title) entry.title = entry.wording.split("\n", 1)[0];
  meta.id = meta.id.trim();
  if (!meta.id) {
    const stem =
      entry.wording
        .normalize("NFKD")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "") || "question";
    meta.id = stem;
    for (let n = 2; used.has(meta.id); n++) meta.id = stem + "-" + n;
  }
  if (meta.suggestion.enabled && !meta.suggestion.label?.trim()) meta.suggestion.label = entry.wording;
  if (meta.benchmark.enabled && !meta.benchmark.type?.trim()) meta.benchmark.type = "evidence";
  return entry;
}
async function cqSave(rows, fromProposals = false) {
  if (cqView.saving || !rows.length) return;
  const used = new Set(cqState.questions.map((q) => q.metadata.id));
  const changed = new Set(cqChanges().map(([id]) => id));
  const changes = [];
  for (const [original, q] of rows) {
    if (original && !changed.has(original)) continue;
    const entry = cqPrepareEntry(q, used);
    if (
      (!original ||
        cqState.questions.find((saved) => saved.metadata.id === original)?.wording !== entry.wording) &&
      cqEntries().some(
        (other) => other !== q && other.wording.trim().toLowerCase() === entry.wording.toLowerCase()
      )
    )
      throw Error("This wording is already in the portfolio. Open the existing question to edit it.");
    if (!original && used.has(entry.metadata.id)) throw Error("Choose a unique question ID.");
    used.add(entry.metadata.id);
    changes.push({ original, entry });
  }
  if (!changes.length) {
    cqNote("No changes to save.");
    return;
  }
  cqView.saving = true;
  cqScreen.inert = true;
  const footer = document.getElementById("cq-footer-actions");
  footer.inert = true;
  try {
    const saved = await cqPost("save", { changes });
    for (const k of ["questions", "revision", "path", "target", "sharedWith"]) cqState[k] = saved[k];
    if (fromProposals) {
      cqView.proposals.choices = cqView.proposals.choices.filter(
        (c) => !c.checked && !cqAlreadyExists(c.wording)
      );
      if (!cqView.proposals.choices.length) cqView.proposals = null;
    } else {
      for (const { original, entry } of changes) {
        if (original) cqView.edits.delete(original);
        else {
          cqView.fresh = null;
          cqView.seeded = false;
        }
        if (original === cqView.current) {
          cqView.current = entry.metadata.id;
          const fresh = cqState.questions.find((q) => q.metadata.id === entry.metadata.id);
          cqView.edits.set(entry.metadata.id, structuredClone(fresh));
        }
      }
    }
    cqAddress();
    cqDraw();
    cqNote(
      changes.length === 1
        ? "Saved question to this package."
        : `Saved ${changes.length} questions to this package.`
    );
  } finally {
    cqView.saving = false;
    cqScreen.inert = footer.inert = false;
    cqDirty();
  }
}
async function cqRun() {
  const q = cqCurrent();
  if (!q || !cqReferenceReady(q)) return;
  cqAbortReference();
  const run = new AbortController();
  cqView.referenceRun = run;
  const panel = cqScreen.querySelector(".cq-reference"),
    status = panel.querySelector("[data-qb-query-status]");
  const button = panel.querySelector('[data-cq-action="run"]');
  const results = panel.querySelector("[data-qb-query-results]");
  delete status.dataset.error;
  status.textContent = "Running query…";
  results.replaceChildren();
  button.disabled = true;
  try {
    const result = await cqPost("run-reference", { query: q.reference }, { signal: run.signal });
    if (cqView.referenceRun === run) status.textContent = renderQueryResults(results, result);
  } catch (error) {
    if (cqView.referenceRun === run) {
      status.dataset.error = "true";
      status.textContent = error.message;
    }
  } finally {
    if (cqView.referenceRun === run) {
      cqView.referenceRun = null;
      button.disabled = false;
    }
  }
}
function cqAlreadyExists(wording) {
  const normalize = (s) => s.trim().replace(/\s+/g, " ").toLowerCase();
  return [...cqEntries(), ...(cqView.fresh ? [cqView.fresh] : [])].some(
    (q) => normalize(q.wording) === normalize(wording)
  );
}
async function cqSuggest(kind) {
  const model = cqAuthor.selected(),
    current = cqView.current,
    q = cqCurrent();
  if (!model) return cqAuthor.choose();
  const forQuestion = kind === "expectation",
    snapshot = forQuestion ? { wording: q.wording, guidance: q.guidance } : {};
  const result = await cqAuthor.request(kind, snapshot);
  if (
    cqView.current !== current ||
    cqAuthor.selected()?.id !== model.id ||
    (forQuestion && (snapshot.wording !== q.wording || snapshot.guidance !== q.guidance))
  )
    return;
  const candidates = forQuestion
    ? result.expectations.map((text) => ({ text }))
    : result.questions.filter((row) => !cqAlreadyExists(row.wording));
  const key = forQuestion ? "expectations" : "proposals";
  cqView[key] = candidates.length
    ? {
        kind,
        source: model.label + " · " + cqAuthor.sourceLabel(model),
        choices: candidates.map((row) => ({ ...row, checked: candidates.length === 1 }))
      }
    : null;
  cqDraw();
  if (!candidates.length)
    cqNote(
      forQuestion
        ? "The model suggested no additional expectations."
        : "The model suggested no new questions."
    );
}
function cqVisibleProposal() {
  return cqView.current === null ? cqView.proposals : cqView.expectations;
}
function cqUpdateAccept() {
  const proposal = cqVisibleProposal();
  if (proposal) {
    const selected = proposal.choices.filter((c) => c.checked);
    for (const button of cqScreen.querySelectorAll('[data-cq-action="accept"],[data-cq-action="replace"]'))
      button.disabled =
        !selected.length || (proposal.kind === "expectation" && selected.some((c) => !c.text.trim()));
  }
}
async function cqAccept(replace) {
  const proposal = cqVisibleProposal(),
    chosen = proposal?.choices.filter((c) => c.checked);
  if (!chosen?.length) return;
  if (proposal.kind === "questions") {
    const rows = chosen
      .filter((c) => !cqAlreadyExists(c.wording))
      .map((c) => ["", cqBlank(c.wording, c.guidance)]);
    if (!rows.length) return cqNote("These questions are already in the portfolio.");
    return cqSave(rows, true);
  }
  const q = cqCurrent();
  q.guidance = [replace ? "" : q.guidance.trimEnd(), ...chosen.map((c) => c.text.trim())]
    .filter(Boolean)
    .join("\n\n");
  proposal.choices = proposal.choices.filter((c) => !c.checked);
  if (!proposal.choices.length) cqView.expectations = null;
  cqDraw();
  cqNote(
    replace
      ? "Replaced the answer expectations in the question draft."
      : "Added the selected wording to the question draft."
  );
}
async function cqAction(action) {
  if (action === "help") {
    const dialog = document.getElementById("cq-help");
    dialog.querySelector("[data-cq-help-body]").innerHTML = cqHelpContent;
    return dialog.showModal();
  }
  if (action === "new") return cqOpen("");
  if (action === "list") return cqOpen(null);
  if (action === "suggest" || action === "expectation")
    return cqSuggest(action === "suggest" ? "questions" : "expectation");
  if (action === "run") return cqRun();
  if (action === "accept" || action === "replace") return cqAccept(action === "replace");
  if (action === "discard") {
    cqView.fresh = null;
    cqView.seeded = false;
    return cqOpen(null);
  }
  if (action === "discard-suggestions") {
    if (cqView.current === null) cqView.proposals = null;
    else cqView.expectations = null;
    return cqDraw();
  }
  if (action === "save") {
    return cqSave(cqView.current === null ? cqChanges() : [[cqView.current, cqCurrent()]]);
  }
}
function cqHandleError(error) {
  if (error.name !== "AbortError") cqNote(error.message, true);
  if (error.status === 409) cqConflict();
}
function cqClick(event) {
  if (event.target.closest("#cq-to-builder") && !cqCurrent()?.wording.trim()) {
    event.preventDefault();
    return cqNote("Enter a question to find a path.");
  }
  const button = event.target.closest("button");
  if (!button || button.disabled) return;
  if (button.hasAttribute("data-cq-open")) return cqOpen(button.dataset.cqOpen);
  if (button.hasAttribute("data-cq-filter")) {
    const use = button.dataset.cqFilter;
    if (use === "all") cqView.filters.clear();
    else if (cqView.filters.has(use)) cqView.filters.delete(use);
    else cqView.filters.add(use);
    for (const chip of cqScreen.querySelectorAll("[data-cq-filter]")) {
      const key = chip.dataset.cqFilter;
      chip.setAttribute(
        "aria-pressed",
        String(key === "all" ? !cqView.filters.size : cqView.filters.has(key))
      );
    }
    cqScreen.querySelector("#cq-list").innerHTML = cqCards(cqEntries(), cqView.filters, cqView.find);
  } else if (button.dataset.cqAction) cqAction(button.dataset.cqAction).catch(cqHandleError);
}
cqScreen.addEventListener("click", cqClick);
document.getElementById("cq-footer-actions").addEventListener("click", cqClick);
cqScreen.addEventListener("input", (event) => {
  const el = event.target;
  if (el.hasAttribute("data-cq-expectation")) {
    const choice = cqView.expectations?.choices[Number(el.dataset.cqExpectation)];
    if (choice) {
      choice.text = el.value;
      cqUpdateAccept();
    }
  } else if (el.hasAttribute("data-cq-choice")) {
    const choice = cqVisibleProposal()?.choices[Number(el.dataset.cqChoice)];
    if (choice) {
      choice.checked = el.checked;
      cqUpdateAccept();
    }
  } else if (el.dataset.cqField) cqInput(el);
});
cqScreen.addEventListener(
  "toggle",
  (event) => {
    const key = event.target.dataset.cqFold;
    if (key && event.target.isConnected) {
      if (event.target.open) cqView.folds.add(key);
      else cqView.folds.delete(key);
    }
  },
  true
);
cqForm.addEventListener("submit", (event) => {
  event.preventDefault();
  cqAction("save").catch(cqHandleError).finally(cqDirty);
});
window.addEventListener("pagehide", cqAbortReference);
window.addEventListener("pagehide", cqRemember);
window.addEventListener("beforeunload", cqRemember);
const cqParams = new URLSearchParams(location.search);
const cqPrevious = window.workspaceDrafts.get(cqDraftKey);
const cqLatestRevision = cqState.revision;
if (cqPrevious) {
  const originals = new Map(cqPrevious.originals.map((q) => [q.metadata.id, q]));
  cqState.questions = cqState.questions
    .map((q) => {
      const original = originals.get(q.metadata.id);
      originals.delete(q.metadata.id);
      return original || q;
    })
    .concat([...originals.values()]);
  cqState.revision = cqPrevious.revision;
  Object.assign(cqView, {
    edits: new Map(cqPrevious.edits),
    fresh: cqPrevious.fresh,
    seeded: cqPrevious.seeded,
    filters: new Set(cqPrevious.filters),
    find: cqPrevious.find
  });
}
const cqExample = cqParams.get("example")?.trim(),
  cqRequested = cqParams.get("id");
if (cqExample) {
  const existing = cqEntries().find((q) => q.wording.trim() === cqExample);
  if (existing) cqOpen(existing.metadata.id);
  else {
    if (!cqView.fresh) {
      cqView.fresh = cqBlank(cqExample);
      cqView.seeded = true;
    }
    cqOpen("");
    if (cqView.fresh.wording.trim() !== cqExample)
      cqNote("Your unfinished question is open. Save or discard it before starting another path example.");
  }
} else if (cqRequested && cqState.questions.some((q) => q.metadata.id === cqRequested)) cqOpen(cqRequested);
else cqOpen(cqPrevious?.current ?? null);
if (cqPrevious && cqPrevious.current === cqView.current) {
  cqView.folds = new Set(cqPrevious.folds);
  if (cqPrevious.model === cqAuthor.selected()?.id && cqPrevious.revision === cqLatestRevision) {
    cqView.proposals = cqPrevious.proposals;
    cqView.expectations = cqPrevious.expectations;
  }
  cqDraw();
}
if (cqPrevious && cqPrevious.revision !== cqLatestRevision) cqConflict();
