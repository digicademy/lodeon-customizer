// A proposal edits the open draft. Only the ordinary scenario Save writes the package.
function createScenarioAssistance({
  root,
  author,
  escape,
  button,
  draw,
  getSelection,
  getState,
  apply,
  note
}) {
  const panels = new WeakMap();
  function panel() {
    const { scenario } = getSelection();
    if (!panels.has(scenario))
      panels.set(scenario, { goal: "", open: false, proposals: [], selected: new Set() });
    return panels.get(scenario);
  }
  function clear(p) {
    p.proposals = [];
    p.selected.clear();
    p.model = null;
  }
  function current(p) {
    return p.model?.id === author.selected()?.id && p.original === getSelection().scenario.source;
  }
  function html() {
    const p = panel();
    if (!p.open) return "";
    if (p.proposals.length && !current(p)) clear(p);
    const model = author.selected();
    const multiple = getSelection().creating;
    const control = document.getElementById("rw-model-control").content.cloneNode(true);
    control.querySelector("[data-author-name]").textContent =
      model?.label || (getState().authoring?.model ? "Model unavailable" : "Manual editing");
    const wrapper = document.createElement("div");
    wrapper.append(control);
    const choices = p.proposals
      .map(
        (choice, index) => `<div class="pw-field"><label class="pw-help-label"><input
      type="${multiple ? "checkbox" : "radio"}" name="rw-proposal" data-rw-input="ai-choice" value="${index}" ${p.selected.has(index) ? "checked" : ""}>
      ${escape(choice.title)}</label><p>${escape(choice.summary)}</p><pre class="rw-code">${scenarioCode(choice.source, escape)}</pre></div>`
      )
      .join("");
    const count = p.selected.size;
    const review = choices
      ? `<div class="rw-proposal"><strong>${escape(p.model.label)} · ${escape(author.sourceLabel(p.model))}</strong>
      <p>${multiple ? "Select the scenarios to add to this feature." : "Choose a revision for this scenario."}</p>${choices}
      ${button(multiple ? "Apply selected" + (count ? ` (${count})` : "") : "Use suggestion", "ai-apply", "", "ld-button primary", count ? "" : "disabled")}
      ${button("Discard", "ai-discard")}</div>`
      : "";
    return `<section class="rw-assist"><header class="rw-assist-head ui-section-heading"><h2>Suggest with AI</h2>${wrapper.innerHTML}</header>
      <label for="rw-goal">When should this scenario apply, and what should LODEON do next?</label>
      <div class="rw-request"><input id="rw-goal" data-rw-input="ai-goal" placeholder="For example, continue researching when a query returns no rows" value="${escape(p.goal)}">
      ${button("Suggest", "ai-suggest", "", "ld-button", model && !p.busy ? "" : "disabled")}</div>${review}</section>`;
  }
  async function click(action) {
    if (!action.startsWith("ai-")) return false;
    const p = panel(),
      { scenario, creating } = getSelection();
    if (action === "ai-toggle") {
      p.open = !p.open;
      draw();
      if (p.open) root.querySelector("#rw-goal")?.focus();
    } else if (action === "ai-discard") {
      clear(p);
      draw();
    } else if (action === "ai-suggest") {
      const model = author.selected();
      if (!model || p.busy) return true;
      clear(p);
      p.busy = true;
      const source = scenario.source,
        goal = p.goal;
      try {
        const result = await author.request("scenario", { source, goal, creating });
        if (
          getSelection()?.scenario !== scenario ||
          scenario.source !== source ||
          p.goal !== goal ||
          author.selected()?.id !== model.id
        )
          return true;
        p.model = result.model;
        p.original = source;
        p.proposals = result.suggestions;
        if (p.proposals.length === 1) p.selected.add(0);
        if (!p.proposals.length) note("The model returned no scenarios for this request.");
      } finally {
        p.busy = false;
        if (getSelection()?.scenario === scenario) draw();
      }
    } else if (action === "ai-apply") {
      if (!current(p)) {
        clear(p);
        draw();
        note("Request suggestions for the current scenario and model.");
        return true;
      }
      const chosen = p.proposals.filter((_, index) => p.selected.has(index));
      if (!chosen.length) return true;
      apply(chosen, { append: creating && p.applied });
      p.applied = true;
      p.original = scenario.source;
      p.proposals = p.proposals.filter((_, index) => !p.selected.has(index));
      p.selected.clear();
      draw();
      note(
        chosen.length === 1
          ? "Applied the suggestion to the draft."
          : `Added ${chosen.length} scenarios to the feature draft.`
      );
    }
    return true;
  }
  function input(el) {
    const kind = el.dataset.rwInput;
    if (kind !== "ai-goal" && kind !== "ai-choice") return false;
    const p = panel();
    if (kind === "ai-goal") {
      p.goal = el.value;
      clear(p);
      root.querySelector(".rw-proposal")?.remove();
    } else {
      if (el.type === "radio") p.selected.clear();
      if (el.checked) p.selected.add(Number(el.value));
      else p.selected.delete(Number(el.value));
      const accept = root.querySelector('[data-rw-action="ai-apply"]');
      accept.disabled = !p.selected.size;
      if (getSelection().creating)
        accept.textContent = `Apply selected${p.selected.size ? ` (${p.selected.size})` : ""}`;
    }
    return true;
  }
  function snapshot() {
    if (!getSelection()) return null;
    const p = panel();
    if (!p.goal.trim() && !p.proposals.length) return null;
    const { open, goal, original, model, applied, proposals, selected } = p;
    return { open, goal, original, model, applied, proposals, selected: [...selected] };
  }
  function restore(saved) {
    if (!getSelection() || !saved) return;
    Object.assign(panel(), saved, { selected: new Set(saved.selected), busy: false });
  }
  return { html, click, input, snapshot, restore, isOpen: () => panel().open };
}
