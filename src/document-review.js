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
  let reviewRows = [];

  function updateReady() {
    if (stale) return;
    const ready = (kind) =>
      workspace.querySelector('[data-doc-source="' + kind + '"] [data-ready]').dataset.ready === "true";
    openButton.textContent = unfinished ? "Resume sync" : "Preview sync";
    openButton.disabled = busy || !(unfinished || (ready("ragflow") && ready("zotero")));
    if (!sources.ragflow && !sources.zotero)
      hint.textContent = "Connect both sources to compare their contents.";
    else if (!sources.ragflow) hint.textContent = "Connect RAGFlow to compare its dataset with this library.";
    else if (!sources.zotero) hint.textContent = "Connect Zotero to compare its library with this dataset.";
    else if (busy) hint.textContent = "Finishing the current sync request…";
    else if (unfinished) hint.textContent = "An unfinished sync is saved for this dataset and library.";
    else if (openButton.disabled)
      hint.textContent = "Browse each saved source to check its connection before comparing.";
    else hint.textContent = "Review the differences between the selected dataset and library.";
  }

  function clearRows() {
    list.replaceChildren();
    again.hidden = apply.hidden = meter.hidden = true;
    total = 0;
    reviewRows = [];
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

  function choiceControl(row, choice, index, selected) {
    const radio = row.choices.length > 1;
    const label = element("label", "", "doc-check");
    const input = document.createElement("input");
    input.type = radio ? "radio" : "checkbox";
    input.name = "doc-change-" + index;
    input.dataset.choice = "";
    input.value = choice.source;
    input.disabled = Boolean(choice.disabledReason);
    input.checked = selected === choice.source && !input.disabled;
    if (row.sharedField && choice.source === "ragflow") input.dataset.sharedField = row.sharedField;
    const copy = document.createElement("span");
    copy.append(choice.label);
    if (choice.value) copy.append(" · " + choice.value);
    if (choice.disabledReason) copy.append(element("small", choice.disabledReason));
    label.append(input, copy);
    return label;
  }

  function confirmChoice(item, source, confirmed = false) {
    const input = item.querySelector("[data-confirm]");
    if (!input) return;
    const label = input.closest("label");
    label.hidden = !source;
    input.checked = Boolean(source && confirmed);
    const target = source === "ragflow" ? "Zotero" : "RAGFlow";
    label.lastChild.textContent =
      input.dataset.confirm === "file"
        ? "Confirm replacing the original in " + target
        : target === "Zotero"
          ? "Confirm moving this Zotero attachment to trash"
          : "Confirm deleting this RAGFlow document";
  }

  function showRow(row, index, saved) {
    const item = element("div", "", "doc-entry-change");
    item.dataset.row = index;
    const selected = saved ? saved.source : row.default;
    const filePrefix = row.filename + " · ";
    const detail =
      row.detail === row.filename
        ? ""
        : row.detail.startsWith(filePrefix)
          ? row.detail.slice(filePrefix.length)
          : row.detail;
    if (!row.choices.length) {
      if (row.title !== row.recordTitle && row.title !== row.filename)
        item.append(element("strong", row.title));
      item.append(element("p", detail, "kg-note"));
    } else if (row.choices.length === 1) {
      item.append(choiceControl(row, row.choices[0], index, selected));
      if (detail) item.append(element("p", detail, "kg-note"));
    } else {
      const group = element("fieldset", "", "doc-review-choices");
      const legend = document.createElement("legend");
      const help = element("button", "i", "info");
      help.type = "button";
      help.setAttribute("aria-label", "Help choosing a source");
      help.setAttribute("aria-expanded", "false");
      help.dataset.helpText =
        row.kind === "file"
          ? "Choose which original to keep. Confirm the replacement below to copy it to the other service."
          : "Choose which value to copy to the other service. Skip keeps both current values.";
      const field = row.field === "url" ? "URL" : (row.field || "").replace(/([a-z])([A-Z])/g, "$1 $2");
      const label = row.kind === "field" ? field.charAt(0).toUpperCase() + field.slice(1) : row.title;
      legend.append(element("strong", label), " ", help);
      group.append(legend);
      if (detail) group.append(element("p", detail, "kg-note"));
      group.append(choiceControl(row, { source: "", label: "Skip this change" }, index, selected));
      for (const choice of row.choices) group.append(choiceControl(row, choice, index, selected));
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
      confirmChoice(item, selected, saved?.confirmed);
    }
    if (row.verify || row.kind === "unverified") {
      const verify = element("button", "Check original", "ld-button primary");
      verify.type = "button";
      verify.dataset.verify = index;
      verify.setAttribute("aria-label", "Check original for " + row.recordTitle);
      item.append(verify);
    }
    return item;
  }

  function selections() {
    return [...list.querySelectorAll("input[data-choice]:checked:enabled")]
      .filter((input) => input.value)
      .map((input) => {
        const item = input.closest("[data-row]");
        const confirm = item.querySelector("[data-confirm]");
        return {
          row: Number(item.dataset.row),
          source: input.value,
          ...(confirm ? { confirmed: confirm.checked } : {})
        };
      });
  }

  function updateSummary() {
    const selected = selections();
    const needsConfirmation = selected.some((row) => row.confirmed === false);
    const selectedEntries = new Set(selected.map(({ row }) => entryKey(reviewRows[row]))).size;
    status.textContent = total
      ? selectedEntries + " of " + total + (total === 1 ? " entry" : " entries") + " selected."
      : reviewRows.some((row) => row.verify || row.kind === "unverified")
        ? "Check an original to review its file status."
        : "No changes to apply.";
    if (needsConfirmation) status.textContent += " Confirm each selected removal or file replacement below.";
    apply.disabled = !selected.length || needsConfirmation;
  }

  list.addEventListener("change", (event) => {
    const input = event.target;
    if (input.hasAttribute("data-choice")) {
      confirmChoice(input.closest("[data-row]"), input.checked && input.value);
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
    for (const kind of ["ragflow", "zotero"])
      dialog.querySelector('[data-doc-target="' + kind + '"]').textContent = targets[kind];
  }
  const revisions = Object.fromEntries(
    Object.entries(sources).map(([kind, source]) => [kind, source?.revision])
  );
  function showProgress(current, running) {
    clearRows();
    progress = current;
    reviewId = current.reviewId;
    unfinished = current.state !== "complete";
    const unit = current.oldReview
      ? current.total === 1
        ? "change"
        : "changes"
      : current.total === 1
        ? "entry"
        : "entries";
    const count = current.done + " of " + current.total + " " + unit + " completed.";
    title.textContent = !unfinished ? "Sync complete" : running ? "Applying changes" : "Resume sync";
    feedback(dialog, "");
    if (current.error && !running) feedback(dialog, current.error, true);
    status.textContent =
      count + (unfinished && current.title ? (running ? " Applying " : " Next · ") + current.title : "");
    meter.hidden = false;
    meter.max = current.total;
    meter.value = current.done;
    list.replaceChildren(...current.completed.map((entry) => element("li", entry, "doc-review-item")));
    close.textContent = unfinished ? "Close" : "Done";
    apply.textContent = current.state === "paused" ? "Retry" : "Resume";
    apply.hidden = running || !unfinished || current.canResume === false;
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

  function entryKey(row) {
    return JSON.stringify([row.document, row.item, row.attachment]);
  }

  function decisionKey(row) {
    return JSON.stringify([entryKey(row), row.kind, row.field, row.detail, row.choices, row.default]);
  }

  function showPreview(result, saved = new Map()) {
    showTargets(result.targets);
    if (result.progress) {
      showProgress(result.progress, false);
      return;
    }
    unfinished = false;
    updateReady();
    reviewId = result.reviewId;
    reviewRows = result.rows;
    const groups = new Map();
    for (const [index, row] of reviewRows.entries()) {
      const key = entryKey(row);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(index);
    }
    const changes = document.createDocumentFragment();
    const skipped = document.createDocumentFragment();
    for (const indexes of groups.values()) {
      const row = reviewRows[indexes[0]];
      const entry = element("li", "", "doc-review-item");
      entry.append(element("h3", row.recordTitle, "doc-entry-title"));
      if (row.filename && row.filename !== row.recordTitle)
        entry.append(element("small", row.filename, "kg-note"));
      if (row.previousDocument) {
        entry.append(
          element(
            "p",
            "The reuploaded file matches the Zotero attachment. Apply this entry to link the new RAGFlow document.",
            "kg-note"
          )
        );
      }
      for (const index of indexes) {
        const change = reviewRows[index];
        entry.append(showRow(change, index, saved.get(decisionKey(change))));
      }
      const selectable = indexes.some((index) =>
        reviewRows[index].choices.some((choice) => !choice.disabledReason)
      );
      (selectable ? changes : skipped).append(entry);
    }
    total = changes.childElementCount;
    list.replaceChildren(changes, skipped);
    apply.hidden = !total;
    apply.textContent = "Apply selected changes";
    close.textContent = total ? "Cancel" : "Done";
    feedback(dialog, "");
    updateSummary();
  }

  list.addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-verify]");
    if (!button || busy) return;
    const index = Number(button.dataset.verify);
    const saved = new Map();
    for (const node of list.querySelectorAll("[data-row]")) {
      const choice = node.querySelector("input[data-choice]:checked:enabled");
      saved.set(decisionKey(reviewRows[Number(node.dataset.row)]), {
        source: choice?.value || "",
        confirmed: node.querySelector("[data-confirm]")?.checked || false
      });
    }
    const { signal } = session;
    const checkedRow = reviewRows[index];
    const checkedTitle = checkedRow.recordTitle;
    busy = true;
    list.inert = true;
    apply.disabled = true;
    updateReady();
    feedback(dialog, "Checking the original for “" + checkedTitle + "”…");
    try {
      const result = await send("verify", { revisions, reviewId, row: index }, signal);
      if (!signal.aborted && dialog.open) {
        showPreview(result, saved);
        const matched = reviewRows.findIndex(
          (row) => row.previousDocument && row.document === checkedRow.document
        );
        if (matched >= 0) {
          list.inert = false;
          const entry = list.querySelector('[data-row="' + matched + '"]').closest("li");
          entry.tabIndex = -1;
          entry.focus();
        } else {
          if (!result.progress) status.prepend("Original checked for “" + checkedTitle + "”. ");
          status.focus();
        }
      }
    } catch (error) {
      if (!signal.aborted && dialog.open) {
        updateSummary();
        feedback(dialog, errorMessage(error), true);
      }
    } finally {
      busy = false;
      list.inert = false;
      updateReady();
    }
  });

  async function loadPreview() {
    clearRows();
    reviewId = progress = null;
    title.textContent = "Review sync";
    close.textContent = "Cancel";
    showTargets({ ragflow: sources.ragflow.label, zotero: sources.zotero.label });
    feedback(dialog, unfinished ? "Opening saved progress…" : "Comparing catalogue entries…");
    const { signal } = session;
    try {
      const result = await send("preview", { revisions }, signal);
      if (signal.aborted || !dialog.open) return;
      showPreview(result);
    } catch (error) {
      if (!signal.aborted && dialog.open) showFailure(error);
    }
  }

  async function transfer(operation) {
    if (busy) return;
    const { signal } = session;
    const fields = { reviewId, revisions };
    const selected = operation === "apply" ? selections() : [];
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
        progress = (await send("apply", { ...fields, selections: selected })).progress;
        unfinished = progress.state !== "complete";
      }
      while (!signal.aborted && dialog.open) {
        if (progress.state === "complete") {
          showProgress(progress, false);
          return;
        }
        showProgress(progress, true);
        progress = (await send("continue", { ...fields, position: progress.done })).progress;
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
  again.addEventListener("click", () => (progress?.canDiscard ? transfer("discard") : loadPreview()));
  dialog.addEventListener("close", () => {
    session?.abort();
    clearRows();
    updateReady();
  });
  updateReady();
  return { updateReady, invalidated };
}
