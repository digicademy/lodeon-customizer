// The editable document is the package's profile.yml. Keep authoring state in this tab until Save.
(() => {
  const $ = (id) => document.getElementById(id);
  const state = JSON.parse($("designer").dataset.state);
  const profile = state.profile;
  let active = profile.classes[0]?.id;
  let fieldId = null;
  let dirty = false;
  let terms = { classes: [], properties: [] };
  let discoveryRequest = 0;
  let previewRequest = 0;
  const classes = () => profile.classes;
  const properties = () => profile.properties;
  const current = () => classes().find((c) => c.id === active);
  const sourceIds = (p) => (p.source === "*" ? classes().map((c) => c.id) : [].concat(p.source));
  const el = (tag, text, css) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (css) node.className = css;
    return node;
  };
  function notice(text, error = false) {
    $("profile-status").textContent = text;
    $("profile-status").className = text ? "feedback " + (error ? "error" : "success") : "";
  }
  function changed() {
    dirty = true;
    $("output-review").hidden = true;
    $("allow-replacement").checked = false;
    $("save-state").textContent = "Unsaved changes";
    $("save-profile").disabled = Boolean(state.readonly);
  }
  function control(title, value, handle, options) {
    const label = el("label", title);
    const input = el(
      Array.isArray(options) ? "select" : options === "long" ? "textarea" : "input",
      null,
      "ld-metadata-input"
    );
    if (Array.isArray(options)) {
      options.forEach((item) => {
        const [key, name] = Array.isArray(item) ? item : [item, item];
        input.add(new Option(name, key));
      });
    }
    if (input.tagName === "TEXTAREA") input.rows = 3;
    input.value = value ?? "";
    input.addEventListener(input.tagName === "SELECT" ? "change" : "input", () => {
      handle(input.value, input);
      changed();
    });
    label.append(input);
    return label;
  }
  function button(label, action, css = "ld-button") {
    const b = el("button", label, css);
    b.type = "button";
    b.onclick = action;
    return b;
  }
  function group(...nodes) {
    const result = el("div", null, "actions");
    result.append(...nodes);
    return result;
  }
  function move(list, from, to) {
    if (to < 0 || to >= list.length || from < 0) return;
    list.splice(to, 0, list.splice(from, 1)[0]);
    if (list === classes() || list.some((entry) => "order" in entry))
      list.forEach((entry, i) => {
        entry.order = i + 1;
      });
    changed();
    render();
  }
  function draggable(node, type, value) {
    node.draggable = true;
    node.ondragstart = (event) => {
      event.stopPropagation();
      event.dataTransfer.setData("application/x-lodeon-profile", JSON.stringify({ type, value }));
    };
  }
  function drop(node, accept) {
    node.classList.add("profile-drop");
    node.ondragover = (event) => {
      if (!event.dataTransfer.types.includes("application/x-lodeon-profile")) return;
      event.preventDefault();
      event.stopPropagation();
      node.classList.add("drag-over");
    };
    node.ondragleave = () => node.classList.remove("drag-over");
    node.ondrop = (event) => {
      event.preventDefault();
      event.stopPropagation();
      node.classList.remove("drag-over");
      const payload = event.dataTransfer.getData("application/x-lodeon-profile");
      if (payload) accept(JSON.parse(payload));
    };
  }
  function newId(label, entries) {
    let stem = label.replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-+|-+$/g, "") || "item";
    if (!/^[a-z]/i.test(stem)) stem = "item-" + stem;
    let id = stem;
    for (let n = 2; entries.some((entry) => entry.id === id); ++n) id = stem + "-" + n;
    return id;
  }
  function display(term) {
    return term.label && term.label !== term.iri
      ? term.label
      : term.iri.split(/[#/:]/).filter(Boolean).pop() || term.iri;
  }
  function addClass(term) {
    const existing = term && classes().find((c) => expand(c.iri) === term.iri);
    if (existing) {
      selectClass(existing.id);
      return;
    }
    const label = term ? display(term) : "New class";
    const c = {
      id: newId(term ? label : "class", classes()),
      label,
      iri: term?.iri || "",
      role: "start",
      order: classes().length + 1
    };
    classes().push(c);
    changed();
    selectClass(c.id);
    if (!term) $("class-detail").querySelector("input")?.select();
  }
  function addField(term) {
    if (!current()) {
      notice("Select a class first.", true);
      return;
    }
    const label = term ? display(term) : "New field";
    const p = {
      id: newId(term ? label : "field", properties()),
      label,
      source: active,
      path: term?.iri || "",
      kind: term?.kind || "literal"
    };
    properties().push(p);
    fieldId = p.id;
    changed();
    render();
  }
  function selectClass(id) {
    active = id;
    fieldId = null;
    render();
  }
  function expand(value) {
    const colon = value.indexOf(":");
    const prefix = value.slice(0, colon);
    return colon >= 0 && profile.prefixes[prefix] ? profile.prefixes[prefix] + value.slice(colon + 1) : value;
  }
  async function request(action, data = {}) {
    const res = await fetch(location.pathname, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, revision: state.revision, ...data })
    });
    const result = await res.json();
    if (!res.ok) throw Error(result.message || "Could not complete this request.");
    return result;
  }
  function disclosure(title, ...items) {
    const details = el("details", null, "designer-fields");
    details.append(el("summary", title), ...items);
    return details;
  }
  function optional(entry, key, title, options) {
    return control(
      title,
      entry[key],
      (v, input) => {
        if (v === "") delete entry[key];
        else if (options === "number") {
          input.setCustomValidity(Number.isFinite(Number(v)) ? "" : "Enter a number.");
          if (Number.isFinite(Number(v))) entry[key] = Number(v);
        } else entry[key] = v;
      },
      options
    );
  }
  function flag(entry, key, title) {
    return control(
      title,
      key in entry ? String(entry[key]) : "",
      (v) => {
        if (!v) delete entry[key];
        else entry[key] = v === "true";
      },
      [
        ["", "Default"],
        ["true", "Yes"],
        ["false", "No"]
      ]
    );
  }
  function dictionary(owner, key, title, nameLabel, valueLabel) {
    const container = el("div", null, "designer-fields");
    const rows = Object.entries(owner[key] || {});
    function draw() {
      container.replaceChildren();
      rows.forEach((row, i) => {
        const set = (at, value, input) => {
          row[at] = value;
          const duplicate = rows.some((r, j) => j !== i && r[0] === row[0]);
          input.setCustomValidity(duplicate ? "Choose a unique name." : "");
          if (!duplicate) owner[key] = Object.fromEntries(rows);
        };
        container.append(
          group(
            control(nameLabel, row[0], (v, input) => set(0, v, input)),
            control(valueLabel, row[1], (v, input) => set(1, v, input)),
            button("Remove", () => {
              rows.splice(i, 1);
              owner[key] = Object.fromEntries(rows);
              changed();
              draw();
            })
          )
        );
      });
      container.append(
        button("Add " + nameLabel.toLowerCase(), () => {
          rows.push(["", ""]);
          draw();
        })
      );
    }
    draw();
    return disclosure(title, container);
  }
  function identifier(entry, entries) {
    const label = el("label", "Stable ID"),
      input = el("input", null, "ld-metadata-input");
    input.value = entry.id;
    input.oninput = () => input.setCustomValidity("");
    input.onchange = () => {
      const value = input.value.trim();
      if (
        !/^[A-Za-z_][A-Za-z0-9_-]*$/.test(value) ||
        entries.some((other) => other !== entry && other.id === value)
      ) {
        input.setCustomValidity("Use a unique ID with letters, digits, underscores or hyphens.");
        input.reportValidity();
        return;
      }
      if (entries === classes()) {
        for (const p of properties()) {
          if (p.target === entry.id) p.target = value;
          if (p.source === entry.id) p.source = value;
          if (Array.isArray(p.source)) p.source = p.source.map((id) => (id === entry.id ? value : id));
        }
        active = value;
      } else fieldId = value;
      entry.id = value;
      changed();
      renderClasses();
    };
    label.append(input);
    return label;
  }
  function translations(entry) {
    return [
      dictionary(entry, "labels", "Translated names", "Language", "Name"),
      dictionary(entry, "descriptions", "Translated descriptions", "Language", "Description")
    ];
  }
  function sourceSelector(p) {
    const panel = el("fieldset");
    panel.append(el("legend", "Available on"));
    function add(title, checked, toggle) {
      const label = el("label", null, "check"),
        input = el("input");
      input.type = "checkbox";
      input.checked = checked;
      input.onchange = () => {
        toggle(input.checked);
        changed();
        render();
      };
      label.append(input, document.createTextNode(title));
      panel.append(label);
    }
    add("All classes", p.source === "*", (on) => {
      p.source = on ? "*" : active;
    });
    if (p.source !== "*")
      classes().forEach((c) =>
        add(c.label, sourceIds(p).includes(c.id), (on) => {
          const ids = on ? [...sourceIds(p), c.id] : sourceIds(p).filter((id) => id !== c.id);
          if (ids.length) p.source = ids.length === 1 ? ids[0] : ids;
        })
      );
    return panel;
  }
  function datasources() {
    const box = el("div", null, "designer-stack"),
      entries = profile.datasources ?? [];
    function draw() {
      box.replaceChildren();
      entries.forEach((ds, i) =>
        box.append(
          control("Datasource ID", ds.id, (v) => {
            properties()
              .filter((p) => p.datasource === ds.id)
              .forEach((p) => {
                p.datasource = v;
              });
            ds.id = v;
          }),
          control(
            "SPARQL search query",
            ds.queryString,
            (v) => {
              ds.queryString = v;
            },
            "long"
          ),
          button("Remove datasource", () => {
            if (properties().some((p) => p.datasource === ds.id)) {
              notice("Choose another datasource for the fields using this one first.", true);
              return;
            }
            entries.splice(i, 1);
            changed();
            draw();
          })
        )
      );
      box.append(
        button("Add datasource", () => {
          profile.datasources = entries;
          entries.push({ id: newId("search", entries), type: "sparql", queryString: "" });
          changed();
          draw();
        })
      );
    }
    draw();
    return disclosure("Search datasources", box);
  }
  function renderClasses() {
    const container = $("class-list");
    container.replaceChildren();
    if (!classes().length) container.append(el("p", "Add a class or pick one from Discover.", "hint"));
    classes().forEach((c, i) => {
      const row = el("div", null, "designer-item");
      row.setAttribute("aria-current", String(c.id === active));
      row.append(
        button(c.label || c.id, () => selectClass(c.id), "class-name"),
        button("↑", () => move(classes(), i, i - 1)),
        button("↓", () => move(classes(), i, i + 1))
      );
      row.querySelectorAll("button")[1].ariaLabel = "Move " + c.label + " up";
      row.querySelectorAll("button")[2].ariaLabel = "Move " + c.label + " down";
      draggable(row, "class", c.id);
      drop(row, (item) => {
        if (item.type === "class")
          move(
            classes(),
            classes().findIndex((x) => x.id === item.value),
            i
          );
        if (item.type === "suggested-class") addClass(item.value);
        if (item.type === "property") {
          active = c.id;
          addField(item.value);
        }
      });
      container.append(row);
    });
  }
  function pathEditor(path, update) {
    const node = el("div", null, "designer-fields");
    const mode =
      typeof path === "string" ? "predicate" : Array.isArray(path) ? "sequence" : Object.keys(path)[0];
    const parts = Array.isArray(path) ? path : path[mode];
    const modes = [
      ["predicate", "Predicate"],
      ["sequence", "Sequence"],
      ["alternative", "Alternative"],
      ["inverse", "Inverse"]
    ];
    if (mode === "raw") modes.push(["raw", "IRI expression"]);
    node.append(
      control(
        "Path",
        mode,
        (next) => {
          const child = mode === "predicate" ? path : Array.isArray(parts) ? parts[0] || "" : parts;
          update(
            next === "predicate"
              ? typeof child === "string"
                ? child
                : ""
              : next === "inverse"
                ? { inverse: child }
                : { [next]: [child, ""] }
          );
          render();
        },
        modes
      )
    );
    if (mode === "predicate" || mode === "raw") {
      node.append(
        control("Predicate IRI or prefix:name", mode === "raw" ? parts : path, (v) =>
          update(mode === "raw" ? { raw: v } : v)
        )
      );
    } else if (mode === "inverse") {
      node.append(pathEditor(parts, (v) => update({ inverse: v })));
    } else {
      const commit = () => update(Array.isArray(path) ? parts : { [mode]: parts });
      parts.forEach((part, i) => {
        const item = el("div", null, "designer-stack");
        const shift = (n) => {
          if (i + n < 0 || i + n >= parts.length) return;
          parts.splice(i + n, 0, parts.splice(i, 1)[0]);
          commit();
          changed();
          render();
        };
        item.append(
          pathEditor(part, (v) => {
            parts[i] = v;
            commit();
          }),
          group(
            button("Move up", () => shift(-1)),
            button("Move down", () => shift(1)),
            button("Remove step", () => {
              parts.splice(i, 1);
              commit();
              changed();
              render();
            })
          )
        );
        node.append(item);
      });
      node.append(
        button("Add path step", () => {
          parts.push("");
          commit();
          changed();
          render();
        })
      );
    }
    drop(node, (item) => {
      if (item.type !== "property") return;
      if (mode === "predicate" && !path) update(item.value.iri);
      else if (mode === "sequence" || mode === "alternative") {
        parts.push(item.value.iri);
        update({ [mode]: parts });
      } else update([path, item.value.iri]);
      changed();
      render();
    });
    return node;
  }
  function renderField(p) {
    const box = el("div", null, "designer-fields");
    box.append(
      control("Field name", p.label, (v) => {
        p.label = v;
      }),
      control(
        "Description",
        p.description,
        (v) => {
          p.description = v;
        },
        "long"
      ),
      pathEditor(p.path, (v) => {
        p.path = v;
      }),
      control(
        "Values",
        p.kind,
        (v) => {
          p.kind = v;
          if (v === "literal") delete p.target;
          render();
        },
        [
          ["literal", "Text or number"],
          ["iri", "Linked resource"],
          ["blankOrIRI", "Blank node or linked resource"]
        ]
      )
    );
    if (p.kind !== "literal") {
      const target = control(
        "Target class",
        p.target || "",
        (v) => {
          if (v) p.target = v;
          else delete p.target;
          render();
        },
        [["", "Any resource"], ...classes().map((c) => [c.id, c.label])]
      );
      const socket = el("div", "Drop a class here to connect it", "connection-target");
      drop(socket, (item) => {
        if (item.type === "class") {
          p.target = item.value;
          changed();
          render();
        }
      });
      box.prepend(target, socket);
    }
    box.append(
      control(
        "Search widget",
        p.widget || "",
        (v) => {
          if (v) p.widget = v;
          else delete p.widget;
        },
        [["", "Default"], ...["search", "autocomplete", "nonSelectable", "list", "number", "year"]]
      ),
      disclosure(
        "Field settings",
        identifier(p, properties()),
        sourceSelector(p),
        optional(p, "datatype", "Datatype IRI"),
        optional(p, "class", "Class constraint IRI"),
        optional(p, "datasource", "Search datasource", [
          ["", "Default"],
          ...(profile.datasources || []).map((ds) => ds.id)
        ]),
        optional(p, "role", "Field role"),
        optional(p, "order", "Display order", "number"),
        optional(p, "minCount", "Minimum count", "number"),
        optional(p, "minInclusive", "Minimum value", "number"),
        optional(p, "maxInclusive", "Maximum value", "number"),
        flag(p, "optional", "Allow optional matches"),
        flag(p, "negation", "Allow negation"),
        flag(p, "deactivated", "Deactivate field"),
        ...translations(p)
      ),
      group(
        button("Preview values", () =>
          run("preview", { classIri: current().iri, path: p.path, prefixes: profile.prefixes })
        ),
        button("Remove field", () => {
          if (!confirm("Remove this field from the profile, including every source class that uses it?"))
            return;
          properties().splice(properties().indexOf(p), 1);
          fieldId = null;
          changed();
          render();
        })
      )
    );
    return box;
  }
  function renderDetail() {
    const box = $("class-detail"),
      c = current();
    box.replaceChildren();
    if (!c) {
      box.append(el("p", "Choose a class to describe its fields and connections.", "hint"));
      return;
    }
    box.append(
      control("Class name", c.label, (v) => {
        c.label = v;
        renderClasses();
      }),
      control("Class IRI", c.iri, (v) => {
        c.iri = v;
      }),
      control(
        "Description",
        c.description,
        (v) => {
          c.description = v;
        },
        "long"
      ),
      control(
        "Role",
        c.role || "start",
        (v) => {
          c.role = v;
        },
        ["start", "target", "facet", "technical"]
      ),
      disclosure(
        "Class settings",
        identifier(c, classes()),
        optional(c, "defaultLabelProperty", "Label predicate"),
        optional(c, "icon", "Icon name"),
        optional(c, "order", "Display order", "number"),
        flag(c, "visible", "Visible"),
        flag(c, "deactivated", "Deactivate class"),
        ...translations(c)
      )
    );
    const fields = el("div", null, "designer-fields");
    fields.append(
      group(
        el("h3", "Fields and connections"),
        button("Add field", () => addField())
      )
    );
    drop(fields, (item) => {
      if (item.type === "property") addField(item.value);
    });
    const visibleFields = properties().filter((p) => sourceIds(p).includes(active));
    visibleFields.forEach((p, i) => {
      const row = el("div", null, "designer-item");
      row.append(
        button(
          p.label || p.id,
          () => {
            fieldId = fieldId === p.id ? null : p.id;
            render();
          },
          "field-name"
        )
      );
      const linked = classes().find((c) => c.id === p.target);
      if (linked) {
        const target = button("→ " + linked.label, () => selectClass(linked.id), "ld-button");
        target.ariaLabel = "Open target class " + linked.label;
        row.append(target);
      }
      for (const [symbol, step] of [
        ["↑", -1],
        ["↓", 1]
      ]) {
        const adjacent = visibleFields[i + step],
          b = button(symbol, () =>
            move(properties(), properties().indexOf(p), properties().indexOf(adjacent))
          );
        b.disabled = !adjacent;
        b.ariaLabel = "Move " + p.label + (step < 0 ? " up" : " down");
        row.append(b);
      }
      draggable(row, "field", p.id);
      drop(row, (item) => {
        if (item.type === "field")
          move(
            properties(),
            properties().findIndex((x) => x.id === item.value),
            properties().indexOf(p)
          );
        if (item.type === "class") {
          p.target = item.value;
          p.kind = "iri";
          fieldId = p.id;
          changed();
          render();
        }
        if (item.type === "property") addField(item.value);
      });
      fields.append(row);
      if (p.id === fieldId) fields.append(renderField(p));
    });
    box.append(
      fields,
      group(
        button("Remove class", () => {
          if (
            properties().some((p) => p.target === c.id || (p.source !== "*" && sourceIds(p).includes(c.id)))
          ) {
            notice("Remove or reassign the fields that use this class first.", true);
            return;
          }
          if (confirm("Remove this class from the profile?")) {
            classes().splice(classes().indexOf(c), 1);
            changed();
            selectClass(classes()[0]?.id);
          }
        })
      )
    );
  }
  async function run(action, data) {
    const serial = ++previewRequest;
    try {
      $("query-area").open = true;
      $("sample-result").textContent = "Querying…";
      const result = await request(action, data);
      if (serial !== previewRequest) return;
      $("query").value = result.query;
      const box = $("sample-result");
      box.replaceChildren();
      if ("boolean" in result) {
        box.textContent = String(result.boolean);
        return;
      }
      if (!result.rows.length) {
        box.textContent = "No matching rows.";
        return;
      }
      const table = el("table"),
        header = el("tr");
      result.variables.forEach((v) => header.append(el("th", v)));
      table.append(header);
      result.rows.forEach((r) => {
        const row = el("tr");
        result.variables.forEach((v) => row.append(el("td", r[v]?.value || "")));
        table.append(row);
      });
      box.append(table);
    } catch (e) {
      if (serial === previewRequest) $("sample-result").textContent = e.message;
    }
  }
  function renderTerms() {
    const type = $("term-kind").value,
      box = $("term-list"),
      filter = $("find-term").value.toLowerCase();
    const matches = terms[type].filter((t) => (t.iri + " " + t.label).toLowerCase().includes(filter));
    box.replaceChildren();
    matches.slice(0, 100).forEach((t) => {
      const row = el("div", null, "designer-item");
      row.append(button(display(t), () => (type === "classes" ? addClass(t) : addField(t)), "term-name"));
      row.title = t.iri;
      draggable(row, type === "classes" ? "suggested-class" : "property", t);
      box.append(row);
    });
    if (matches.length > 100) box.append(el("p", "Filter to see more matches.", "hint"));
  }
  async function discover() {
    const serial = ++discoveryRequest;
    try {
      const result = await request("ontology", {});
      if (serial !== discoveryRequest) return;
      terms = result;
      $("term-kind").value = terms.classes.length ? "classes" : "properties";
      $("term-source").textContent =
        "Ontology declarations · " +
        terms.classes.length +
        " classes · " +
        terms.properties.length +
        " properties. Click or drag to add.";
      renderTerms();
    } catch (e) {
      if (serial === discoveryRequest) notice(e.message, true);
    }
  }
  function render() {
    renderClasses();
    renderDetail();
    $("profile-count").textContent = classes().length + " classes · " + properties().length + " fields";
  }
  drop($("class-list"), (item) => {
    if (item.type === "suggested-class") addClass(item.value);
  });
  $("new-class").onclick = () => addClass();
  $("ontology").onclick = discover;
  $("find-term").oninput = renderTerms;
  $("term-kind").onchange = renderTerms;
  $("run-query").onclick = () => run("query", { query: $("query").value });
  $("advanced").append(
    control("Profile title", profile.title, (v) => {
      profile.title = v;
    }),
    control(
      "Description",
      profile.description,
      (v) => {
        profile.description = v;
      },
      "long"
    ),
    control(
      "Assistant guidance · one instruction per line",
      (profile.assistant?.guidance || []).join("\n"),
      (v) => {
        (profile.assistant ||= {}).guidance = v.split("\n").filter(Boolean);
      },
      "long"
    ),
    control("Default label predicate", profile.defaults?.defaultLabelProperty, (v) => {
      (profile.defaults ||= {}).defaultLabelProperty = v;
    }),
    control(
      "Fields in the visual query builder",
      profile.defaults?.shapeScope || "start",
      (v) => {
        (profile.defaults ||= {}).shapeScope = v;
      },
      [
        ["start", "Show fields on start classes"],
        ["all", "Show fields on all classes"]
      ]
    ),
    dictionary(profile, "prefixes", "Namespace prefixes", "Prefix", "Namespace IRI"),
    datasources()
  );
  $("save-profile").onclick = async () => {
    const invalid = $("designer").querySelector(":invalid");
    if (invalid) {
      invalid.reportValidity();
      return;
    }
    $("designer").inert = true;
    try {
      const replaceDivergent = !$("output-review").hidden && $("allow-replacement").checked;
      if (!replaceDivergent) {
        const review = await request("review", { profile });
        if (review.files.some((file) => file.divergent)) {
          showGraphOutputReview(review);
          notice("Review the files and confirm replacement before saving.");
          return;
        }
      }
      const result = await request("save", { profile, replaceDivergent });
      $("output-review").hidden = true;
      state.revision = result.revision;
      dirty = false;
      $("save-profile").disabled = true;
      $("save-state").textContent = "Saved in the local package";
      notice("Saved profile.yml, assistant-schema.json and sparnatural.ttl.");
    } catch (e) {
      notice(e.message, true);
    } finally {
      $("designer").inert = false;
    }
  };
  window.addEventListener("beforeunload", (event) => {
    if (dirty) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
  $("save-profile").disabled = Boolean(state.readonly) || !state.hasSource;
  $("save-state").textContent =
    state.readonly || "Save to generate the Assistant and visual query builder files.";
  render();
  if (state.readonly) {
    document.querySelectorAll(".designer-grid, #advanced").forEach((n) => (n.inert = true));
  }
  async function openSection() {
    const [section, value] = location.hash.slice(1).split("/");
    if (section === "class" && classes().some((c) => c.id === decodeURIComponent(value))) {
      active = decodeURIComponent(value);
      fieldId = null;
      render();
    } else if (section === "search") {
      const details = $("advanced").closest("details");
      details.open = true;
      details.scrollIntoView();
    } else if (section === "new-class" && !state.readonly) {
      $("new-class").click();
    } else if (["ontology", "term", "relationship"].includes(section)) {
      await discover();
      $("term-kind").value = section === "relationship" ? "properties" : "classes";
      $("find-term").value = value ? decodeURIComponent(value) : "";
      $("find-term").dispatchEvent(new Event("input"));
    }
  }
  openSection();
  window.addEventListener("hashchange", openSection);
})();
