// Graphical descriptions of saved and suggested paths, including nested RDF path expressions.
// One clickable drawing per path. Unknown intermediate classes remain unlabelled.
function galleryTermLabels(designer) {
  const labels = new Map();
  for (const term of canvasOntologyTerms(designer, "predicate")) {
    if (term.label && !labels.has(term.iri)) labels.set(term.iri, term.label);
  }
  return labels;
}

function galleryClass(x, id) {
  if (id === "*") return "All classes";
  const entry = x.classes.find((c) => c.id === id);
  return builderIconFor(entry) + "<span>" + builderEscape(builderClassLabel(x, id) || "Resource") + "</span>";
}

function galleryNode(x, n, p, words) {
  const literal = n.type === "value";
  let content;
  if (literal) {
    const label = builderEndName(x, { kind: "literal", datatype: n.id });
    words.push(n.id, label);
    content = builderEscape(label);
  } else if (Array.isArray(n.id)) {
    words.push(...n.id.map((id) => builderClassLabel(x, id)));
    content =
      n.id
        .map((id) => '<span class="qbg-class">' + galleryClass(x, id) + "</span>")
        .join('<span class="qbg-or">or</span>') || "Choose a class";
  } else if (n.id) {
    words.push(n.id, n.id === "*" ? "All classes" : builderClassLabel(x, n.id));
    content = galleryClass(x, n.id);
  } else {
    const label = n.label || builderEndName(x, p);
    words.push(label);
    content = builderEscape(label);
  }
  return '<span class="qbg-node' + (literal ? " qbg-value" : "") + '">' + content + "</span>";
}

// Reverse both the edge direction and step order when traversing an inverse sequence.
function galleryEdges(x, path, labels, words, reverse = false) {
  const mode = pathExpressionKind(path);
  if (mode === "inverse") return galleryEdges(x, path.inverse, labels, words, !reverse);
  if (mode === "alternative") {
    const choices = pathExpressionChildren(path).map(
      (part) => '<span class="qbg-branch">' + galleryEdges(x, part, labels, words, reverse) + "</span>"
    );
    return '<span class="qbg-alternatives">' + choices.join('<span class="qbg-or">or</span>') + "</span>";
  }
  if (mode === "sequence") {
    const parts = pathExpressionChildren(path);
    return (reverse ? [...parts].reverse() : parts)
      .map((part) => galleryEdges(x, part, labels, words, reverse))
      .join('<span class="qbg-joint" aria-hidden="true"></span>');
  }
  const term = typeof path === "string" ? path : (path?.raw || "").replace(/^<|>$/g, "");
  const iri = builderExpand(x, term);
  const name = labels.get(iri) || (term ? inspectorTermName(x, term) : "Choose a relationship");
  words.push(term, iri, name);
  const desc = reverse ? "Follow in reverse · " + term : term;
  return (
    '<span class="qbg-edge' +
    (reverse ? " qbg-reverse" : "") +
    '" title="' +
    builderEscape(desc) +
    '">' +
    (reverse ? '<span class="qb-sr">Inverse of </span>' : "") +
    '<span class="qbg-predicate">' +
    builderEscape(name) +
    "</span></span>"
  );
}

function builderPathGraphic(designer, p, labels = galleryTermLabels(designer), words = []) {
  const sections = canvasPathSections(designer, p);
  const path = sections?.length
    ? sections
    : [
        {
          from: { type: "class", id: p.source },
          path: p.path,
          to: p.kind === "literal" ? { type: "value", id: p.datatype } : { type: "class", id: p.target }
        }
      ];
  return galleryChain(designer, p, path, labels, words);
}

function galleryChain(designer, p, sections, labels, words) {
  let chain = galleryNode(designer.graph, sections[0].from, p, words);
  for (const segment of sections) {
    chain +=
      galleryEdges(designer.graph, segment.path, labels, words) +
      galleryNode(designer.graph, segment.to, p, words);
  }
  return '<span class="qbg-chain">' + chain + "</span>";
}

function pathDeleteLabel(path) {
  return "Delete path · " + (path.label || path.id);
}

function pathDeleteButton(path) {
  const label = builderEscape(pathDeleteLabel(path));
  return (
    '<button type="button" class="ld-icon-button" data-qb-act="delete-path" data-value="' +
    builderEscape(path.id) +
    '" aria-haspopup="dialog" aria-label="' +
    label +
    '" title="' +
    label +
    '">' +
    builderUiIcon("trash-2") +
    "</button>"
  );
}

function galleryRow(path, graphic, changed, readonly) {
  const name = path.label || path.id;
  return (
    '<div class="ui-list-row qbg-row"><div class="qbg-diagram"><div class="qbg-heading"><strong>' +
    builderEscape(name) +
    "</strong>" +
    (changed ? ' <small class="qb-unsaved">Unsaved</small>' : "") +
    "</div>" +
    graphic +
    "</div>" +
    '<div class="ld-action-group"><button type="button" class="ld-button qbg-edit" data-qb-act="path" data-value="' +
    builderEscape(path.id) +
    '" aria-label="' +
    builderEscape("Edit path · " + name) +
    '">' +
    builderUiIcon("pencil") +
    "Edit path</button>" +
    (readonly ? "" : pathDeleteButton(path)) +
    "</div></div>"
  );
}

function builderGraphicalPathRows(designer) {
  const search = (designer.pathFilter || "").trim().toLowerCase();
  const labels = galleryTermLabels(designer);
  const saved = new Map(designer.saved.properties.map((p) => [p.id, p]));
  const rows = [];
  for (const p of designer.graph.properties) {
    const name = p.label || p.id;
    const words = [name, p.id, p.description];
    const graphic = builderPathGraphic(designer, p, labels, words);
    if (
      search &&
      !words.some((word) =>
        String(word || "")
          .toLowerCase()
          .includes(search)
      )
    )
      continue;
    const changed = designer.changed && JSON.stringify(saved.get(p.id)) !== JSON.stringify(p);
    rows.push(galleryRow(p, graphic, changed, designer.options.readonly));
  }
  return (
    rows.join("") ||
    '<p class="qb-no-paths">' + (search ? "No paths match this search." : "No paths yet.") + "</p>"
  );
}
