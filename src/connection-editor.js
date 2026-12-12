function connectionEditor({ byId, state, request, busy, status, navigate, preview }) {
  const el = (tag, text = "") => Object.assign(document.createElement(tag), { textContent: text });
  function button(label, action) {
    const node = el("button", label);
    node.type = "button";
    node.className = "ld-button";
    node.onclick = action;
    return node;
  }
  const board = byId("route-board");
  let source,
    prop,
    original,
    question = {},
    slot = "source",
    changed = false;
  let ontology = { classes: [], properties: [] },
    ontologyRequest,
    picked;
  function expand(term) {
    const colon = term.indexOf(":");
    return colon > 0 && source.prefixes[term.slice(0, colon)] && !term.slice(colon + 1).startsWith("//")
      ? source.prefixes[term.slice(0, colon)] + term.slice(colon + 1)
      : term;
  }
  function short(term) {
    const full = expand(term);
    const prefix = Object.entries(source.prefixes)
      .filter(([, base]) => full.startsWith(base) && full.length > base.length)
      .sort((a, b) => b[1].length - a[1].length)[0];
    return prefix ? prefix[0] + ":" + full.slice(prefix[1].length) : term;
  }
  function caption(item) {
    return (
      item.label ||
      ontology.classes.find((c) => c.iri === expand(item.iri || "") && c.label)?.label ||
      short(item.iri || item.id)
    );
  }
  function ids(value) {
    if (value === "*") return ["All starting terms"];
    return [].concat(value || []).map((id) => caption(source.classes.find((c) => c.id === id) || { id }));
  }
  function predicateName(iri) {
    const known = predicates().get(expand(iri));
    return known?.label || short(iri);
  }
  function leaves(path) {
    if (typeof path === "string") return path ? [path] : [];
    if (Array.isArray(path)) return path.flatMap(leaves);
    if (path.raw) return [path.raw.slice(1, -1)];
    return leaves(Object.values(path)[0]);
  }
  let predicateMap;
  function predicates() {
    if (!predicateMap) {
      predicateMap = new Map(ontology.properties.map((t) => [t.iri, t]));
      for (const field of source.properties) {
        const direct = typeof field.path === "string";
        for (const iri of leaves(field.path)) {
          const full = expand(iri);
          if (direct || !predicateMap.has(full))
            predicateMap.set(full, {
              ...predicateMap.get(full),
              iri,
              label: (direct && field.label) || predicateMap.get(full)?.label || short(iri),
              kind: direct ? field.kind : "iri"
            });
        }
      }
    }
    return predicateMap;
  }
  function connectionName(field) {
    return (
      field.label ||
      (field.target && ids(field.target)[0]) ||
      leaves(field.path).map(predicateName).join(" → ") ||
      field.id
    );
  }
  function heading() {
    const name = byId("relation-name").value.trim() || connectionName(prop);
    const title =
      prop.source && name ? ids(prop.source).join(" / ") + " → " + name : "Describe a new connection";
    byId("connection-heading").textContent = question.label || question.wording || title;
    byId("edit-heading").textContent = title;
    byId("selected-path-heading").textContent = title;
    byId("selected-property").textContent = name;
    byId("path-origin").textContent = original ? "Existing profile path" : "New path";
    byId("working-context").textContent = question.wording
      ? "You picked this question and the “" + name + "” connection."
      : "Follow each relationship from the starting record to the result.";
    if (question.suggestion?.id === original)
      byId("working-context").textContent =
        "Suggested by " + question.suggestion.model + " · " + question.suggestion.explanation;
    byId("route-origin").textContent = question.wording
      ? "Questions people ask  /  " + (question.title || "Working question")
      : "Explore connections";
    byId("question-context").hidden = !question.wording;
    byId("selected-question").textContent = question.wording || "";
    byId("working-origin").textContent = question.origin || "Entered by you";
  }
  function mark() {
    changed = true;
    heading();
  }
  function showSuggestion() {
    const available = question.suggestion && question.suggestion.id === original;
    byId("suggested-guidance").hidden = !available;
    byId("accepted-guidance").value = available ? question.suggestion.explanation : "";
  }
  function unique(label, rows) {
    const stem =
      "term-" +
      (label
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "") || "new");
    let id = stem;
    for (let n = 2; rows.some((row) => row.id === id); n++) id = stem + "-" + n;
    return id;
  }
  function open(id) {
    source = structuredClone(picked?.draft || state.profile);
    predicateMap = null;
    original = id;
    prop = source.properties.find((p) => p.id === id) || { label: "", source: "", path: "", kind: "iri" };
    byId("relation-name").value = prop.label || "";
    byId("value-kind").value = prop.kind;
    byId("apply-connection").disabled = !!state.readonly;
    byId("review-route").disabled = !!state.readonly;
    byId("connection-problem").textContent = state.readonly;
    byId("connection-problem").hidden = !state.readonly;
    slot = prop.source ? "append" : "source";
    changed = false;
    render();
    showSuggestion();
  }
  function selectConnection(id) {
    if (id && id === original) return true;
    if (changed && !window.confirm("Discard the unsaved changes to this connection?")) return false;
    open(id);
    status("");
    return true;
  }
  function selectSlot(value) {
    slot = value;
    render();
    board.querySelector('[aria-pressed="true"]')?.focus();
  }
  function dropTarget(node, target) {
    node.ondragover = (e) => {
      if (e.dataTransfer.types.includes("application/x-lodeon-term")) e.preventDefault();
    };
    node.ondrop = (e) => {
      e.preventDefault();
      e.stopPropagation();
      try {
        const { kind, iri } = JSON.parse(e.dataTransfer.getData("application/x-lodeon-term"));
        const item = vocabulary(kind).find((t) => expand(t.iri) === expand(iri));
        if (item) applyTerm(target, kind, item);
      } catch {
        status("Choose a term from this graph’s vocabulary.", true);
      }
    };
  }
  function tile(label, target, name) {
    const node = button(label, () => selectSlot(target));
    node.className = "route-tile";

    node.title = name;
    node.setAttribute("aria-label", name + " · " + label);
    node.setAttribute("aria-pressed", String(JSON.stringify(slot) === JSON.stringify(target)));
    dropTarget(node, target);
    return node;
  }
  function period(path) {
    return Array.isArray(path) ? "sequence" : typeof path === "object" ? Object.keys(path)[0] : "predicate";
  }
  function children(path) {
    if (Array.isArray(path)) return path;
    const kind = period(path);
    return kind === "inverse" ? [path.inverse] : path[kind];
  }
  function transform(path, at, fn) {
    if (!at.length) return fn(path);
    const kind = period(path);
    const parts = children(path).slice();
    parts[at[0]] = transform(parts[at[0]], at.slice(1), fn);
    if (kind === "inverse") return { inverse: parts[0] };
    return Array.isArray(path) ? parts : { [kind]: parts };
  }
  function pathAt(at) {
    return at.reduce((p, i) => children(p)[i], prop.path);
  }
  function endpointOf(path, side) {
    const kind = period(path);
    if (kind === "inverse") return endpointOf(path.inverse, side === "range" ? "domain" : "range");
    if (kind === "sequence") return endpointOf(children(path).at(side === "range" ? -1 : 0), side);
    if (kind === "alternative") {
      const endpoints = new Set(children(path).map((p) => endpointOf(p, side)));
      return endpoints.size === 1 ? [...endpoints][0] : null;
    }
    const iri = kind === "raw" ? path.raw.slice(1, -1) : path;
    return predicates().get(expand(iri))?.[side];
  }
  function edgeText(path) {
    const kind = period(path);
    if (kind === "predicate") return short(path);
    if (kind === "raw") return path.raw;
    if (kind === "inverse") return "← " + edgeText(path.inverse);
    return (
      "(" +
      children(path)
        .map(edgeText)
        .join(kind === "alternative" ? " or " : " → ") +
      ")"
    );
  }
  function editableEdge(path, at) {
    const kind = period(path);
    if (kind === "predicate" || kind === "raw")
      return tile(edgeText(path) || "Choose relationship", at, "Relationship");
    const group = el("span");
    if (kind === "inverse") group.append("← ", editableEdge(path.inverse, at.concat(0)));
    else
      children(path).forEach((part, i) => {
        if (i) group.append(kind === "alternative" ? " or " : " → ");
        group.append(editableEdge(part, at.concat(i)));
      });
    return group;
  }
  function track(editing) {
    const line = el("div");
    line.className = editing ? "kg-vertical" : "kg-track";
    const station = (name, position) => {
      const n =
        editing && position
          ? tile(name, position, position === "source" ? "Starting term" : "Destination term")
          : el("span", name);
      n.classList.add("kg-station");
      line.append(n);
    };
    station(prop.source ? ids(prop.source).join(" / ") : "Choose starting term", "source");
    const sequence = period(prop.path) === "sequence";
    const steps = sequence ? children(prop.path) : prop.path ? [prop.path] : [];
    steps.forEach((step, i) => {
      const edge = el("span");
      edge.className = "kg-edge";
      edge.append(
        editing
          ? editableEdge(step, sequence ? [i] : [])
          : el("small", edgeText(step).replace(/^[\w-]+:/, ""))
      );
      line.append(edge);
      if (i + 1 < steps.length) {
        const left = endpointOf(step, "range"),
          right = endpointOf(steps[i + 1], "domain");
        const iri = left && right && left !== right ? null : left || right;
        const cls = iri && vocabulary("classes").find((c) => expand(c.iri) === iri);
        station(cls ? caption(cls) : iri ? short(iri) : "Intermediate record");
      }
    });
    if (steps.length || editing) {
      const name = prop.target
        ? ids(prop.target).join(" / ")
        : prop.kind === "literal"
          ? predicates().get(expand(leaves(prop.path).at(-1) || ""))?.label || prop.datatype || "Value"
          : "Choose destination";
      station(name, prop.kind === "literal" ? null : "target");
    }
    return line;
  }
  function rebuild(parts, kind) {
    if (parts.length <= 1) return parts[0] || "";
    return { [kind]: parts };
  }
  function changeStep(action, delta = 0) {
    const at = slot;
    if (!Array.isArray(at)) return;
    // Include the incoming direction when moving or removing a reversed relationship.
    let branch = at.slice();
    while (branch.length && period(pathAt(branch.slice(0, -1))) === "inverse") branch.pop();
    if (action === "reverse") prop.path = transform(prop.path, branch, (p) => p.inverse || { inverse: p });
    if (action === "alternative") {
      prop.path = transform(prop.path, branch, (p) => ({ alternative: [p, ""] }));
      slot = branch.concat(1);
    } else if (action === "remove" || action === "move") {
      if (!branch.length) {
        if (action === "remove") prop.path = "";
      } else {
        const index = branch.pop();
        prop.path = transform(prop.path, branch, (parent) => {
          const parts = children(parent).slice();
          if (action === "remove") parts.splice(index, 1);
          else if (index + delta >= 0 && index + delta < parts.length)
            parts.splice(index + delta, 0, parts.splice(index, 1)[0]);
          return rebuild(parts, period(parent));
        });
      }
    }
    if (action !== "alternative") slot = "append";
    mark();
    render();
  }
  function vocabulary(kind) {
    if (kind === "properties") return Array.from(predicates().values());
    const items = new Map(ontology.classes.map((t) => [t.iri, t]));
    for (const c of source.classes) items.set(expand(c.iri), c);
    return Array.from(items.values());
  }
  function renderVocab() {
    const kind = byId("vocab-kind").value;
    const term = byId("vocab-search").value.toLowerCase();
    const panel = byId("vocab-items");
    const fragment = document.createDocumentFragment();
    let count = 0;
    for (const item of vocabulary(kind)) {
      if (!(caption(item) + " " + item.iri).toLowerCase().includes(term)) continue;
      const node = button(caption(item), () => applyTerm(slot, kind, item));
      node.className = "vocab-term";
      node.title = item.iri;
      node.append(el("code", short(item.iri)));
      node.draggable = true;
      node.ondragstart = (e) =>
        e.dataTransfer.setData("application/x-lodeon-term", JSON.stringify({ kind, iri: item.iri }));
      fragment.append(node);
      count++;
    }
    if (!count)
      fragment.append(
        el(
          "p",
          term
            ? "No matching terms."
            : "Add a known term below or register an ontology in Connection & ontologies."
        )
      );
    panel.replaceChildren(fragment);
  }
  function applyTerm(target, kind, item) {
    if (state.readonly) return;
    const isClass = target === "source" || target === "target";
    if ((kind === "classes") !== isClass) {
      status(
        isClass
          ? "Choose a starting or destination term from Terms."
          : "Choose a relationship for this step.",
        true
      );
      return;
    }
    if (isClass) {
      let c = source.classes.find((c) => expand(c.iri) === expand(item.iri));
      if (!c) {
        c = {
          id: unique(caption(item), source.classes),
          label: caption(item),
          iri: item.iri,
          role: target === "source" ? "start" : "target"
        };
        source.classes.push(c);
      }
      if (target === "source") prop.source = c.id;
      else {
        prop.target = c.id;
        if (prop.kind === "literal") prop.kind = "iri";
      }
      slot = "append";
    } else {
      if (Array.isArray(target)) prop.path = transform(prop.path, target, () => item.iri);
      else if (!prop.path) prop.path = item.iri;
      else
        prop.path = {
          sequence: [...(period(prop.path) === "sequence" ? children(prop.path) : [prop.path]), item.iri]
        };
      if (!byId("relation-name").value.trim()) byId("relation-name").value = caption(item);
      if (item.kind === "literal" && (target === "append" || !target.length)) {
        prop.kind = "literal";
        delete prop.target;
      }
      slot = prop.kind === "literal" ? "append" : "target";
    }
    byId("value-kind").value = prop.kind;
    byId("vocab-search").value = "";
    mark();
    render();
    status("");
    return true;
  }
  function render() {
    heading();
    byId("path-diagram").replaceChildren(track(false));
    const insert = tile("+ Insert step", "append", "Next relationship");
    insert.classList.add("kg-link");
    board.replaceChildren(track(true), insert);
    if (slot === "target" && prop.target)
      board.append(
        button("Clear destination", () => {
          delete prop.target;
          mark();
          render();
        })
      );
    if (Array.isArray(slot)) {
      const actions = el("div");
      actions.className = "actions";
      for (const [label, action, n] of [
        ["Reverse direction", "reverse"],
        ["Add alternative", "alternative"],
        ["Move earlier", "move", -1],
        ["Move later", "move", 1],
        ["Remove step", "remove"]
      ])
        actions.append(button(label, () => changeStep(action, n)));
      board.append(actions);
    }
    byId("vocab-kind").value = slot === "source" || slot === "target" ? "classes" : "properties";

    renderVocab();
  }
  function candidate() {
    if (!prop.source || !prop.path) throw Error("Choose a starting term and at least one relationship.");
    const name = byId("relation-name").value.trim();
    if (!name) throw Error("Give this connection a name.");
    const draft = structuredClone(source);
    const entry = { ...structuredClone(prop), label: name };
    if (original)
      Object.assign(
        draft.properties.find((p) => p.id === original),
        entry
      );
    else {
      entry.id = unique(name, draft.properties);
      draft.properties.push(entry);
    }
    return { draft, id: entry.id };
  }
  function suggested(result, entries) {
    const parts = result.steps.map((id) => entries.find((p) => p.id === id));
    const termId = (value, role) => {
      if (!value || value === "*") return value;
      const known = source.classes.find((c) => c.id === value || expand(c.iri) === value);
      if (known) return known.id;
      const term = ontology.classes.find((c) => c.iri === value);
      const label = term?.label || short(value),
        id = unique(label, source.classes);
      source.classes.push({ id, iri: value, label, role });
      return id;
    };
    open(parts.length === 1 && source.properties.some((p) => p.id === parts[0].id) ? parts[0].id : "");
    const fields = parts.map((p, index) => ({
      ...p,
      source:
        p.source === "*"
          ? "*"
          : [].concat(p.source || []).map((v) => termId(v, index === 0 ? "start" : "target")),
      target: termId(p.target, "target")
    }));
    for (let i = 1; i < fields.length; i++) {
      if (
        !fields[i - 1].target ||
        (fields[i].source !== "*" && !fields[i].source.includes(fields[i - 1].target))
      )
        throw Error(
          "These links do not share a declared intermediate term. Choose a connection or edit the path directly."
        );
    }
    if (!original) {
      const first = fields[0],
        last = fields.at(-1);
      prop = {
        label: result.label,
        source: first.source,
        path: rebuild(
          fields.flatMap((p) => (period(p.path) === "sequence" ? children(p.path) : [p.path])),
          "sequence"
        ),
        kind: last.kind || "iri"
      };
      if (last.target) prop.target = last.target;
      if (last.datatype) prop.datatype = last.datatype;
      byId("relation-name").value = prop.label;
      byId("value-kind").value = prop.kind;
      slot = "append";
    }
    render();
    return track(false);
  }
  async function review() {
    const value = candidate();
    byId("review-model-check").textContent = "";
    if (question.suggestion?.id === original)
      addGuidance(value.draft, byId("accepted-guidance").value.trim());
    const result = await request("review", { profile: value.draft });
    const field = value.draft.properties.find((p) => p.id === value.id);
    const destination = field.target
      ? ids(field.target)[0]
      : field.datatype || (field.kind === "literal" ? "a value" : "a linked record");
    byId("review-description").textContent =
      "“" +
      field.label +
      "” describes how to reach " +
      destination +
      " from " +
      ids(field.source).join(" / ") +
      ". Expand each file to inspect the effect of saving.";
    showGraphOutputReview(result);
    picked = value;
    changed = false;
    navigate("review");
  }
  function addGuidance(draft, wording) {
    if (!wording) return;
    const assistant = (draft.assistant ||= {});
    const guidance = (assistant.guidance ||= []);
    if (!guidance.includes(wording)) guidance.push(wording);
  }
  byId("stage-guidance").onclick = busy(async () => {
    const wording = byId("model-guidance").value.trim();
    if (!wording) {
      navigate("review");
      return;
    }
    if (state.readonly) throw Error(state.readonly);
    const draft = structuredClone(picked?.draft || state.profile);
    addGuidance(draft, wording);
    const result = await request("review", { profile: draft });
    picked = { draft, id: picked?.id || original };
    byId("review-description").textContent = wording;
    showGraphOutputReview(result);
    navigate("review");
  });
  byId("relation-name").oninput = mark;
  byId("value-kind").onchange = () => {
    prop.kind = byId("value-kind").value;
    if (prop.kind === "literal") {
      delete prop.target;
      slot = "append";
    }
    mark();
    render();
  };
  byId("vocab-search").oninput = byId("vocab-kind").onchange = renderVocab;
  byId("use-term").onclick = () => {
    const iri = byId("term-iri").value.trim(),
      label = byId("term-label").value.trim();
    if (!iri || !label) {
      status("Supply the name and RDF identifier for this vocabulary entry.", true);
      return;
    }
    const kind = byId("vocab-kind").value;
    if (applyTerm(slot, kind, { iri, label })) {
      byId("term-label").value = "";
      byId("term-iri").value = "";
    }
  };
  byId("review-route").onclick = busy(review);
  byId("apply-connection").onclick = busy(review);
  byId("view-rdf").onclick = () =>
    preview("RDF terms", edgeText(prop.path) + "\n\n" + leaves(prop.path).map(expand).join("\n"));
  async function save() {
    if (!picked) throw Error("Review the current connection first.");
    if (!byId("replacement").hidden && !byId("allow-replacement").checked)
      throw Error("Confirm replacement of the independently edited output to save.");
    const { draft, id } = picked;
    const result = await request("save", {
      profile: draft,
      portfolioRevision: state.portfolio?.revision,
      replaceDivergent: !byId("replacement").hidden && byId("allow-replacement").checked
    });
    state.profile = draft;
    if (result.portfolioRevision && state.portfolio) state.portfolio.revision = result.portfolioRevision;
    picked = null;
    byId("output-review").hidden = true;
    open(id);
  }
  open("");
  if (state.readonly) byId("connection-edit").inert = true;
  async function loadVocabulary() {
    if (state.hasOntologies && !ontologyRequest) {
      ontologyRequest = request("ontology")
        .then((data) => {
          ontology = data;
          predicateMap = null;
          render();
        })
        .catch((error) => {
          ontologyRequest = null;
          status(error.message, true);
        });
    }
    await ontologyRequest;
    return ontology;
  }
  return {
    dirty: () => changed || !!picked,
    staged: () => !!picked,
    selected: () => original,
    save,
    entries: () => (picked?.draft || state.profile).properties,
    connectionName,
    ids,
    select: selectConnection,
    vocabulary,
    loadVocabulary,
    suggested,
    review,
    startWithTerm(kind, item) {
      applyTerm(kind === "classes" ? "source" : "append", kind, item);
    },
    focusQuestion(value) {
      question = value;
      heading();
      showSuggestion();
    },
    rdf: () => (prop.path ? edgeText(prop.path) : "")
  };
}
