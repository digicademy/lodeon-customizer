(() => {
  const page = document.querySelector(".ontology-page");
  const data = JSON.parse(page.dataset.state);
  const form = document.getElementById("ontology-files");
  const dialog = document.getElementById("ontology-picker");
  const list = form.querySelector(".ontology-sources");
  const chooser = form.querySelector("[data-dialog-open]");
  const finish = document.getElementById("ontology-finish");
  const linked = [...data.linked],
    files = new Map(),
    terms = new Map(Object.entries(data.terms)),
    views = new Map();
  const drafts = window.workspaceDrafts,
    key = "ontologies:" + data.designer;
  const attachments = new Map();
  const initial = JSON.stringify(linked);
  let baseLinks = data.linked,
    writeRevision = data.revision,
    finished = false;
  const dirty = () => attachments.size > 0 || JSON.stringify(linked) !== initial;
  const node = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });

  // The tab keeps only file handles and selections in session storage. Large
  // dropped files stay local in the browser until save, unlink or app restart.
  const cachePrefix = "lodeon-ontology-uploads-";
  const cacheName = cachePrefix + data.run;
  async function uploadCache() {
    if (!window.caches)
      throw Error(
        "The browser cannot keep this upload. Choose a file already in the package or enable local browser storage."
      );
    return caches.open(cacheName);
  }
  async function forgetUploads() {
    if (!attachments.size) return;
    const cache = await uploadCache();
    await Promise.all([...attachments.values()].map((file) => cache.delete(file.url)));
  }
  if ("caches" in window) {
    caches
      .keys()
      .then((names) =>
        Promise.all(
          names
            .filter((name) => name.startsWith(cachePrefix) && name !== cacheName)
            .map((name) => caches.delete(name))
        )
      )
      .catch(() => {});
  }
  function remember() {
    if (finished) return;
    const choices = [...views]
      .filter(([, view]) => view.selected || view.search || view.all || view.kind !== "classes")
      .map(([path, view]) => [path, { ...view, selected: view.selected?.iri }]);
    if (dirty() || choices.length)
      drafts.set(key, {
        links: linked,
        baseLinks,
        revision: writeRevision,
        changed: dirty(),
        files: [...attachments],
        views: choices
      });
    else drafts.remove(key);
  }
  function conflict() {
    drafts.conflict(async () => {
      finished = true;
      drafts.remove(key);
      try {
        await forgetUploads();
      } finally {
        location.replace(location.pathname);
      }
    });
  }
  function button(label, css, action) {
    const control = node("button", label);
    Object.assign(control, { type: "button", className: css, onclick: action });
    return control;
  }

  function errorMessage(message) {
    const box = (dialog.open ? dialog : form).querySelector('[role="alert"]');
    box.textContent = message;
    box.hidden = !message;
  }

  async function request(action, paths, uploads) {
    const body = new FormData();
    body.set("action", action);
    body.set("paths", JSON.stringify(paths));
    body.set("revision", action === "save" ? writeRevision : data.revision);
    for (const upload of uploads) body.append("upload", upload);
    const response = await fetch(location.pathname, { method: "POST", body });
    const result = await response.json();
    if (!response.ok)
      throw Object.assign(Error(result.message || "The selected files could not be read."), {
        status: response.status
      });
    return result;
  }

  let pending = false;
  function busy(action) {
    return async () => {
      if (pending) return;
      pending = true;
      errorMessage("");
      form.inert = dialog.inert = finish.disabled = true;
      try {
        await action();
      } catch (error) {
        errorMessage(error.message);
        if (error.status === 409) conflict();
        form.dispatchEvent(new Event("change"));
      } finally {
        form.inert = dialog.inert = finish.disabled = pending = false;
      }
    };
  }

  function picker() {
    const options = dialog.querySelector(".source-picker");
    options.replaceChildren();
    for (const path of data.available.filter((path) => !linked.includes(path))) {
      options.append(
        button(
          path,
          "ld-button ui-list-row",
          busy(() => inspect([path], []))
        )
      );
    }
    if (!options.childElementCount) options.append(node("p", "No other matching files in this package."));
  }

  async function inspect(paths, uploads) {
    if (!paths.length && !uploads.length) return;
    const { entries } = await request("inspect", paths, uploads);
    if (entries.some(({ path }) => files.has(path)))
      throw Error("An upload with this name is already in the list.");
    const staged = [];
    if (uploads.length) {
      const cache = await uploadCache();
      try {
        for (const file of uploads) {
          const url = location.origin + "/ontology-draft/" + crypto.randomUUID();
          await cache.put(url, new Response(file));
          staged.push({ url, name: file.name });
        }
      } catch {
        await Promise.all(staged.map((file) => cache.delete(file.url)));
        throw Error(
          "The browser could not keep the selected files. Check its available storage and try again."
        );
      }
    }
    entries.forEach(({ path, terms: result }, i) => {
      terms.set(path, result);
      if (i >= paths.length) {
        attachments.set(path, staged[i - paths.length]);
        files.set(path, uploads[i - paths.length]);
      }
      if (!linked.includes(path)) linked.push(path);
    });
    if (dialog.open) dialog.close();
    render();
    chooser.focus();
  }

  for (const zone of page.querySelectorAll(".file-drop")) {
    const input = zone.querySelector("input");
    input.onchange = busy(async () => {
      const uploads = [...input.files];
      input.value = "";
      await inspect([], uploads);
    });
    zone.ondragover = (event) => {
      if (event.dataTransfer.types.includes("Files")) {
        event.preventDefault();
        zone.classList.add("over");
      }
    };
    zone.ondragleave = (event) => {
      if (!zone.contains(event.relatedTarget)) zone.classList.remove("over");
    };
    zone.ondrop = (event) => {
      event.preventDefault();
      zone.classList.remove("over");
      busy(() => inspect([], [...event.dataTransfer.files]))();
    };
  }

  function move(from, to) {
    if (from < 0 || to < 0 || from === to || from >= linked.length || to >= linked.length) return;
    linked.splice(to, 0, linked.splice(from, 1)[0]);
    render();
  }

  function termLabel(term) {
    return term.label || term.iri.split(/[#/:]/).filter(Boolean).pop() || term.iri;
  }

  function results(card, path, view) {
    const target = card.querySelector(".ontology-matches");
    const find = view.search.trim().toLowerCase();
    const items = terms.get(path)[view.kind];
    const matches = items.filter((t) => (t.label + " " + t.iri).toLowerCase().includes(find));
    const choices = node("div", "");
    choices.className = "discovery-choices";
    for (const term of view.all ? matches : matches.slice(0, 8)) {
      const item = button(termLabel(term), "ui-segment", () => {
        view.selected = term;
        results(card, path, view);
        target.querySelector("[aria-pressed=true]")?.focus({ preventScroll: true });
      });
      item.setAttribute("aria-pressed", String(term === view.selected));
      choices.append(item);
    }
    target.replaceChildren(choices);
    if (!matches.length) target.append(node("p", "No matching term in this ontology."));
    if (matches.length > 8 && !view.all)
      target.append(
        button("Show all " + matches.length + " matches", "ld-button", () => {
          view.all = true;
          results(card, path, view);
          target.querySelector(".discovery-choices").children[8]?.focus({ preventScroll: true });
        })
      );
    if (view.selected) {
      const term = view.selected,
        detail = node("div", ""),
        identity = node("div", "");
      identity.append(node("strong", termLabel(term)), node("small", term.iri));
      detail.className = "discovery-selection";
      const kind = view.kind === "classes" ? "class" : "property";
      const action = node("a", "Use this " + kind + " in Query Builder");
      action.className = "ld-button";
      const seed = new URLSearchParams({
        type: view.kind,
        iri: term.iri,
        label: termLabel(term),
        kind: term.kind
      });
      action.href = data.designer + "#term?" + seed;
      action.addEventListener("click", remember);
      detail.append(identity, action);
      target.append(detail);
    }
  }

  function cardFor(path, index) {
    const card = document.getElementById("ontology-card").content.firstElementChild.cloneNode(true);
    const name = path.split("/").pop(),
      heading = card.querySelector("h3");
    heading.textContent = name;
    heading.title = path;
    const row = card.querySelector(".source-row");
    row.draggable = linked.length > 1;
    row.querySelector(".ontology-grip").hidden = !row.draggable;
    row.ondragstart = (event) => event.dataTransfer.setData("application/x-ontology-path", path);
    row.ondragover = (event) => {
      if (event.dataTransfer.types.includes("application/x-ontology-path")) {
        event.preventDefault();
        row.classList.add("over");
      }
    };
    row.ondragleave = (event) => {
      if (!row.contains(event.relatedTarget)) row.classList.remove("over");
    };
    row.ondrop = (event) => {
      event.preventDefault();
      row.classList.remove("over");
      move(linked.indexOf(event.dataTransfer.getData("application/x-ontology-path")), index);
    };
    for (const control of row.querySelectorAll("[data-move]")) {
      const to = index + Number(control.dataset.move);
      control.hidden = to < 0 || to >= linked.length;
      control.onclick = () => {
        move(index, to);
        const next = list.children[to].querySelector(
          '[data-move="' + control.dataset.move + '"]:not([hidden])'
        );
        (next || list.children[to].querySelector("[data-move]:not([hidden])"))?.focus();
      };
    }
    row.querySelector("[data-unlink]").onclick = () => {
      linked.splice(index, 1);
      files.delete(path);
      views.delete(path);
      const upload = attachments.get(path);
      if (upload) {
        attachments.delete(path);
        uploadCache()
          .then((cache) => cache.delete(upload.url))
          .catch(() => {});
      }
      render();
      (list.children[Math.min(index, linked.length - 1)]?.querySelector("[data-unlink]") || chooser).focus();
    };
    const vocabulary = terms.get(path);
    if (vocabulary.error) {
      const body = card.querySelector(".ontology-terms");
      body.replaceChildren(body.querySelector("h4"), node("p", vocabulary.error));
      return card;
    }
    if (!views.has(path)) views.set(path, { kind: "classes", search: "", selected: null, all: false });
    const view = views.get(path);
    const group = card.querySelector(".term-options");
    group.setAttribute("aria-label", "Term type in " + name);
    for (const control of group.querySelectorAll("[data-kind]")) {
      const kind = control.dataset.kind;
      control.textContent =
        (kind === "classes" ? "Classes" : "Properties") + " (" + vocabulary[kind].length + ")";
      control.setAttribute("aria-pressed", String(view.kind === kind));
      control.onclick = () => {
        Object.assign(view, { kind, selected: null, all: false });
        for (const other of group.children) other.setAttribute("aria-pressed", String(other === control));
        results(card, path, view);
      };
    }
    const search = card.querySelector("input[type=search]");
    const label = card.querySelector(".fieldline label");
    search.id = "ontology-search-" + index;
    label.htmlFor = search.id;
    label.textContent = "Find a term in " + name;
    search.value = view.search;
    search.oninput = () => {
      Object.assign(view, { search: search.value, selected: null, all: false });
      results(card, path, view);
    };
    results(card, path, view);
    return card;
  }

  function render() {
    form.querySelector(".overview-count").textContent = "(" + linked.length + ")";
    const guidance = document.getElementById("ontology-guidance");
    guidance.textContent = !linked.length
      ? "The endpoint is enough to query this graph. You can also link an ontology."
      : linked.some((path) => terms.get(path).error)
        ? "Choose a copy of a missing file or unlink it."
        : "";
    guidance.hidden = !guidance.textContent;
    list.replaceChildren(...linked.map(cardFor));
    list.hidden = linked.length === 0;
    document.getElementById("ontology-drop").hidden = linked.length > 0;
    chooser.textContent = linked.length ? "Add another ontology…" : "Choose from this package…";
    form.elements.links.value = JSON.stringify(linked);
    form.elements.uploads.value = JSON.stringify([...files.keys()]);
    form.dispatchEvent(new Event("change"));
    finish.textContent = data.endpoint ? (dirty() ? "Save and finish" : "Done") : "Save ontologies";
    finish.hidden = !data.endpoint && !dirty();
    finish.classList.toggle("primary", dirty());
    document.getElementById("footnote").textContent = dirty()
      ? "Unsaved changes · config.yml"
      : "Ontology settings · " + data.label;
    picker();
    remember();
  }

  form.onsubmit = (event) => {
    event.preventDefault();
    busy(async () => {
      if ([...attachments.keys()].some((path) => !files.has(path)))
        throw Error("Unlink the unavailable upload and choose the file again.");
      if (dirty()) await request("save", linked, files.values());
      finished = true;
      drafts.remove(key);
      try {
        await forgetUploads();
      } finally {
        window.location.assign(data.endpoint ? "/graphs" : location.pathname);
      }
    })();
  };
  dialog.addEventListener("close", () => {
    dialog.querySelector("[role=alert]").hidden = true;
  });
  async function restore() {
    const draft = drafts.get(key);
    if (draft) {
      if (draft.changed) linked.splice(0, linked.length, ...draft.links);
      const stale = draft.changed && JSON.stringify(draft.baseLinks) !== initial;
      if (stale) {
        baseLinks = draft.baseLinks;
        writeRevision = draft.revision;
      }
      for (const [path, upload] of draft.files) {
        attachments.set(path, upload);
        const record = await (await uploadCache()).match(upload.url);
        if (record) files.set(path, new File([await record.blob()], upload.name));
        else terms.set(path, { error: "This upload is unavailable. Unlink it and choose the file again." });
      }
      for (const path of linked) {
        if (terms.has(path) && !files.has(path)) continue;
        try {
          const file = files.get(path);
          const { entries } = await request("inspect", file ? [] : [path], file ? [file] : []);
          terms.set(path, entries[0].terms);
        } catch (error) {
          terms.set(path, { error: error.message });
        }
      }
      for (const [path, view] of draft.views) {
        view.selected = terms.get(path)?.[view.kind]?.find((term) => term.iri === view.selected) || null;
        views.set(path, view);
      }
      if (stale) conflict();
    }
    render();
    window.addEventListener("pagehide", remember);
  }
  busy(restore)();
})();
