/* The sample records share fixture IDs for pairs already identified by the sync. */
(() => {
  "use strict";

  const names = {ragflow: "RAGFlow", zotero: "Zotero"};
  const other = {ragflow: "zotero", zotero: "ragflow"};

  function compare(sources, libraryIds) {
    const pairs = new Map();
    for (const kind of Object.keys(names)) {
      for (const record of sources[kind].records) {
        const pair = pairs.get(record.id) || {};
        pair[kind] = record;
        pairs.set(record.id, pair);
      }
    }
    const changes = [], outsideCollection = [];
    for (const pair of pairs.values()) {
      if (!pair.zotero && libraryIds.has(pair.ragflow.id)) {
        outsideCollection.push(pair.ragflow.title);
      } else if (!pair.ragflow || !pair.zotero || pair.ragflow.title !== pair.zotero.title) {
        changes.push(pair);
      }
    }
    return {changes, outsideCollection};
  }

  function unavailable(sources, pair, from) {
    const target = other[from];
    if (!sources[target].canWrite) return `Write access to the selected ${names[target]} ${target === "zotero" ? "library" : "dataset"} is required.`;
    if (!pair[target] && !pair[from].filename) return "This reference has no original file to copy.";
    return "";
  }

  function reviewRow(sources, pair, index) {
    if (pair.ragflow && pair.zotero) {
      const options = Object.keys(names).map(from => {
        const reason = unavailable(sources, pair, from);
        return `<label class="doc-check"><input type="radio" name="doc-title-${index}" value="${from}" ${reason ? "disabled" : ""}>
          <span>Use ${names[from]} title · ${E(pair[from].title)}${reason ? `<small class="kg-note">${E(reason)}</small>` : ""}</span></label>`;
      });
      return `<li class="doc-review-item"><fieldset class="doc-review-choices" data-doc-row="${index}">
        <legend><strong>Different titles</strong> ${info("Different titles", "Both copies of this file have a title. Choosing one updates the title on the other side. The original file stays in place.")}</legend>
        <p class="kg-note">${E(pair.ragflow.filename || pair.ragflow.title)}</p>
        <label class="doc-check"><input type="radio" name="doc-title-${index}" value="" checked>Skip this title change</label>
        ${options.join("")}</fieldset></li>`;
    }
    const from = pair.ragflow ? "ragflow" : "zotero";
    const record = pair[from], target = other[from];
    const reason = unavailable(sources, pair, from);
    const description = target === "ragflow" ? "Upload and index the file in RAGFlow." : "Create a Zotero item with its file attached.";
    return `<li class="doc-review-item" data-doc-row="${index}">
      <label class="doc-check"><input type="checkbox" value="${from}" ${reason ? "disabled" : "checked"}>
      <span><strong>${E(record.title)}</strong> · Add to ${names[target]}</span></label>
      <p class="kg-note">${E(record.filename || record.title)} · ${E(reason || description)}</p></li>`;
  }

  function copyChange(sources, pair, from) {
    const source = pair[from], target = other[from];
    if (pair[target]) {
      pair[target].title = source.title;
      return;
    }
    const record = {id: source.id, title: source.title, filename: source.filename};
    if (target === "ragflow") record.status = "Indexed";
    else record.type = "Document";
    sources[target].records.push(record);
  }

  function open(app) {
    const {ragflow, zotero} = app.sources;
    if (!ragflow || !zotero) return;
    const sources = {ragflow, zotero};
    const targets = `<dl class="policy-facts doc-review-targets">
      <div><dt>RAGFlow dataset</dt><dd>${E(ragflow.label)}</dd></div>
      <div><dt>Zotero library or collection</dt><dd>${E(zotero.label)}</dd></div></dl>`;
    const close = label => app.button(label, "review-close");
    const inaccessible = Object.keys(names).filter(kind => !sources[kind].canReadFiles
      && sources[kind].records.some(record => record.filename));
    if (inaccessible.length) {
      const providers = inaccessible.map(kind => names[kind]).join(" and ");
      app.modal("Review sync", `<p class="doc-error" role="alert">Could not complete the comparison. The ${providers}
        connection allows metadata access only. Connect with a key that can read the original files, then preview again.</p>`
        + targets, close("Back to sources"));
      dlg.querySelector('[data-doc-action="review-close"]').onclick = () => dlg.close();
      return;
    }
    const libraryRecords = zotero.target === "all" ? [] :
      app.getRecords("zotero", zotero.library + "/all", DocumentSources.fixtures.zotero);
    const {changes: pairs, outsideCollection} = compare(sources, new Set(libraryRecords.map(record => record.id)));
    const skipped = outsideCollection.length ? `<p class="kg-note">Already in Zotero, outside the selected collection · ${outsideCollection.map(E).join(", ")}. Skipped.</p>` : "";
    if (!pairs.length) {
      app.modal("Review sync", targets + '<p role="status">No changes to apply.</p>' + skipped, close("Done"));
      dlg.querySelector('[data-doc-action="review-close"]').onclick = () => dlg.close();
      return;
    }
    const summary = '<p class="doc-review-summary" data-doc-summary role="status" aria-live="polite"></p>';
    app.modal("Review sync", targets + summary +
      `<ul class="doc-review-list">${pairs.map((pair, i) => reviewRow(sources, pair, i)).join("")}</ul>` + skipped,
      close("Cancel") + app.button("Apply selected changes", "review-apply"));
    const status = dlg.querySelector("[data-doc-summary]");
    const list = dlg.querySelector(".doc-review-list");
    const apply = dlg.querySelector('[data-doc-action="review-apply"]');
    const cancel = dlg.querySelector('[data-doc-action="review-close"]');
    cancel.onclick = () => dlg.close();
    function selection() {
      return [...list.querySelectorAll("input:checked:enabled")].filter(input => input.value).map(input => ({
        pair: pairs[Number(input.closest("[data-doc-row]").dataset.docRow)], from: input.value
      }));
    }
    function updateSummary() {
      const count = selection().length;
      apply.disabled = count === 0;
      status.textContent = `${count} of ${pairs.length} ${pairs.length === 1 ? "change" : "changes"} selected.`;
    }
    list.onchange = updateSummary;
    updateSummary();
    apply.onclick = () => {
      const choices = selection();
      if (!choices.length || apply.disabled) return;
      apply.disabled = true;
      cancel.disabled = true;
      dlg.querySelector('[data-act="close"]').disabled = true;
      const keepOpen = event => event.preventDefault();
      dlg.addEventListener("cancel", keepOpen);
      for (const input of list.querySelectorAll("input")) input.disabled = true;
      status.textContent = "Applying selected changes to the sample data…";
      status.scrollIntoView({block: "nearest"});
      window.setTimeout(() => {
        dlg.removeEventListener("cancel", keepOpen);
        if (!dlg.open || !status.isConnected || ragflow !== app.sources.ragflow || zotero !== app.sources.zotero) return;
        for (const {pair, from} of choices) copyChange(sources, pair, from);
        app.commitReview();
        const result = choices.map(({pair, from}) => `<li class="doc-review-item"><strong>${E(pair[from].title)}</strong> · ${pair[other[from]] ? "Updated title in" : "Added to"} ${names[other[from]]}</li>`);
        app.modal("Sync complete", targets + `<p role="status">Applied ${choices.length} ${choices.length === 1 ? "change" : "changes"} to the sample data.</p>
          <ul class="doc-review-list">${result.join("")}</ul>`, close("Done"));
        const done = dlg.querySelector('[data-doc-action="review-close"]');
        done.onclick = () => dlg.close();
        done.focus();
      }, 350);
    };
  }

  window.DocumentReview = {open};
})();
