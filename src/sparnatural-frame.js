// This widget has an opaque origin. Only the containing desktop page can run its requests.
function startSparnatural(turtle, configuration) {
  const parentOrigin = new URL(document.URL).origin;
  const send = (type, value) => parent.postMessage({ owner: "sparnatural", type, value }, parentOrigin);
  const widget = document.createElement("spar-natural");
  const lookups = new Map();
  let nextLookup = 0;
  let interacted = false;
  let scheduled = false;

  const fail = () =>
    send("error", "Sparnatural could not display the saved paths. Check the classes and their connections.");
  window.addEventListener("error", fail);
  window.addEventListener("unhandledrejection", (event) => {
    event.preventDefault();
    fail();
  });
  window.addEventListener("message", (event) => {
    if (
      event.source !== parent ||
      event.origin !== parentOrigin ||
      event.data?.owner !== "sparnatural-desktop"
    )
      return;
    const { type, value } = event.data;
    if (type === "theme") {
      for (const name of ["panel", "text"])
        document.documentElement.style.setProperty("--qb-" + name, value[name]);
    }
    if (type === "lookup") {
      const pending = lookups.get(value.id);
      if (!pending) return;
      lookups.delete(value.id);
      if (value.error) pending.failed?.(new Error(value.error));
      else pending.done(value.result);
    }
  });
  for (const name of ["pointerdown", "keydown", "click"]) {
    widget.addEventListener(
      name,
      (event) => {
        if (event.isTrusted) interacted = true;
      },
      true
    );
  }
  widget.customization = {
    ...widget.customization,
    sparqlHandler: {
      executeSparql(query, done, failed) {
        if (!interacted) {
          done({ head: { vars: [] }, results: { bindings: [] } });
          return;
        }
        const id = ++nextLookup;
        lookups.set(id, { done, failed });
        send("lookup", { id, query, configuration });
      }
    }
  };
  for (const [name, value] of Object.entries({
    src: turtle,
    endpoint: "urn:lodeon:local-preview",
    lang: "en",
    defaultLang: "en",
    distinct: "true",
    limit: "100",
    submitButton: "false"
  }))
    widget.setAttribute(name, value);

  function resize() {
    // The upstream chooser keeps this breadcrumb in French even with lang="en".
    for (const home of widget.querySelectorAll(".htmlBreadCrumPathHome")) {
      if (home.textContent === "Tout") home.textContent = "All";
    }
    let height = document.body.offsetHeight;
    for (const node of widget.querySelectorAll(".open,.open ul,.tippy-box")) {
      const rect = node.getBoundingClientRect();
      if (rect.height) height = Math.max(height, rect.bottom + 12);
    }
    send("height", Math.ceil(height));
  }
  document.documentElement.classList.add("qb-idle");
  const start = (event) => {
    if (event.type === "keydown" && !["Enter", " "].includes(event.key)) return;
    if (!event.target.closest(".ClassTypeId")) return;
    document.documentElement.classList.remove("qb-idle");
    widget.removeEventListener("click", start);
    widget.removeEventListener("keydown", start);
    if (event.type === "keydown") event.preventDefault();
    resize();
  };
  widget.addEventListener("click", start);
  widget.addEventListener("keydown", start);
  widget.addEventListener("init", () => {
    const chooser = widget.querySelector(".ClassTypeId .current");
    if (chooser) {
      chooser.tabIndex = 0;
      chooser.setAttribute("role", "button");
      chooser.setAttribute("aria-label", "Choose a starting class");
    }
    send("ready", configuration);
    resize();
  });
  widget.addEventListener("queryUpdated", (event) => {
    try {
      send("query", widget.expandSparql(event.detail.queryString));
    } catch {
      const variables = event.detail.queryJson?.variables || [];
      const unusableName = variables.some(
        (term) => typeof term.value === "string" && /[:/]/.test(term.value)
      );
      send(
        "error",
        unusableName
          ? "Sparnatural could not make a column name from the shape IRI. In Designer settings → Prefixes, end the lodeon namespace with # or / and save."
          : "Sparnatural could not expand this expression using the saved class and relationship definitions."
      );
    }
  });
  widget.addEventListener("reset", () => send("query", ""));
  new MutationObserver(() => {
    if (!scheduled) {
      scheduled = true;
      requestAnimationFrame(() => {
        scheduled = false;
        resize();
      });
    }
  }).observe(document.body, {
    subtree: true,
    childList: true,
    attributes: true,
    attributeFilter: ["class", "style"]
  });
  new ResizeObserver(resize).observe(document.body);
  document.body.append(widget);
}
