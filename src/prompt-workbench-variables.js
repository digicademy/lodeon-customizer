const pwVarNames = {
  model_task: "Current model task",
  completion_reason: "Reason for this model call",
  selection_mode: "Row selection mode",
  row_count: "Number of selected rows",
  total_count: "Total result count",
  tool_name: "Tool name",
  tool_arguments: "Tool arguments"
};
const pwToken = /{{\s*([A-Za-z_][A-Za-z0-9_]*)\s*}}/g;
function pwTokens(body) {
  return [...new Set(Array.from((body || "").matchAll(pwToken), (match) => match[1]))];
}
function pwCompatiblePlacement(draft, key, flow, when) {
  const item = draft.items[key];
  return pwVarProblem(item?.text, [{ label: pwPhase(flow), vars: pwPlacementVars(flow, when) }]);
}
function pwVarProblem(text, uses) {
  for (const name of pwTokens(text)) {
    const unavailable = uses.find((use) => !use.vars.includes(name));
    if (unavailable)
      return (
        unavailable.label +
        " cannot supply {{" +
        name +
        "}} here. Change the wording or where the prompt is used."
      );
  }
  return "";
}
function pwVarsState(draft, view) {
  const item = view.creating ? null : draft.items[draft.promptId];
  const uses = view.creating
    ? [{ label: pwPhase(view.flow), vars: pwPlacementVars(view.flow, view.newWhen) }]
    : pwVarUses(draft, item.key);
  const body = view.creating ? view.newbody : item.text;
  const available = (uses[0]?.vars || []).filter((name) => uses.every((use) => use.vars.includes(name)));
  return { item, uses, body, names: pwTokens(body), available };
}
function pwVariables(draft, view, editable) {
  const { uses, body, names, available } = pwVarsState(draft, view);
  const chips = names
    .map((name) => {
      const label = "Remove " + name + " from the wording";
      return `<span class="chip pw-use-chip"><code>${pwEscape(name)}</code>${
        editable
          ? pwButton(
              "×",
              "var-remove",
              name,
              "ld-icon-button ui-close-control pw-use-remove",
              `title="${pwEscape(label)}" aria-label="${pwEscape(label)}"`
            )
          : ""
      }</span>`;
    })
    .join("");
  const toggle = editable
    ? pwButton(
        view.varPicker ? "Close variables" : "Add variable",
        "var-pick",
        "",
        "ld-button pw-use-add",
        `aria-expanded="${Boolean(view.varPicker)}"`
      )
    : "";
  const options = available
    .map(
      (name) =>
        `<div>${pwButton(pwVarNames[name] || name, "var-insert", name, "ld-button pw-var-row")} <code>{{${pwEscape(name)}}}</code></div>`
    )
    .join("");
  const picker =
    view.varPicker && editable
      ? `<div class="pw-var-picker">
        <p>Insert a value that LODEON supplies at every selected use.</p>${
          options ||
          `<small>${
            uses.length
              ? "These uses have no variables in common."
              : "Choose a use to see which variables it supplies."
          }</small>`
        }</div>`
      : "";
  return `<div class="pw-vars">
    <div class="pw-var-list"><span class="pw-help-label"><strong>Variables</strong>${pwInfo(
      "Variables",
      "Insert a placeholder at the cursor. LODEON fills it when sending the prompt and records each used variable in the registry. Available choices depend on the use and its condition."
    )}</span>${chips || (!editable ? "<small>None</small>" : "")}${toggle}</div>${picker}<small class="pw-var-note" aria-live="polite">${pwEscape(pwVarProblem(body, uses))}</small></div>`;
}
function pwSyncVars(draft, view, item, oldText, text) {
  const names = pwTokens(text);
  if (item) item.variables = names;
  if (JSON.stringify(pwTokens(oldText)) === JSON.stringify(names)) return;
  const area = document.querySelector(".pw-vars");
  if (area) area.outerHTML = pwVariables(draft, view, true);
}
function pwVarAction(action, name, draft, view) {
  const editor = document.querySelector(
    view.creating ? '[data-bind="pwork.newbody"]' : '[data-bind="pwork.body"]'
  );
  if (!editor || editor.readOnly) return;
  if (action === "var-pick") {
    view.varPicker = !view.varPicker;
    document.querySelector(".pw-vars").outerHTML = pwVariables(draft, view, true);
    (
      document.querySelector('[data-act="pwork-var-insert"]') ||
      document.querySelector('[data-act="pwork-var-pick"]')
    )?.focus({ preventScroll: true });
    return;
  }
  const { item, body, names, available } = pwVarsState(draft, view);
  let text,
    caret = editor.selectionStart;
  if (action === "var-insert" && available.includes(name)) {
    const token = "{{" + name + "}}";
    text = body.slice(0, caret) + token + body.slice(editor.selectionEnd);
    caret += token.length;
  } else if (action === "var-remove" && names.includes(name)) {
    text = body.replace(pwToken, (match, token) => (token === name ? "" : match));
    caret = Math.min(caret, text.length);
  } else return;
  view.varPicker = false;
  pwWording.clear();
  if (view.creating) {
    view.newbody = text;
    pwSyncVars(draft, view, null, body, text);
  } else pwChangeWording(draft, item, text);
  editor.value = text;
  editor.focus({ preventScroll: true });
  editor.setSelectionRange(caret, caret);
  document.querySelector(".pw-vars").outerHTML = pwVariables(draft, view, true);
}
function pwPlacementVars(flow, when) {
  const available = pwApp.state.stepVariables[flow];
  return available[when || ""] || available[""];
}
function pwVarUses(draft, key) {
  const uses = pwPlacements(draft, key).map(({ flow, step }) => ({
    label: pwPhase(flow),
    vars: pwPlacementVars(flow, step.when)
  }));
  if (key === draft.base) uses.push({ label: "System prompt", vars: pwPlacementVars("chat", "") });
  for (const [broker, id] of Object.entries(draft.state.routers)) {
    if (id === key) uses.push({ label: "Broker " + broker, vars: draft.state.routerVariables || [] });
  }
  return uses;
}
