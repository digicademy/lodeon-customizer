function questionEditor({ byId, state, request, busy, status, navigate, preview }) {
  const drafts = new Map();
  const form = byId("question-form");
  let original = "",
    changed = false;
  const lists = {
    expectedToolsAny: "At least one of these tools",
    expectedToolsAll: "All of these tools",
    forbiddenTools: "Tools to exclude",
    expectedMention: "Wording expected in the answer"
  };
  const flags = {
    requireEvidence: "Require tool evidence",
    requireProposal: "Require a story proposal",
    requireExactIdentifier: "Require an exact identifier"
  };
  const numbers = {
    maxWarnings: "Maximum warnings",
    maxDurationMs: "Maximum duration (ms)",
    maxInputTokens: "Maximum input tokens"
  };
  function field(key, label, type) {
    const row = document.createElement("label");
    const input = document.createElement(type === "list" ? "textarea" : "input");
    input.id = key;
    if (type === "list") {
      input.rows = 2;
      label += " (one per line)";
    } else input.type = type;
    if (type === "checkbox") row.append(input, label);
    else row.append(label, input);
    byId("expectations").append(row);
  }
  for (const [key, label] of Object.entries(lists)) field(key, label, "list");
  for (const [key, label] of Object.entries(flags)) field(key, label, "checkbox");
  for (const [key, label] of Object.entries(numbers)) field(key, label, "number");
  function entries() {
    const all = new Map((state.portfolio?.questions || []).map((q) => [q.metadata.id, q]));
    for (const [id, q] of drafts) all.set(id, q);
    return [...all.values()];
  }
  function current() {
    return entries().find((q) => q.metadata.id === original);
  }
  function referenceHint() {
    byId("reference-hint").textContent =
      byId("evaluate").checked && !byId("reference").value.trim()
        ? "Add a reference query so the Tracer can compare results."
        : "This reference is available to the Tracer for comparison.";
  }
  function open(id) {
    original = id;
    const q = current();
    const m = q?.metadata || { suggestion: {}, benchmark: {} };
    for (const [field, value] of Object.entries({
      wording: q?.wording,
      guidance: q?.guidance,
      reference: q?.reference,
      "suggestion-label": m.suggestion.label,
      "section-title": q?.title,
      category: m.category || "general",
      "benchmark-type": m.benchmark.type,
      "question-id": id
    }))
      byId(field).value = value || "";
    byId("question-origin").textContent = drafts.has(id)
      ? "Draft question"
      : q
        ? "Saved question"
        : "New question";
    byId("question-file").textContent = "Competency question" + (id ? " · " + id : "");
    byId("question-id").readOnly = !!id;
    for (const [field, value] of Object.entries({
      enabled: m.enabled ?? true,
      suggest: m.suggestion.enabled,
      initial: m.suggestion.initial,
      benchmark: m.benchmark.enabled,
      evaluate: m.evaluation?.textToSparql?.enabled,
      ordered: m.evaluation?.textToSparql?.orderMatters
    }))
      byId(field).checked = !!value;
    for (const key of Object.keys(lists)) byId(key).value = (m.benchmark[key] || []).join("\n");
    for (const key of Object.keys(flags)) byId(key).checked = !!m.benchmark[key];
    for (const key of Object.keys(numbers)) byId(key).value = m.benchmark[key] ?? "";
    byId("question-heading").textContent = q?.wording || "What should someone be able to ask?";

    byId("question-options").open = false;
    referenceHint();
    changed = false;
  }
  function switchTo(id) {
    if (id === original && id) return true;
    if (changed && !window.confirm("Discard the unsaved changes to this question?")) return false;
    open(id);
    status("");
    return true;
  }
  function collect() {
    const q = current();
    const wording = byId("wording").value.trim();
    const stem =
      wording
        .normalize("NFKD")
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "") || "question";
    let id = byId("question-id").value.trim();
    if (!id) {
      id = stem;
      for (let i = 2; entries().some((item) => item.metadata.id === id); i++) id = stem + "-" + i;
    }
    const m = structuredClone(q?.metadata || { suggestion: {}, benchmark: {} });
    Object.assign(m, { id, category: byId("category").value.trim(), enabled: byId("enabled").checked });
    m.suggestion.enabled = byId("suggest").checked;
    m.suggestion.initial = byId("initial").checked;
    const label = byId("suggestion-label").value.trim() || (m.suggestion.enabled ? wording : "");
    if (label || "label" in m.suggestion) m.suggestion.label = label;
    const b = m.benchmark;
    b.enabled = byId("benchmark").checked;
    const type = byId("benchmark-type").value.trim() || (b.enabled ? "evidence" : "");
    if (type) b.type = type;
    else delete b.type;
    for (const key of Object.keys(lists)) {
      const values = byId(key)
        .value.split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
      if (values.length) b[key] = values;
      else delete b[key];
    }
    for (const key of Object.keys(flags)) if (byId(key).checked || key in b) b[key] = byId(key).checked;
    for (const key of Object.keys(numbers)) {
      if (byId(key).value !== "") b[key] = byId(key).valueAsNumber;
      else delete b[key];
    }
    if (m.evaluation?.textToSparql || byId("evaluate").checked || byId("ordered").checked) {
      m.evaluation ||= {};
      const evaluation = (m.evaluation.textToSparql ||= {});
      evaluation.enabled = byId("evaluate").checked;
      if ("orderMatters" in evaluation || byId("ordered").checked)
        evaluation.orderMatters = byId("ordered").checked;
    }
    return {
      metadata: m,
      title: byId("section-title").value.trim() || wording.split("\n")[0],
      wording,
      guidance: byId("guidance").value.trim(),
      reference: byId("reference").value.trim()
    };
  }
  form.oninput = () => {
    changed = true;
    referenceHint();
  };
  form.onsubmit = busy(async () => {
    const entry = collect();
    if (!original && entries().some((q) => q.metadata.id === entry.metadata.id))
      throw Error("Choose a unique question ID.");
    drafts.set(entry.metadata.id, entry);
    open(entry.metadata.id);
    navigate("review");
  });
  byId("view-markdown").onclick = busy(async () => {
    const result = await request("question-markdown", { entry: collect() });
    preview("Competency question · Markdown", result.markdown);
  });
  if (state.questionError) {
    byId("question-problem").textContent = state.questionError;
    byId("save-question").disabled = true;
  }
  open("");
  return {
    entries,
    current,
    select: switchTo,
    drafts,
    dirty: () => changed || drafts.size > 0,
    async save() {
      for (const [id, entry] of drafts) {
        const existing = state.portfolio.questions.some((q) => q.metadata.id === id);
        const result = await request("question", {
          original: existing ? id : "",
          entry,
          portfolioRevision: state.portfolio.revision
        });
        state.portfolio = result.portfolio;
        drafts.delete(id);
      }
    }
  };
}
