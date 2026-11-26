(() => {
  const byId = id => document.getElementById(id);
  const state = JSON.parse(byId("graph-canvas").dataset.state);
  function status(message, error = false) {
    const box = byId("author-status");
    box.hidden = !message;
    box.className = error ? "feedback error" : "feedback success";
    box.textContent = message;
  }
  async function request(action, data = {}) {
    const response = await fetch(location.pathname, {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action, revision: state.revision, ...data})});
    const result = await response.json();
    if (!response.ok) throw Error(result.message || "The package could not be read.");
    if (result.revision) state.revision = result.revision;
    return result;
  }
  function busy(fn) {
    return async event => {
      event?.preventDefault();
      const section = byId("graph-canvas");
      if (section.inert) return;
      section.inert = true;
      try { await fn(); } catch (error) { status(error.message, true); }
      finally { section.inert = false; }
    };
  }
  if (!state.key) {
    byId("connect-graph").hidden = false;
    byId("connect-graph").onsubmit = busy(async () => {
      const result = await request("address", {endpoint: byId("graph-address").value, label: byId("graph-name").value});
      location.assign("/graphs/design/" + encodeURIComponent(result.existing || result.key));
    });
    return;
  }
  function show(section) {
    for (const name of ["questions", "connections"]) {
      byId(name + "-panel").hidden = name !== section;
      byId(name + "-tab").setAttribute("aria-current", name === section ? "page" : "false");
    }
    status("");
    if (section === "connections") connections.focusQuestion(byId("wording").value.trim());
  }
  const api = {byId, state, request, busy, status};
  const questions = questionEditor(api);
  const connections = connectionEditor(api);
  byId("questions-tab").onclick = () => show("questions");
  byId("connections-tab").onclick = byId("use-question").onclick = () => show("connections");
  window.addEventListener("beforeunload", event => {
    if (questions.dirty() || connections.dirty()) { event.preventDefault(); event.returnValue = ""; }
  });
  byId("authoring").hidden = false;
  show("questions");
})();
