// The Path designer connects the graphical overview, canvas and inspectors to one editable package source.
const builderUiIcon = workspaceUiIcon;
function builderButton(label, action, value = "", style = "ld-button", extra = "") {
  return (
    '<button type="button" class="' +
    style +
    '" data-qb-act="' +
    action +
    '" data-value="' +
    builderEscape(value) +
    '" ' +
    extra +
    ">" +
    builderEscape(label) +
    "</button>"
  );
}
function builderClassLabel(x, id) {
  return x.classes.find((c) => c.id === id)?.label || id || "";
}
function builderIconFor(c) {
  return c?.icon ? inspectorIconImage(c.icon, 18) : "";
}
function builderEndName(x, p) {
  if (p.target) return builderClassLabel(x, p.target);
  if (p.kind === "literal") {
    const local = String(p.datatype || "")
      .split(/[/#:]/)
      .at(-1);
    return (
      {
        string: "Text",
        langString: "Text",
        integer: "Integer",
        decimal: "Decimal",
        date: "Date",
        gYear: "Year",
        boolean: "Boolean",
        dateTime: "Date and time"
      }[local] ||
      local ||
      "Value"
    );
  }
  return p.kind === "blankOrIRI" ? "Resource or blank node" : "Resource";
}
function builderPathArea(designer) {
  const overview = designer.mode === "paths";
  let body;
  if (overview) {
    body =
      '<div class="qb-toolbar ui-section-heading"><h2>Path designer</h2><div class="ld-action-group">' +
      '<button type="button" class="ld-button" data-qb-act="settings" aria-expanded="' +
      !!designer.settingsOpen +
      '">' +
      builderUiIcon("settings") +
      "Designer settings</button>" +
      '<button type="button" class="ld-button" data-qb-act="new">' +
      builderUiIcon("plus") +
      "New path</button></div></div>" +
      '<label class="qb-find qb-path-filter"><span class="qb-sr">Find a path</span><input type="search" data-qb-input="path-filter" value="' +
      builderEscape(designer.pathFilter || "") +
      '" placeholder="Find a path…"></label>' +
      '<div class="qb-path-list" data-qb-path-list>' +
      builderGraphicalPathRows(designer) +
      "</div>";
  } else {
    const path = designer.graph.properties.find((p) => p.id === designer.pathId);
    body =
      '<div class="qb-toolbar ui-section-heading"><div class="qb-toolbar-title"><button type="button" class="ld-button" data-qb-act="paths">' +
      builderUiIcon("arrow-left") +
      "All paths</button>" +
      "<h2>" +
      (designer.openingPath ? "Edit path" : "New path") +
      (path ? " · <span data-qb-path-title>" + builderEscape(path.label || path.id) + "</span>" : "") +
      "</h2></div>" +
      (path
        ? '<div class="ld-action-group"><button type="button" class="ld-button" data-draw="line" aria-expanded="' +
          (designer.inspectorView === "property") +
          '">' +
          builderUiIcon("sliders-horizontal") +
          "Path settings</button>" +
          (designer.candidate || designer.options.readonly ? "" : pathDeleteButton(path)) +
          "</div>"
        : "") +
      "</div>";
    if (designer.candidate)
      body +=
        '<div class="qb-candidate"><span>Suggested by ' +
        builderEscape(designer.candidate.model) +
        "</span>" +
        builderButton("Use path", "keep") +
        builderButton("Discard", "discard") +
        "</div>";
    body +=
      '<div data-qb-drawing-wrap class="' +
      (designer.candidate ? "qb-suggested-drawing" : "") +
      '">' +
      drawing(designer) +
      "</div>";
  }
  return (
    '<section class="qb-path-work" id="qb-profile-editor" aria-label="Path designer">' +
    body +
    builderInspector(designer) +
    "</section>"
  );
}
function builderOpenPath(designer, id = "") {
  builderCloseInspector(designer);
  designer.mode = "draw";
  designer.pathId = id;
  designer.message = "";
  const path = designer.graph.properties.find((p) => p.id === id);
  designer.openingPath = path ? structuredClone(path) : null;
  builderCanvasOpen(designer, id);
  designer.openingCanvas = path ? canvasSnapshot(designer.drawing, path) : null;
}
function builderDiscardCandidate(designer) {
  if (!designer.candidate) return;
  const before = designer.candidate;
  designer.graph = before.graph;
  designer.changed = before.changed;
  designer.canvasDrafts = before.layouts;
  designer.removedLayouts = before.hidden;
  delete designer.candidate;
}
function builderLeaveDrawing(designer) {
  builderDiscardCandidate(designer);
  builderCloseInspector(designer);
  designer.pathId = "";
  designer.drawing = {};
  designer.mode = "paths";
  designer.message = "";
  designer.openingPath = null;
  designer.openingCanvas = null;
}

// All edits stay in a single graph draft until the enclosing page saves it.
const builderEscape = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]
  );
