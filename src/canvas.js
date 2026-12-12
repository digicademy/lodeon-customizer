(() => {
  const byId = (id) => document.getElementById(id);
  const state = JSON.parse(byId("graph-canvas").dataset.state);
  function status(message, error = false) {
    const box = byId("author-status");
    box.hidden = !message;
    box.className = error ? "feedback error" : "feedback success";
    box.textContent = message;
  }
  async function request(action, data = {}) {
    const response = await fetch(location.pathname, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, revision: state.revision, ...data })
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.message || "The package could not be read.");
    if (result.revision) state.revision = result.revision;
    return result;
  }
  function busy(fn) {
    return async (event) => {
      event?.preventDefault();
      const section = byId("graph-canvas");
      if (section.inert) return;
      section.inert = true;
      try {
        await fn();
      } catch (error) {
        status(error.message, error.name !== "AbortError");
      } finally {
        section.inert = false;
      }
    };
  }
  const node = (tag, text) => Object.assign(document.createElement(tag), { textContent: text });
  function link(label, href, className = "kg-link") {
    const a = node("a", label);
    a.href = href;
    a.className = className;
    return a;
  }
  function preview(title, text) {
    byId("preview-title").textContent = title;
    byId("preview-content").textContent = text;
    byId("graph-preview").showModal();
  }
  function navigate(view) {
    location.hash = view;
  }
  const api = { byId, state, request, busy, status, navigate, preview };
  const questions = questionEditor(api),
    connections = connectionEditor(api);
  const detail = "/graphs/details/" + encodeURIComponent(state.key);
  let working = {},
    lastHash = "",
    editingQuestion = "",
    ontology = { classes: [], properties: [] };
  const resourcePath = "/graphs/resources/" + encodeURIComponent(state.key);
  const resourceDrafts = new Map();
  let resourceRequest = 0,
    resourceDirty = false;
  const resourceKey = (r) => r.kind + "/" + r.id;
  function resourceHash(query) {
    return "resource/" + encodeURIComponent(query);
  }
  document.querySelector(".kg-shell").addEventListener("click", (e) => {
    const a = e.target.closest("a");
    if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (a.closest("#resource-area") && a.getAttribute("href")?.startsWith("?")) {
      e.preventDefault();
      navigate(resourceHash(a.getAttribute("href").slice(1)));
      return;
    }
    if (a.pathname === resourcePath) {
      e.preventDefault();
      navigate(resourceHash(a.search.slice(1)));
    }
  });
  async function openResource(query) {
    const n = ++resourceRequest,
      target = byId("resource-area");
    const address = new URL(resourcePath, location.origin);
    address.search = query;
    const args = address.searchParams;
    const draft = resourceDrafts.get(args.get("kind") + "/" + (args.get("draft") || args.get("id")));
    target.replaceChildren();
    const response = await fetch(address);
    if (n !== resourceRequest || !location.hash.startsWith("#resource")) return;
    const html = new DOMParser().parseFromString(await response.text(), "text/html");
    if (n !== resourceRequest || !location.hash.startsWith("#resource")) return;
    const screen = html.getElementById("resource-screen");
    if (!screen) throw Error("Open this resource from the graph navigation.");
    target.replaceChildren(document.importNode(screen, true));
    const content = target.firstElementChild;
    content.addEventListener("input", () => {
      resourceDirty = true;
    });
    bindGraphResource(content, {
      preview,
      draft,
      stage: async (value) => {
        try {
          if (draft) value.revision = draft.revision;
          const result = await request("resource-review", { resource: value });
          const nextQuery = new URLSearchParams(query);
          nextQuery.set("draft", value.id);
          value.query = nextQuery.toString();
          value.files = result.files;
          resourceDrafts.set(resourceKey(value), value);
          resourceDirty = false;
          navigate("review");
        } catch (error) {
          status(error.message, true);
        }
      }
    });
  }
  const section = (name) => document.querySelector('[data-view="' + name + '"]');
  const profile = state.profile;
  function setWorking(q) {
    working = q
      ? {
          wording: q.wording,
          label: q.metadata?.suggestion?.label,
          title: q.title,
          reference: q.reference,
          origin: q.metadata
            ? questions.drafts.has(q.metadata.id)
              ? "Local draft"
              : "From this package"
            : "Entered by you"
        }
      : {};
    byId("working-question").value = working.wording || "";
    connections.focusQuestion(working);
  }
  function questionList(target, filter, choose) {
    const all = questions.entries();
    const fragment = document.createDocumentFragment();
    for (const q of all) {
      if (!(q.wording + " " + q.title).toLowerCase().includes(filter.toLowerCase())) continue;
      const a = link(q.wording, "#question/" + encodeURIComponent(q.metadata.id), "");
      if (choose)
        a.onclick = (e) => {
          e.preventDefault();
          setWorking(q);
          byId("working-question").focus();
        };
      fragment.append(a);
    }
    target.replaceChildren(
      fragment.childNodes.length
        ? fragment
        : node("p", all.length ? "No matching questions." : "No saved questions yet.")
    );
  }
  let directPaths = false;
  function listPaths() {
    const filter = byId("path-filter").value.toLowerCase(),
      box = byId("path-list");
    box.replaceChildren();
    for (const p of connections.entries()) {
      const title = connections.ids(p.source).join(" / ") + " → " + connections.connectionName(p);
      if (title.toLowerCase().includes(filter))
        box.append(link(title, (directPaths ? "#edit/" : "#connection/") + encodeURIComponent(p.id), ""));
    }
    if (!box.childElementCount)
      box.append(node("p", filter ? "No matching connections." : "No saved connections yet."));
  }
  function browse() {
    const filter = byId("browse-search").value.toLowerCase(),
      list = byId("browse-list");
    const rows = document.createDocumentFragment();
    const items = new Map();
    for (const [kind, entries] of [
      ["class", profile.classes],
      ["path", connections.entries()],
      ["term", ontology.classes],
      ["relationship", ontology.properties]
    ]) {
      for (const item of entries) {
        const name = item.label || item.id || item.iri;
        const identity = item.iri || kind + "/" + item.id;
        if (items.has(identity)) continue;
        items.set(identity, true);
        if (!(name + " " + (item.iri || "") + " " + (item.description || "")).toLowerCase().includes(filter))
          continue;
        const row = node("tr", ""),
          action = node("td", "");
        const href =
          kind === "path"
            ? "#edit/" + encodeURIComponent(item.id)
            : detail + "#" + kind + "/" + encodeURIComponent(item.id || item.iri);
        action.append(link(kind === "class" || kind === "path" ? "Edit →" : "Open →", href));
        row.append(
          node("td", name),
          node("td", item.description || item.iri || connections.ids(item.source).join(" / ")),
          action
        );
        rows.append(row);
      }
    }
    list.replaceChildren(rows);
  }
  async function loadVocabulary() {
    ontology = await connections.loadVocabulary();
    byId("ontology-title").textContent = ontology.titles?.join(" · ") || "Graph ontology";
    byId("ontology-count").textContent = state.hasOntologies
      ? ontology.classes.length + " named classes · " + ontology.properties.length + " relationships"
      : "Add terms directly or register an ontology.";
    browse();
  }
  function showReview() {
    const box = byId("question-review");
    box.replaceChildren();
    const files = new Set();
    function change(target, title, description, caption, href) {
      const row = node("article", "");
      row.className = "kg-behavior-row";
      row.append(node("h2", title), node("p", description), link(caption, href));
      target.append(row);
    }
    for (const [id, q] of questions.drafts) {
      files.add(state.portfolio.target);
      if (state.portfolio.target !== state.registeredFiles.competencyQuestionsFile) files.add("config.yml");
      const uses = [];
      if (q.metadata.suggestion.enabled) uses.push("offered to readers");
      if (q.metadata.benchmark.enabled) uses.push("used as a benchmark");
      change(
        box,
        "Question and evaluation",
        q.wording +
          " " +
          (uses.length ? "This question is " + uses.join(" and ") + ". " : "") +
          (q.reference ? "The reference query stays with the evaluation." : ""),
        "Review question →",
        "#question/" + encodeURIComponent(id)
      );
    }
    const resources = byId("resource-review");
    resources.replaceChildren();
    for (const draft of resourceDrafts.values()) {
      for (const path of draft.files) files.add(path);
      change(
        resources,
        draft.label,
        draft.workflow
          ? "Adds this instruction to " +
              draft.stepLabel +
              " at position " +
              (draft.workflow.position + 1) +
              "."
          : "Updates the wording available to this graph.",
        "Review wording →",
        "#" + resourceHash(draft.query)
      );
    }
    byId("behavior-files").hidden = !files.size;
    byId("behavior-files")
      .querySelector("ul")
      .replaceChildren(...[...files].map((path) => node("li", path)));
    byId("review-heading").textContent =
      questions.drafts.size === 1
        ? [...questions.drafts.values()][0].title
        : "What will be saved in your package?";
    const empty = !box.childElementCount && !connections.staged() && !resourceDrafts.size;
    byId("empty-review").hidden = !empty;
    byId("save-draft").disabled = empty;
  }
  function show() {
    if (resourceDirty && lastHash !== location.hash.slice(1)) {
      if (!window.confirm("Discard the edits you have not added to your draft?")) {
        history.replaceState(null, "", "#" + lastHash);
        return;
      }
      resourceDirty = false;
    }
    let [view, rawId, termQuery] = location.hash.slice(1).split("/");
    let id = rawId ? decodeURIComponent(rawId) : "";
    if (!view)
      view = state.hasSource || state.hasOntologies || questions.entries().length ? "overview" : "start";
    directPaths = view === "paths";
    if (directPaths) view = "connections";
    if (!section(view)) view = "overview";
    if (view === "question") {
      if (id && !questions.entries().some((q) => q.metadata.id === id)) view = "questions";
      else if (editingQuestion !== view + "/" + id && !questions.select(id)) {
        history.replaceState(null, "", "#" + lastHash);
        return;
      } else {
        editingQuestion = view + "/" + id;
        setWorking(questions.current());
      }
    }
    if (view === "connection" || view === "edit") {
      if (id === "new") id = "";
      else id = id || connections.selected();
      if (id === "@suggestion" && !suggestion) view = "start";
      else if (id && id !== "@suggestion" && !connections.entries().some((p) => p.id === id))
        view = "connections";
      else if (view === "connection" && !id) view = "connections";
      else if (!(view === "edit" && id === "@suggestion") && !connections.select(id)) {
        history.replaceState(null, "", "#" + lastHash);
        return;
      }
    }
    if (
      lastHash.split("/")[0] === "question" &&
      ["connections", "resource", "model", "review"].includes(view)
    ) {
      const value = byId("wording").value.trim();
      if (value)
        setWorking(questions.current()?.wording === value ? questions.current() : { wording: value });
    }
    if (view === "review" && lastHash && lastHash !== "review") {
      const back = byId("back-to-editing");
      back.href = "#" + lastHash;
      back.textContent = lastHash === "model" ? "Revise guidance" : "Back to editing";
    }
    lastHash = location.hash.slice(1) || view;
    if (view === "review") {
      const guided = ["start", "model", "edit"].includes(byId("back-to-editing").hash.slice(1).split("/")[0]);
      section("review").querySelector(".kg-kicker").hidden = guided;
      byId("review-folder").textContent = guided
        ? "4 of 4"
        : "Folder · " + state.sourceFile.split("/").slice(0, -1).join("/");
    }
    for (const panel of document.querySelectorAll("[data-view]")) panel.hidden = panel.dataset.view !== view;
    status("");
    if (view === "resource") openResource(id).catch((e) => status(e.message, true));
    if (view === "overview") {
      browse();
      loadVocabulary();
    }
    if (view === "connections") {
      listPaths();
      byId("choose-context").textContent =
        working.wording || "Open a connection to see how the records connect.";
    }
    if (view === "connection" || view === "edit") loadVocabulary();
    if (view === "edit" && rawId === "new" && termQuery) {
      const seed = new URLSearchParams(termQuery);
      if (["classes", "properties"].includes(seed.get("type")) && seed.get("iri")) {
        connections.startWithTerm(seed.get("type"), {
          iri: seed.get("iri"),
          label: seed.get("label"),
          kind: seed.get("kind")
        });
        history.replaceState(null, "", "#edit/new");
        lastHash = "edit/new";
      }
    }
    if (view === "question" && !id && termQuery) {
      byId("wording").value = new URLSearchParams(termQuery).get("wording") || "";
      byId("wording").dispatchEvent(new Event("input", { bubbles: true }));
      history.replaceState(null, "", "#question");
      lastHash = "question";
    }
    if (view === "start") {
      clearSuggestion();
      questionList(byId("start-questions"), "", true);
      byId("start-connection").textContent = connections.entries().length
        ? "Choose a connection"
        : "Add a connection";
      const offer = connections.entries().length || state.hasOntologies;
      byId("suggest-with-model").hidden = byId("suggest-path").hidden = !offer;
    }
    if (view === "questions") questionList(byId("question-list"), byId("question-filter").value, false);
    if (view === "review") showReview();
    if (view === "model") {
      if (working.wording && working.wording !== byId("test-wording").dataset.working) {
        byId("test-wording").value = working.wording;
        byId("test-wording").dataset.working = working.wording;
        byId("model-reference").value = working.reference || "";
      }
      if (!byId("model-vocabulary").value) byId("model-vocabulary").value = connections.rdf();
    }
    window.scrollTo(0, 0);
  }
  byId("ontology-name").textContent = state.ontologies.join(", ") || "No ontology registered";
  byId("profile-source").textContent = state.hasSource ? state.sourceFile : "No editable vocabulary yet";
  byId("profile-count").textContent =
    profile.classes.length +
    " classes · " +
    profile.properties.length +
    " properties and paths · " +
    (profile.datasources || []).length +
    " search sources";
  byId("browse-search").oninput = browse;
  byId("browse-ontology").onclick = () => {
    location.href = detail + "#ontology";
  };
  byId("question-filter").oninput = () =>
    questionList(byId("question-list"), byId("question-filter").value, false);
  byId("path-filter").oninput = listPaths;
  byId("start-connection").onclick = () => {
    const value = byId("working-question").value.trim();
    if (value !== working.wording) setWorking({ wording: value });
    navigate(connections.entries().length ? "connections" : "edit/new");
  };
  byId("new-connection").onclick = () => navigate("edit/new");
  for (const btn of document.querySelectorAll("[data-new-question]"))
    btn.onclick = () => {
      if (location.hash === "#question") {
        if (questions.select("")) byId("wording").focus();
      } else navigate("question");
    };
  byId("start-questions").className = "kg-list kg-scroll-list";
  byId("save-draft").onclick = busy(async () => {
    for (const [key, draft] of resourceDrafts) {
      const previous = draft.revision;
      const result = await request("resource-save", {
        resource: draft,
        portfolioRevision: state.portfolio?.revision
      });
      resourceDrafts.delete(key);
      if (result.portfolioRevision && state.portfolio) state.portfolio.revision = result.portfolioRevision;
      for (const remaining of resourceDrafts.values())
        if (remaining.revision === previous) remaining.revision = result.resourceRevision;
      showReview();
    }
    if (connections.staged()) await connections.save();
    try {
      await questions.save();
    } finally {
      showReview();
    }
    editingQuestion = "";
    status("Saved to your local package.");
  });
  byId("review-folder").textContent = "Folder · " + state.sourceFile.split("/").slice(0, -1).join("/");
  for (const [name, paths] of Object.entries(state.registeredFiles)) {
    for (const path of [].concat(paths || [])) {
      const row = node("div", "");
      row.append(node("strong", name), node("code", path));
      byId("registered-files").append(row);
    }
  }
  byId("visual-files").textContent =
    state.registeredFiles.visualQueryBuilder || "No visual query builder file registered.";
  const author = createGraphAuthoring({
    state: state.authoring,
    post: graphAuthoringPost(state.key, () => state.revision),
    onSelection: () => {
      clearSuggestion();
      resetComparison();
      updateAuthorControls();
    }
  });
  function updateAuthorControls() {
    const selected = author.selected();
    byId("suggest-path").textContent = selected ? "Suggest a connection" : "Choose a model";
    byId("run-model").textContent = selected ? "Compare drafts" : "Choose a model";
    byId("model-note").textContent =
      "Compare drafts makes two calls. You can review both inputs before sending. The reference query and test records stay on this computer.";
  }
  updateAuthorControls();
  let suggestion;
  byId("suggest-ontology").checked = state.hasOntologies && !connections.entries().length;
  function inputs() {
    const paths = connections.entries().map((p) => ({
      id: p.id,
      label: connections.connectionName(p),
      source: p.source,
      path: p.path,
      target: p.target,
      kind: p.kind,
      datatype: p.datatype
    }));
    if (byId("suggest-ontology").checked) {
      for (const p of ontology.properties.filter((t) => t.domain)) {
        paths.push({
          id: "ontology/" + p.iri,
          label: p.label || p.iri,
          source: p.domain,
          path: p.iri,
          kind: p.kind,
          ...(p.kind === "literal" ? { datatype: p.range } : { target: p.range })
        });
      }
    }
    return paths;
  }
  function clearSuggestion() {
    suggestion = null;
    delete working.suggestion;
    connections.focusQuestion(working);
    byId("suggested-route").hidden = byId("edit-suggestion").hidden = byId("accept-suggestion").hidden = true;
    byId("start-options").hidden = byId("start-connection").hidden = false;
    byId("suggestion-result").textContent = "";
  }
  byId("suggest-ontology").onchange = clearSuggestion;
  byId("working-question").addEventListener("input", clearSuggestion);
  byId("suggest-path").onclick = busy(async () => {
    if (!author.selected()) {
      author.choose();
      return;
    }
    const question = byId("working-question").value.trim();
    if (!question) throw Error("Enter the working question.");
    if (byId("suggest-ontology").checked) await loadVocabulary();
    const paths = inputs();
    if (!paths.length) throw Error("Add a term and a relationship before requesting a suggested path.");
    const result = await author.request("suggest-path", {
      question,
      vocabulary: JSON.stringify(paths, null, 2)
    });
    if (state.hasOntologies) await loadVocabulary();
    if (working.wording !== question) setWorking({ wording: question });
    const entries = inputs(),
      diagram = connections.suggested(result, entries);
    working.suggestion = {
      id: connections.selected(),
      explanation: result.explanation,
      model: result.model.label + " · " + author.sourceLabel(result.model)
    };
    connections.focusQuestion(working);
    suggestion = result;
    byId("suggested-diagram").replaceChildren(diagram);
    byId("suggestion-result").textContent = result.explanation;
    byId("suggestion-evidence").textContent = result.steps
      .map((id) => entries.find((p) => p.id === id).label)
      .join(" → ");
    byId("suggested-route").hidden =
      byId("edit-suggestion").hidden =
      byId("accept-suggestion").hidden =
        false;
    byId("start-options").hidden = byId("start-connection").hidden = true;
  });
  byId("edit-suggestion").onclick = () => navigate("edit/@suggestion");
  byId("accept-suggestion").onclick = busy(() => connections.review());
  byId("inspect-suggestion").onclick = () =>
    preview(
      "Source evidence",
      suggestion.steps
        .map((id) =>
          JSON.stringify(
            inputs().find((p) => p.id === id),
            null,
            2
          )
        )
        .join("\n\n")
    );
  byId("run-model").onclick = busy(async () => {
    if (!author.selected()) {
      author.choose();
      return;
    }
    const question = byId("test-wording").value.trim(),
      guidance = byId("model-guidance").value.trim(),
      vocabulary = byId("model-vocabulary").value;
    if (!question || !guidance) throw Error("Enter the test question and the revised guidance.");
    const records = byId("model-records").value.trim(),
      reference = byId("model-reference").value.trim();
    if (records && !reference) throw Error("Add a reference SELECT to check the supplied test records.");
    const result = await author.request("model-check", {
      question,
      guidance,
      vocabulary,
      records,
      reference
    });
    byId("comparison-model").textContent =
      "Drafts from " +
      result.model.label +
      " · " +
      author.sourceLabel(result.model) +
      " · " +
      result.model.provider;
    byId("comparison-model").hidden = false;
    byId("baseline-draft").textContent = result.baseline;
    byId("guided-draft").textContent = result.guided;
    for (const key of ["baseline", "guided"]) {
      const summary = byId(key + "-result"),
        outcome = result.evaluation?.[key];
      summary.replaceChildren();
      if (!outcome)
        summary.append(
          node("p", "Draft returned. Add constructed records and a reference to compare results.")
        );
      else if (outcome.problem) summary.append(node("p", outcome.problem));
      else {
        summary.append(node("strong", outcome.matched + " of " + outcome.expected + " expected rows"));
        for (const [title, rows] of [
          ["Missing", outcome.missing],
          ["Unexpected", outcome.extra]
        ]) {
          if (!rows.length) continue;
          const details = node("details", "");
          details.append(node("summary", title + " rows"));
          for (const row of rows)
            details.append(
              node(
                "p",
                Object.entries(row.values)
                  .map(([v, t]) => v + " = " + t)
                  .join(" · ") + (row.count > 1 ? " × " + row.count : "")
              )
            );
          summary.append(details);
        }
      }
      summary.parentElement.dataset.outcome = !outcome
        ? "draft"
        : !outcome.problem && !outcome.missing.length && !outcome.extra.length
          ? "match"
          : "partial";
    }
    const outcome = result.evaluation?.guided;
    byId("review-model-check").textContent = outcome
      ? outcome.problem ||
        "Model check · " +
          outcome.matched +
          " of " +
          outcome.expected +
          " expected rows. " +
          (outcome.missing.length || outcome.extra.length
            ? "Review the differences before accepting the guidance."
            : "The results match the reference.")
      : "";
    byId("model-queries").hidden = false;
    byId("run-model").textContent = "Run again";
    byId("model-results").hidden = false;
  });
  function resetComparison() {
    byId("comparison-model").hidden = true;
    byId("model-results").hidden = true;
    byId("model-queries").hidden = true;
    byId("review-model-check").textContent = "";
    updateAuthorControls();
  }
  for (const id of [
    "test-wording",
    "model-vocabulary",
    "model-records",
    "model-reference",
    "model-guidance"
  ]) {
    byId(id).addEventListener("input", resetComparison);
  }
  window.addEventListener("hashchange", () => {
    author.cancel();
    show();
  });
  window.addEventListener("beforeunload", (e) => {
    if (resourceDirty || resourceDrafts.size || questions.dirty() || connections.dirty()) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  show();
})();
