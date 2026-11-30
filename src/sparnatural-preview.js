function mountSparnaturalPreview() {
  const preview = document.querySelector(".qb-live");
  const frame = preview?.querySelector("iframe[data-src]");
  if (!frame) return;
  const notice = preview.querySelector(".qb-preview-status");
  const panel = preview.querySelector(".qb-preview-query");
  const source = panel.querySelector("[data-qb-sparql]");
  const results = panel.querySelector("[data-qb-query-results]");
  const status = panel.querySelector("[data-qb-query-status]");
  const run = panel.querySelector("[data-qb-run-query]");
  const lifetime = new AbortController();
  let configuration = "";
  let active = null;
  const send = (type, value) => frame.contentWindow.postMessage({owner: "sparnatural-desktop", type, value}, "*");

  function theme() {
    const style = getComputedStyle(document.documentElement);
    send("theme", {panel: style.getPropertyValue("--lodeon-panel"), text: style.getPropertyValue("--lodeon-text")});
  }
  async function execute(query, signal) {
    const reply = await fetch(frame.dataset.src, {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({query, configuration}), signal});
    const result = await reply.json();
    if (!reply.ok) throw Error(result.message || "Could not query the saved endpoint.");
    return result;
  }
  function showQuery(text) {
    if (text === source.textContent) return;
    const interrupted = Boolean(active);
    active?.abort();
    active = null;
    run.disabled = false;
    source.textContent = text;
    panel.hidden = !text.trim();
    status.textContent = interrupted && text.trim() ? "The expression changed. Run the updated query." : "";
    delete status.dataset.error;
    results.replaceChildren();
  }
  function showResults(result) {
    if (typeof result.boolean === "boolean") {
      const output = document.createElement("output");
      output.textContent = result.boolean ? "True" : "False";
      results.replaceChildren(output);
      return "ASK result";
    }
    const columns = result.head.vars;
    const rows = result.results.bindings;
    if (!rows.length) return "0 results";
    const table = document.createElement("table");
    table.setAttribute("aria-label", "Query results");
    const head = table.createTHead().insertRow();
    for (const name of columns) {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = name;
      head.append(th);
    }
    const body = table.createTBody();
    for (const binding of rows) {
      const row = body.insertRow();
      for (const name of columns) {
        const cell = row.insertCell(), term = binding[name];
        cell.textContent = term == null ? "—" : (term.type === "bnode" ? "_:" : "") + term.value;
        if (term?.["xml:lang"]) cell.lang = term["xml:lang"];
        if (term?.datatype || term?.["xml:lang"]) cell.title = term.datatype || "@" + term["xml:lang"];
      }
    }
    results.replaceChildren(table);
    return rows.length + (rows.length === 1 ? " result" : " results");
  }
  window.addEventListener("message", async event => {
    if (!frame.isConnected || event.source !== frame.contentWindow || event.origin !== "null" || event.data?.owner !== "sparnatural") return;
    const {type, value} = event.data;
    if (type === "ready") {
      configuration = value;
      notice.hidden = true;
      frame.dataset.ready = "true";
      theme();
    } else if (type === "height" && Number.isFinite(value)) {
      frame.style.height = Math.min(620, Math.max(92, value)) + "px";
    } else if (type === "query" && typeof value === "string") {
      showQuery(value);
    } else if (type === "error") {
      showQuery("");
      notice.textContent = value;
      notice.hidden = false;
    } else if (type === "lookup" && value.configuration === configuration) {
      try {
        const result = await execute(value.query, lifetime.signal);
        if (lifetime.signal.aborted) return;
        notice.hidden = true;
        send("lookup", {id: value.id, result});
      } catch (error) {
        if (lifetime.signal.aborted) return;
        send("lookup", {id: value.id, error: error.message});
        notice.textContent = error.message;
        notice.hidden = false;
      }
    }
  }, {signal: lifetime.signal});
  run.addEventListener("click", async () => {
    if (active || !configuration || !source.textContent.trim()) return;
    const request = new AbortController();
    active = request;
    run.disabled = true;
    delete status.dataset.error;
    results.replaceChildren();
    status.textContent = "Running query…";
    try {
      const result = await execute(source.textContent, request.signal);
      if (active === request) status.textContent = showResults(result);
    } catch (error) {
      if (active === request) { status.textContent = error.message; status.dataset.error = "true"; }
    } finally {
      if (active === request) { active = null; run.disabled = false; }
    }
  }, {signal: lifetime.signal});
  const colors = new MutationObserver(theme);
  colors.observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]});
  frame.src = frame.dataset.src;
  return () => {
    active?.abort();
    lifetime.abort();
    colors.disconnect();
  };
}

(() => {
  let unmount = mountSparnaturalPreview();
  window.addEventListener("qb-preview-saved", () => {
    unmount?.();
    unmount = mountSparnaturalPreview();
  });
})();