const builderCloseIcon =
  '<svg class="ui-close-mark" width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="m4 4 8 8m0-8-8 8"/></svg>';
function builderHelp(label, explanation) {
  return (
    '<button type="button" class="info" aria-haspopup="dialog" aria-label="Help for ' +
    builderEscape(label) +
    '" data-help-label="' +
    builderEscape(label) +
    '" data-help-text="' +
    builderEscape(explanation) +
    '">i</button>'
  );
}
function builderUnique(ids, base) {
  let id = base,
    index = 2;
  while (ids.includes(id)) id = base + "-" + index++;
  return id;
}
function builderExpand(x, term) {
  if (typeof term !== "string") return term;
  const at = term.indexOf(":");
  const prefix = term.slice(0, at);
  return at > 0 && Object.hasOwn(x.prefixes, prefix) ? x.prefixes[prefix] + term.slice(at + 1) : term;
}
function builderLocalName(iri) {
  return String(iri).split(/[/#:]/).filter(Boolean).at(-1) || iri;
}

function builderView(source, ontology) {
  const { classes, properties, datasources = [], assistant, prefixes, ...metadata } = structuredClone(source);
  metadata.defaults ??= {};
  return {
    classes,
    properties,
    prefixes,
    datasources,
    metadata,
    guidance: assistant?.guidance || [],
    ontologyClasses: ontology.classes || [],
    ontologyProperties: ontology.properties || []
  };
}
function builderSource(designer) {
  const x = designer.graph,
    original = designer.saved;
  const source = { ...x.metadata, prefixes: x.prefixes, classes: x.classes, properties: x.properties };
  if (!original.defaults && !Object.keys(source.defaults).length) delete source.defaults;
  if (original.assistant || x.guidance.length) {
    source.assistant = { ...original.assistant };
    if (original.assistant?.guidance || x.guidance.length) source.assistant.guidance = x.guidance;
  }
  if (original.datasources || x.datasources.length) source.datasources = x.datasources;
  return structuredClone(source);
}
function builderChanged(designer) {
  designer.edits++;
  designer.changed = true;
  if (!designer.candidate) designer.options.onChange?.(builderSource(designer));
}
function builderRefreshDrawing(designer) {
  const surface = designer.host.querySelector("[data-qb-drawing-wrap]"),
    title = designer.host.querySelector("[data-qb-path-title]");
  if (surface) surface.innerHTML = drawing(designer);
  if (title) {
    const p = currentCanvasPath(designer);
    title.textContent = p?.label || p?.id || "New path";
    const remove = designer.host.querySelector('[data-qb-act="delete-path"]');
    if (p && remove) {
      remove.dataset.value = p.id;
      remove.title = pathDeleteLabel(p);
      remove.setAttribute("aria-label", remove.title);
    }
  }
  const list = designer.host.querySelector("[data-qb-path-list]");
  if (list) list.innerHTML = builderGraphicalPathRows(designer);
}
function builderRender(designer) {
  designer.host.innerHTML = builderPathArea(designer);
  if (designer.options.readonly) {
    for (const control of designer.host.querySelectorAll("input,textarea,select,button,[draggable=true]")) {
      if (
        control.matches(
          "[data-qb-input=path-filter], [data-help-text], [data-qb-act=path], [data-qb-act=paths], [data-qb-act=settings], [data-qbf-act=tab], [data-qbf-act=close], [data-qbf-act=edit-lookup], [data-draw=line], [data-draw=node], [data-draw=step]"
        )
      )
        continue;
      control.draggable = false;
      if (control.matches("input,textarea") && !["radio", "checkbox"].includes(control.type))
        control.readOnly = true;
      else control.disabled = true;
    }
  }
}
function builderRestorePath(designer) {
  const index = designer.graph.properties.findIndex((p) => p.id === designer.pathId);
  if (index >= 0) {
    if (designer.openingPath)
      designer.graph.properties.splice(index, 1, structuredClone(designer.openingPath));
    else designer.graph.properties.splice(index, 1);
  }
  canvasForgetDraft(designer, designer.pathId);
  if (designer.openingPath && designer.openingCanvas) {
    (designer.canvasDrafts ??= new Map()).set(
      designer.openingPath.id,
      structuredClone(designer.openingCanvas)
    );
  }
  builderChanged(designer);
}
async function builderCanLeave(designer) {
  if (designer.mode !== "draw") return true;
  const issue = canvasDraftIssue(designer);
  if (!designer.candidate && issue) {
    if (!(await designer.options.confirmDiscard(issue))) return false;
    builderRestorePath(designer);
  } else canvasRememberCanvas(designer);
  builderDiscardCandidate(designer);
  return true;
}
async function builderOpen(designer, id = "") {
  if (!(await builderCanLeave(designer))) return false;
  builderOpenPath(designer, id);
  builderRender(designer);
  return true;
}
function builderCandidateProperty(designer, candidate, startIris) {
  const x = designer.graph;
  function useClass(term, role) {
    const known = x.classes.find((c) => builderExpand(x, c.iri) === term.iri);
    if (known) return known.id;
    const name = term.label || builderLocalName(term.iri),
      id = builderUnique(
        x.classes.map((c) => c.id),
        idFromPathLabel(name)
      );
    x.classes.push({ id, label: name, iri: term.iri, role });
    return id;
  }
  const source = useClass(candidate.from, "start");
  const label = candidate.label || builderLocalName(candidate.path.at(-1));
  const id = builderUnique(
    x.properties.map((p) => p.id),
    idFromPathLabel(label)
  );
  const property = {
    id,
    label,
    source,
    path: candidate.path.length === 1 ? candidate.path[0] : structuredClone(candidate.path),
    kind: candidate.literal ? "literal" : "iri"
  };
  if (candidate.literal) property.datatype = candidate.to.iri;
  else property.target = useClass(candidate.to, startIris?.has(candidate.to.iri) ? "start" : "target");
  if (candidate.guidance) property.description = candidate.guidance;
  return property;
}
async function builderOpenCandidate(designer, candidate, model) {
  if (designer.options.readonly || !(await builderCanLeave(designer))) return;
  const before = {
    model,
    suggestion: candidate,
    graph: designer.graph,
    changed: designer.changed,
    layouts: structuredClone(designer.canvasDrafts),
    hidden: structuredClone(designer.removedLayouts)
  };
  designer.graph = builderView(builderSource(designer), designer.options.ontology || {});
  designer.candidate = before;
  const p = builderCandidateProperty(designer, candidate);
  designer.graph.properties.push(p);
  builderOpenPath(designer, p.id);
  builderRender(designer);
  designer.host.scrollIntoView({ block: "start" });
}
async function builderAction(designer, action, value) {
  if (action === "new" || action === "path") return builderOpen(designer, action === "new" ? "" : value);
  if (action === "settings") {
    if (designer.settingsOpen) builderCloseInspector(designer);
    else builderOpenInspector(designer, "profile");
  } else if (action === "paths" || action === "discard") {
    if (!(await builderCanLeave(designer))) return;
    builderLeaveDrawing(designer);
  } else if (action === "keep" && designer.candidate) {
    const issue = canvasDraftIssue(designer);
    if (issue) return designer.options.report(issue);
    const suggestion = designer.candidate.suggestion;
    delete designer.candidate;
    builderChanged(designer);
    designer.options.onSuggestionUsed?.(suggestion);
  } else if (action === "delete-path") {
    if (designer.options.readonly || designer.candidate) return;
    const path = designer.graph.properties.find((p) => p.id === value);
    if (!path || !(await designer.options.confirmDelete(path.label || path.id))) return;
    const rowIndex = [...designer.host.querySelectorAll(".qbg-edit")].findIndex(
      (button) => button.dataset.value === path.id
    );
    designer.graph.properties = designer.graph.properties.filter((p) => p !== path);
    canvasPathRemoved(designer, path.id);
    if (designer.mode === "draw") builderLeaveDrawing(designer);
    builderChanged(designer);
    builderRender(designer);
    const rows = designer.host.querySelectorAll(".qbg-edit");
    const next =
      rows[rowIndex] ||
      rows[rowIndex - 1] ||
      rows[0] ||
      designer.host.querySelector('[data-qb-input="path-filter"]');
    next.focus();
    return;
  } else if (action === "question") {
    const p = currentCanvasPath(designer);
    if (p)
      designer.options.onQuestion?.(
        p.description?.trim().endsWith("?")
          ? p.description.trim()
          : "Which " +
              []
                .concat(p.source)
                .map((id) => builderClassLabel(designer.graph, id))
                .join(" or ") +
              " records have " +
              (p.label || p.id) +
              "?"
      );
    return;
  }
  builderRender(designer);
  if (action === "settings" && designer.settingsOpen)
    designer.host.querySelector("[data-qbf-editor]")?.scrollIntoView({ block: "nearest" });
}

// A draft includes the unfinished drawing: it may have nodes before it has any RDF path.
const builderDraftFields = [
  "changed",
  "mode",
  "pathId",
  "openingPath",
  "openingCanvas",
  "drawing",
  "pathFilter",
  "inspectorKind",
  "inspectorView",
  "inspectorId",
  "inspectorTab",
  "settingsOpen",
  "sourceClassId",
  "lookupOrigin",
  "fieldSuggestion"
];

function builderDraft(designer) {
  const view = Object.fromEntries(builderDraftFields.map((key) => [key, designer[key]]));
  const data = {
    view,
    layouts: [...(designer.canvasDrafts || [])],
    hidden: [...(designer.removedLayouts || [])],
    savedLayouts: [...designer.savedLayouts]
  };
  if (designer.changed || designer.candidate) data.profile = builderSource(designer);
  if (designer.candidate) {
    const { graph, layouts, hidden, ...before } = designer.candidate;
    data.candidate = {
      ...before,
      profile: builderSource({ ...designer, graph }),
      layouts: [...(layouts || [])],
      hidden: [...(hidden || [])]
    };
  }
  const creating = designer.host.querySelector("[data-draw-class]");
  if (creating) data.newClass = Object.fromEntries(new FormData(creating));
  return data;
}

function builderRecover(designer, data) {
  if (data.profile) designer.graph = builderView(data.profile, designer.options.ontology);
  if (data.candidate) {
    const { profile, layouts, hidden, ...before } = data.candidate;
    designer.candidate = {
      ...before,
      graph: builderView(profile, designer.options.ontology),
      layouts: new Map(layouts),
      hidden: new Set(hidden)
    };
  }
  designer.canvasDrafts = new Map(data.layouts);
  designer.removedLayouts = new Set(data.hidden);
  designer.savedLayouts = new Map(data.savedLayouts);
  for (const key of builderDraftFields) if (Object.hasOwn(data.view, key)) designer[key] = data.view[key];
  if (designer.drawing?.edit) designer.drawing.edit.busy = false;
  builderRender(designer);
  const creating = designer.host.querySelector("[data-draw-class]");
  if (creating && data.newClass) {
    for (const key of ["name", "iri"]) creating.elements[key].value = data.newClass[key] || "";
  }
}

function createPathDesigner(host, options) {
  const saved = structuredClone(options.profile);
  const designer = {
    host,
    options,
    saved,
    edits: 0,
    changed: false,
    savedLayouts: new Map(),
    graph: builderView(saved, options.ontology || {})
  };
  designer.resize = new ResizeObserver(() => canvasLayout(designer));
  builderLeaveDrawing(designer);
  bindPathFields(designer);
  bindPathDrawing(designer);
  host.addEventListener("click", (event) => {
    const button =
      event.target.closest("[data-qb-act]") || event.target.closest(".qbg-row")?.querySelector(".qbg-edit");
    if (!button || button.disabled) return;
    builderAction(designer, button.dataset.qbAct, button.dataset.value);
  });
  host.addEventListener("input", (event) => {
    if (event.target.dataset.qbInput !== "path-filter") return;
    designer.pathFilter = event.target.value;
    designer.host.querySelector("[data-qb-path-list]").innerHTML = builderGraphicalPathRows(designer);
  });
  builderRender(designer);
  return {
    getProfile: () => builderSource(designer),
    snapshot: () => builderDraft(designer),
    restore: (data) => builderRecover(designer, data),
    issue: () =>
      designer.candidate
        ? "Choose Use path or Discard before saving this suggestion."
        : canvasDraftIssue(designer) || null,
    acceptSaved: () => {
      canvasSaveCanvas(designer);
      designer.saved = builderSource(designer);
      const path = currentCanvasPath(designer);
      if (path && designer.mode === "draw") {
        designer.openingPath = structuredClone(path);
        designer.openingCanvas = canvasSnapshot(designer.drawing, path);
      }
      designer.changed = false;
      builderRender(designer);
    },
    openPath: async (id) => {
      if (designer.graph.properties.some((p) => p.id === id) && (await builderOpen(designer, id)))
        designer.host.scrollIntoView({ block: "start" });
    },
    openSuggestion: (candidate, modelLabel) => builderOpenCandidate(designer, candidate, modelLabel),
    addSuggestions: async (entries) => {
      if (options.readonly || !entries.length) return false;
      if (designer.candidate) {
        options.report("Choose Use path or Discard on the canvas before adding selected paths.");
        return false;
      }
      if (!(await builderCanLeave(designer))) return false;
      builderLeaveDrawing(designer);
      designer.pathFilter = "";
      const startIris = new Set(entries.map((entry) => entry.from.iri));
      const firstAdded = designer.graph.properties.length;
      for (const entry of entries) {
        const path = builderCandidateProperty(designer, entry, startIris);
        designer.graph.properties.push(path);
      }
      builderChanged(designer);
      builderRender(designer);
      designer.host.querySelectorAll('[data-qb-act="path"]')[firstAdded]?.focus();
      return true;
    },
    graphic: (candidate) => {
      if ("source" in candidate) return builderPathGraphic(designer, candidate);
      const node = (term) => ({
        type: "class",
        id: designer.graph.classes.find((c) => builderExpand(designer.graph, c.iri) === term.iri)?.id,
        label: term.label || term.iri
      });
      return galleryChain(
        designer,
        {},
        [
          {
            from: node(candidate.from),
            path: candidate.path,
            to: candidate.literal ? { type: "value", id: candidate.to.iri } : node(candidate.to)
          }
        ],
        galleryTermLabels(designer),
        []
      );
    },
    seed: async (term) => {
      if (designer.options.readonly || (designer.mode !== "draw" && !(await builderOpen(designer)))) return;
      builderCanvasSeed(designer, {
        ...term,
        kind: ["properties", "predicate", "property"].includes(term.type || term.kind) ? "predicate" : "class"
      });
      builderRender(designer);
      designer.host.scrollIntoView({ block: "start" });
    }
  };
}
