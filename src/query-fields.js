// Contextual fields for classes, paths, value selection and graph-wide builder settings.
const inspectorCollections = { class: "classes", property: "properties", datasource: "datasources" };
function inspectorEntry(designer) {
  return designer.inspectorKind === "profile"
    ? designer.graph.metadata
    : designer.graph[inspectorCollections[designer.inspectorKind]]?.find(
        (x) => x.id === designer.inspectorId
      );
}
const inspectorName = (obj) => obj?.label || obj?.id || "";
const inspectorLabels = { class: "class", property: "path", datasource: "lookup query", profile: "builder" };
const inspectorStoredValue = (s, k) => (Object.hasOwn(s, k) ? s[k] : "");
function inspectorButton(label, action, value = "", className = "ld-button", attrs = "") {
  return (
    '<button type="button" class="' +
    className +
    '" data-qbf-act="' +
    action +
    '" data-qbf-val="' +
    builderEscape(value) +
    '" ' +
    attrs +
    ">" +
    builderEscape(label) +
    "</button>"
  );
}
function inspectorLabel(label, help, id) {
  return (
    '<div class="qbf-caption">' +
    (id
      ? '<label for="' + builderEscape(id) + '">' + builderEscape(label) + "</label>"
      : "<span>" + builderEscape(label) + "</span>") +
    (help ? builderHelp(label, help) : "") +
    "</div>"
  );
}
function inspectorInput(label, key, value, help = "", options = {}) {
  const id = "qbf-" + key,
    attrs =
      'id="' +
      id +
      '" data-qbf-key="' +
      key +
      '"' +
      (options.list ? ' list="' + builderEscape(options.list) + '"' : "") +
      (options.placeholder ? ' placeholder="' + builderEscape(options.placeholder) + '"' : "");
  let control;
  if (options.rows)
    control =
      "<textarea " +
      attrs +
      ' rows="' +
      options.rows +
      '"' +
      (options.code ? ' class="qbf-code" spellcheck="false"' : "") +
      ">" +
      builderEscape(value) +
      "</textarea>";
  else if (options.choices)
    control =
      "<select " +
      attrs +
      ">" +
      options.choices
        .map((option) => {
          const [v, t] = Array.isArray(option) ? option : [option, option];
          return (
            '<option value="' +
            builderEscape(v) +
            '" ' +
            (String(value) === String(v) ? "selected" : "") +
            ">" +
            builderEscape(t) +
            "</option>"
          );
        })
        .join("") +
      "</select>";
  else
    control =
      "<input " +
      attrs +
      ' type="' +
      (options.number ? "number" : "text") +
      '" ' +
      (options.number ? 'step="any" ' : "") +
      'value="' +
      builderEscape(value) +
      '">';
  return '<div class="qbf-control">' + inspectorLabel(label, help, id) + control + "</div>";
}
function inspectorFlags(entry, flags) {
  return (
    '<div class="qbf-flags">' +
    flags
      .map(
        ([key, label, help, defaultValue]) =>
          '<div><label><input type="checkbox" data-qbf-key="' +
          key +
          '" ' +
          ((entry[key] ?? defaultValue) ? "checked" : "") +
          ">" +
          builderEscape(label) +
          "</label>" +
          builderHelp(label, help) +
          "</div>"
      )
      .join("") +
    "</div>"
  );
}
function inspectorChoices(entry, key, caption, help, options, fallback = "") {
  const current = entry[key] ?? fallback;
  return (
    '<div class="qbf-control">' +
    inspectorLabel(caption, help) +
    '<div class="qbf-choices">' +
    options
      .map(([v, l]) =>
        inspectorButton(l, "choose", key + "|" + v, "ui-segment", 'aria-pressed="' + (v === current) + '"')
      )
      .join("") +
    "</div></div>"
  );
}
function inspectorIconImage(iconClass, size = 23) {
  if (!iconClass || !/^(?:[A-Za-z][\w-]*\s*)+$/.test(iconClass)) return "";
  return (
    '<i aria-hidden="true" class="' + builderEscape(iconClass) + '" style="font-size:' + size + 'px"></i>'
  );
}
function inspectorIconGrid(designer, query = "") {
  const symbols = designer.options.icons || [];
  const featured = [
    "user",
    "book",
    "landmark",
    "map-pin",
    "music",
    "folder-tree",
    "calendar-days",
    "tags",
    "database",
    "image",
    "link",
    "globe"
  ];
  const matched = query.trim()
    ? symbols.filter((name) => name.includes(query.trim().toLowerCase().replace(/ /g, "-")))
    : featured;
  const buttons = matched
    .slice(0, 30)
    .map(
      (name) =>
        '<button type="button" class="ld-icon-button qbf-symbol" title="' +
        builderEscape(name) +
        '" aria-label="Use ' +
        builderEscape(name) +
        ' icon" data-qbf-act="icon" data-qbf-val="' +
        builderEscape("fa-solid fa-" + name) +
        '">' +
        inspectorIconImage("fa-solid fa-" + name, 20) +
        "</button>"
    );
  return buttons.length
    ? buttons.join("")
    : "<small>No matching icon. You can enter a custom icon name below.</small>";
}
function inspectorIconPicker(designer, c) {
  const current = c.icon || "";
  return (
    '<div class="qbf-control">' +
    inspectorLabel(
      "Icon",
      "The symbol shown for this class in the visual query builder. Choose a symbol or enter its Font Awesome classes."
    ) +
    '<div class="qbf-icon-current">' +
    inspectorIconImage(current, 25) +
    "<span>" +
    builderEscape(current ? current.replace(/^.*?fa-(?=[a-z0-9-]+$)/, "").replaceAll("-", " ") : "No icon") +
    "</span>" +
    inspectorButton(designer.showIcons ? "Close icon picker" : "Choose icon", "icons") +
    (current ? inspectorButton("Clear icon", "icon", "") : "") +
    "</div>" +
    (current && !inspectorIconImage(current)
      ? '<small class="qbf-hint">The preview keeps this icon name. Its symbol is unavailable in the bundled icon set.</small>'
      : "") +
    (designer.showIcons
      ? '<div class="qbf-icon-picker"><input type="search" data-qbf-icon-search placeholder="Search icons by name" aria-label="Search icons"><div class="qbf-symbols" data-qbf-symbols>' +
        inspectorIconGrid(designer) +
        "</div>" +
        inspectorInput("Icon name", "icon", current, "Custom icon class names are preserved.", {
          placeholder: "fa-solid fa-book"
        }) +
        "</div>"
      : "") +
    "</div>"
  );
}
function inspectorTranslations(entry) {
  const names = [...new Set([...Object.keys(entry.labels || {}), ...Object.keys(entry.descriptions || {})])];
  return (
    '<div class="qbf-translations"><p class="qbf-explain">Translate the name and description shown in Sparnatural. The Assistant uses the main name and description.</p>' +
    names
      .map(
        (lang) =>
          '<section><div class="qbf-line"><h4>' +
          builderEscape(lang) +
          "</h4>" +
          inspectorButton("Remove language", "remove-lang", lang) +
          "</div>" +
          '<label>Name<input data-qbf-lang="' +
          builderEscape(lang) +
          '" data-qbf-map="labels" value="' +
          builderEscape(entry.labels?.[lang] || "") +
          '"></label>' +
          '<label>Description<textarea rows="2" data-qbf-lang="' +
          builderEscape(lang) +
          '" data-qbf-map="descriptions">' +
          builderEscape(entry.descriptions?.[lang] || "") +
          "</textarea></label></section>"
      )
      .join("") +
    '<div class="qbf-line"><label>Language code<input data-qbf-language placeholder="e.g. en-GB"></label>' +
    inspectorButton("Add language", "add-lang", "", "ld-button") +
    "</div></div>"
  );
}
function inspectorIdentity(designer, o) {
  return (
    inspectorInput(
      "Name",
      "label",
      o.label || "",
      "The Assistant uses this name to find the class or path. Sparnatural can display a translation."
    ) +
    inspectorInput(
      "Description",
      "description",
      o.description || "",
      "Use a short, specific explanation of when to use this " +
        inspectorLabels[designer.inspectorKind] +
        ".",
      { rows: 2 }
    )
  );
}
function inspectorEntryId(entry) {
  return inspectorInput(
    "ID in this package",
    "id",
    entry.id,
    "An identifier for this definition. Renaming it also updates its references."
  );
}
function inspectorLookups(x) {
  return [["", "Default"], ...x.datasources.map((ds) => [ds.id, ds.id])];
}
function inspectorClassSettings(designer, c, tab) {
  if (tab === "Translations") return inspectorTranslations(c);
  if (tab === "Use as")
    return (
      inspectorChoices(
        c,
        "role",
        "Use as",
        "Starting classes can begin queries. A target is reached by a path. Facets and intermediate classes describe how this class is used in the graph.",
        [
          ["start", "Starting class"],
          ["target", "Target"],
          ["facet", "Facet"],
          ["technical", "Intermediate class"]
        ],
        "start"
      ) +
      inspectorFlags(c, [
        [
          "visible",
          "Visible in Sparnatural",
          "Include this class when generating visible shapes. The all-classes setting includes it regardless.",
          true
        ],
        ["deactivated", "Deactivate shape", "Mark this class shape as inactive in Sparnatural.", false]
      ]) +
      '<div class="qbf-pair">' +
      inspectorInput(
        "Display order",
        "order",
        inspectorStoredValue(c, "order"),
        "Lower numbers appear first.",
        { number: true }
      ) +
      inspectorInput(
        "Property for display names",
        "defaultLabelProperty",
        c.defaultLabelProperty || "",
        "The predicate used for names of instances of this class. Leave empty to inherit the builder default.",
        { list: "qbf-predicates" }
      ) +
      "</div>" +
      inspectorEntryId(c)
    );
  return (
    inspectorIdentity(designer, c) +
    inspectorIconPicker(designer, c) +
    inspectorInput("Class IRI", "iri", c.iri || "", "Use a full IRI or a name with a declared prefix.", {
      list: "qbf-class-terms"
    })
  );
}
function pathExpressionKind(path) {
  return typeof path === "string"
    ? "step"
    : Array.isArray(path)
      ? "sequence"
      : Object.keys(path || {})[0] || "step";
}
function pathExpressionChildren(path) {
  const mode = pathExpressionKind(path);
  return Array.isArray(path) ? path : ["sequence", "alternative"].includes(mode) ? path[mode] : [];
}
function pathExpressionAt(p, indexes) {
  for (const index of indexes) {
    const mode = pathExpressionKind(p);
    p = mode === "inverse" ? p.inverse : pathExpressionChildren(p)[index];
  }
  return p;
}
function replacePathExpression(field, address, replacement) {
  if (!address.length) {
    field.path = replacement;
    return;
  }
  const parent = pathExpressionAt(field.path, address.slice(0, -1)),
    index = address.at(-1);
  if (pathExpressionKind(parent) === "inverse") parent.inverse = replacement;
  else pathExpressionChildren(parent)[index] = replacement;
}
const pathExpressionAddress = (s) => (s ? String(s).split(".").map(Number) : []);
function inspectorTermName(x, term) {
  const vocabulary = x.ontologyProperties?.find((t) => t.iri === term || t.iri === builderExpand(x, term));
  return vocabulary?.label || String(term || "Choose a relationship").replace(/^.*[/#:]/, "") || term;
}
function inspectorSources(designer, p) {
  const all = p.source === "*",
    origins = [].concat(p.source || []);
  return (
    '<div class="qbf-control">' +
    inspectorLabel(
      "Offered from",
      "Choose the classes that offer this path. All classes also covers classes added later."
    ) +
    '<label class="qbf-check"><input type="checkbox" data-qbf-source="*" ' +
    (all ? "checked" : "") +
    ">All classes</label>" +
    (all
      ? ""
      : '<div class="qbf-sources">' +
        designer.graph.classes
          .map(
            (c) =>
              '<label class="qbf-check"><input type="checkbox" data-qbf-source="' +
              builderEscape(c.id) +
              '" ' +
              (origins.includes(c.id) ? "checked" : "") +
              ">" +
              builderEscape(inspectorName(c)) +
              "</label>"
          )
          .join("") +
        "</div>") +
    "</div>"
  );
}
function inspectorPropertySettings(designer, p, tab) {
  if (tab === "Translations") return inspectorTranslations(p);
  if (tab === "Offered from")
    return (
      inspectorSources(designer, p) +
      inspectorFlags(p, [
        [
          "optional",
          "Allow optional matches",
          "Allow the query to keep a result that has no value on this path."
        ],
        ["negation", "Allow exclusion", "Allow a query to exclude results that match this path."],
        ["deactivated", "Deactivate this path", "Mark this path as inactive in Sparnatural."]
      ]) +
      inspectorInput(
        "Display order",
        "order",
        inspectorStoredValue(p, "order"),
        "Lower numbers appear first.",
        { number: true }
      ) +
      inspectorEntryId(p)
    );
  if (tab === "Value requirements")
    return (
      (p.kind === "literal"
        ? inspectorInput(
            "Datatype",
            "datatype",
            p.datatype || "",
            "The RDF datatype of a matching value, such as xsd:string or xsd:date.",
            { list: "qbf-datatypes" }
          )
        : inspectorChoices(
            p,
            "kind",
            "Resource type",
            "Choose which RDF resources this path may return.",
            [
              ["iri", "IRI"],
              ["blankOrIRI", "IRI or blank node"]
            ],
            "iri"
          )) +
      inspectorInput(
        "Required RDF class",
        "class",
        p.class || "",
        "Optionally constrain each matching resource to this RDF class.",
        {
          list: "qbf-class-terms"
        }
      ) +
      '<div class="qbf-pair">' +
      inspectorInput(
        "Minimum number of values",
        "minCount",
        inspectorStoredValue(p, "minCount"),
        "Minimum number of matching values per source.",
        { number: true }
      ) +
      inspectorInput(
        "Minimum value",
        "minInclusive",
        inspectorStoredValue(p, "minInclusive"),
        "Inclusive lower bound for matching values.",
        { number: true }
      ) +
      inspectorInput(
        "Maximum value",
        "maxInclusive",
        inspectorStoredValue(p, "maxInclusive"),
        "Inclusive upper bound for matching values.",
        { number: true }
      ) +
      "</div>"
    );
  if (tab === "Value selection")
    return (
      inspectorChoices(
        p,
        "widget",
        "How should people choose a value?",
        "Choose the interaction Sparnatural offers at this end of the path.",
        [
          ["", "Builder default"],
          ["search", "Text search"],
          ["autocomplete", "Autocomplete"],
          ["list", "List"],
          ["year", "Year"],
          ["number", "Number"],
          ["nonSelectable", "No value picker"]
        ]
      ) +
      '<div class="qbf-lookup-choice">' +
      inspectorInput(
        "Suggestions from",
        "datasource",
        p.datasource || "",
        "A reusable SPARQL lookup supplies the choices for a list or autocomplete.",
        { choices: inspectorLookups(designer.graph) }
      ) +
      '<div class="qbf-line">' +
      (p.datasource ? inspectorButton("Edit lookup", "edit-lookup", p.datasource) : "") +
      inspectorButton("New lookup", "new-lookup") +
      "</div></div>"
    );
  return (
    inspectorIdentity(designer, p) +
    inspectorInput(
      "Role",
      "role",
      p.role || "",
      "Use label when this path provides a display name. Other role names are kept for the Assistant.",
      { list: "qbf-roles" }
    )
  );
}
function inspectorProfileSettings(designer, tab) {
  const x = designer.graph,
    meta = x.metadata,
    defaults = meta.defaults;
  if (tab === "Prefixes") {
    const rows = Object.entries(x.prefixes)
      .map(
        ([key, uri]) =>
          '<div class="qbf-prefix"><input aria-label="Prefix" data-qbf-prefix="' +
          builderEscape(key) +
          '" data-qbf-part="name" value="' +
          builderEscape(key) +
          '"><input aria-label="Namespace IRI" data-qbf-prefix="' +
          builderEscape(key) +
          '" data-qbf-part="uri" value="' +
          builderEscape(uri) +
          '">' +
          inspectorButton("Remove", "prefix-remove", key) +
          "</div>"
      )
      .join("");
    return (
      '<p class="qbf-explain">Prefixes let you write short names for graph terms. Each name expands to the IRI beside it.</p><div class="qbf-prefixes">' +
      rows +
      "</div>" +
      inspectorButton("Add prefix", "prefix-add", "", "ld-button")
    );
  }
  if (tab === "Lookup queries")
    return (
      '<div class="qbf-lookup-index"><p class="qbf-explain">These reusable SPARQL queries supply choices in Sparnatural.</p>' +
      x.datasources
        .map((ds) => inspectorButton(ds.id, "edit-lookup", ds.id, "ld-button ui-list-row qbf-lookup"))
        .join("") +
      inspectorButton("New lookup", "new-lookup", "", "ld-button") +
      "</div>"
    );
  if (tab === "Assistant guidance")
    return inspectorInput(
      "Instructions for using these paths",
      "guidance",
      x.guidance.join("\n"),
      "The Assistant receives these notes with the generated schema. Write one instruction per line.",
      { rows: 6 }
    );
  return (
    inspectorInput("Title", "title", meta.title, "Name of this graph description in the generated files.") +
    inspectorInput(
      "Description",
      "description",
      meta.description,
      "Explain which classes and paths this builder covers.",
      {
        rows: 3
      }
    ) +
    inspectorInput(
      "Default label property",
      "defaultLabelProperty",
      defaults.defaultLabelProperty || "",
      "How the builder finds a name for a record, unless a class overrides it.",
      { list: "qbf-predicates" }
    ) +
    inspectorInput(
      "Shapes supplied to Sparnatural",
      "shapeScope",
      defaults.shapeScope || "",
      "By default only visible starting classes get outgoing paths. Choose all classes to include paths on target, facet and intermediate classes too.",
      {
        choices: [
          ["", "Default · visible starting classes"],
          ["start", "Visible starting classes"],
          ["all", "All classes"]
        ]
      }
    ) +
    '<p class="qbf-hint">Source format version ' +
    builderEscape(meta.schemaVersion) +
    " · supported source format</p>"
  );
}
function inspectorLookupSettings(designer, entry) {
  const users = designer.graph.properties.filter((p) => p.datasource === entry.id);
  return (
    inspectorEntryId(entry) +
    inspectorInput(
      "SPARQL query",
      "queryString",
      entry.queryString || "",
      "The list or autocomplete uses this query to offer values. Keep the placeholders required by the widget.",
      { rows: 7, code: true }
    ) +
    '<p class="qbf-hint">' +
    (users.length
      ? "Used by " + builderEscape(users.map(inspectorName).join(", ")) + "."
      : "Available to assign to any path under Suggestions from.") +
    "</p>"
  );
}
function inspectorDatalists(x) {
  const list = (id, values) =>
    '<datalist id="' +
    id +
    '">' +
    [...new Map(values.filter((v) => v[0]).map((v) => [v[0], v])).values()]
      .map(([v, l]) => '<option value="' + builderEscape(v) + '">' + builderEscape(l || v) + "</option>")
      .join("") +
    "</datalist>";
  const props = x.properties.filter((p) => typeof p.path === "string").map((p) => [p.path, p.label]);
  const terms = (x.ontologyProperties || []).map((t) => [t.iri, t.label]);
  return (
    list("qbf-predicates", [...props, ...terms]) +
    list(
      "qbf-class-terms",
      [...x.classes, ...(x.ontologyClasses || [])].map((c) => [c.iri, c.label])
    ) +
    list(
      "qbf-datatypes",
      [
        "xsd:string",
        "xsd:integer",
        "xsd:decimal",
        "xsd:date",
        "xsd:gYear",
        "xsd:dateTime",
        "xsd:boolean",
        "rdf:langString"
      ].map((v) => [v])
    ) +
    list("qbf-roles", [["label"]])
  );
}
// Selection is local to the inspector. Opening it never edits the canvas.
function builderCloseInspector(designer) {
  delete designer.inspectorView;
  delete designer.lookupOrigin;
  delete designer.fieldSuggestion;
  delete designer.confirmRemoval;
  designer.settingsOpen = false;
}
function builderOpenInspector(designer, kind, id = "", tab = "") {
  builderCloseInspector(designer);
  designer.inspectorKind = kind;
  designer.inspectorId = id;
  designer.showIcons = false;
  designer.inspectorView = kind === "property" && tab === "Value selection" ? "target" : kind;
  designer.settingsOpen = kind === "profile";
  designer.inspectorTab =
    {
      Connection: "Path",
      Languages: "Translations",
      Availability: "Offered from",
      "Use in queries": "Use as"
    }[tab] || tab;
}
function inspectorInspectTabs(designer) {
  return (
    {
      class: ["Appearance", "Use as", "Translations"],
      property: ["Path", "Offered from", "Translations"],
      target: ["Value selection", "Value requirements"],
      profile: ["General", "Prefixes", "Assistant guidance", "Lookup queries"],
      datasource: []
    }[designer.inspectorView] || []
  );
}
function builderInspector(designer) {
  if (designer.settingsOpen && !designer.inspectorView) builderOpenInspector(designer, "profile");
  const view = designer.inspectorView,
    kind = designer.inspectorKind,
    entry = view && inspectorEntry(designer);
  if (!entry) return "";
  const tabs = inspectorInspectTabs(designer);
  const tab = tabs.includes(designer.inspectorTab) ? designer.inspectorTab : tabs[0];
  const panel =
    kind === "class"
      ? inspectorClassSettings(designer, entry, tab)
      : kind === "property"
        ? inspectorPropertySettings(designer, entry, tab)
        : kind === "profile"
          ? inspectorProfileSettings(designer, tab)
          : inspectorLookupSettings(designer, entry);
  const suggest = {
    class: "Suggest description and icon",
    property: "Suggest description",
    target: "Suggest value selection",
    datasource: "Suggest lookup query",
    profile: "Suggest Assistant guidance"
  }[view];
  const offerSuggestion = kind !== "profile" || tab === "Assistant guidance";
  const s = designer.fieldSuggestion;
  const review = s
    ? '<section class="qbf-proposal"><strong>' +
      builderEscape(s.model) +
      " · suggestion</strong>" +
      Object.entries(s.values)
        .map(
          ([key, value]) =>
            '<div class="qbf-proposed">' +
            (s.selected
              ? '<label class="qbf-check"><input type="checkbox" data-qbf-suggestion="' +
                builderEscape(key) +
                '"' +
                (s.selected.includes(key) ? " checked" : "") +
                ">"
              : "<span>") +
            builderEscape(
              {
                description: "Description",
                icon: "Icon",
                widget: "Value selection",
                queryString: "Lookup query",
                guidance: "Assistant guidance"
              }[key] || key
            ) +
            (s.selected ? "</label>" : "</span>") +
            "<div>" +
            (key === "icon" ? inspectorIconImage(value) + " " : "") +
            builderEscape([].concat(value).join("\n")) +
            "</div></div>"
        )
        .join("") +
      '<div class="qbf-actions">' +
      inspectorButton(
        s.selected ? "Apply selected" : "Apply suggestion",
        "apply",
        "",
        "ld-button kg-primary",
        s.selected && !s.selected.length ? "disabled" : ""
      ) +
      inspectorButton("Dismiss", "discard") +
      "</div></section>"
    : "";
  const title =
    kind === "profile"
      ? "Designer settings"
      : { class: "Class", property: "Path", target: "Value selection", datasource: "Lookup query" }[view] +
        " · " +
        inspectorName(entry);
  const back = view === "datasource" && designer.lookupOrigin ? "Back" : "Close";
  const question =
    designer.options.onQuestion && view === "property" && tab === "Path"
      ? builderButton("Create a competency question from this path", "question", entry.id, "ld-button")
      : "";
  return (
    '<section class="qbf-details" aria-label="' +
    builderEscape(title) +
    '" data-qbf-editor><div class="qbf-inspector-heading"><h3>' +
    builderEscape(title) +
    "</h3>" +
    inspectorButton(back, "close") +
    "</div>" +
    inspectorDatalists(designer.graph) +
    (tabs.length
      ? '<div class="qbf-tabs" aria-label="Properties">' +
        tabs
          .map((t) => inspectorButton(t, "tab", t, "ui-segment", 'aria-pressed="' + (t === tab) + '"'))
          .join("") +
        "</div>"
      : "") +
    '<div class="qbf-panel">' +
    panel +
    '</div><div class="qbf-actions">' +
    (offerSuggestion
      ? designer.options.onSuggest
        ? inspectorButton(
            designer.suggesting ? "Suggesting…" : suggest + " with AI",
            "suggest",
            "",
            "ld-button",
            designer.suggesting ? "disabled" : ""
          )
        : ""
      : "") +
    question +
    (kind === "class" || kind === "datasource"
      ? inspectorButton(
          kind === "class" ? "Delete class from package" : "Remove lookup query",
          "delete-check",
          "",
          "ld-button qbf-remove"
        )
      : "") +
    "</div>" +
    review +
    (designer.confirmRemoval
      ? '<div class="qbf-delete"><p>Remove ' +
        builderEscape(inspectorName(entry)) +
        " from this package?</p>" +
        inspectorButton("Remove", "delete", "", "ld-button") +
        " " +
        inspectorButton("Keep", "keep") +
        "</div>"
      : "") +
    "</section>"
  );
}
function inspectorChanged(designer, redraw = false) {
  builderChanged(designer);
  if (redraw) builderRender(designer);
  else builderRefreshDrawing(designer);
}
function idFromPathLabel(label) {
  return (
    String(label || "")
      .trim()
      .replace(/[^a-zA-Z0-9]+([a-zA-Z0-9]?)/g, (_, next) => next.toUpperCase())
      .replace(/^[^A-Za-z_]+/, "") || "entry"
  );
}
function inspectorReferences(x, kind, id) {
  return kind === "class"
    ? x.properties.filter((p) => p.target === id || [].concat(p.source).includes(id))
    : kind === "datasource"
      ? x.properties.filter((p) => p.datasource === id)
      : [];
}
function inspectorDeletionRefs(designer, id) {
  const refs = inspectorReferences(designer.graph, designer.inspectorKind, id);
  if (designer.inspectorKind === "class") return [...new Set([...refs, ...canvasUsesClass(designer, id)])];
  return refs;
}
function inspectorRename(designer, entry, value) {
  const id = value.trim(),
    old = entry.id;
  if (id === old) return true;
  if (
    !/^[A-Za-z_][\w-]*$/.test(id) ||
    designer.graph[inspectorCollections[designer.inspectorKind]].some((v) => v.id === id)
  ) {
    designer.options.report("Use a unique ID beginning with a letter or underscore.");
    return false;
  }
  const refs = inspectorReferences(designer.graph, designer.inspectorKind, old);
  if (designer.inspectorKind === "class") {
    for (const p of refs) {
      if (p.target === old) p.target = id;
      if (Array.isArray(p.source)) p.source = p.source.map((k) => (k === old ? id : k));
      else if (p.source === old) p.source = id;
    }
    if (designer.sourceClassId === old) designer.sourceClassId = id;
    for (const node of designer.drawing?.nodes || [])
      if (node.type === "class" && node.id === old) node.id = id;
  } else if (designer.inspectorKind === "datasource") for (const p of refs) p.datasource = id;
  else if (designer.inspectorKind === "property" && designer.pathId === old) designer.pathId = id;
  entry.id = designer.inspectorId = id;
  canvasRenamed(designer, designer.inspectorKind, old, id);
  return true;
}
function inspectorDefaultQuery(designer) {
  const used = designer.graph.properties.filter((p) => p.datasource === designer.inspectorId);
  const c =
    used.length && used.every((p) => p.target === used[0].target)
      ? designer.graph.classes.find((v) => v.id === used[0].target)
      : null;
  const label =
    c?.defaultLabelProperty || designer.graph.metadata.defaults.defaultLabelProperty || "rdfs:label";
  const prefixFor = (term) => String(term).split(":")[0];
  const iri = (v) => (/^(https?:|urn:)/.test(v) ? "<" + v + ">" : v);
  const terms = [label, ...(c ? [c.iri] : [])];
  const prefixes = [...new Set(terms.map(prefixFor))]
    .filter((k) => Object.hasOwn(designer.graph.prefixes, k))
    .map((k) => "PREFIX " + k + ": <" + designer.graph.prefixes[k] + ">");
  return prefixes
    .concat([
      "SELECT DISTINCT ?uri ?label WHERE {",
      "  ?domain $type $domain .",
      "  ?domain $property ?uri .",
      ...(c ? ["  ?uri a " + iri(c.iri) + " ."] : []),
      "  ?uri " + iri(label) + " ?label .",
      ...(used.some((p) => p.widget === "autocomplete")
        ? ['  FILTER(CONTAINS(LCASE(STR(?label)), LCASE("$key")))']
        : []),
      "}",
      "ORDER BY ?label",
      "LIMIT 50"
    ])
    .join("\n");
}
async function inspectorSuggestion(designer) {
  if (designer.suggesting || !designer.options.onSuggest) return;
  const entry = inspectorEntry(designer),
    view = designer.inspectorView,
    tab = designer.inspectorTab,
    revision = designer.edits;
  designer.suggesting = true;
  builderRender(designer);
  try {
    const result = await designer.options.onSuggest(view, structuredClone(entry));
    if (
      result &&
      entry === inspectorEntry(designer) &&
      view === designer.inspectorView &&
      tab === designer.inspectorTab &&
      revision === designer.edits
    ) {
      designer.fieldSuggestion = { ...result, selected: Object.keys(result.values).length > 1 ? [] : null };
    }
  } catch (error) {
    designer.options.report(error.message);
  } finally {
    designer.suggesting = false;
    builderRender(designer);
  }
}
function builderFieldAction(a, v, designer) {
  const e = inspectorEntry(designer);
  if (!e) return;
  if (a === "close") {
    inspectorBack(designer);
    builderRender(designer);
    return;
  }
  if (a === "new-lookup" || a === "edit-lookup") {
    const origin = designer.inspectorView === "target" ? { path: e.id } : { settings: true };
    const id =
      a === "edit-lookup"
        ? v
        : builderUnique(
            designer.graph.datasources.map((ds) => ds.id),
            origin.path ? idFromPathLabel(inspectorName(e) + " lookup") : "lookup"
          );
    if (a === "new-lookup") {
      designer.graph.datasources.push({ id, type: "sparql", queryString: "" });
      if (origin.path) e.datasource = id;
    }
    builderOpenInspector(designer, "datasource", id);
    designer.lookupOrigin = origin;
    designer.settingsOpen = !!origin.settings;
    if (a === "new-lookup") {
      inspectorEntry(designer).queryString = inspectorDefaultQuery(designer);
      inspectorChanged(designer, true);
    } else builderRender(designer);
    return;
  }
  if (a === "tab") {
    designer.inspectorTab = v;
    designer.fieldSuggestion = null;
    builderRender(designer);
    return;
  }
  if (a === "icons") {
    designer.showIcons = !designer.showIcons;
    builderRender(designer);
    return;
  }
  if (a === "icon") {
    if (v) e.icon = v;
    else delete e.icon;
    designer.showIcons = false;
    return inspectorChanged(designer, true);
  }

  if (a === "choose") {
    const [k, value] = v.split("|");
    if (value) e[k] = value;
    else delete e[k];
    return inspectorChanged(designer, true);
  }
  if (a === "add-lang") {
    const lang = designer.host.querySelector("[data-qbf-language]")?.value.trim();
    if (!/^[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*$/.test(lang || ""))
      return designer.options.report("Enter a language code such as en or de-AT.");
    if (Object.hasOwn(e.labels || {}, lang) || Object.hasOwn(e.descriptions || {}, lang))
      return designer.options.report("That language is already listed.");
    (e.labels ??= {})[lang] = e.label || e.id;
    inspectorChanged(designer, true);
    return;
  }
  if (a === "remove-lang") {
    for (const k of ["labels", "descriptions"])
      if (e[k]) {
        delete e[k][v];
        if (!Object.keys(e[k]).length) delete e[k];
      }
    return inspectorChanged(designer, true);
  }
  if (a === "prefix-add") {
    const key = builderUnique(Object.keys(designer.graph.prefixes), "ns");
    designer.graph.prefixes[key] = "";
    inspectorChanged(designer, true);
    designer.host.querySelector('[data-qbf-prefix="' + key + '"][data-qbf-part="uri"]')?.focus();
    return;
  }
  if (a === "prefix-remove") {
    const used = inspectorUsesPrefix(designer.graph, v);
    if (used)
      return designer.options.report(
        "This prefix is used by " + used + ". Update the referenced term first."
      );
    delete designer.graph.prefixes[v];
    return inspectorChanged(designer, true);
  }
  if (a === "suggest") return inspectorSuggestion(designer);
  if (a === "apply") {
    if (!designer.fieldSuggestion) return;
    const suggestion = designer.fieldSuggestion;
    for (const key of suggestion.selected ?? Object.keys(suggestion.values)) {
      if (key === "guidance") designer.graph.guidance = suggestion.values[key];
      else e[key] = suggestion.values[key];
      delete suggestion.values[key];
    }
    if (Object.keys(suggestion.values).length) suggestion.selected = [];
    else designer.fieldSuggestion = null;
    return inspectorChanged(designer, true);
  }
  if (a === "discard") {
    designer.fieldSuggestion = null;
    builderRender(designer);
    return;
  }
  if (a === "delete-check") {
    const refs = inspectorDeletionRefs(designer, e.id);
    if (refs.length)
      return designer.options.report(
        "Used by " + refs.slice(0, 4).map(inspectorName).join(", ") + ". Reassign these paths before removal."
      );
    designer.confirmRemoval = true;
    builderRender(designer);
    return;
  }
  if (a === "keep") {
    designer.confirmRemoval = false;
    builderRender(designer);
    return;
  }
  if (a === "delete") {
    if (!designer.confirmRemoval || inspectorDeletionRefs(designer, e.id).length) return;
    designer.graph[inspectorCollections[designer.inspectorKind]] = designer.graph[
      inspectorCollections[designer.inspectorKind]
    ].filter((v) => v !== e);
    if (designer.inspectorKind === "class") {
      if (designer.drawing?.nodes)
        designer.drawing.nodes = designer.drawing.nodes.filter((n) => n.type !== "class" || n.id !== e.id);
      if (designer.sourceClassId === e.id) designer.sourceClassId = designer.graph.classes[0]?.id || "";
      builderCloseInspector(designer);
    } else inspectorBack(designer);
    inspectorChanged(designer, true);
  }
}
function inspectorBack(designer) {
  const origin = designer.lookupOrigin;
  if (origin?.settings) builderOpenInspector(designer, "profile", "", "Lookup queries");
  else if (origin?.path && designer.graph.properties.some((p) => p.id === origin.path))
    builderOpenInspector(designer, "property", origin.path, "Value selection");
  else builderCloseInspector(designer);
}
function inspectorUsesPrefix(x, prefix) {
  // References in free-form queries are significant too. A user can change them explicitly first.
  const parts = [...x.classes, ...x.properties, ...x.datasources, x.metadata.defaults];
  return (
    parts.find((obj) => JSON.stringify(obj).includes(prefix + ":"))?.id ||
    ((x.metadata.defaults.defaultLabelProperty || "").startsWith(prefix + ":")
      ? "the default label property"
      : "")
  );
}
function builderFieldInput(element, designer, type) {
  const e = inspectorEntry(designer);
  if (!e) return;
  if (element.hasAttribute("data-qbf-icon-search")) {
    const host = element.parentElement.querySelector("[data-qbf-symbols]");
    if (host) host.innerHTML = inspectorIconGrid(designer, element.value);
    return;
  }
  const source = element.dataset.qbfSource;
  if (source !== undefined) {
    if (type !== "change") return;
    if (source === "*")
      e.source = element.checked ? "*" : designer.sourceClassId || designer.graph.classes[0]?.id || "";
    else {
      const next = [].concat(e.source || []).filter((k) => k && k !== source);
      if (element.checked) next.push(source);
      if (!next.length) {
        element.checked = true;
        return designer.options.report("Choose at least one source class.");
      }
      e.source = next.length === 1 ? next[0] : next;
    }
    return inspectorChanged(designer, true);
  }
  const map = element.dataset.qbfMap;
  if (map) {
    (e[map] ??= {})[element.dataset.qbfLang] = element.value;
    return inspectorChanged(designer);
  }
  if (element.hasAttribute("data-qbf-prefix")) {
    const old = element.dataset.qbfPrefix;
    if (element.dataset.qbfPart === "uri") {
      designer.graph.prefixes[old] = element.value.trim();
      return inspectorChanged(designer);
    }
    if (type !== "change") return;
    const key = element.value.trim();
    if (key === old) return;
    if (
      !/^[A-Za-z_][\w-]*$/.test(key) ||
      ["__proto__", "constructor", "prototype"].includes(key) ||
      Object.hasOwn(designer.graph.prefixes, key) ||
      inspectorUsesPrefix(designer.graph, old)
    ) {
      element.value = old;
      return designer.options.report(
        "Use a new prefix name. Reassign any terms that still use the current prefix first."
      );
    }
    designer.graph.prefixes[key] = designer.graph.prefixes[old];
    delete designer.graph.prefixes[old];
    return inspectorChanged(designer, true);
  }
  const key = element.dataset.qbfKey;
  if (!key) return;
  if (element.tagName === "SELECT" && type !== "change") return;
  if (element.type === "checkbox" && type !== "change") return;
  if (key === "id") {
    if (type !== "change") return;
    if (!inspectorRename(designer, e, element.value)) {
      element.value = e.id;
      return;
    }
    element.value = e.id;
    if (designer.inspectorKind !== "property") return inspectorChanged(designer, true);
    // The change fires on blur, between pointerdown and click on the toolbar.
    // Keep that button mounted while refreshing the active path's ID.
  } else if (key === "guidance")
    designer.graph.guidance = element.value
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
  else {
    const target =
      ["shapeScope", "defaultLabelProperty"].includes(key) && designer.inspectorKind === "profile"
        ? e.defaults
        : e;
    const val =
      element.type === "checkbox"
        ? element.checked
        : element.type === "number" && element.value !== ""
          ? Number(element.value)
          : element.value;
    if (
      val === "" &&
      !["title", "description", "iri", "queryString", "label", "defaultLabelProperty"].includes(key)
    )
      delete target[key];
    else if (
      val === "" &&
      ["description", "label", "defaultLabelProperty"].includes(key) &&
      designer.inspectorKind !== "profile"
    )
      delete target[key];
    else target[key] = val;
  }
  if (key === "label" || key === "id") {
    const panel = element.closest("[data-qbf-editor]"),
      title = (designer.inspectorKind === "class" ? "Class" : "Path") + " · " + inspectorName(e);
    if (panel) {
      panel.querySelector("h3").textContent = title;
      panel.setAttribute("aria-label", title);
    }
  }
  inspectorChanged(designer, element.tagName === "SELECT");
}

function bindPathFields(designer) {
  designer.host.addEventListener("change", (event) => {
    const field = event.target;
    if (!field.matches("[data-qbf-suggestion]") || !designer.fieldSuggestion) return;
    const picked = [...designer.host.querySelectorAll("[data-qbf-suggestion]:checked")].map(
      (input) => input.dataset.qbfSuggestion
    );
    designer.fieldSuggestion.selected = picked;
    designer.host.querySelector('[data-qbf-act="apply"]').disabled = !picked.length;
  });
  designer.host.addEventListener("click", (event) => {
    const b = event.target.closest("[data-qbf-act]");
    if (!b) return;
    builderFieldAction(b.dataset.qbfAct, b.dataset.qbfVal, designer);
  });
  for (const ev of ["input", "change"])
    designer.host.addEventListener(ev, (event) => {
      if (event.target.closest("[data-qbf-editor]")) builderFieldInput(event.target, designer, ev);
    });
}
