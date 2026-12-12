// Model suggestions belong to the open prompt draft. Only the normal Save writes Markdown.
function createPromptWording(author, report) {
  let context,
    proposal,
    requestNumber = 0;
  const host = () => document.querySelector("[data-pw-wording-offers]");
  function clear() {
    requestNumber++;
    proposal = null;
    host()?.replaceChildren();
  }
  function element(tag, text, cls) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }
  function current(p) {
    return (
      p &&
      context?.key === p.key &&
      context.editor?.isConnected &&
      context.editor.value === p.original &&
      context.title === p.title &&
      context.goal === p.goal &&
      JSON.stringify([context.variables, context.uses]) === p.bindings &&
      author.selected()?.id === p.modelId &&
      host()
    );
  }
  function applySelected() {
    if (!current(proposal)) {
      clear();
      report("The prompt or model changed. Request wording for the current text.");
      return;
    }
    const chosen = proposal.choices.filter((choice) => choice.selected);
    if (!chosen.length || chosen.some((choice) => !choice.text.trim())) return;
    const left = proposal.original.slice(0, proposal.at),
      right = proposal.original.slice(proposal.at);
    let separator = "";
    if (left && !right) separator = left.endsWith("\n\n") ? "" : left.endsWith("\n") ? "\n" : "\n\n";
    else if (left && !/\s$/.test(left)) separator = " ";
    const inserted = separator + chosen.map((choice) => choice.text.trim()).join("\n\n");
    const next = left + inserted + (right && !/^\s/.test(right) ? " " : "") + right;
    proposal.at += inserted.length;
    proposal.original = next;
    proposal.choices = proposal.choices.filter((choice) => !choice.selected);
    if (!proposal.choices.length) clear();
    context.apply(next);
    render(context);
    report(
      chosen.length === 1
        ? "Added the selected wording to the draft."
        : `Added ${chosen.length} suggestions to the draft.`
    );
  }
  function render(next) {
    context = next;
    const area = host();
    if (!area || !proposal) return;
    if (!current(proposal)) {
      clear();
      return;
    }
    const panel = element("section", "", "pw-proposal");
    panel.append(element("strong", "Suggested additions"), element("small", " · " + proposal.model));
    if (proposal.passage) {
      panel.append(element("p", "Insert after this passage"), element("blockquote", proposal.passage));
    } else panel.append(element("p", "Insert at the start of the prompt."));
    const apply = element("button", "", "ld-button kg-primary");
    apply.type = "button";
    apply.onclick = applySelected;
    const updateAction = () => {
      const selected = proposal.choices.filter((choice) => choice.selected);
      apply.disabled = !selected.length || selected.some((choice) => !choice.text.trim());
      apply.textContent = selected.length ? `Apply selected (${selected.length})` : "Apply selected";
    };
    for (const [index, choice] of proposal.choices.entries()) {
      const label = element("label", "", "pw-help-label");
      const checkbox = element("input");
      checkbox.type = "checkbox";
      checkbox.checked = choice.selected;
      checkbox.onchange = () => {
        choice.selected = checkbox.checked;
        updateAction();
      };
      label.append(checkbox, document.createTextNode(" Suggestion " + (index + 1)));
      const text = element("textarea");
      text.value = choice.text;
      text.rows = 2;
      text.setAttribute("aria-label", "Proposed wording " + (index + 1));
      text.oninput = () => {
        choice.text = text.value;
        updateAction();
      };
      const field = element("div", "", "pw-field");
      field.append(label, text);
      panel.append(field);
    }
    const actions = element("div", "", "pw-actions"),
      discard = element("button", "Discard", "ld-button");
    discard.type = "button";
    discard.onclick = clear;
    actions.append(apply, discard);
    updateAction();
    panel.append(actions);
    area.replaceChildren(panel);
  }
  async function request(options) {
    const { key, title, editor, goal, variables, uses = [] } = options;
    context = options;
    const model = author.selected();
    if (!model) {
      await author.choose();
      return;
    }
    clear();
    const sequence = requestNumber,
      original = editor.value;
    const selection = original.slice(editor.selectionStart, editor.selectionEnd);
    const line = original.match(/^(?![ \t]*#)[ \t]*\S[^\n]*$/m);
    const passage = selection || line?.[0]?.trim() || original.trim();
    const at = selection
      ? editor.selectionEnd
      : line
        ? line.index + line[0].trimEnd().length
        : original.trimEnd().length;
    const draft = {
      key,
      original,
      passage,
      title,
      goal,
      bindings: JSON.stringify([variables, options.uses]),
      at,
      modelId: model.id
    };
    try {
      const result = await author.request("prompt-wording", {
        title,
        wording: original,
        goal,
        passage,
        variables,
        uses
      });
      if (sequence !== requestNumber || !current(draft)) return;
      if (!result.additions.length) {
        report("The model suggested no additions for this request.");
        return;
      }
      proposal = {
        ...draft,
        model: result.model.label + " · " + author.sourceLabel(result.model),
        choices: result.additions.map((text) => ({ text, selected: result.additions.length === 1 }))
      };
      render(context);
      host()?.querySelector("input")?.focus({ preventScroll: true });
    } catch (error) {
      if (sequence === requestNumber && error.name !== "AbortError") report(error.message, true);
    }
  }
  return {
    request,
    render,
    clear,
    draft: () => proposal,
    restore(value) {
      proposal = value;
    }
  };
}
