/* Extension of the External Tools design fixture. Nothing leaves the tab. */
(() => {
  "use strict";
  const connections = new Map();
  const catalogues = {ragflow: new Map(), zotero: new Map()};
  const labels = {ragflow: "RAGFlow", zotero: "Zotero"};
  const ragflowTools = ["retrieve", "result_set", "list_documents"];
  const hasRagflow = tools => tools.some(t => t.server === "ragflow" && ragflowTools.includes(t.tool));

  function sources() {
    const key = JSON.stringify([openFolder, gid]);
    if (!connections.has(key)) connections.set(key, {ragflow: null, zotero: null});
    return connections.get(key);
  }

  function button(label, action, attrs = "") {
    return `<button type="button" class="ld-button primary" data-doc-action="${E(action)}" ${attrs}>${E(label)}</button>`;
  }

  function modal(title, body, actions = "") {
    dlg.classList.add("doc-dialog");
    dialog(title, body, actions);
  }
  dlg.addEventListener("close", () => dlg.classList.remove("doc-dialog"));

  const app = {
    get sources() { return sources(); },
    modal, button,
    redraw: render,
    getRecords(kind, id, initial) {
      const records = catalogues[kind].get(id) || initial;
      if (kind !== "zotero" || id.endsWith("/all")) return records;
      const library = catalogues.zotero.get(id.split("/")[0] + "/all") || [];
      return records.map(row => library.find(item => item.id === row.id) || row);
    },
    setSource(kind, source) {
      sources()[kind] = source;
      dlg.close();
      render();
      main.querySelector(`[data-doc-source="${kind}"] .doc-source-actions button`)?.focus();
    },
    commitReview() {
      for (const [kind, source] of Object.entries(sources())) {
        catalogues[kind].set(source.id, copy(source.records));
      }
      const {zotero} = sources();
      if (zotero.target !== "all") {
        const key = zotero.library + "/all";
        const library = new Map(app.getRecords("zotero", key, DocumentSources.fixtures.zotero)
          .map(item => [item.id, item]));
        for (const item of zotero.records) library.set(item.id, {...item});
        catalogues.zotero.set(key, [...library.values()]);
      }
      render();
    }
  };

  function sourceCard(kind) {
    const name = labels[kind];
    const source = sources()[kind];
    const isRag = kind === "ragflow";
    const noun = isRag ? "document" : "item";
    const description = isRag ? "Choose a dataset to browse its documents and indexing status."
      : "Open a personal or group library to browse references and attachments.";
    const help = isRag ? "Connect directly to the RAGFlow server with your own API key. You can read a dataset before connecting Zotero."
      : "Browse a whole Zotero library or one collection. Public bibliographic records can be read without a key.";
    const settings = `<button type="button" class="ld-icon-button" data-doc-action="configure" aria-label="Edit ${name} connection" title="Edit ${name} connection" aria-haspopup="dialog">${qbUiIcon("settings")}</button>`;
    const buttons = source ? button(isRag ? "Browse documents" : "Browse library", "browse", 'aria-haspopup="dialog"') + settings
      : button("Connect " + name, "configure", 'aria-haspopup="dialog"');
    const detail = source ? `<strong>${E(source.label)}</strong><small>${source.records.length} ${noun}${source.records.length === 1 ? "" : "s"} · ${E(source.location)}</small>`
      : `<p>${description}</p>`;
    return `<section class="setting-box doc-source" data-doc-source="${kind}" aria-label="${name}">
      <header class="ui-section-heading"><div class="titleline"><h2>${name}</h2>${info(name, help)}</div>
      <span class="doc-chip" data-ready="${Boolean(source)}">${source ? "Connected" : "Not connected"}</span></header>
      <div class="setting-content"><div class="doc-source-detail">${detail}</div><div class="tools doc-source-actions">${buttons}</div></div></section>`;
  }

  function workspace() {
    const {ragflow, zotero} = sources();
    const ready = Boolean(ragflow && zotero);
    const instruction = ready ? "Review the differences between the selected dataset and library."
      : ragflow ? "Connect Zotero to compare its library with this dataset."
      : zotero ? "Connect RAGFlow to compare its dataset with this library."
      : "Connect both sources to compare their contents.";
    const sync = sectionBox("Sync", `<div class="doc-sync-action"><p id="doc-preview-hint">${instruction}</p>
      ${button("Preview sync", "preview", 'aria-describedby="doc-preview-hint" aria-haspopup="dialog"' + (ready ? "" : " disabled"))}</div>`,
      "A preview lists proposed changes and their destinations. Select the changes you want, then use Apply selected changes to write them.");
    return lead("RAGFlow", "Browse RAGFlow documents or Zotero references. Connect both to review changes between them.")
      + `<div class="doc-workspace"><div class="doc-sources">${sourceCard("ragflow")}${sourceCard("zotero")}</div>${sync}</div>`;
  }

  function page(tools) {
    const available = hasRagflow(tools);
    const hub = graphLink("tools");
    const note = "Design preview · Sample data resets on reload.";
    if (available && parts[3] === "ragflow") {
      return [workspace(), setFooter(note, href("Back to External Tools", hub))];
    }
    const content = available
      ? '<div class="overview-grid" aria-label="External tools">' + overviewTile(
        hub + "/ragflow", "files", "RAGFlow", "",
        "Browse a document dataset and a Zotero library, and review changes before syncing them.", "Open RAGFlow") + '</div>'
      : '<p class="overview-empty">No external tools are available to configure for this graph.</p>';
    return ['<div class="doc-tool-hub">' + (available
      ? lead("External Tools", "Choose a tool to use with this graph.") : '<h1>External Tools</h1>')
      + content + '</div>', setFooter(note, href("Done", "graphs"))];
  }

  main.addEventListener("click", event => {
    const control = event.target.closest("[data-doc-action]");
    if (!control || control.disabled) return;
    const kind = control.closest("[data-doc-source]")?.dataset.docSource;
    switch (control.dataset.docAction) {
      case "configure": DocumentSources.configure(app, kind); break;
      case "browse": DocumentSources.browse(app, kind); break;
      case "preview": DocumentReview.open(app); break;
    }
  });

  window.DocumentSync = {page};
})();
