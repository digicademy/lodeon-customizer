// The active path on the canvas. Waypoint names and positions belong to this editing session.
// Coordinates belong to the work surface; the package stores only semantic changes.
const canvasValues = { "xsd:string": "Text", "xsd:decimal": "Number", "xsd:date": "Date" };
// Layout and named waypoints belong to this tab. Only the combined RDF path
// and its actual endpoints are written to the package.

function currentCanvasPath(designer) {
  return designer.graph.properties.find((p) => p.id === designer.pathId);
}
function canvasSignature(p) {
  return JSON.stringify([p.source, p.path, p.kind, p.target, p.datatype]);
}

function canvasMetadata(designer, p) {
  const sig = canvasSignature(p);
  const candidate = designer.canvasDrafts?.get(p.id);
  if (candidate?.sig === sig) return candidate;
  if (!designer.removedLayouts?.has(p.id)) {
    const saved = designer.savedLayouts.get(p.id);
    if (saved?.sig === sig) return saved;
  }
}
function canvasSnapshot(drawing, p) {
  return structuredClone({
    sig: canvasSignature(p),
    nodes: drawing.nodes,
    edges: drawing.edges,
    autoLabel: drawing.autoLabel || ""
  });
}
function canvasForgetDraft(designer, id) {
  designer.canvasDrafts?.delete(id);
  designer.removedLayouts?.delete(id);
}
function canvasPathRemoved(designer, id) {
  designer.canvasDrafts?.delete(id);
  (designer.removedLayouts ??= new Set()).add(id);
}
function canvasRememberCanvas(designer) {
  const p = currentCanvasPath(designer),
    drawing = designer.drawing;
  if (p && drawing?.edges && !designer.candidate && !canvasDraftIssue(designer)) {
    (designer.canvasDrafts ??= new Map()).set(p.id, canvasSnapshot(drawing, p));
  }
}
function canvasSaveCanvas(designer) {
  canvasRememberCanvas(designer);
  const ids = new Set(designer.graph.properties.map((p) => p.id));
  for (const id of designer.savedLayouts.keys())
    if (!ids.has(id) || designer.removedLayouts?.has(id)) designer.savedLayouts.delete(id);
  for (const p of designer.graph.properties) {
    const v = designer.canvasDrafts?.get(p.id);
    if (v?.sig === canvasSignature(p)) designer.savedLayouts.set(p.id, structuredClone(v));
  }
  designer.canvasDrafts?.clear();
  designer.removedLayouts?.clear();
}
function canvasRenamed(designer, kind, old, id) {
  if (kind === "property") {
    const layout = designer.canvasDrafts?.get(old) || designer.savedLayouts.get(old);
    if (layout) (designer.canvasDrafts ??= new Map()).set(id, structuredClone(layout));
    canvasPathRemoved(designer, old);
    return;
  }
  if (kind !== "class") return;
  const rename = (v) => (Array.isArray(v) ? v.map((i) => (i === old ? id : i)) : v === old ? id : v);
  for (const drawing of [designer.drawing, ...(designer.canvasDrafts?.values() || [])])
    if (drawing?.nodes) {
      for (const n of drawing.nodes) if (n.type === "class") n.id = rename(n.id);
      if (drawing.sig) {
        const a = JSON.parse(drawing.sig);
        a[0] = rename(a[0]);
        a[3] = rename(a[3]);
        drawing.sig = JSON.stringify(a);
      }
    }
  // A rename itself is a draft edit. Stage updated layout separately.
  for (const [key, saved] of designer.savedLayouts)
    if (
      !designer.canvasDrafts?.has(key) &&
      saved.nodes.some((n) => n.type === "class" && [].concat(n.id).includes(old))
    ) {
      const next = structuredClone(saved);
      for (const n of next.nodes) if (n.type === "class") n.id = rename(n.id);
      const p = designer.graph.properties.find((it) => it.id === key);
      if (p) {
        next.sig = canvasSignature(p);
        (designer.canvasDrafts ??= new Map()).set(key, next);
      }
    }
}
function canvasUsesClass(designer, id) {
  return designer.graph.properties.filter((p) => {
    const drawing =
      designer.pathId === p.id && designer.drawing?.edges ? designer.drawing : canvasMetadata(designer, p);
    return drawing?.nodes.some((n) => n.type === "class" && [].concat(n.id).includes(id));
  });
}
function canvasInitialNodes(p) {
  return [
    { key: 0, type: "class", id: structuredClone(p.source) },
    {
      key: 1,
      type: p.kind === "literal" ? "value" : "class",
      id: p.kind === "literal" ? p.datatype || "" : p.target || "",
      kind: p.kind
    }
  ];
}
function builderCanvasOpen(designer, id) {
  const p = designer.graph.properties.find((p) => p.id === id);
  const previous = p && canvasMetadata(designer, p);
  designer.drawing = { nodes: [], edges: [], filter: "", connectFrom: null, edit: null, active: 0 };
  const drawing = designer.drawing;
  if (previous) Object.assign(drawing, structuredClone(previous));
  else if (p) {
    drawing.nodes = canvasInitialNodes(p);
    drawing.edges = [{ from: 0, to: 1, path: structuredClone(p.path) }];
    drawing.sig = canvasSignature(p);
  }
}
function canvasState(designer) {
  if (!designer.drawing?.edges) builderCanvasOpen(designer, designer.pathId);
  return designer.drawing;
}
function builderCanvasSeed(designer, term) {
  const drawing = canvasState(designer);
  if (term.kind === "predicate") {
    drawing.seed = term.iri;
    return;
  }
  if (term.kind === "class") {
    const known = designer.graph.classes.find((c) => builderExpand(designer.graph, c.iri) === term.iri);
    const n = known
      ? { type: "class", id: known.id }
      : canvasMaterialize(designer, "ontology", term.iri, term);
    if (n) drawing.nodes.push({ ...n, key: Math.max(-1, ...drawing.nodes.map((node) => node.key)) + 1 });
  }
}
function orderedCanvasEdges(drawing) {
  if (!drawing.edges.length) return [];
  const tail = new Set(drawing.edges.map((e) => e.to)),
    first = drawing.edges.find((e) => !tail.has(e.from)),
    result = [];
  for (let e = first; e && !result.includes(e); e = drawing.edges.find((k) => k.from === e.to))
    result.push(e);
  return result.length === drawing.edges.length ? result : [];
}
function canvasDraftIssue(designer) {
  if (designer.mode && designer.mode !== "draw") return "";
  const drawing = designer.drawing;
  if (!drawing?.edges) return "";
  if (!drawing.edges.length)
    return drawing.nodes.length || currentCanvasPath(designer)
      ? "Connect the remaining nodes to draw a path."
      : "";
  const order = orderedCanvasEdges(drawing);
  if (order.length + 1 !== drawing.nodes.length || !order.length)
    return "Connect all nodes into one path, or remove unused nodes.";
  if (order.some((e) => !e.path)) return "Choose a relationship for every connection before saving.";
  return "";
}
function canvasPathSections(designer, p) {
  const drawing =
    designer.pathId === p.id && designer.drawing?.edges ? designer.drawing : canvasMetadata(designer, p);
  if (!drawing) return [];
  const byKey = (key) => drawing.nodes.find((n) => n.key === key);
  return orderedCanvasEdges(drawing).map((e) => ({ from: byKey(e.from), path: e.path, to: byKey(e.to) }));
}
function canvasNodeBy(drawing, key) {
  return drawing.nodes.find((n) => n.key === key);
}
function activeCanvasEdge(designer, index = canvasState(designer).active) {
  const drawing = canvasState(designer),
    e = drawing.edges[index];
  if (!e) return;
  const a = canvasNodeBy(drawing, e.from),
    b = canvasNodeBy(drawing, e.to);
  if (!a || !b) return;
  return {
    source: a.id,
    target: b.type === "value" ? undefined : b.id || undefined,
    kind: b.type === "value" ? "literal" : b.kind || "iri",
    datatype: b.type === "value" ? b.id || undefined : undefined,
    get path() {
      return e.path;
    },
    set path(value) {
      e.path = value;
    }
  };
}
function canvasUpdate(designer) {
  const drawing = canvasState(designer),
    order = orderedCanvasEdges(drawing);
  let p = currentCanvasPath(designer);
  if (order.length) {
    const a = canvasNodeBy(drawing, order[0].from),
      z = canvasNodeBy(drawing, order.at(-1).to);
    if (!p) {
      const label = canvasNodeLabel(designer.graph, a) + " to " + canvasNodeLabel(designer.graph, z);
      const id = builderUnique(
        designer.graph.properties.map((p) => p.id),
        idFromPathLabel(label)
      );
      p = { id, label };
      designer.graph.properties.push(p);
      designer.pathId = id;
      drawing.autoLabel = label;
    }
    p.source = structuredClone(a.id);
    if (z.type === "value") {
      p.kind = "literal";
      if (z.id) p.datatype = z.id;
      else delete p.datatype;
      delete p.target;
    } else {
      p.kind = z.kind || "iri";
      if (z.id) p.target = z.id;
      else delete p.target;
      delete p.datatype;
    }
    p.path =
      order.length === 1
        ? structuredClone(order[0].path)
        : order.flatMap((e) =>
            pathExpressionKind(e.path) === "sequence"
              ? structuredClone(pathExpressionChildren(e.path))
              : [structuredClone(e.path)]
          );
    if (drawing.autoLabel && p.label === drawing.autoLabel) {
      drawing.autoLabel = canvasNodeLabel(designer.graph, a) + " to " + canvasNodeLabel(designer.graph, z);
      p.label = drawing.autoLabel;
    }
    drawing.sig = canvasSignature(p);
    designer.sourceClassId = typeof a.id === "string" && a.id !== "*" ? a.id : "";
  }
  builderChanged(designer);
}
function canvasExternalEdits(designer, drawing, p) {
  if (!p || !drawing.sig || drawing.sig === canvasSignature(p)) return;
  const before = JSON.parse(drawing.sig),
    order = orderedCanvasEdges(drawing);
  if (!order.length) return;
  // Detector for edits in the contextual property sheet, including source,
  // datatype and target changes. These affect only the two outer endpoints.
  if (JSON.stringify(before[0]) !== JSON.stringify(p.source))
    canvasNodeBy(drawing, order[0].from).id = structuredClone(p.source);
  const t = canvasNodeBy(drawing, order.at(-1).to);
  t.type = p.kind === "literal" ? "value" : "class";
  t.kind = p.kind;
  t.id = t.type === "value" ? p.datatype || "" : p.target || "";
  if (JSON.stringify(before[1]) !== JSON.stringify(p.path)) {
    // A separately replaced complete expression may have a different structure.
    const a = canvasNodeBy(drawing, order[0].from);
    drawing.nodes = [a, t];
    drawing.edges = [{ from: a.key, to: t.key, path: structuredClone(p.path) }];
    drawing.active = 0;
    drawing.edit = null;
  }
  drawing.sig = canvasSignature(p);
}
function findCanvasClass(x, id) {
  return x.classes.find((c) => c.id === id);
}
function canvasNodeLabel(x, n) {
  if (n.type === "value") return builderEndName(x, { kind: "literal", datatype: n.id });
  if (n.id === "*") return "All classes";
  if (Array.isArray(n.id)) return n.id.map((id) => canvasNodeLabel(x, { type: "class", id })).join(", ");
  return inspectorName(findCanvasClass(x, n.id)) || n.id || "Resource";
}
function canvasPaletteButton(type, id, label, source = "") {
  return (
    '<button type="button" draggable="true" class="token qbd-piece" data-draw="place" data-type="' +
    type +
    '" data-id="' +
    builderEscape(id) +
    '" title="' +
    builderEscape(source || "Drag onto the canvas, or click to place") +
    '"><span>' +
    builderEscape(label) +
    "</span></button>"
  );
}
function canvasOntologyTerms(designer, kind) {
  return (kind === "class" ? designer.graph.ontologyClasses : designer.graph.ontologyProperties) || [];
}
function canvasPalette(designer) {
  const query = canvasState(designer).filter.trim().toLowerCase();
  const used = new Set(designer.graph.classes.map((c) => builderExpand(designer.graph, c.iri)));
  const matches = (...v) =>
    v.some((s) =>
      String(s || "")
        .toLowerCase()
        .includes(query)
    );
  const known = designer.graph.classes
    .filter((c) => matches(c.label, c.id, c.iri))
    .map((c) => canvasPaletteButton("class", c.id, inspectorName(c), c.iri));
  for (const t of canvasOntologyTerms(designer, "class")) {
    if (used.has(t.iri) || !matches(t.label, t.iri)) continue;
    used.add(t.iri);
    known.push(
      canvasPaletteButton(
        "ontology",
        t.iri,
        t.label || builderLocalName(t.iri),
        [t.file, t.iri].filter(Boolean).join(" · ")
      )
    );
  }
  return known.join("") || '<p class="qbd-hint">No matching classes.</p>';
}
function canvasButton(action, text, value = "", attrs = 'class="ld-button"') {
  return (
    '<button type="button" data-draw="' +
    action +
    '" data-id="' +
    builderEscape(value) +
    '" ' +
    attrs +
    ">" +
    builderEscape(text) +
    "</button>"
  );
}
function canvasInsertionSlot(address, index, around = false) {
  const name = (around ? "@" : "") + address.join(".") + ":" + index;
  return canvasButton(
    "insert",
    "+",
    name,
    'class="qbd-insert" data-slot="' +
      name +
      '" aria-label="Insert relationship at position ' +
      (index + 1) +
      '"'
  );
}
function canvasParts(designer, node, at = [], labels) {
  const mode = pathExpressionKind(node),
    addr = at.join(".");
  if (mode === "inverse") {
    return (
      '<span class="qbd-inverse">' +
      canvasButton("step", "←", addr, 'class="qbd-operator" title="Reverse relationship"') +
      canvasParts(designer, node.inverse, [...at, 0], labels) +
      "</span>"
    );
  }
  if (mode === "alternative" || mode === "sequence") {
    const list = pathExpressionChildren(node),
      vertical = mode === "alternative";
    const children =
      list
        .map((part, i) => canvasInsertionSlot(at, i) + canvasParts(designer, part, [...at, i], labels))
        .join("") + canvasInsertionSlot(at, list.length);
    return (
      '<span class="' +
      (vertical ? "qbd-branches" : "qbd-sequence") +
      '">' +
      (vertical
        ? canvasButton("step", "Either", addr, 'class="qbd-operator" title="Edit this alternative"')
        : "") +
      children +
      "</span>"
    );
  }
  const term = typeof node === "string" ? node : (node?.raw || "").replace(/^<|>$/g, "");
  if (!term) return canvasButton("step", "+ Add relationship", addr, 'class="qbd-empty-step"');
  return canvasButton(
    "step",
    labels.get(builderExpand(designer.graph, term)) || term.split(/[/#:]/).filter(Boolean).at(-1) || term,
    addr,
    'draggable="true" data-step="' + addr + '" class="qbd-step" title="' + builderEscape(term) + '"'
  );
}
function canvasNode(designer, n, index) {
  const drawing = canvasState(designer),
    i = n.key,
    end = drawing.edges.find((e) => e.to === i);
  const rows = Math.ceil(drawing.nodes.length / 3),
    row = Math.floor(index / 3),
    col = row % 2 ? 2 - (index % 3) : index % 3;
  const pos = n.position || {
    x: drawing.nodes.length < 3 ? (index ? 84 : 16) : [13, 50, 87][col],
    y: ((row + 0.5) / rows) * 100
  };
  const port = (side, title) =>
    canvasButton(
      "port",
      "",
      String(i),
      'data-side="' +
        side +
        '" draggable="' +
        (side === "out") +
        '" class="qbd-port qbd-' +
        side +
        '" aria-label="' +
        builderEscape(title + " · " + canvasNodeLabel(designer.graph, n)) +
        '" title="' +
        builderEscape(title) +
        '"'
    );
  const c = n.type === "class" && findCanvasClass(designer.graph, n.id);
  const canExtend = n.type === "class" && !drawing.edges.some((e) => e.from === i);
  const waypoint =
    end && drawing.edges.some((e) => e.from === i)
      ? ' title="Intermediate waypoint. The saved RDF path follows the relationships through this node."'
      : "";
  const removeLabel = "Remove " + canvasNodeLabel(designer.graph, n) + " from canvas";
  return (
    '<div data-draw-node="' +
    i +
    '" draggable="true" class="qbd-node ' +
    (n.type === "value" ? "qbd-value " : "") +
    (drawing.connectFrom === i ? "qbd-active" : "") +
    '" style="left:' +
    pos.x +
    "%;top:" +
    pos.y +
    '%">' +
    '<button type="button" class="qbd-node-name"' +
    waypoint +
    ' data-draw="node" data-id="' +
    i +
    '" aria-label="' +
    builderEscape("Edit " + canvasNodeLabel(designer.graph, n)) +
    '">' +
    (c ? builderIconFor(c) : "") +
    builderEscape(canvasNodeLabel(designer.graph, n)) +
    "</button>" +
    port("in", end ? "Incoming connection" : "Connect here") +
    (canExtend || n.type === "class"
      ? port("out", canExtend ? "Connect to the next node" : "Outgoing connection")
      : "") +
    '<button type="button" class="qbd-node-remove" data-draw="remove-node" data-id="' +
    i +
    '" title="' +
    builderEscape(removeLabel) +
    '" aria-label="' +
    builderEscape(removeLabel) +
    '">' +
    builderCloseIcon +
    "</button></div>"
  );
}
function canvasRelations(designer, search) {
  const terms = new Map();
  const add = (term, label, file) => {
    if (!term) return;
    const full = builderExpand(designer.graph, term);
    if (!terms.has(full))
      terms.set(full, { term, full, file, label: label || inspectorTermName(designer.graph, term) });
  };
  const visit = (p) => {
    if (typeof p === "string") {
      add(p);
      return;
    }
    const mode = pathExpressionKind(p);
    if (mode === "raw") add(p.raw.slice(1, -1));
    else if (mode === "inverse") visit(p.inverse);
    else pathExpressionChildren(p).forEach(visit);
  };
  for (const t of canvasOntologyTerms(designer, "predicate")) add(t.iri, t.label, t.file);
  designer.graph.properties.forEach((p) => visit(p.path));
  const q = search.trim().toLowerCase();
  const rows = [...terms.values()].filter(
    (t) =>
      (t.label + " " + t.term + " " + t.full).toLowerCase().includes(q) ||
      (q && builderExpand(designer.graph, search.trim()) === t.full)
  );
  if (
    q &&
    canvasValidTerm(designer.graph, search.trim()) &&
    !terms.has(builderExpand(designer.graph, search.trim()))
  )
    rows.unshift({ term: search.trim(), label: "Use " + search.trim() });
  return (
    rows
      .map((t) =>
        canvasButton(
          "use-term",
          t.label,
          t.term,
          'class="token qbd-relation" title="' +
            builderEscape([t.file, t.term].filter(Boolean).join(" · ")) +
            '" draggable="true" data-relation="' +
            builderEscape(t.term) +
            '"'
        )
      )
      .join("") || '<p class="qbd-hint">Enter a full IRI or a known prefix.</p>'
  );
}
function canvasValidTerm(x, value) {
  return (
    typeof value === "string" &&
    !/[\s<>"{}`|^\\]/.test(value) &&
    (/^(?:https?:\/\/|urn:)\S+$/i.test(value) ||
      !!(value.includes(":") && x.prefixes[value.split(":")[0]] && value.split(":").slice(1).join(":")))
  );
}
function canvasAssist(designer, edit) {
  let result = "";
  if (edit.suggestion) {
    const { model, values } = edit.suggestion;
    result =
      '<div class="qbd-ai-row"><span><strong>' +
      builderEscape(model) +
      "</strong> · " +
      builderEscape(values.steps.join(" → ")) +
      "</span>" +
      canvasButton("insert-suggestion", "Insert") +
      "</div>";
  }
  return designer.options.onSuggest
    ? '<div class="qbd-assist">' +
        canvasButton(
          "suggest-steps",
          edit.busy ? "Suggesting…" : "Suggest steps",
          "",
          'class="ld-button" ' + (edit.busy ? "disabled" : "")
        ) +
        result +
        "</div>"
    : "";
}
function canvasTools(designer) {
  const drawing = canvasState(designer),
    edit = drawing.edit;
  if (!edit) return "";
  const p = activeCanvasEdge(designer);
  if (!p) return "";
  let actions = "";
  if (edit.mode === "step") {
    const a = pathExpressionAddress(edit.at),
      node = pathExpressionAt(p.path, a),
      mode = pathExpressionKind(node);
    const siblings = a.length ? pathExpressionChildren(pathExpressionAt(p.path, a.slice(0, -1))) : [],
      index = a.at(-1);
    if (node)
      actions =
        '<div class="qbd-tools">' +
        (mode === "raw" || mode === "step"
          ? canvasButton("notation", mode === "raw" ? "Use property IRI" : "Use explicit IRI")
          : "") +
        canvasButton("reverse", mode === "inverse" ? "Use forward direction" : "Reverse direction") +
        canvasButton("alternative", "Add alternative") +
        canvasButton("follow", "Add next step") +
        (index > 0 ? canvasButton("earlier", "Move earlier") : "") +
        (index < siblings.length - 1 ? canvasButton("later", "Move later") : "") +
        canvasButton("remove", "Remove step") +
        "</div>";
  }
  return (
    '<div class="qbd-picker"><div class="qbd-picker-head"><label for="qbd-relation-search">' +
    (edit.mode === "step" ? "Edit relationship" : "Insert relationship") +
    "</label>" +
    canvasButton("close", "Done") +
    "</div>" +
    '<input type="search" id="qbd-relation-search" data-draw-input="term" placeholder="Find a relationship or enter its IRI" value="' +
    builderEscape(edit.query || "") +
    '">' +
    '<div class="qbd-options" data-draw-options>' +
    canvasRelations(designer, edit.query || "") +
    "</div>" +
    canvasAssist(designer, edit) +
    actions +
    "</div>"
  );
}
function drawing(designer) {
  const drawing = canvasState(designer),
    p = currentCanvasPath(designer);
  canvasExternalEdits(designer, drawing, p);
  const nodes = drawing.nodes;
  const geometry =
    '<defs><marker id="qbd-arrow" viewBox="0 0 8 8" markerWidth="8" markerHeight="8" refX="12" refY="4" orient="auto" overflow="visible"><path d="M 0 0 L 7 4 L 0 8" fill="none" stroke="currentColor"/></marker></defs>' +
    drawing.edges
      .map(
        (_, i) =>
          '<path class="qbd-wire" data-wire="a' +
          i +
          '"/><path class="qbd-wire" data-wire="b' +
          i +
          '" marker-end="url(#qbd-arrow)"/>'
      )
      .join("");
  const labels = new Map(canvasOntologyTerms(designer, "predicate").map((t) => [t.iri, t.label]));
  const alternative = drawing.edges.some((e) => JSON.stringify(e.path).includes('"alternative"'));
  const steps = drawing.edges
    .map((e, i) => {
      const path = e.path || "",
        grouped = pathExpressionKind(path) === "sequence";
      return (
        '<div class="qbd-track" data-edge="' +
        i +
        '" data-from="' +
        e.from +
        '" data-to="' +
        e.to +
        '">' +
        '<div class="qbd-syntax">' +
        (!grouped && path ? canvasInsertionSlot([], 0, true) : "") +
        canvasParts(designer, path, [], labels) +
        (!grouped && path ? canvasInsertionSlot([], 1, true) : "") +
        "</div></div>"
      );
    })
    .join("");
  const hint =
    nodes.length === 0
      ? "Drag a class here to start a path."
      : nodes.length === 1
        ? "Add another class or a value."
        : drawing.connectFrom !== null
          ? "Choose the next node to finish the connection."
          : drawing.edges.length + 1 < nodes.length
            ? "Drag from a class’s right circle to the next node."
            : !drawing.edges.length
              ? "Drag from a class’s right circle to the next node."
              : "";
  requestAnimationFrame(() => canvasLayout(designer));
  return (
    '<div class="qbd"><aside class="qbd-palette" aria-label="Canvas building blocks"><div class="qbd-heading"><h3>Classes</h3>' +
    canvasButton("new-class", "+", "", 'class="ld-icon-button" aria-label="Add class" title="Add class"') +
    "</div>" +
    '<input type="search" aria-label="Find a class" data-draw-input="classes" placeholder="Find a class" value="' +
    builderEscape(drawing.filter) +
    '"><div class="qbd-classes" data-draw-classes>' +
    canvasPalette(designer) +
    "</div>" +
    (drawing.create
      ? '<form class="qbd-create" data-draw-class><label>Class name<input required name="name"></label><label>Class IRI<input required name="iri"></label><button class="ld-button">Add class</button></form>'
      : "") +
    '<h3>Values</h3><div class="qbd-values">' +
    Object.entries(canvasValues)
      .map(([id, label]) => canvasPaletteButton("value", id, label))
      .join("") +
    "</div></aside>" +
    '<div class="qbd-work">' +
    (drawing.edges.length
      ? '<div class="qbd-guide">Drag from a class’s right circle to extend the path, or drop a class between steps.</div>'
      : "") +
    '<div class="qbd-view"><div class="ui-drop qbd-board' +
    (designer.candidate ? " qbd-suggested" : "") +
    (alternative ? " qbd-branch-board" : "") +
    '" aria-label="Path canvas" data-draw-board style="--qbd-rows:' +
    Math.max(1, Math.ceil(nodes.length / 3)) +
    '">' +
    '<svg class="qbd-wires" aria-hidden="true">' +
    geometry +
    '<path data-wire="temp" class="qbd-wire qbd-wire-new"/></svg>' +
    nodes.map((n, i) => canvasNode(designer, n, i)).join("") +
    steps +
    (hint ? '<p class="qbd-canvas-hint">' + builderEscape(hint) + "</p>" : "") +
    "</div></div>" +
    canvasTools(designer) +
    "</div></div>"
  );
}
function canvasPosition(board, x, y) {
  const r = board.getBoundingClientRect();
  return {
    x: Math.max(14, Math.min(86, (100 * (x - r.left)) / r.width)),
    y: Math.max(15, Math.min(85, (100 * (y - r.top)) / r.height))
  };
}
function canvasWire(p, a, b) {
  if (!p) return;
  const mid = (a.x + b.x) / 2;
  p.setAttribute(
    "d",
    "M " + a.x + " " + a.y + " C " + mid + " " + a.y + " " + mid + " " + b.y + " " + b.x + " " + b.y
  );
}
function canvasLayout(designer) {
  const board = designer.host.querySelector("[data-draw-board]");
  if (!board) return;
  if (designer.watchedBoard !== board) {
    designer.resize.disconnect();
    designer.resize.observe(board);
    designer.watchedBoard = board;
  }
  const r = board.getBoundingClientRect();
  const point = (n) => ({ x: n.left + n.width / 2 - r.left, y: n.top + n.height / 2 - r.top });
  for (const track of board.querySelectorAll(".qbd-track")) {
    const port = (key, side) =>
      board.querySelector('[data-draw="port"][data-id="' + key + '"][data-side="' + side + '"]');
    const a = port(track.dataset.from, "out"),
      b = port(track.dataset.to, "in");
    if (!a || !b) continue;
    const start = point(a.getBoundingClientRect()),
      end = point(b.getBoundingClientRect());
    let x = (start.x + end.x) / 2,
      y = (start.y + end.y) / 2;
    const available = Math.abs(end.x - start.x) - 18;
    if (available < track.offsetWidth || end.x < start.x) {
      y +=
        y < r.height * 0.65
          ? Math.max(48, track.offsetHeight / 2 + 30)
          : -Math.max(48, track.offsetHeight / 2 + 30);
    }
    x = Math.max(track.offsetWidth / 2 + 4, Math.min(r.width - track.offsetWidth / 2 - 4, x));
    y = Math.max(track.offsetHeight / 2 + 27, Math.min(r.height - track.offsetHeight / 2 - 10, y));
    track.style.left = x + "px";
    track.style.top = y + "px";
    const syn = track.querySelector(".qbd-syntax").getBoundingClientRect(),
      forward = start.x <= end.x;
    const entrance = { x: (forward ? syn.left : syn.right) - r.left, y: syn.top + syn.height / 2 - r.top };
    const exit = { x: (forward ? syn.right : syn.left) - r.left, y: entrance.y };
    const i = track.dataset.edge;
    canvasWire(board.querySelector("[data-wire=a" + i + "]"), start, entrance);
    canvasWire(board.querySelector("[data-wire=b" + i + "]"), exit, end);
  }
}
function canvasMaterialize(designer, type, id, selectedTerm) {
  if (type === "value" && id.startsWith("xsd:") && !Object.hasOwn(designer.graph.prefixes, "xsd")) {
    return { type, id: "http://www.w3.org/2001/XMLSchema#" + id.slice(4) };
  }
  if (type !== "ontology") return { type, id };
  const t = canvasOntologyTerms(designer, "class").find((it) => it.iri === id) || selectedTerm;
  if (!t) return null;
  const existing = designer.graph.classes.find((c) => builderExpand(designer.graph, c.iri) === t.iri);
  if (existing) return { type: "class", id: existing.id };
  const name = t.label || builderLocalName(t.iri),
    key = builderUnique(
      designer.graph.classes.map((c) => c.id),
      idFromPathLabel(name)
    );
  designer.graph.classes.push({ id: key, label: name, iri: t.iri, role: "start" });
  builderChanged(designer);
  return { type: "class", id: key };
}
function canvasPlace(designer, type, id, position) {
  const drawing = canvasState(designer),
    n = canvasMaterialize(designer, type, id);
  if (!n) return;
  const key = Math.max(-1, ...drawing.nodes.map((n) => n.key)) + 1;
  drawing.nodes.push({ ...n, key, position });
  drawing.edit = null;
  builderRender(designer);
}
// A class dropped between RDF steps is a labelled waypoint on the canvas.
function canvasSplit(designer, edgeIndex, element, piece, position) {
  if (piece.type === "value")
    return designer.options.report(
      "A value belongs at the end of a path. Drop it onto the canvas and connect it."
    );
  const drawing = canvasState(designer),
    e = drawing.edges[edgeIndex];
  if (!e) return;
  const expression = e.path,
    sequence = pathExpressionKind(expression) === "sequence";
  const steps = sequence ? pathExpressionChildren(expression) : expression ? [expression] : [];
  const slot = element.closest("[data-slot]")?.dataset.slot,
    step = element.closest("[data-step]")?.dataset.step;
  let boundary = steps.length;
  if (slot !== undefined) {
    const insertion = canvasInsertion(slot);
    if (insertion.at.length)
      return designer.options.report("Place the class between complete steps of this connection.");
    boundary = insertion.index === 0 ? 0 : insertion.around ? steps.length : insertion.index;
  } else if (step !== undefined) {
    const at = pathExpressionAddress(step);
    if (at.length > (sequence ? 1 : 0))
      return designer.options.report("Place the class between complete steps of this connection.");
    if (at.length === 1) boundary = at[0] + 1;
  }
  const waypoint = canvasMaterialize(designer, piece.type, piece.id);
  if (!waypoint) return;
  const key = Math.max(-1, ...drawing.nodes.map((n) => n.key)) + 1;
  drawing.nodes.push({ ...waypoint, key, position });
  const group = (parts) => (parts.length === 1 ? parts[0] : parts.length ? parts : "");
  const left = group(steps.slice(0, boundary)),
    right = group(steps.slice(boundary));
  drawing.edges.splice(
    edgeIndex,
    1,
    { from: e.from, to: key, path: left },
    { from: key, to: e.to, path: right }
  );
  drawing.active = edgeIndex + (!right && left ? 1 : 0);
  drawing.edit = !left || !right ? { mode: "step", at: "" } : null;
  drawing.connectFrom = null;
  canvasUpdate(designer);
  builderRender(designer);
}
function canvasConnect(designer, from, to) {
  const drawing = canvasState(designer),
    a = canvasNodeBy(drawing, from),
    z = canvasNodeBy(drawing, to);
  if (!a || !z || from === to) return;
  if (a.type === "value") return designer.options.report("A value is the end of a path.");
  if (drawing.edges.some((e) => e.from === from) || drawing.edges.some((e) => e.to === to))
    return designer.options.report("Use the open ends to add another connection.");
  for (let key = to; key !== undefined; key = drawing.edges.find((e) => e.from === key)?.to)
    if (key === from)
      return designer.options.report(
        "A single path cannot loop back to the same canvas node. Place another copy of the class to revisit it."
      );
  if (z.id === "*" || Array.isArray(z.id))
    return designer.options.report(
      "All classes or multiple classes can be used only at the start of a path."
    );
  drawing.active = drawing.edges.push({ from, to, path: drawing.seed || "" }) - 1;
  drawing.connectFrom = null;
  drawing.edit = drawing.seed ? null : { mode: "step", at: "" };
  delete drawing.seed;
  canvasUpdate(designer);
  builderRender(designer);
  designer.host.querySelector("#qbd-relation-search")?.focus({ preventScroll: true });
}
function canvasRemoveNode(designer, key) {
  const drawing = canvasState(designer),
    n = canvasNodeBy(drawing, key);
  if (!n) return;
  const wasConnected = drawing.edges.some((e) => e.from === key || e.to === key);
  drawing.nodes = drawing.nodes.filter((it) => it !== n);
  drawing.edges = drawing.edges.filter((e) => e.from !== key && e.to !== key);
  drawing.edit = null;
  drawing.connectFrom = null;
  drawing.active = Math.max(0, drawing.edges.length - 1);
  if (wasConnected) canvasUpdate(designer);
  builderRender(designer);
}
function canvasSetTerm(designer, p, edit, term, suggested = false) {
  if (!suggested && !canvasValidTerm(designer.graph, term))
    return designer.options.report("Choose a relationship or enter a valid IRI.");
  const at = pathExpressionAddress(edit.at);
  if (edit.mode === "insert") {
    const parent = pathExpressionAt(p.path, at),
      parts = pathExpressionChildren(parent);
    if (!edit.around && ["sequence", "alternative"].includes(pathExpressionKind(parent)))
      parts.splice(
        edit.index,
        0,
        ...(Array.isArray(term) && pathExpressionKind(parent) === "sequence" ? term : [term])
      );
    else replacePathExpression(p, at, edit.index === 0 ? [term, parent] : [parent, term]);
  } else if (edit.mode === "alternative") {
    replacePathExpression(p, at, { alternative: [pathExpressionAt(p.path, at), term] });
  } else {
    const old = pathExpressionAt(p.path, at);
    replacePathExpression(
      p,
      at,
      !suggested && pathExpressionKind(old) === "raw"
        ? { raw: "<" + builderExpand(designer.graph, term) + ">" }
        : term
    );
  }
  canvasState(designer).edit = null;
  canvasUpdate(designer);
  builderRender(designer);
}
function canvasRemoveStep(p, at) {
  if (!at.length) {
    p.path = "";
    return;
  }
  const parent = at.slice(0, -1),
    group = pathExpressionAt(p.path, parent),
    children = pathExpressionChildren(group);
  if (pathExpressionKind(group) === "inverse") return canvasRemoveStep(p, parent);
  children.splice(at.at(-1), 1);
  if (children.length === 1) replacePathExpression(p, parent, children[0]);
  if (!children.length) canvasRemoveStep(p, parent);
}
function canvasInsertion(value) {
  const [target, index] = value.split(":");
  return {
    mode: "insert",
    at: target.replace(/^@/, ""),
    index: Number(index),
    around: target.startsWith("@")
  };
}
function canvasFocusPicker(designer, drawing, edit) {
  drawing.edit = edit;
  builderRender(designer);
  designer.host.querySelector("#qbd-relation-search")?.focus({ preventScroll: true });
}
function canvasInspect(designer, kind, id, tab) {
  canvasState(designer).edit = null;
  builderOpenInspector(designer, kind, id, tab);
  builderRender(designer);
  designer.host.querySelector(".qbf-inspector-heading")?.scrollIntoView({ block: "nearest" });
}
function canvasAction(designer, a, id, element) {
  const drawing = canvasState(designer),
    idNum = Number(id),
    n = canvasNodeBy(drawing, idNum),
    row = element?.closest?.("[data-edge]");
  if (row) drawing.active = Number(row.dataset.edge);
  const p = activeCanvasEdge(designer);
  if (a === "place") return canvasPlace(designer, element.dataset.type, id);
  if (a === "new-class") {
    drawing.create = !drawing.create;
    builderRender(designer);
    return;
  }
  if (a === "remove-node") return canvasRemoveNode(designer, idNum);
  if (a === "node") {
    if (drawing.connectFrom !== null) return canvasConnect(designer, drawing.connectFrom, idNum);
    if (n?.type === "class" && typeof n.id === "string" && findCanvasClass(designer.graph, n.id))
      return canvasInspect(designer, "class", n.id, "Appearance");
    if (p)
      return canvasInspect(
        designer,
        "property",
        designer.pathId,
        n.type === "class" ? "Availability" : "Value selection"
      );
    return designer.options.report("Connect this endpoint to a class to configure its value.");
  }
  if (a === "port") {
    if (drawing.connectFrom !== null) {
      if (drawing.connectFrom === idNum) {
        drawing.connectFrom = null;
        builderRender(designer);
        return;
      }
      return canvasConnect(designer, drawing.connectFrom, idNum);
    }
    if (element.dataset.side === "out") {
      if (!drawing.edges.some((e) => e.from === idNum)) {
        drawing.connectFrom = idNum;
        drawing.edit = null;
        builderRender(designer);
        return;
      }
      return canvasInspect(designer, "property", designer.pathId, "Connection");
    }
    if (designer.pathId && drawing.edges.some((e) => e.to === idNum)) {
      return canvasInspect(
        designer,
        "property",
        designer.pathId,
        drawing.edges.some((e) => e.from === idNum) ? "Connection" : "Value selection"
      );
    }
    return designer.options.report("Draw from the outgoing circle of a class to this node.");
  }
  if (a === "close") {
    drawing.edit = null;
    builderRender(designer);
    return;
  }
  if (a === "line" && currentCanvasPath(designer))
    return canvasInspect(designer, "property", designer.pathId, "Connection");
  if (!p) return;
  if (a === "suggest-steps") {
    const edit = drawing.edit;
    if (!edit || edit.busy || !designer.options.onSuggest) return;
    edit.busy = true;
    builderRender(designer);
    const entry = { ...currentCanvasPath(designer), path: p.path, ...edit };
    return Promise.resolve()
      .then(() => designer.options.onSuggest("steps", entry))
      .then((result) => {
        if (result?.values?.steps?.length && designer.drawing === drawing && drawing.edit === edit)
          edit.suggestion = result;
      })
      .catch((error) => designer.options.report(error.message))
      .finally(() => {
        if (designer.drawing === drawing && drawing.edit === edit) {
          edit.busy = false;
          builderRender(designer);
        }
      });
  }
  if (a === "insert-suggestion") {
    const steps = drawing.edit?.suggestion?.values.steps;
    if (steps?.length)
      return canvasSetTerm(
        designer,
        p,
        drawing.edit,
        steps.length === 1 ? steps[0] : structuredClone(steps),
        true
      );
    return;
  }
  if (a === "insert") return canvasFocusPicker(designer, drawing, canvasInsertion(id));
  if (a === "step") return canvasFocusPicker(designer, drawing, { mode: "step", at: id });
  if (a === "use-term") return canvasSetTerm(designer, p, drawing.edit, id);
  const at = pathExpressionAddress(drawing.edit?.at),
    node = pathExpressionAt(p.path, at);
  if (a === "notation" && (typeof node === "string" || node?.raw)) {
    replacePathExpression(
      p,
      at,
      typeof node === "string"
        ? { raw: "<" + builderExpand(designer.graph, node) + ">" }
        : node.raw.slice(1, -1)
    );
    drawing.edit = null;
    canvasUpdate(designer);
    builderRender(designer);
    return;
  }
  if (a === "reverse") {
    replacePathExpression(p, at, pathExpressionKind(node) === "inverse" ? node.inverse : { inverse: node });
    drawing.edit = null;
    canvasUpdate(designer);
    builderRender(designer);
  }
  if (a === "follow")
    return canvasFocusPicker(designer, drawing, { mode: "insert", at: at.join("."), index: 1, around: true });
  if (a === "earlier" || a === "later") {
    const list = pathExpressionChildren(pathExpressionAt(p.path, at.slice(0, -1))),
      i = at.at(-1),
      j = i + (a === "earlier" ? -1 : 1);
    if (j >= 0 && j < list.length) {
      [list[i], list[j]] = [list[j], list[i]];
      drawing.edit = null;
      canvasUpdate(designer);
      builderRender(designer);
    }
    return;
  }
  if (a === "alternative") canvasFocusPicker(designer, drawing, { mode: "alternative", at: at.join(".") });
  if (a === "remove") {
    canvasRemoveStep(p, at);
    drawing.edit = null;
    canvasUpdate(designer);
    builderRender(designer);
  }
}
function canvasReorder(p, from, to, index) {
  const a = pathExpressionAddress(from),
    parent = pathExpressionAddress(to);
  if (!a.length || a.slice(0, -1).join(".") !== parent.join(".")) return false;
  const list = pathExpressionChildren(pathExpressionAt(p.path, parent)),
    old = a.at(-1);
  if (old === index || old + 1 === index) return false;
  const [item] = list.splice(old, 1);
  list.splice(index > old ? index - 1 : index, 0, item);
  return true;
}

function bindPathDrawing(designer) {
  designer.host.addEventListener("click", (e) => {
    const element = e.target.closest("[data-draw]");
    if (!element) return;
    e.preventDefault();
    canvasAction(designer, element.dataset.draw, element.dataset.id, element);
  });
  designer.host.addEventListener("input", (e) => {
    const kind = e.target.dataset.drawInput;
    if (!kind) return;
    const drawing = canvasState(designer);
    if (kind === "classes") {
      drawing.filter = e.target.value;
      designer.host.querySelector("[data-draw-classes]").innerHTML = canvasPalette(designer);
    } else if (kind === "term" && drawing.edit) {
      drawing.edit.query = e.target.value;
      designer.host.querySelector("[data-draw-options]").innerHTML = canvasRelations(
        designer,
        drawing.edit.query
      );
    }
  });
  designer.host.addEventListener("submit", (e) => {
    if (!e.target.matches("[data-draw-class]")) return;
    e.preventDefault();
    const f = new FormData(e.target),
      name = f.get("name").trim(),
      iri = f.get("iri").trim();
    if (!name || !canvasValidTerm(designer.graph, iri))
      return designer.options.report("Enter a class name and a valid IRI.");
    if (
      designer.graph.classes.some(
        (c) => builderExpand(designer.graph, c.iri) === builderExpand(designer.graph, iri)
      )
    )
      return designer.options.report("This class already exists.");
    const id = builderUnique(
      designer.graph.classes.map((c) => c.id),
      idFromPathLabel(name)
    );
    designer.graph.classes.push({ id, label: name, iri, role: "start" });
    builderChanged(designer);
    const drawing = canvasState(designer);
    drawing.create = false;
    drawing.filter = name;
    canvasPlace(designer, "class", id);
  });
  let canvasDrag = null;
  designer.host.addEventListener("dragstart", (e) => {
    const element = e.target.closest('.qbd [draggable="true"]');
    if (!element) return;
    const ds = element.dataset;
    if (ds.draw === "place") canvasDrag = { kind: "place", type: ds.type, id: ds.id };
    else if (ds.draw === "port") canvasDrag = { kind: "connect", from: Number(ds.id) };
    else if (ds.step !== undefined)
      canvasDrag = { kind: "step", edge: Number(element.closest("[data-edge]").dataset.edge), at: ds.step };
    else if (ds.relation !== undefined) canvasDrag = { kind: "relation", term: ds.relation };
    else if (ds.drawNode !== undefined) canvasDrag = { kind: "move", index: Number(ds.drawNode) };
    if (!canvasDrag) return;
    designer.host.querySelector("[data-draw-board]")?.classList.add("qbd-dragging");
    e.dataTransfer.setData("text/x-lodeon-canvas", JSON.stringify(canvasDrag));
    e.dataTransfer.effectAllowed = "copyMove";
  });
  designer.host.addEventListener("dragover", (e) => {
    const board = e.target.closest("[data-draw-board]");
    if (!canvasDrag || !board) return;
    e.preventDefault();
    e.dataTransfer.dropEffect =
      canvasDrag.kind === "place" || canvasDrag.kind === "relation" ? "copy" : "move";
    if (canvasDrag.kind === "connect") {
      const b = board.getBoundingClientRect(),
        port = board
          .querySelector('[data-draw="port"][data-side="out"][data-id="' + canvasDrag.from + '"]')
          .getBoundingClientRect();
      canvasWire(
        board.querySelector("[data-wire=temp]"),
        { x: port.left + port.width / 2 - b.left, y: port.top + port.height / 2 - b.top },
        { x: e.clientX - b.left, y: e.clientY - b.top }
      );
    }
  });
  designer.host.addEventListener("drop", (e) => {
    const board = e.target.closest("[data-draw-board]");
    if (!board || !canvasDrag) return;
    e.preventDefault();
    const drag = canvasDrag;
    canvasDrag = null;
    const drawing = canvasState(designer),
      target = e.target.closest("[data-draw-node]");
    const index = target ? Number(target.dataset.drawNode) : undefined,
      pos = canvasPosition(board, e.clientX, e.clientY);
    board.querySelector("[data-wire=temp]")?.removeAttribute("d");
    if (drag.kind === "move") {
      const n = canvasNodeBy(drawing, drag.index);
      if (n) n.position = pos;
      builderRender(designer);
      return;
    }
    if (drag.kind === "place") {
      const section = e.target.closest("[data-edge]");
      if (section) return canvasSplit(designer, Number(section.dataset.edge), e.target, drag, pos);
      if (target) {
        pos.y = pos.y > 67 ? pos.y - 20 : pos.y + 20;
      }
      return canvasPlace(designer, drag.type, drag.id, pos);
    }
    if (drag.kind === "connect" && index !== undefined) return canvasConnect(designer, drag.from, index);
    const edge = e.target.closest("[data-edge]");
    if (!edge) return;
    drawing.active = Number(edge.dataset.edge);
    const p = activeCanvasEdge(designer);
    if (!p || (drag.kind === "step" && drag.edge !== drawing.active)) return;
    const slot = e.target.closest("[data-slot]")?.dataset.slot;
    const step = e.target.closest("[data-step]")?.dataset.step;
    if (drag.kind === "step") {
      const a = pathExpressionAddress(step);
      if (!slot && !a.length) return;
      if (slot?.startsWith("@")) return;
      const [pa, i] = slot
        ? slot.split(":")
        : [
            a.slice(0, -1).join("."),
            String(a.at(-1) + (pathExpressionAddress(drag.at).at(-1) < a.at(-1) ? 1 : 0))
          ];
      if (canvasReorder(p, drag.at, pa, Number(i))) {
        drawing.edit = null;
        canvasUpdate(designer);
        builderRender(designer);
      }
    } else if (drag.kind === "relation" && (slot || step !== undefined)) {
      canvasSetTerm(designer, p, slot ? canvasInsertion(slot) : { mode: "step", at: step }, drag.term);
    }
  });
  designer.host.addEventListener("dragend", () => {
    canvasDrag = null;
    designer.host.querySelector("[data-draw-board]")?.classList.remove("qbd-dragging");
    designer.host.querySelector("[data-wire=temp]")?.removeAttribute("d");
  });

  designer.host.addEventListener("keydown", (e) => {
    const node = e.target.closest(".qbd-node");
    if (!node || designer.options.readonly) return;
    if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      canvasRemoveNode(designer, Number(node.dataset.drawNode));
    } else if (e.key === "Escape") {
      canvasState(designer).connectFrom = null;
      builderRender(designer);
    }
  });
}
