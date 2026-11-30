(() => {
  const gallery = document.querySelector(".lib-page");
  const form = gallery.querySelector("[data-library-form]");
  const field = form.querySelector("input");
  const heading = gallery.querySelector("#lib-feature-title");
  const feedback = form.querySelector('[role="status"]');
  const scenario = gallery.querySelector("#lib-scenario-title");
  const dialog = document.getElementById("library-scenario");
  const title = dialog.querySelector("input");
  const methodButtons = gallery.querySelectorAll('[data-library="method"]');
  const board = gallery.querySelector("[data-library-drag]");
  const model = board.querySelector('[data-library="model"]');
  const slot = board.querySelector("[data-lib-slot]");
  const assign = slot.querySelector('[data-library="slot"]');
  const remove = slot.querySelector('[data-library="unassign"]');
  const status = board.querySelector('[role="status"]');
  const dragType = "application/x-lodeon-library-model";

  function showEdits(message) {
    const changed = field.value.trim() !== heading.textContent;
    for (const button of form.querySelectorAll('button[type="submit"], button[type="reset"]')) {
      button.disabled = !changed;
    }
    feedback.textContent = message;
  }
  field.addEventListener("input", () => showEdits(""));
  form.addEventListener("reset", event => {
    event.preventDefault();
    field.value = heading.textContent;
    showEdits("Edit cancelled.");
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    field.value = field.value.trim();
    if (!field.reportValidity()) return;
    heading.textContent = field.value;
    showEdits("Example updated.");
  });
  gallery.querySelector('[data-library="scenario"]').addEventListener("click", () => {
    title.value = scenario.textContent;
    dialog.showModal();
    title.focus();
  });
  dialog.querySelector('[data-library="save-scenario"]').addEventListener("click", () => {
    title.value = title.value.trim();
    if (!title.reportValidity()) return;
    scenario.textContent = title.value;
    dialog.close();
  });
  methodButtons.forEach(button => button.addEventListener("click", () => {
    methodButtons.forEach(choice => choice.setAttribute("aria-pressed", String(choice === button)));
  }));
  gallery.querySelectorAll('[data-library="filter"]').forEach(button => {
    button.addEventListener("click", () => button.setAttribute("aria-pressed", String(button.getAttribute("aria-pressed") !== "true")));
  });
  function assignModel(assigned) {
    model.hidden = assigned;
    model.setAttribute("aria-pressed", "false");
    model.classList.remove("chosen");
    slot.classList.remove("over");
    slot.classList.toggle("occupied", assigned);
    assign.hidden = assigned;
    remove.parentElement.hidden = !assigned;
    status.textContent = assigned ? "Local model assigned as worker." : "Worker assignment removed.";
    (assigned ? remove : model).focus();
  }
  model.addEventListener("click", () => {
    const selected = model.classList.toggle("chosen");
    model.setAttribute("aria-pressed", String(selected));
    status.textContent = selected ? "Model selected. Choose the worker slot." : "Model deselected.";
  });
  assign.addEventListener("click", () => model.classList.contains("chosen") ? assignModel(true) : model.focus());
  remove.addEventListener("click", () => assignModel(false));
  model.addEventListener("dragstart", event => event.dataTransfer.setData(dragType, "local"));
  model.addEventListener("dragend", () => slot.classList.remove("over"));
  slot.addEventListener("dragover", event => {
    if (!event.dataTransfer.types.includes(dragType)) return;
    event.preventDefault();
    slot.classList.add("over");
  });
  slot.addEventListener("dragleave", event => {
    if (!slot.contains(event.relatedTarget)) slot.classList.remove("over");
  });
  slot.addEventListener("drop", event => {
    if (event.dataTransfer.getData(dragType) !== "local") return;
    event.preventDefault();
    assignModel(true);
  });
})();
