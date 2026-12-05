// The desktop owns the reviewed changes and the progress of a confirmed sync.
function bindDocumentReview(workspace, sources, send, element, feedback, errorMessage) {
  const openButton = workspace.querySelector('[data-doc-action="preview"]');
  const hint = workspace.querySelector("#doc-preview-hint");
  const dialog = workspace.querySelector("#doc-review");
  const list = dialog.querySelector("[data-doc-rows]");
  const status = dialog.querySelector("[data-doc-result]");
  const close = dialog.querySelector('[data-doc-action="close"]');
  const apply = dialog.querySelector('[data-doc-action="review-apply"]');
  const again = dialog.querySelector('[data-doc-action="review-again"]');
  const meter = dialog.querySelector("[data-doc-progress]");
  const title = dialog.querySelector("h2");
  let session;
  let reviewId;
  let progress;
  let busy = false;
  let unfinished = workspace.dataset.pending === "true";
  let stale = false;
  let total = 0;

  function updateReady() {
    if (stale) return;
    const ready = kind => workspace.querySelector('[data-doc-source="' + kind + '"] [data-ready]').dataset.ready === "true";
    openButton.textContent = unfinished ? "Resume sync" : "Preview sync";
    openButton.disabled = busy || !(unfinished || (ready("ragflow") && ready("zotero")));
    if (!sources.ragflow && !sources.zotero) hint.textContent = "Connect both sources to compare their contents.";
    else if (!sources.ragflow) hint.textContent = "Connect RAGFlow to compare its dataset with this library.";
    else if (!sources.zotero) hint.textContent = "Connect Zotero to compare its library with this dataset.";
    else if (busy) hint.textContent = "Finishing the current sync request…";
    else if (unfinished) hint.textContent = "An unfinished sync is saved for this dataset and library.";
    else if (openButton.disabled) hint.textContent = "Browse each saved source to check its connection before comparing.";
    else hint.textContent = "Review the differences between the selected dataset and library.";
  }

  function clearRows() {
    list.replaceChildren();
    again.hidden = apply.hidden = meter.hidden = true;
    total = 0;
  }

  function invalidated() {
    stale = true;
    session?.abort();
    const wasOpen = dialog.open;
    if (wasOpen) dialog.close();
    openButton.disabled = true;
    const reload = element("a", "Reload connections");
    reload.href = workspace.dataset.docUrl;
    hint.replaceChildren("A connection changed. ", reload, " to preview the current sources.");
    if (wasOpen) reload.focus();
  }

  function choiceControl(row, choice, index, checked) {
    const radio = row.choices.length > 1;
    const label = element("label", "", "doc-check");
    const input = document.createElement("input");
    input.type = radio ? "radio" : "checkbox";
    input.name = "doc-change-" + index;
    input.dataset.choice = "";
    input.value = choice.source;
    input.disabled = Boolean(choice.disabledReason);
    input.checked = checked && !input.disabled;
    if (row.sharedField && choice.source === "ragflow") input.dataset.sharedField = row.sharedField;
    const copy = document.createElement("span");
    if (!radio) copy.append(element("strong", row.title), " · ");
    copy.append(choice.label);
    if (choice.value) copy.append(" · " + choice.value);
    if (choice.disabledReason) copy.append(element("small", choice.disabledReason));
    label.append(input, copy);
    return label;
  }

  function showRow(row, index) {
    const item = element("li", "", "doc-review-item");
    item.dataset.row = index;
    if (!row.choices.length) {
      item.append(element("strong", row.title), element("p", row.detail, "kg-note"));
      return item;
    }
    if (row.choices.length === 1) {
      const choice = row.choices[0];
      item.append(choiceControl(row, choice, index, row.default === choice.source));
      if (row.detail) item.append(element("p", row.detail, "kg-note"));
    } else {
      const group = element("fieldset", "", "doc-review-choices");
      const legend = document.createElement("legend");
      const help = element("button", "i", "info");
      help.type = "button";
      help.setAttribute("aria-label", "Help choosing a source");
      help.setAttribute("aria-expanded", "false");
      help.dataset.helpText = row.kind === "file"
        ? "Choose which original to keep. Confirm the replacement below to copy it to the other service."
        : "Choose which value to copy to the other service. Skip keeps both current values.";
      legend.append(element("strong", row.title), " ", help);
      group.append(legend);
      if (row.detail) group.append(element("p", row.detail, "kg-note"));
      const selected = row.choices.find(choice => row.default === choice.source && !choice.disabledReason);
      group.append(choiceControl(row, {source: "", label: "Skip this change"}, index, !selected));
      for (const choice of row.choices) group.append(choiceControl(row, choice, index, selected === choice));
      item.append(group);
    }
    if (row.kind === "remove" || row.kind === "file") {
      const label = element("label", "", "doc-check doc-confirm");
      label.hidden = true;
      const input = document.createElement("input");
      input.type = "checkbox";
      input.dataset.confirm = row.kind;
      label.append(input, element("span", ""));
      item.append(label);
    }
    return item;
  }

  function selections() {
    return [...list.querySelectorAll("input[data-choice]:checked:enabled")].filter(input => input.value).map(input => {
      const item = input.closest("[data-row]");
      const confirm = item.querySelector("[data-confirm]");
      return {row: Number(item.dataset.row), source: input.value, ...(confirm ? {confirmed: confirm.checked} : {})};
    });
  }

  function updateSummary() {
    const selected = selections();
    const needsConfirmation = selected.some(row => row.confirmed === false);
    status.textContent = total ? selected.length + " of " + total + (total === 1 ? " change" : " changes") + " selected." : "No changes to apply.";
    if (needsConfirmation) status.textContent += " Confirm each selected removal or file replacement below.";
    apply.disabled = !selected.length || needsConfirmation;
  }

  list.addEventListener("change", event => {
    const input = event.target;
    if (input.hasAttribute("data-choice")) {
      const confirm = input.closest("[data-row]").querySelector("[data-confirm]");
      if (confirm) {
        const label = confirm.closest("label");
        label.hidden = !(input.checked && input.value);
        confirm.checked = false;
        const target = input.value === "ragflow" ? "Zotero" : "RAGFlow";
        label.lastChild.textContent = confirm.dataset.confirm === "file" ? "Confirm replacing the original in " + target
          : target === "Zotero" ? "Confirm moving this Zotero attachment to trash" : "Confirm deleting this RAGFlow document";
      }
    }
    if (input.checked && input.dataset.sharedField) {
      for (const other of list.querySelectorAll("input[data-shared-field]:checked")) {
        if (other !== input && other.dataset.sharedField === input.dataset.sharedField) {
          other.checked = false;
          const skip = other.closest("fieldset")?.querySelector("input[value='']");
          if (skip) skip.checked = true;
        }
      }
    }
    updateSummary();
  });

  function showTargets(targets) {
    for (const kind of ["ragflow", "zotero"]) dialog.querySelector('[data-doc-target="' + kind + '"]').textContent = targets[kind];
  }
  const revisions = Object.fromEntries(Object.entries(sources).map(([kind, source]) => [kind, source?.revision]));
  function showProgress(current, running) {
    clearRows();
    progress = current;
    reviewId = current.reviewId;
    unfinished = current.state !== "complete";
    const count = current.done + " of " + current.total + " completed.";
    title.textContent = !unfinished ? "Sync complete" : running ? "Applying changes" : "Resume sync";
    feedback(dialog, "");
    if (current.error && !running) feedback(dialog, current.error, true);
    status.textContent = count + (unfinished && current.title ? (running ? " Applying " : " Next change · ") + current.title : "");
    meter.hidden = false;
    meter.max = current.total;
    meter.value = current.done;
    list.replaceChildren(...current.completed.map(entry => element("li", entry, "doc-review-item")));
    close.textContent = unfinished ? "Close" : "Done";
    apply.textContent = current.state === "paused" ? "Retry" : "Resume";
    apply.hidden = running || !unfinished;
    apply.disabled = false;
    again.hidden = running || !unfinished || !current.canDiscard;
    again.textContent = "Review again";
    again.title = "Keep completed changes and start a fresh review for the remaining records.";
    updateReady();
  }

  function showFailure(error) {
    clearRows();
    progress = reviewId = null;
    close.textContent = "Back to sources";
    again.hidden = false;
    again.textContent = "Reload review";
    again.removeAttribute("title");
    feedback(dialog, errorMessage(error), true);
  }

  async function loadPreview() {
    clearRows();
    reviewId = progress = null;
    title.textContent = "Review sync";
    close.textContent = "Cancel";
    showTargets({ragflow: sources.ragflow.label, zotero: sources.zotero.label});
    feedback(dialog, unfinished ? "Opening saved progress…" : "Comparing records and original files…");
    const {signal} = session;
    try {
      const result = await send("preview", {revisions}, signal);
      if (signal.aborted || !dialog.open) return;
      showTargets(result.targets);
      if (result.progress) {
        showProgress(result.progress, false);
        return;
      }
      unfinished = false;
      updateReady();
      reviewId = result.reviewId;
      const changes = document.createDocumentFragment();
      const skipped = document.createDocumentFragment();
      for (const [index, row] of result.rows.entries()) {
        const section = row.choices.length ? changes : skipped;
        section.append(showRow(row, index));
      }
      total = changes.childElementCount;
      list.replaceChildren(changes, skipped);
      apply.hidden = !total;
      apply.textContent = "Apply selected changes";
      close.textContent = total ? "Cancel" : "Done";
      updateSummary();
    } catch (error) {
      if (!signal.aborted && dialog.open) showFailure(error);
    }
  }

  async function transfer(operation) {
    if (busy) return;
    const {signal} = session;
    const fields = {reviewId, revisions};
    if (operation === "apply") fields.selections = selections();
    busy = true;
    updateReady();
    try {
      if (operation === "discard") {
        clearRows();
        feedback(dialog, "Opening a new review…");
        await send("discard", fields);
        unfinished = false;
        if (!signal.aborted && dialog.open) await loadPreview();
        return;
      }
      if (operation === "apply") {
        clearRows();
        title.textContent = "Applying changes";
        close.textContent = "Close";
        feedback(dialog, "Checking the selected changes…");
        progress = (await send("apply", fields)).progress;
        unfinished = progress.state !== "complete";
      }
      while (!signal.aborted && dialog.open) {
        if (progress.state === "complete") {
          showProgress(progress, false);
          return;
        }
        showProgress(progress, true);
        progress = (await send("continue", {...fields, position: progress.done})).progress;
        unfinished = progress.state !== "complete";
        if (progress.state === "paused") {
          if (!signal.aborted && dialog.open) showProgress(progress, false);
          return;
        }
      }
    } catch (error) {
      if (!signal.aborted && dialog.open) showFailure(error);
    } finally {
      busy = false;
      updateReady();
    }
  }

  openButton.addEventListener("click", () => {
    session = new AbortController();
    dialog.showModal();
    loadPreview();
  });
  apply.addEventListener("click", () => transfer(progress ? "continue" : "apply"));
  again.addEventListener("click", () => progress?.canDiscard ? transfer("discard") : loadPreview());
  dialog.addEventListener("close", () => {
    session?.abort();
    clearRows();
    updateReady();
  });
  updateReady();
  return {updateReady, invalidated};
}
