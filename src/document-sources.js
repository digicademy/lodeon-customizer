// Each action goes to the local desktop, which reads the chosen provider directly.
(() => {
  const workspace = document.querySelector(".doc-workspace");
  if (!workspace) return;
  const sources = JSON.parse(workspace.dataset.sources);
  const browseDialog = workspace.querySelector("#doc-browse");
  const names = { ragflow: "RAGFlow", zotero: "Zotero" };
  const noticeKey = "document-connection-notice:" + workspace.dataset.context;
  const notice = workspace.querySelector("[data-doc-notice]");
  const savedNotice = sessionStorage.getItem(noticeKey);
  if (savedNotice) {
    sessionStorage.removeItem(noticeKey);
    notice.textContent = savedNotice;
    notice.hidden = false;
  }
  const element = (tag, text, cls = "") => {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = cls;
    return node;
  };
  for (const gear of workspace.querySelectorAll("[data-doc-gear]"))
    gear.innerHTML = workspaceUiIcon("settings");

  async function send(path, fields, signal) {
    const response = await fetch(workspace.dataset.docUrl + "/" + path, {
      method: "POST",
      mode: "same-origin",
      redirect: "error",
      cache: "no-store",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...fields, context: workspace.dataset.context })
    });
    const result = await response.json();
    if (!response.ok)
      throw new Error(
        typeof result.error === "string" ? result.error : "Reopen External Tools and try again."
      );
    return result;
  }
  function request(kind, operation, fields) {
    return send(kind + "/" + operation, { ...fields, revision: sources[kind]?.revision || "" });
  }

  function feedback(dialog, message = "", error = false) {
    const alert = dialog.querySelector("[data-doc-error]");
    dialog.querySelector("[data-doc-result]").textContent = error ? "" : message;
    alert.hidden = !error;
    alert.textContent = error ? message : "";
    if (error) alert.focus();
  }
  function errorMessage(error) {
    return error instanceof TypeError
      ? "The local Customizer could not be reached. Check the connection and try again."
      : error.message;
  }
  const review = bindDocumentReview(workspace, sources, send, element, feedback, errorMessage);
  const updates = new BroadcastChannel("lodeon-document-connections");
  updates.addEventListener("message", (event) => {
    if (event.data === workspace.dataset.context) review.invalidated();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) window.location.reload();
  });

  function showRecords(data, kind) {
    const rag = kind === "ragflow";
    const { records, label } = data;
    const noun = rag ? "document" : "item";
    const box = browseDialog.querySelector("[data-doc-records]");
    box.replaceChildren(
      element("h3", label),
      element("p", records.length + " " + noun + (records.length === 1 ? "" : "s"), "kg-note")
    );
    if (!records.length) {
      box.append(
        element(
          "p",
          "This " + (rag ? "dataset" : sources[kind].target ? "collection" : "library") + " is empty."
        )
      );
      return;
    }
    const list = element("ul", "", "doc-records");
    for (const row of records) {
      const item = element("li", "", "doc-record");
      const text = element("div", "");
      text.append(element("strong", row.title));
      const files = rag ? [row.filename] : row.attachments.map((file) => file.filename || file.title);
      for (const file of files.filter(Boolean))
        text.append(element("small", (rag ? "" : "Attachment · ") + file));
      if (!rag && !files.length) text.append(element("small", "No attachment"));
      item.append(text, element("span", rag ? row.status : row.type, "doc-chip"));
      list.append(item);
    }
    box.append(list);
  }
  let latestBrowse = 0;
  browseDialog.addEventListener("close", () => {
    latestBrowse++;
    browseDialog.querySelector("[data-doc-records]").replaceChildren();
  });
  async function browse(kind) {
    const stamp = ++latestBrowse;
    const records = browseDialog.querySelector("[data-doc-records]");
    records.replaceChildren();
    browseDialog.querySelector("h2").textContent = kind === "ragflow" ? "RAGFlow documents" : "Zotero items";
    feedback(browseDialog, "Reading " + names[kind] + "…");
    browseDialog.showModal();
    const chip = workspace.querySelector('[data-doc-source="' + kind + '"] .doc-chip');
    try {
      const result = await request(kind, "browse", {});
      if (!browseDialog.open || latestBrowse !== stamp) return;
      feedback(browseDialog);
      showRecords(result, kind);
      chip.dataset.ready = "true";
      chip.textContent = "Connected";
    } catch (error) {
      if (!browseDialog.open || latestBrowse !== stamp) return;
      feedback(browseDialog, errorMessage(error), true);
      chip.dataset.ready = "false";
      chip.textContent = "Check connection";
    } finally {
      review.updateReady();
    }
  }

  for (const [kind, current] of Object.entries(sources)) {
    const rag = kind === "ragflow";
    const settings = document.getElementById("doc-settings-" + kind);
    const form = settings.querySelector("form");
    const field = (name) => form.elements.namedItem(name);
    const target = field(kind + "-target");
    const picker = settings.querySelector("[data-target]");
    const key = field(kind + "-key");
    const remember = field(kind + "-remember");
    const save = settings.querySelector('[data-doc-action="save"]');
    let tested = false;
    let busy = false;
    let generation = 0;

    function syncFields() {
      const isPublic = !rag && field("doc-public").checked;
      settings.querySelector("[data-private-key]").hidden = isPublic;
      key.disabled = remember.disabled = isPublic;
      if (isPublic) {
        key.value = "";
        remember.checked = false;
      }
      const sameSource =
        current &&
        (rag
          ? field("doc-server").value.trim().replace(/\/+$/, "") === current.server.replace(/\/+$/, "")
          : field("doc-library-id").value.trim() === current.libraryId &&
            field("doc-library-type").value === current.libraryType);
      key.required = !isPublic && (!sameSource || current.public);
    }
    function resetTest() {
      generation++;
      tested = false;
      target.replaceChildren();
      picker.hidden = true;
      save.disabled = true;
      feedback(settings);
      syncFields();
    }
    function open() {
      form.reset();
      resetTest();
      if (current) {
        target.add(new Option(current.label, current.target));
        picker.hidden = false;
        tested = true;
        save.disabled = false;
      }
      settings.showModal();
    }
    settings.addEventListener("close", () => {
      generation++;
      key.value = "";
    });
    form.addEventListener("input", (event) => {
      if (![target, remember].includes(event.target)) resetTest();
    });
    function fields() {
      const source = rag
        ? { server: field("doc-server").value.trim() }
        : {
            libraryType: field("doc-library-type").value,
            libraryId: field("doc-library-id").value.trim(),
            public: field("doc-public").checked
          };
      return {
        ...source,
        key: key.disabled ? "" : key.value,
        remember: !remember.disabled && remember.checked
      };
    }
    async function act(operation) {
      if (busy || (operation !== "disconnect" && !form.reportValidity())) return;
      const payload = operation === "disconnect" ? {} : fields();
      if (operation === "save") {
        if (!tested) return;
        payload.target = target.value;
      }
      const stamp = ++generation;
      busy = true;
      const controls = [...settings.querySelectorAll("input, select, button")].filter(
        (control) => !control.disabled
      );
      for (const control of controls) control.disabled = true;
      feedback(
        settings,
        { test: "Testing connection…", save: "Reading selection…", disconnect: "Disconnecting…" }[operation]
      );
      try {
        const result = await request(kind, operation, payload);
        if (!settings.open || stamp !== generation) return;
        if (operation !== "test") {
          updates.postMessage(workspace.dataset.context);
          sessionStorage.setItem(noticeKey, result.message);
          window.location.reload();
          return;
        }
        target.replaceChildren(...result.choices.map((choice) => new Option(choice.label, choice.id)));
        if (current && [...target.options].some((option) => option.value === current.target))
          target.value = current.target;
        tested = target.options.length > 0;
        picker.hidden = !tested;
        feedback(
          settings,
          tested
            ? rag
              ? "Dataset list available."
              : "Library available."
            : "No datasets are available to this key."
        );
      } catch (error) {
        if (!settings.open || stamp !== generation) return;
        if (operation === "test") {
          tested = false;
          picker.hidden = true;
        }
        feedback(settings, errorMessage(error), true);
      } finally {
        busy = false;
        for (const control of controls) control.disabled = false;
        save.disabled = !tested;
        if (operation === "test" && tested && settings.open) target.focus();
      }
    }
    settings.addEventListener("cancel", (event) => {
      if (busy) event.preventDefault();
    });
    settings.addEventListener(
      "click",
      (event) => {
        if (busy && event.target === settings) event.stopImmediatePropagation();
        else if (event.target.closest('[data-doc-action="test"]')) act("test");
        else if (event.target.closest('[data-doc-action="disconnect"]')) act("disconnect");
      },
      true
    );
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      act(tested ? "save" : "test");
    });
    const card = workspace.querySelector('[data-doc-source="' + kind + '"]');
    card.querySelector('[data-doc-action="configure"]').addEventListener("click", open);
    card.querySelector('[data-doc-action="browse"]')?.addEventListener("click", () => browse(kind));
  }
  workspace.addEventListener("click", (event) => {
    event.target.closest('[data-doc-action="close"]')?.closest("dialog")?.close();
  });
})();
