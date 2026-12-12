// Configure the graph's native index and test it using the selected connection.
(() => {
  const root = document.getElementById("search-workbench");
  const content = root.querySelector("[data-search-settings]");
  const dialog = root.querySelector("#search-dialog");
  const save = root.querySelector("#search-save");
  const { escape, icon, button, choice, choices, section, line, field } = graphSettingsUi;
  const state = JSON.parse(root.dataset.state);
  const post = graphAuthoringPost(state.key, () => state.revision, "search");
  const key = "search/" + state.key;
  const tools = { search_entities: "Records", search_literals: "Text values" };
  const tabs = ["Find matches", "Use the results", "Match identifiers"];
  let ft = structuredClone(state.fullText),
    tab = tabs[0],
    editing = null,
    probe = null,
    saving = false;

  function note(text, error = false) {
    const target = document.getElementById("footnote");
    target.textContent = text;
    target.classList.toggle("error", error);
  }
  function dirty() {
    return JSON.stringify(ft) !== JSON.stringify(state.fullText);
  }
  function mark() {
    save.elements.changes.value = dirty() ? "changed" : "";
    save.elements.changes.dispatchEvent(new Event("change", { bubbles: true }));
    note(dirty() ? "Unsaved search settings · config.yml" : "config.yml");
    if (dirty()) window.workspaceDrafts.set(key, { revision: state.revision, fullText: ft, tab });
    else window.workspaceDrafts.remove(key);
  }
  function conflict() {
    window.workspaceDrafts.conflict(() => {
      window.workspaceDrafts.remove(key);
      location.reload();
    });
  }
  function enable() {
    ft ??= {};
    ft.enabled = true;
    ft.provider ??= "qlever";
    if (!ft.enabledTools?.length) ft.enabledTools = Object.keys(tools);
    ft.defaultLimit ??= 10;
    ft.minScore ??= null;
    ft.language ??= null;
    ft.queryGuidance = {
      defaultNextStep: "use_candidate_iris",
      literalNextStep: "use_literal_evidence",
      allowInlineFullTextInSparql: false,
      ...ft.queryGuidance
    };
    ft.entityReidentification = { enabled: false, patterns: {}, ...ft.entityReidentification };
    if (ft.provider === "virtuoso") ft.entityReidentification.enabled = false;
  }
  function testPanel() {
    if (!state.endpoint || !["GET", "POST"].includes(state.method))
      return section(
        "Test the endpoint index",
        "<p>Set the endpoint and request method in Connection to run a test.</p>"
      );
    const selected = Object.keys(tools).filter((tool) => ft.enabledTools?.includes(tool));
    if (!selected.length || !["qlever", "virtuoso"].includes(ft.provider))
      return section(
        "Test the endpoint index",
        "<p>Choose an index provider and at least one search tool to run a test.</p>"
      );
    const options =
      selected.length === 1
        ? "<p>Search in <strong>" +
          tools[selected[0]] +
          '</strong></p><input type="hidden" name="lookup" value="' +
          selected[0] +
          '">'
        : '<fieldset class="method-row"><legend>Look for</legend>' +
          selected
            .map(
              (tool, index) =>
                '<label><input type="radio" name="lookup" value="' +
                tool +
                '"' +
                (index === 0 ? " checked" : "") +
                "> " +
                tools[tool] +
                "</label>"
            )
            .join("") +
          "</fieldset>";
    return section(
      "Test the endpoint index",
      "<form data-search-probe>" +
        options +
        '<label class="fieldline" for="test-search-text"><span class="fl">Word or name</span><input id="test-search-text" name="term" type="search" required></label>' +
        '<div class="qb-preview-actions"><button type="submit" class="ld-button kg-primary">' +
        icon("play") +
        "Test search</button><span data-qb-query-endpoint>Up to 5 rows · " +
        escape(state.method) +
        " · " +
        escape(state.endpoint) +
        "</span></div>" +
        '<div class="qb-preview-query" hidden><p data-qb-query-status role="status"></p><div data-qb-query-results></div></div></form>',
      "Sends a read-only query to this endpoint and shows up to 5 rows. This tests its text index. Assistant guidance and identifier matching apply during an Assistant search."
    );
  }
  function editButton(label, action, value = "") {
    return button(label, action, value, "ld-button", "pencil");
  }
  function findMatches() {
    return (
      section(
        "Which searches use the index?",
        '<div class="method-row"><b>Endpoint software</b>' +
          choices(
            "Text index",
            ["qlever", "virtuoso"]
              .map((provider, index) =>
                choice(["QLever", "Virtuoso"][index], "provider", provider, ft.provider === provider)
              )
              .join("")
          ) +
          "</div>" +
          choices(
            "Use the index for",
            Object.entries(tools)
              .map(([id, label]) =>
                choice(label, "tool", id, ft.enabledTools?.includes(id), "chip ui-filter")
              )
              .join("")
          ) +
          '<p class="small snug">Choose one or both. An unchecked search uses ordinary SPARQL.</p>',
        "Record searches return possible graph resources. Text searches return matching values, such as a title or description, along with the resource they belong to."
      ) +
      testPanel() +
      section(
        "Package search values",
        line(
          "Stored in config.yml",
          "Default limit " +
            (ft.defaultLimit ?? "unset") +
            " · language " +
            (ft.language ?? "unset") +
            " · minimum score " +
            (ft.minScore ?? "unset"),
          editButton("Edit values", "limits")
        ) +
          '<p class="small snug">The current Assistant uses the limit in its tool call, or 25 if omitted. The search adapters do not yet apply the package limit, language or minimum score.</p>'
      )
    );
  }
  function useResults() {
    const guidance = ft.queryGuidance || {};
    return section(
      "After a match",
      line(
        "A record matches",
        guidance.defaultNextStep === "use_candidate_iris"
          ? "Follow the matching record identifiers in the graph."
          : guidance.defaultNextStep || "Use the default guidance",
        editButton("Edit next step", "guidance", "defaultNextStep")
      ) +
        line(
          "A text passage matches",
          guidance.literalNextStep === "use_literal_evidence"
            ? "Use the matching text as evidence."
            : guidance.literalNextStep || "Use the default guidance",
          editButton("Edit next step", "guidance", "literalNextStep")
        ) +
        '<div class="method-row"><b>Provider search syntax in later SPARQL queries</b>' +
        choices(
          "Inline search syntax",
          choice("Allow", "inline", "yes", guidance.allowInlineFullTextInSparql === true) +
            choice("Avoid", "inline", "no", guidance.allowInlineFullTextInSparql === false)
        ) +
        '</div><p class="small snug">These hints accompany the search results. The Assistant uses them when choosing its next action.</p>',
      "A record hit can lead to a query about its IRI. A text hit also identifies the value that matched. These settings describe what the model should do next."
    );
  }
  function matchIdentifiers() {
    const match = ft.entityReidentification || {};
    return section(
      "Find a graph record from an identifier",
      '<div class="example-route"><b>Search hit</b><span>→ Stable identifier →</span><b>Graph record</b></div>' +
        choices(
          "Match identifiers",
          choice("On", "match", "yes", match.enabled) + choice("Off", "match", "no", !match.enabled)
        ) +
        (ft.enabledTools?.includes("search_entities")
          ? ""
          : '<p class="small snug">To use these patterns, select Records under Find matches.</p>') +
        (match.enabled
          ? Object.entries(match.patterns || {})
              .map(([id, p]) => line(p.label, p.sparqlPattern, editButton("Edit rule", "pattern", id)))
              .join("") +
            '<div class="setting-actions">' +
            button("Add a matching rule", "pattern", "", "ld-button", "plus") +
            "</div>"
          : ""),
      "Use this when a text-index hit carries an identifier rather than the graph record you need. Each rule describes how to find that record by its identifier."
    );
  }
  function draw() {
    probe?.abort();
    const availableTabs = ft?.provider === "qlever" ? tabs : tabs.slice(0, 2);
    if (!availableTabs.includes(tab)) tab = tabs[0];
    const availability = state.schema
      ? ""
      : '<p class="snug">To offer these search tools to the Assistant, register an Assistant schema for this graph in <a class="kg-link" href="/graphs/query-builder/' +
        encodeURIComponent(state.key) +
        '">Query Builder</a>.</p>';
    content.innerHTML =
      section(
        "Use the endpoint’s text index",
        choices(
          "Full-text search",
          choice("Off", "enabled", "off", !ft?.enabled) + choice("On", "enabled", "on", ft?.enabled)
        ) +
          '<p class="small snug">' +
          (ft?.enabled
            ? "Choose the index installed at this graph’s endpoint."
            : "With the index off, the Assistant uses ordinary SPARQL. Turn it on if the endpoint already has a QLever or Virtuoso text index.") +
          "</p>" +
          availability,
        "This switch changes how LODEON searches the graph. The endpoint and request method come from Connection."
      ) +
      (ft?.enabled
        ? choices(
            "Settings to edit",
            availableTabs.map((item) => choice(item, "tab", item, item === tab)).join("")
          ) + (tab === tabs[0] ? findMatches() : tab === tabs[1] ? useResults() : matchIdentifiers())
        : "");
  }

  function showDialog(action, id) {
    let title, description, fields;
    if (action === "limits") {
      title = "Result settings";
      description =
        "These values are saved in the package. The current search tools use the limit from the tool call and do not apply the saved language or score.";
      fields =
        field(
          "defaultLimit",
          "Default hit limit",
          ft.defaultLimit,
          "A positive whole number to record as the package default.",
          "number"
        ) +
        field(
          "language",
          "Language tag",
          ft.language,
          "Leave empty for no language preference. Examples include en, de and fr-CA."
        ) +
        field(
          "minScore",
          "Minimum score",
          ft.minScore,
          "Optional numeric threshold. Leave empty for no threshold.",
          "number"
        );
    } else if (action === "guidance") {
      title = id === "literalNextStep" ? "After a text match" : "After a record match";
      description =
        "The search tool returns this hint with its results. The Assistant uses it when planning its next step.";
      fields = field(
        "value",
        "Recommendation",
        ft.queryGuidance?.[id],
        "You can keep the existing identifier or write a short instruction for the Assistant."
      );
    } else {
      const pattern = ft.entityReidentification?.patterns?.[id] || {};
      title = pattern.label || "New identifier match";
      description = "Describe the one graph pattern that connects a search identifier to a graph record.";
      fields =
        field("label", "Rule name", pattern.label, "Choose a meaningful label.") +
        field(
          "patternId",
          "Pattern ID",
          id,
          "The stable name used in the package and tool result. For a new pattern, leave blank to use its name."
        ) +
        field(
          "sparqlPattern",
          "Connection pattern",
          pattern.sparqlPattern,
          "SPARQL pattern binding the identifier and the graph record.",
          "area"
        ) +
        '<div class="editor-grid">' +
        field(
          "anchorVariable",
          "Identifier variable",
          pattern.anchorVariable ?? "identifier",
          "Variable used for the IRI from the text index."
        ) +
        field(
          "nodeVariable",
          "Graph record variable",
          pattern.nodeVariable ?? "candidate",
          "Variable used for the graph record in the pattern."
        ) +
        "</div>";
    }
    editing = { action, id };
    dialog.querySelector(".heading h2").textContent = title;
    dialog.querySelector("[data-search-dialog-content]").innerHTML =
      '<p class="small block">' +
      escape(description) +
      "</p>" +
      fields +
      '<p data-settings-error role="alert" hidden></p>';
    dialog.querySelector(".dialog-footer").innerHTML =
      (action === "pattern" && id
        ? button("Remove rule", "remove", "", "ld-button ui-danger", "trash-2")
        : "") +
      '<button class="ld-button" type="button" data-dialog-close>Cancel</button>' +
      button("Apply to draft", "apply", "", "ld-button primary");
    if (action === "limits") {
      const limit = dialog.querySelector("#gs-field-defaultLimit");
      limit.required = true;
      limit.min = "1";
      limit.step = "1";
      dialog.querySelector("#gs-field-minScore").step = "any";
    }
    dialog.showModal();
  }
  function apply() {
    const inputs = Array.from(dialog.querySelectorAll("[data-setting-field]"));
    if (!inputs.every((input) => input.reportValidity())) return;
    const values = Object.fromEntries(
      inputs.map((input) => [input.dataset.settingField, input.value.trim()])
    );
    const { action, id } = editing;
    if (action === "limits") {
      const limit = Number(values.defaultLimit),
        score = values.minScore ? Number(values.minScore) : null;
      if (!Number.isSafeInteger(limit) || limit < 1)
        throw Error("Enter a positive whole number for the default hit limit.");
      if (score !== null && !Number.isFinite(score)) throw Error("Enter a numeric minimum score.");
      Object.assign(ft, { defaultLimit: limit, minScore: score, language: values.language || null });
    } else if (action === "guidance") {
      if (!values.value) throw Error("Enter a recommendation.");
      (ft.queryGuidance ??= {})[id] = values.value;
    } else {
      const { label, sparqlPattern, anchorVariable, nodeVariable } = values;
      if (!label || !sparqlPattern) throw Error("Supply a name and a SPARQL connection pattern.");
      if (![anchorVariable, nodeVariable].every((name) => /^\??[\p{L}\p{N}_]+$/u.test(name)))
        throw Error("Enter both SPARQL variable names, for example identifier and candidate.");
      const patternId =
        values.patternId ||
        id ||
        label
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, "-")
          .replace(/^-|-$/g, "");
      if (!/^[a-zA-Z][a-zA-Z0-9_-]*$/.test(patternId))
        throw Error(
          "Choose a pattern ID beginning with a letter and containing only letters, numbers, underscores or hyphens."
        );
      const patterns = (ft.entityReidentification.patterns ??= {});
      if (id !== patternId && Object.hasOwn(patterns, patternId))
        throw Error("That pattern ID is already in use.");
      if (id && id !== patternId) delete patterns[id];
      patterns[patternId] = { type: "iri-anchor", label, anchorVariable, nodeVariable, sparqlPattern };
    }
    dialog.close();
    draw();
    mark();
  }
  root.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-setting-action]");
    if (!btn || saving) return;
    const action = btn.dataset.settingAction,
      value = btn.dataset.settingValue;
    try {
      if (action === "tab") {
        tab = value;
        draw();
        return;
      }
      if (["limits", "guidance", "pattern"].includes(action)) return showDialog(action, value);
      if (action === "apply") return apply();
      if (action === "remove") {
        delete ft.entityReidentification.patterns[editing.id];
        dialog.close();
      } else if (action === "enabled") {
        if (value === "on") enable();
        else (ft ??= {}).enabled = false;
      } else if (action === "provider") {
        ft.provider = value;
        if (value === "virtuoso") (ft.entityReidentification ??= { patterns: {} }).enabled = false;
      } else if (action === "tool") {
        const selected = ft.enabledTools || [];
        if (selected.length === 1 && selected[0] === value)
          return note("Keep at least one search tool selected, or switch full-text search off.", true);
        ft.enabledTools = selected.includes(value)
          ? selected.filter((id) => id !== value)
          : [...selected, value];
      } else if (action === "inline") (ft.queryGuidance ??= {}).allowInlineFullTextInSparql = value === "yes";
      else if (action === "match") (ft.entityReidentification ??= { patterns: {} }).enabled = value === "yes";
      else return;
      draw();
      mark();
    } catch (error) {
      const output = dialog.querySelector("[data-settings-error]");
      if (dialog.open && output) {
        output.textContent = error.message;
        output.hidden = false;
      } else note(error.message, true);
    }
  });
  content.addEventListener("input", (event) => {
    const form = event.target.closest("[data-search-probe]");
    if (!form) return;
    probe?.abort();
    form.elements.term.setCustomValidity("");
    form.querySelector("[type=submit]").disabled = false;
    form.querySelector(".qb-preview-query").hidden = true;
  });
  content.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-search-probe]");
    if (!form) return;
    event.preventDefault();
    const term = form.elements.term.value.trim();
    if (!term) {
      form.elements.term.setCustomValidity("Enter a word or name.");
      form.elements.term.reportValidity();
      return;
    }
    probe?.abort();
    const request = new AbortController();
    probe = request;
    const output = form.querySelector(".qb-preview-query"),
      status = output.querySelector("[role=status]"),
      results = output.querySelector("[data-qb-query-results]");
    form.querySelector("[type=submit]").disabled = true;
    output.hidden = false;
    delete status.dataset.error;
    status.textContent = "Running query…";
    results.replaceChildren();
    try {
      const result = await post(
        "test",
        { provider: ft.provider, tool: form.elements.lookup.value, term },
        { signal: request.signal }
      );
      if (!request.signal.aborted) status.textContent = renderQueryResults(results, result);
    } catch (error) {
      if (!request.signal.aborted) {
        status.dataset.error = "true";
        status.textContent = error.message;
      }
      if (error.status === 409) conflict();
    } finally {
      if (probe === request) form.querySelector("[type=submit]").disabled = false;
    }
  });
  save.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (saving) return;
    saving = true;
    content.inert = true;
    try {
      const saved = await post("save", { fullText: ft });
      Object.assign(state, saved);
      ft = structuredClone(saved.fullText);
      mark();
      note("Search settings saved · config.yml");
    } catch (error) {
      note(error.message, true);
      if (error.status === 409) conflict();
    } finally {
      saving = false;
      content.inert = false;
    }
  });
  const retained = window.workspaceDrafts.get(key);
  if (retained) {
    ft = retained.fullText;
    tab = retained.tab;
  }
  draw();
  if (retained) {
    if (retained.revision !== state.revision) {
      state.revision = retained.revision;
      conflict();
    }
    mark();
  }
})();
