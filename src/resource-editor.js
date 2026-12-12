// Standalone resource links enter the same tab-owned graph draft as sidebar navigation.
if (document.getElementById("resource-screen") && !document.getElementById("graph-canvas")) {
  const url = new URL(location.href);
  location.replace(
    url.pathname.replace("/resources/", "/design/") + "#resource/" + encodeURIComponent(url.search.slice(1))
  );
}

function bindGraphResource(screen, { stage, preview, draft }) {
  const form = screen.querySelector("#resource-form");
  const text = screen.querySelector("#resource-text");
  const kind = screen.dataset.kind,
    create = screen.dataset.create === "1";
  const name = screen.querySelector('[name="label"]');
  const selectOption = (select, value, label) => select.add(new Option(label, value));
  if (draft && form) {
    text.value = draft.content;
    if (name) name.value = draft.label;
  }
  const placement = screen.querySelector("[data-steps]");
  if (form && placement) {
    const steps = JSON.parse(placement.dataset.steps),
      facts = JSON.parse(placement.dataset.facts);
    const { step, position, role, when } = form.elements;
    const effect = () => {
      screen.querySelector("[data-workflow-name]").textContent = step.selectedOptions[0].text;
      screen.querySelector("[data-workflow-use]").textContent = step.value
        ? role.selectedOptions[0].text + " message · " + when.selectedOptions[0].text
        : "";
      screen.querySelector("[data-placement]").textContent =
        (step.value ? position.selectedOptions[0]?.text : "Choose a step") + " →";
      screen.querySelector("[data-effect]").textContent = step.value
        ? "The model receives this " +
          role.value +
          " message during " +
          step.selectedOptions[0].text.toLowerCase() +
          (when.value ? " when " + when.value + " applies." : " on every use of this step.")
        : "The instruction is available to assign later.";
    };
    const update = () => {
      position.replaceChildren(new Option("First instruction", "0"));
      const assignments = steps[step.value] || [];
      assignments.forEach((item, i) => selectOption(position, String(i + 1), "After " + item.prompt));
      position.value = String(assignments.length);
      when.replaceChildren(new Option("Always", ""));
      for (const fact of facts[step.value] || []) selectOption(when, fact, fact);
      effect();
    };
    step.onchange = update;
    position.onchange = role.onchange = when.onchange = effect;
    if (draft?.workflow) {
      step.value = draft.workflow.step;
      role.value = draft.workflow.role;
    } else if (!draft && "finalSynthesis" in steps) step.value = "finalSynthesis";
    update();
    if (draft?.workflow) {
      position.value = String(draft.workflow.position);
      when.value = draft.workflow.when;
      effect();
    }
  }
  const previewButton = screen.querySelector("[data-preview-prompt]");
  if (previewButton) previewButton.onclick = () => preview("Instruction sent to the model", text.value);
  const variable = screen.querySelector("[data-variable]");
  if (variable)
    variable.onchange = () => {
      if (!variable.value) return;
      text.setRangeText("{{" + variable.value + "}}", text.selectionStart, text.selectionEnd, "end");
      text.dispatchEvent(new Event("input", { bubbles: true }));
      variable.value = "";
      text.focus();
    };
  if (form) {
    form.onsubmit = async (e) => {
      e.preventDefault();
      let id =
        screen.dataset.id ||
        name?.value
          .normalize("NFKD")
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, "-")
          .replace(/^-|-$/g, "");
      if (create && id && !/^[a-z]/i.test(id)) id = "graph-" + id;
      const value = {
        id,
        kind,
        create,
        revision: form.elements.revision.value,
        content: text.value,
        label: name?.value || screen.querySelector("h1").textContent
      };
      if (create && kind === "prompts" && form.elements.step.value) {
        const { step, role, when, position } = form.elements;
        value.workflow = {
          step: step.value,
          role: role.value,
          when: when.value,
          position: Number(position.value)
        };
        value.stepLabel = step.selectedOptions[0].text;
      }
      await stage(value);
    };
  }
}
