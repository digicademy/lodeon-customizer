/* Sample catalogues for the document sync design review. All state stays in the tab. */
(() => {
  "use strict";

  const server = "https://ragflow.example.org";
  const names = {ragflow: "RAGFlow", zotero: "Zotero"};
  const fixtures = {
    ragflow: [
      {id: "atlas", title: "Atlas of coastal archives", filename: "coastal-atlas.pdf", status: "Indexed"},
      {id: "field-notes", title: "Field notes from the harbour survey", filename: "field-notes.pdf", status: "Indexed"}
    ],
    zotero: [
      {id: "atlas", title: "Atlas of coastal archives, revised edition", filename: "coastal-atlas.pdf", type: "Book"},
      {id: "catalogue", title: "Catalogue of maritime collections", filename: "catalogue.pdf", type: "Report"}
    ]
  };
  const libraries = {
    group: "Maritime collections (group library)",
    personal: "My reading list (personal library)",
    public: "Open bibliography (public group library)"
  };
  const datasets = {papers: "Research documents", empty: "Incoming documents"};
  const collections = {all: "All items", empty: "Reading queue"};

  function field(id, label, contents, help) {
    return `<div class="fieldline"><div class="fl"><label for="${id}">${label}</label>${info(label, help)}</div>${contents}</div>`;
  }

  function select(id, entries, selected) {
    const options = Object.entries(entries).map(([key, text]) =>
      `<option value="${E(key)}"${key === selected ? " selected" : ""}>${E(text)}</option>`);
    return `<select class="ld-metadata-input" id="${id}">${options.join("")}</select>`;
  }

  function configure(app, kind) {
    const rag = kind === "ragflow";
    const name = names[kind];
    const current = app.sources[kind];
    const addressField = rag
      ? field("doc-server", "Server URL",
        `<input class="ld-metadata-input" type="url" required id="doc-server" value="${E(current?.server || server)}">`,
        "Enter the RAGFlow website address reachable from this computer. The demo server is " + server + ".")
      : field("doc-library", "Library", select("doc-library", libraries, current?.library || "group"),
        "Choose a personal or group library. The sample public group lets you browse bibliographic records without an API key.");
    const choices = {sample: "Sample API key", expired: "Expired sample key"};
    if (!rag) choices.none = "No key (public records)";
    const credentials = field("doc-credential", "API key", select("doc-credential", choices, current?.credential || "sample"),
      `Choose an example key to try ${name} access. In the app you enter your own key, which stays on your computer.`);
    const remember = `<div class="tools doc-remember"><label for="doc-remember"><input id="doc-remember" type="checkbox"${current?.remember ? " checked" : ""}> Remember key on this computer</label>
      ${info("Remember key on this computer", "By default the key lasts for this session. Choosing this option uses the operating system’s credential store in the desktop app. The mockup resets on reload.")}</div>`;
    const selection = field("doc-target", rag ? "Dataset" : "Collection",
      select("doc-target", rag ? datasets : collections, current?.target || (rag ? "papers" : "all")),
      rag ? "Choose the dataset whose documents you want to browse or compare with Zotero." :
        "Choose All items for the whole library, or limit the comparison to a collection and its direct members.");
    const saveLabel = rag ? "Use dataset" : "Use library";
    app.modal(`${current ? "Edit" : "Connect"} ${name}`,
      `<form id="doc-source-form">
        <p data-doc-error class="doc-error" role="alert" tabindex="-1" hidden></p>
        ${addressField}${credentials}${remember}
        <div class="tools doc-test">${app.button("Test connection", "test-source")}
          <span class="kg-note" data-doc-test-result role="status"></span></div>
        <div data-doc-selection${current ? "" : " hidden"}>${selection}</div>
      </form>`,
      (current ? app.button("Disconnect", "remove-source") : "") +
      app.button("Cancel", "cancel-source") + app.button(saveLabel, "save-source", current ? "" : "disabled"));

    const form = dlg.querySelector("#doc-source-form");
    const lookup = id => form.querySelector("#doc-" + id);
    const action = id => dlg.querySelector('[data-doc-action="' + id + '"]');
    const target = lookup("target");
    const credential = lookup("credential");
    const keyStore = lookup("remember");
    const error = form.querySelector("[data-doc-error]");
    const result = form.querySelector("[data-doc-test-result]");
    const picker = form.querySelector("[data-doc-selection]");
    const save = action("save-source");
    let tested = Boolean(current);

    function selectedLibrary() {
      return rag ? server : lookup("library").value;
    }

    function labelChoices() {
      const labels = rag ? datasets : collections;
      for (const option of target.options) {
        const defaults = option.value === "empty" ? [] : fixtures[kind];
        const count = app.getRecords(kind, selectedLibrary() + "/" + option.value, defaults).length;
        option.textContent = labels[option.value] + " (" + count + ")";
      }
    }

    function clearTest() {
      tested = false;
      picker.hidden = true;
      save.disabled = true;
      error.hidden = true;
      result.textContent = "";
      target.selectedIndex = 0;
    }

    function updateKeyChoice() {
      keyStore.closest(".doc-remember").hidden = credential.value === "none";
      if (credential.value === "none") keyStore.checked = false;
    }
    function problem(message) {
      clearTest();
      error.textContent = message;
      error.hidden = false;
      error.focus();
    }
    function checkAccess() {
      if (rag && lookup("server").value.trim().replace(/\/+$/, "") !== server) {
        return problem("This preview uses the sample RAGFlow server " + server + ". Enter that address to try the connection.");
      }
      if (credential.value === "expired") {
        return problem(`${name} rejected the expired example key. Choose the sample API key and test again.`);
      }
      if (!rag && credential.value === "none" && lookup("library").value !== "public") {
        return problem("This Zotero library is private. Choose the sample API key or the public group library.");
      }
      tested = true;
      labelChoices();
      picker.hidden = false;
      error.hidden = true;
      result.textContent = rag ? "Dataset list available." : "Library available.";
      save.disabled = false;
      target.focus();
    }
    function useSelection() {
      if (!tested) return;
      const library = rag ? null : lookup("library").value;
      const id = selectedLibrary() + "/" + target.value;
      const label = rag ? datasets[target.value] :
        (target.value === "all" ? libraries[library] : libraries[library] + " · " + collections[target.value]);
      const defaults = target.value === "empty" ? [] : fixtures[kind];
      const records = app.getRecords(kind, id, defaults).map(row => ({...row}));
      const source = {id, label, location: rag ? server : "Zotero · " + collections[target.value],
        target: target.value, records, credential: credential.value, remember: keyStore.checked,
        canReadFiles: credential.value === "sample", canWrite: credential.value === "sample"};
      if (rag) source.server = server;
      else source.library = library;
      app.setSource(kind, source);
    }

    updateKeyChoice();
    if (tested) labelChoices();
    if (rag) lookup("server").oninput = clearTest;
    else lookup("library").onchange = clearTest;
    credential.onchange = () => { clearTest(); updateKeyChoice(); };
    action("test-source").onclick = checkAccess;
    action("cancel-source").onclick = () => dlg.close();
    if (current) action("remove-source").onclick = () => app.setSource(kind, null);
    save.onclick = useSelection;
    form.onsubmit = event => {
      event.preventDefault();
      if (tested) useSelection(); else checkAccess();
    };
  }

  function browse(app, kind) {
    const source = app.sources[kind];
    if (!source) return;
    const rag = kind === "ragflow";
    const noun = rag ? "document" : "item";
    const rows = source.records.map(record => `<li class="doc-record"><div>
      <strong>${E(record.title)}</strong>
      <small>${record.filename ? (rag ? E(record.filename) : "Attachment · " + E(record.filename)) :
        (rag ? "" : "No attachment")}</small></div>
      <span class="doc-chip">${E(rag ? record.status : record.type)}</span></li>`);
    app.modal(rag ? "RAGFlow documents" : "Zotero items",
      `<div class="doc-browse"><h3>${E(source.label)}</h3><p class="kg-note">${source.records.length} ${noun}${source.records.length === 1 ? "" : "s"}</p>
      ${rows.length ? '<ul class="doc-records">' + rows.join("") + "</ul>" :
        `<p>This ${rag ? "dataset" : (source.target === "all" ? "library" : "collection")} is empty.</p>`}</div>`,
      app.button("Done", "close-browse"));
    dlg.querySelector('[data-doc-action="close-browse"]').onclick = () => dlg.close();
  }

  window.DocumentSources = {configure, browse, fixtures};
})();
