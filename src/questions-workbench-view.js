// The Questions views render the portfolio entries in their Markdown file order.
const cqUseLabels = {
  starter: "Starter question",
  suggestion: "Chat suggestion",
  benchmark: "Benchmark case",
  disabled: "Disabled"
};
function cqUses(question) {
  const { enabled, suggestion, benchmark } = question.metadata;
  if (!enabled) return ["disabled"];
  const uses = [];
  if (suggestion.enabled && suggestion.initial) uses.push("starter");
  if (suggestion.enabled) uses.push("suggestion");
  if (benchmark.enabled) uses.push("benchmark");
  return uses;
}
function cqEscape(text) {
  return String(text ?? "").replace(
    /[&<>"']/g,
    (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]
  );
}
function cqButton(label, action, css = "ld-button", attributes = "") {
  return `<button type="button" class="${css}" data-cq-action="${action}" ${attributes}>${cqEscape(label)}</button>`;
}
function cqHelp(label, explanation) {
  return `<button type="button" class="info" aria-label="Help for ${cqEscape(label)}" aria-haspopup="dialog"
    data-help-label="${cqEscape(label)}" data-help-text="${cqEscape(explanation)}">i</button>`;
}
function cqField(label, key, value, help, type = "text", attrs = "") {
  const id = "cq-" + key;
  const attributes = `id="${id}" data-cq-field="${key}" ${attrs}`;
  const control =
    type === "area"
      ? `<textarea ${attributes} rows="4">\n${cqEscape(value)}</textarea>`
      : `<input ${attributes} type="${type}" value="${cqEscape(value)}">`;
  return `<div class="fieldline"><div class="fl"><label for="${id}">${cqEscape(label)}</label>${cqHelp(label, help)}</div>${control}</div>`;
}
function cqToggle(label, key, checked, help, disabled = false) {
  return `<span class="cq-option"><label><input type="checkbox" data-cq-field="${key}" ${checked ? "checked" : ""} ${disabled ? "disabled" : ""}>${cqEscape(label)}</label>${cqHelp(label, help)}</span>`;
}
function cqFold(label, body, key, open) {
  return `<details class="fold" data-cq-fold="${key}" ${open.has(key) ? "open" : ""}><summary>${cqEscape(label)}</summary><div>${body}</div></details>`;
}
function cqCards(entries, filters, find) {
  const term = find.trim().toLowerCase();
  const shown = entries.filter(
    (q) => q.wording.toLowerCase().includes(term) && [...filters].every((id) => cqUses(q).includes(id))
  );
  return (
    shown
      .map(
        (
          q
        ) => `<button type="button" class="ui-tile cq-card" data-cq-open="${cqEscape(q.metadata.id)}"><span class="cq-caption">Question</span><strong>${cqEscape(q.wording)}</strong>
    <span class="cq-uses">${cqUses(q)
      .map((use) => `<span class="chip">${cqUseLabels[use]}</span>`)
      .join("")}</span>
    <span class="cq-answer"><b>What a good answer should include</b>${cqEscape(q.guidance || "No answer guidance written yet.")}</span></button>`
      )
      .join("") || "<p>No matching questions.</p>"
  );
}
function cqSuggestionPanel(proposal) {
  if (!proposal) return "";
  const wording = proposal.kind === "expectation";
  const choices = proposal.choices
    .map((choice, i) => {
      const checkbox = `<input type="checkbox" data-cq-choice="${i}" ${choice.checked ? "checked" : ""}>`;
      if (wording)
        return `<div class="cq-choice cq-wording-choice"><label>${checkbox} Suggestion ${i + 1}</label>
      <textarea rows="2" data-cq-expectation="${i}" aria-label="Proposed wording ${i + 1}">\n${cqEscape(choice.text)}</textarea></div>`;
      return `<label class="cq-choice">${checkbox}<span><strong>${cqEscape(choice.wording)}</strong>
      <small class="cq-answer"><b>What a good answer should include</b>${cqEscape(choice.guidance)}</small></span></label>`;
    })
    .join("");
  return `<section class="cq-proposals"><header class="ui-section-heading"><h2>${wording ? "Suggested expectations" : "Suggested questions"}</h2><small>${cqEscape(proposal.source)}</small></header>
    ${choices}<div class="cq-tools">${cqButton(wording ? "Append selected" : "Save selected questions", "accept", "kg-primary", "disabled")}${wording ? cqButton("Replace existing wording", "replace", "ld-button", "disabled") : ""}${cqButton("Discard suggestions", "discard-suggestions")}</div></section>`;
}
function cqList(entries, view, model) {
  const available = new Set(entries.flatMap(cqUses));
  for (const use of view.filters) if (!available.has(use)) view.filters.delete(use);
  const filters = ["all", ...Object.keys(cqUseLabels).filter((key) => available.has(key))]
    .map(
      (use) =>
        `<button type="button" class="chip ui-filter cq-filter" data-cq-filter="${use}" aria-controls="cq-list"
      aria-pressed="${use === "all" ? !view.filters.size : view.filters.has(use)}">${cqUseLabels[use] || "All"}</button>`
    )
    .join("");
  return `<div class="between"><h2>Questions in this profile (${entries.length})</h2><div class="cq-tools">
    ${cqButton("Suggest questions", "suggest", "kg-primary", model ? "" : "disabled")}${cqButton(view.fresh ? "Resume new question" : "Add a question", "new")}</div></div>
    ${cqSuggestionPanel(view.proposals)}
    ${
      entries.length
        ? cqField(
            "Find a question",
            "filter",
            view.find,
            "Search by wording. Select any combination of uses to show questions with all of them. Select All to clear the use filters."
          ) +
          `<div class="cq-filters" role="group" aria-label="Filter by use"><span>Filter by use</span>${filters}</div><div class="cq-grid" id="cq-list">${cqCards(entries, view.filters, view.find)}</div>`
        : '<p class="cq-empty">Start with a question a reader would ask about this graph.</p>'
    }`;
}
const cqBenchmarkFields = [
  [
    "expectedToolsAny",
    "At least one of these tools",
    "list",
    "Enter one tool name per line. The benchmark checks that at least one appears in the turn."
  ],
  [
    "expectedToolsAll",
    "All of these tools",
    "list",
    "Enter one tool name per line. The benchmark checks for every tool listed."
  ],
  [
    "forbiddenTools",
    "Tools to exclude",
    "list",
    "Enter one tool name per line. A listed tool appearing in the turn fails this check."
  ],
  [
    "requireEvidence",
    "Require tool evidence",
    "flag",
    "Check that the turn uses a tool that supplies evidence."
  ],
  [
    "requireProposal",
    "Require a story proposal",
    "flag",
    "Check that the Assistant proposes content for the story."
  ],
  [
    "requireExactIdentifier",
    "Require an exact identifier",
    "flag",
    "For each expected mention containing a digit, check that the exact identifier appears in a tool argument or query."
  ],
  ["maxWarnings", "Maximum warnings", "number", "Maximum number of warnings allowed in a benchmark turn."],
  [
    "maxDurationMs",
    "Maximum duration (ms)",
    "number",
    "Maximum elapsed time, in milliseconds, for the benchmark turn."
  ],
  [
    "maxInputTokens",
    "Maximum input tokens",
    "number",
    "Maximum number of model input tokens allowed for the benchmark turn."
  ]
];
function cqMetadata(q, fresh) {
  const m = q.metadata,
    b = m.benchmark,
    t = m.evaluation?.textToSparql || {};
  const identity =
    cqField(
      "Question ID",
      "id",
      m.id,
      "Stable identifier used by suggestions, traces and benchmarks. A new question can use an ID generated from its wording.",
      "text",
      fresh ? "" : "readonly"
    ) +
    cqField("Section title", "title", q.title, "The heading of this question in the package Markdown file.") +
    cqField(
      "Category",
      "category",
      m.category,
      "Group related questions under a short category name in suggestions and reports."
    ) +
    cqField(
      "Benchmark type",
      "type",
      b.type,
      "Name the behavior this benchmark tests, for example evidence or proposal."
    );
  return (
    identity +
    cqBenchmarkFields
      .map(([key, label, type, help]) => {
        if (type === "flag") return cqToggle(label, key, b[key], help);
        return cqField(
          label,
          key,
          type === "list" ? (b[key] || []).join("\n") : b[key],
          help,
          type === "list" ? "area" : "number",
          type === "number" ? 'step="1"' : ""
        );
      })
      .join("") +
    '<div class="cq-checks">' +
    cqToggle(
      "Use in Text-to-SPARQL evaluation",
      "evaluate",
      t.enabled,
      "Compare the query actually executed by the Assistant with the saved reference query when using a Text-to-SPARQL evaluation adapter."
    ) +
    cqToggle(
      "Result order matters",
      "ordered",
      t.orderMatters,
      "Tell the evaluation adapter that the ordering of rows is part of the expected result."
    ) +
    "</div>"
  );
}
function cqReference(q, state) {
  const ready = state.endpoint && ["GET", "POST"].includes(state.method);
  return `<section class="qb-preview-query cq-reference">
    ${cqField("Reference SPARQL", "reference", q.reference, "When a reader clicks a linked suggestion, the Query worker can adapt this query to answer it. The Tracer can also use it to evaluate a benchmark. Run the query here to check its results before saving.", "area")}
    <div class="qb-preview-actions">${cqButton("Run reference query", "run", "ld-button kg-primary", ready && q.reference.trim() ? "" : "disabled")}
    <span data-qb-query-endpoint>${cqEscape(ready ? state.method + " · " + state.endpoint : "Set the endpoint and request method under Connection.")}</span></div>
    <p role="status" data-qb-query-status></p><div data-qb-query-results></div></section>`;
}
function cqDetail(q, view, state, model) {
  const m = q.metadata,
    enabled = m.enabled;
  const toggles =
    cqToggle(
      "Offer as a starter question",
      "starter",
      enabled && m.suggestion.enabled && m.suggestion.initial,
      "In an empty chat with suggestions turned on and no prior tool activity or project memory, LODEON draws up to three starter questions at random. Clicking a starter sends its visible label as the reader’s message. Selecting this option also enables chat suggestions.",
      !enabled
    ) +
    cqToggle(
      "Use in benchmarks",
      "benchmark",
      enabled && m.benchmark.enabled,
      "Makes this question available to the LODEON Tracer. When you run its benchmark, the Tracer sends the full question to the Assistant and checks the recorded result against your expectations. Saving here does not start a run.",
      !enabled
    );
  const extras =
    '<div class="cq-checks">' +
    cqToggle(
      "Enable this question",
      "enabled",
      enabled,
      "Turn this off to keep the question on file while excluding it from suggestions, benchmark runs and Text-to-SPARQL evaluation."
    ) +
    cqToggle(
      "Allow chat suggestions",
      "suggestion",
      enabled && m.suggestion.enabled,
      "The model can receive this question’s suggestion label as an example when it proposes what to ask next. It can adapt the wording to the conversation. Also select “Offer as a starter question” to make the label eligible for an empty chat.",
      !enabled
    ) +
    "</div>" +
    cqField(
      "Suggestion label",
      "slabel",
      m.suggestion.label,
      "Write the question readers will see and send when they click this starter."
    ) +
    cqField(
      "Expected mentions",
      "mentions",
      (m.benchmark.expectedMention || []).join("\n"),
      "Enter one word or phrase per line. For example, enter “Paris” if you expect a record to name that city. The Tracer looks for each entry in the response or recorded turn, ignoring case. A match in a tool result or even in the recorded question counts.",
      "area"
    ) +
    cqReference(q, state) +
    cqFold("Portfolio and benchmark metadata", cqMetadata(q, view.current === ""), "metadata", view.folds);
  return (
    cqButton("← All questions", "list") +
    `<div class="cq-paper">${view.current === "" && view.seeded ? '<p class="cq-draft-note">Draft from a path example. Add your expectations, then save the question to this profile.</p>' : ""}
    ${cqField("Question", "wording", q.wording, "Write the question used in benchmarks. Clicking a starter sends its Suggestion label.", "area")}
    ${cqField("What a good answer should include", "guidance", q.guidance, "Write down what you would look for when reviewing an answer. This note stays with the question for human reviewers. To give the model an instruction, use Prompts.", "area")}
    ${cqButton("Suggest an expectation", "expectation", "ld-button", model && q.wording.trim() ? "" : "disabled")}${cqSuggestionPanel(view.expectations)}
    <div class="cq-checks">${toggles}</div>${cqFold("Additional question settings", extras, "settings", view.folds)}</div>
    <div class="cq-secondary"><a id="cq-to-builder" class="kg-link" href="${cqEscape(cqBuilderLink(q.wording))}">Open this question in Query Builder →</a></div>`
  );
}
const cqHelpContent = `<div class="pw-help-body"><dl class="pw-turn-others">
  <div><dt>Before the first turn</dt><dd>In an empty chat with no prior tool activity or project memory, LODEON can show up to three starter questions without calling a model. Clicking one sends exactly the displayed label. If you supplied reference SPARQL, the Query worker can use it when writing the query.</dd></div>
  <div><dt>When suggesting what to ask next</dt><dd>The model receives the recent conversation, available tool context and up to three short examples. A reference used in the last turn gets one of those places. The model can link a new question to an example with a reference query. Clicking that suggestion sends the new wording and makes the linked query available to the Query worker. Edit the instructions under Prompts → Follow-up suggestions.</dd></div>
  <div><dt>In a benchmark</dt><dd>The Tracer sends the full question as a user message. Once the Assistant has answered, the Tracer checks the result. The expected mentions and reference query stay on the evaluation side.</dd></div>
  </dl><p>During ordinary research and answer writing, the model receives the reader’s message and the instructions configured in Prompts. The other questions in this list stay in the portfolio.</p></div>`;
