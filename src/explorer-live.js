// Adapt the Core viewer to the desktop's saved graph and local read-only endpoint operations.
function createExplorerLive(host, post) {
  const { section, choice, choices, icon } = graphSettingsUi;
  const labels = {
    zoomIn: "Zoom in",
    zoomOut: "Zoom out",
    resetZoom: "Reset zoom",
    togglePredicateLabels: "Toggle relationship labels",
    expandNode: "Expand node",
    enterFullscreen: "Enter fullscreen",
    exitFullscreen: "Exit fullscreen",
    popupLabel: "Label",
    popupResource: "Resource",
    popupType: "Type"
  };
  let savedProfile = null;
  let signature = "";
  let source = "iri";
  let lastStart = null;
  let controller = null;
  let viewer = null;
  const panel = document.createElement("div");
  panel.className = "explorer-live";
  panel.innerHTML = `<form><div class="method-row"><strong>Start from</strong>${choices(
    "Starting resources",
    choice("Resource IRIs", "start-mode", "iri", true) + choice("SPARQL query", "start-mode", "query", false)
  )}</div>
    <label class="fieldline" data-source="iri"><span class="fl">Starting resource IRIs</span><textarea name="iris" rows="2" placeholder="Enter one resource IRI per line" required></textarea></label>
    <label class="fieldline" data-source="query" hidden><span class="fl">Query for starting resources</span><textarea name="query" rows="5" spellcheck="false" disabled>SELECT DISTINCT ?resource WHERE {
  ?resource a ?type .
  FILTER(isIRI(?resource))
}
LIMIT 1</textarea></label>
    <div class="qb-preview-actions"><button type="submit" class="ld-button kg-primary">${icon("play")}Open graph</button><span class="small" data-explorer-endpoint></span></div></form>
    <p class="explorer-status" data-explorer-status role="status"></p><div data-explorer-host></div>`;
  const form = panel.querySelector("form");
  const status = panel.querySelector("[data-explorer-status]");
  const container = panel.querySelector("[data-explorer-host]");
  function say(message, error = false) {
    status.textContent = message;
    status.toggleAttribute("data-error", error);
  }
  function report(graph) {
    const count = (n, term) => n + " " + term + (n === 1 ? "" : "s");
    const parts = [count(graph.nodes.length, "node"), count(graph.edges.length, "connection")];
    if (graph.truncated) parts.push("Expansion limit reached");
    say(parts.concat([...new Set(graph.warnings || [])]).join(" · "));
  }
  function clear() {
    controller?.abort();
    viewer?.destroy();
    viewer = null;
    container.replaceChildren();
  }
  function markLoading(graph, id, flag) {
    return {
      ...graph,
      nodes: graph.nodes.map((node) => (node.id === id ? { ...node, loading: flag } : node))
    };
  }
  async function neighbors(node, signal) {
    if (signal.aborted || node.loading || node.kind === "literal" || !viewer) return;
    viewer.update(markLoading(viewer.getGraphData(), node.id, true));
    say("Loading connections for " + (node.label || node.id) + "…");
    try {
      const next = await post("expand", { iris: [node.iri || node.id] }, { signal });
      if (signal.aborted) return;
      const previous = markLoading(viewer.getGraphData(), node.id, false);
      const nodes = new Map(previous.nodes.map((row) => [row.id, row]));
      for (const row of next.nodes) {
        const prior = nodes.get(row.id);
        nodes.set(row.id, { ...prior, ...row, start: Boolean(prior?.start || row.start) });
      }
      const edges = new Map([...previous.edges, ...next.edges].map((row) => [row.id, row]));
      const merged = {
        nodes: [...nodes.values()],
        edges: [...edges.values()],
        truncated: previous.truncated || next.truncated,
        warnings: [...new Set([...(previous.warnings || []), ...(next.warnings || [])])]
      };
      viewer.update(merged);
      report(merged);
    } catch (error) {
      if (signal.aborted) return;
      viewer.update(markLoading(viewer.getGraphData(), node.id, false));
      say(error.message, true);
    }
  }
  function resourceRows(data) {
    if (!data.head?.vars?.includes("resource") || !Array.isArray(data.results?.bindings))
      throw Error(
        "The SELECT query must return a ?resource column. Add ?label if you want to name the starting resources."
      );
    const resources = new Map();
    for (const row of data.results.bindings) {
      if (!["uri", "bnode"].includes(row.resource?.type) || !row.resource.value) continue;
      const value = row.resource.value;
      const iri = row.resource.type === "bnode" && !value.startsWith("_:") ? "_:" + value : value;
      resources.set(iri, resources.get(iri) || row.label?.value || "");
    }
    if (!resources.size) throw Error("The query found no starting resources. Try another SELECT query.");
    return resources;
  }
  async function open(start) {
    clear();
    const { signal } = (controller = new AbortController());
    lastStart = start;
    say("Loading starting resources…");
    try {
      if (!start.resources) {
        const result = await post("query", { query: start.query }, { signal });
        if (signal.aborted) return;
        start.resources = resourceRows(result);
      }
      if (!start.resources.size) throw Error("Enter a starting resource IRI.");
      const graph = await post("expand", { iris: [...start.resources.keys()] }, { signal });
      if (signal.aborted) return;
      for (const node of graph.nodes) {
        const name = start.resources.get(node.iri || node.id);
        if (!node.hasLabel && name) Object.assign(node, { label: name, hasLabel: true });
      }
      if (!graph.nodes.length) return say("No graph resources were returned for this start.");
      viewer = LodeonExplorer.renderGraphExplorerViewer(container, graph, {
        height: 420,
        showPredicateLabels: savedProfile.showPredicateLabels,
        showTypes: savedProfile.showTypes,
        colors: savedProfile.colorSchemes[savedProfile.defaultColorScheme],
        labels,
        onExpand: (node) => neighbors(node, signal)
      });
      report(graph);
    } catch (error) {
      if (!signal.aborted) say(error.message, true);
    }
  }
  form.addEventListener("click", (event) => {
    const button = event.target.closest('[data-setting-action="start-mode"]');
    if (!button) return;
    source = button.dataset.settingValue;
    for (const item of form.querySelectorAll('[data-setting-action="start-mode"]'))
      item.setAttribute("aria-pressed", String(item.dataset.settingValue === source));
    for (const field of form.querySelectorAll("[data-source]")) {
      field.hidden = field.dataset.source !== source;
      field.querySelector("textarea").disabled = field.hidden;
      field.querySelector("textarea").required = !field.hidden;
    }
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    open(
      source === "query"
        ? { query: form.elements.query.value.trim() }
        : {
            resources: new Map(
              form.elements.iris.value
                .trim()
                .split(/\s+/)
                .filter(Boolean)
                .map((iri) => [iri, ""])
            )
          }
    );
  });
  function render(saved, ready, dirty) {
    if (!ready) {
      if (signature) clear();
      host.replaceChildren();
      lastStart = null;
      signature = "";
      return;
    }
    const reason = !saved.complete
      ? "Save the Explorer settings to try them on this graph."
      : !saved.endpoint || !["GET", "POST"].includes(saved.method)
        ? "Set the endpoint and request method in Connection to open this graph."
        : "";
    if (!host.firstChild)
      host.innerHTML = section(
        "Try the Graph Explorer",
        '<div data-explorer-slot></div><p class="small" data-explorer-pending hidden>Save your changes to use them in the Explorer.</p>',
        "Open a resource from the configured endpoint, then click a node to follow its connections. Hover over a node for details. Saving your Explorer settings reloads the same starting resources."
      );
    const slot = host.querySelector("[data-explorer-slot]");
    host.querySelector("[data-explorer-pending]").hidden = Boolean(reason) || !dirty;
    if (reason) {
      if (signature) clear();
      lastStart = null;
      signature = "";
      const message = document.createElement("p");
      message.textContent = reason;
      slot.replaceChildren(message);
      return;
    }
    if (panel.parentElement !== slot) slot.replaceChildren(panel);
    const next = JSON.stringify([saved.endpoint, saved.method, saved.settings]);
    if (next === signature) return;
    signature = next;
    savedProfile = saved.settings;
    panel.querySelector("[data-explorer-endpoint]").textContent = saved.method + " · " + saved.endpoint;
    if (lastStart) open(lastStart);
  }
  return { render, destroy: clear };
}
