const explorerPropertyLabels = {
  labelProperties: "Record name",
  descriptionProperties: "Description",
  typeProperties: "Record type",
  predicateLabelProperties: "Relationship name",
  typeLabelProperties: "Type name in the popup"
};
const explorerLimitLabels = {
  defaultDepth: "Initial distance",
  maxDepth: "Maximum distance",
  maxNodes: "Records per view",
  maxEdgesPerNode: "Links per record"
};
const explorerColors = [
  ["nodeColors", "iri", "Named record"],
  ["nodeColors", "blank", "Unnamed record"],
  ["nodeColors", "literal", "Text or number"],
  ["edgeColors", "default", "Link"],
  ["edgeColors", "incoming", "Incoming link"],
  ["edgeColors", "outgoing", "Outgoing link"]
];
function explorerShortIri(iri) {
  return iri.split(/[/#]/).filter(Boolean).at(-1) || iri;
}

function createExplorerDialogs(dialog, { config, update, remove, post, conflict }) {
  const { escape, button, field, line } = graphSettingsUi;
  const body = dialog.querySelector("[data-explorer-fields]");
  const footer = dialog.querySelector(".dialog-footer");
  let form = {},
    apply,
    extra,
    propertyNames;
  const cancel = button("Cancel", "cancel");
  function error(message) {
    const alert = body.querySelector("[data-settings-error]");
    alert.textContent = message;
    alert.hidden = false;
  }
  function show(title, explanation, content, actions, accept, more) {
    dialog.querySelector(".heading h2").textContent = title;
    body.innerHTML =
      (explanation ? '<p class="small block">' + escape(explanation) + "</p>" : "") +
      content +
      '<p role="alert" data-settings-error hidden></p>';
    footer.innerHTML = actions;
    apply = accept;
    extra = more;
    if (!dialog.open) dialog.showModal();
  }
  function applyDraft() {
    dialog.close();
    update();
  }
  const applyButtons = () => cancel + button("Apply to draft", "apply", "", "ld-button primary");
  function limits() {
    const descriptions = {
      defaultDepth: "Default depth recorded for an expansion request.",
      maxDepth: "Upper bound for the requested depth.",
      maxNodes: "Maximum records returned for a view.",
      maxEdgesPerNode: "Maximum links followed per record."
    };
    const keys = Object.keys(explorerLimitLabels);
    form = Object.fromEntries(keys.map((key) => [key, config()[key]]));
    show(
      "Expansion limits",
      "The record and link limits bound each request. Depth settings are saved in the package. The current Explorer loads one hop per expansion.",
      keys
        .map((key) => field(key, explorerLimitLabels[key], form[key], descriptions[key], "number"))
        .join(""),
      applyButtons(),
      () => {
        const numbers = Object.fromEntries(keys.map((key) => [key, Number(form[key])]));
        if (
          Object.values(numbers).some((v) => !Number.isSafeInteger(v) || v < 1) ||
          numbers.defaultDepth > numbers.maxDepth
        )
          return error(
            "Use positive whole numbers. The initial distance must fit within the maximum distance."
          );
        Object.assign(config(), numbers);
        applyDraft();
      }
    );
  }
  function pickerColor(value) {
    const context = document.createElement("canvas").getContext("2d");
    context.fillStyle = value;
    context.fillRect(0, 0, 1, 1);
    return (
      "#" +
      Array.from(context.getImageData(0, 0, 1, 1).data.slice(0, 3), (c) =>
        c.toString(16).padStart(2, "0")
      ).join("")
    );
  }
  function slug(text) {
    return text
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "");
  }
  function scheme(adding) {
    const e = config(),
      currentId = e.defaultColorScheme,
      current = e.colorSchemes[currentId];
    form = { id: adding ? "" : currentId, label: adding ? "" : current.label };
    const controls = explorerColors.map(([group, key, label]) => {
      const value = current[group][key] || "";
      form[key] = value;
      const optional = key === "incoming" || key === "outgoing";
      return `<div class="fieldline"><div class="fl"><label for="gx-color-${key}">${label}</label></div><div class="explorer-color-pair">
        <input type="color" aria-label="Pick color for ${label.toLowerCase()}" data-color-picker="${key}" value="${pickerColor(value || current.edgeColors.default)}">
        <input id="gx-color-${key}" data-setting-field="${key}" data-color-text="${key}" value="${escape(value)}" placeholder="${optional ? "Use link color" : "#0072B2"}"></div></div>`;
    });
    const canRemove = !adding && Object.keys(e.colorSchemes).length > 1;
    const actions =
      (canRemove ? button("Remove scheme", "remove-scheme", "", "ld-button ui-danger") : "") + applyButtons();
    show(
      adding ? "Add color scheme" : "Edit color scheme",
      "Pick a color or enter its CSS value. Leave either direction empty to use the link color.",
      '<div class="editor-grid">' +
        field("label", "Scheme name", form.label, "The name shown when choosing colors for this graph.") +
        field(
          "id",
          "Scheme ID",
          form.id,
          "This key identifies the scheme in the package. Leave blank on a new scheme to use its name."
        ) +
        '</div><h3>Records</h3><div class="explorer-color-grid">' +
        controls.slice(0, 3).join("") +
        '</div><h3>Links</h3><div class="explorer-color-grid">' +
        controls.slice(3).join("") +
        "</div>",
      actions,
      () => {
        const label = form.label.trim(),
          id = form.id.trim() || slug(label);
        if (!label) return error("Enter a scheme name.");
        if ((adding || id !== currentId) && !/^[A-Za-z][A-Za-z0-9_-]*$/.test(id))
          return error(
            "Choose a scheme ID beginning with a letter and containing letters, numbers, underscores or hyphens."
          );
        const others = Object.entries(e.colorSchemes).filter(([key]) => adding || key !== currentId);
        if (others.some(([key, s]) => key === id || s.label === label))
          return error("Use a different name and ID for each scheme.");
        const colorScheme = { label, nodeColors: {}, edgeColors: {} };
        for (const [group, key, name] of explorerColors) {
          const value = form[key].trim();
          if (!value && (key === "incoming" || key === "outgoing")) continue;
          if (!/^(?:#[0-9a-f]{3,8}|[a-z][a-z0-9-]*|(?:rgba?|hsla?)\([^\r\n]+\))$/i.test(value))
            return error("Enter a CSS color for " + name.toLowerCase() + ".");
          colorScheme[group][key] = value;
        }
        if (!adding && id !== currentId) delete e.colorSchemes[currentId];
        Object.defineProperty(e.colorSchemes, id, {
          value: colorScheme,
          enumerable: true,
          writable: true,
          configurable: true
        });
        e.defaultColorScheme = id;
        applyDraft();
      },
      (action) => {
        if (action !== "remove-scheme" || !canRemove) return;
        const nextId = Object.keys(e.colorSchemes).find((key) => key !== currentId);
        show(
          "Remove " + current.label + "?",
          "",
          `<p>After saving, the default scheme will be ${escape(e.colorSchemes[nextId].label)}.</p>`,
          cancel + button("Remove scheme", "apply", "", "ld-button ui-danger"),
          () => {
            delete e.colorSchemes[currentId];
            e.defaultColorScheme = nextId;
            applyDraft();
          }
        );
      }
    );
  }
  function validIri(input) {
    try {
      return (
        /^https?:\/\/[^/?#\s]+(?:[/?#]|$)/i.test(input) &&
        !/[\s<>]/.test(input) &&
        Boolean(new URL(input).hostname)
      );
    } catch {
      return false;
    }
  }
  async function properties(key) {
    const target = key === "typeLabelProperties" ? config().nodePopup : config();
    const values = [...target[key]];
    form = {};
    let query = "";
    function insertNames() {
      const list = body.querySelector("#gx-ontology-properties");
      if (!list || !propertyNames) return;
      const options = document.createDocumentFragment();
      for (const row of propertyNames) options.append(new Option(row.label, row.iri));
      list.replaceChildren(options);
    }
    function draw() {
      show(
        explorerPropertyLabels[key],
        "",
        "<p>Choose a property from the ontology or enter its full HTTP(S) IRI. Put the preferred property first.</p>" +
          values
            .map((iri, i) =>
              line(
                explorerShortIri(iri),
                iri,
                '<div class="tools">' +
                  (i ? button("Move up", "term-up", i) : "") +
                  button("Remove", "term-remove", i, "ld-button ui-danger") +
                  "</div>"
              )
            )
            .join("") +
          `<div class="fieldline"><label for="gx-property">Property IRI</label><input id="gx-property" list="gx-ontology-properties" value="${escape(query)}"><datalist id="gx-ontology-properties"></datalist></div>` +
          button("Add property", "term-add"),
        cancel + button("Apply order", "apply", "", "ld-button primary"),
        () => {
          target[key] = values;
          applyDraft();
        },
        (action, position) => {
          query = body.querySelector("#gx-property").value.trim();
          if (action === "term-add") {
            if (!validIri(query) || values.includes(query))
              return error("Enter a distinct HTTP or HTTPS property IRI with a host.");
            values.push(query);
            query = "";
          } else if (action === "term-up") {
            const i = Number(position);
            [values[i - 1], values[i]] = [values[i], values[i - 1]];
          } else if (action === "term-remove") values.splice(Number(position), 1);
          else return;
          draw();
        }
      );
      insertNames();
    }
    draw();
    if (propertyNames) return;
    try {
      const data = await post("ontology-properties");
      propertyNames = data.properties;
      insertNames();
    } catch (failure) {
      if (failure.status === 409) conflict();
      else if (dialog.open && body.querySelector("#gx-property")) error(failure.message);
    }
  }
  function popupField(position) {
    const rows = config().nodePopup.properties;
    const row =
      position === ""
        ? { label: "", id: "", predicate: "", maxValues: 1, link: true }
        : rows[Number(position)];
    form = { ...row, link: row.link ? "yes" : "no" };
    const deleteAction =
      position === "" ? "" : button("Remove detail", "remove-detail", "", "ld-button ui-danger");
    show(
      position === "" ? "Add a record detail" : row.label,
      "Choose the property readers see when opening a record.",
      '<div class="editor-grid">' +
        field("label", "Display name", row.label, "Shown beside the values in the popup.") +
        field(
          "id",
          "Detail ID",
          row.id,
          "Unique key for this detail. Leave blank to generate it from the display name."
        ) +
        "</div>" +
        field(
          "predicate",
          "Property IRI",
          row.predicate,
          "The full HTTP or HTTPS IRI of the property whose values you want to show."
        ) +
        field("maxValues", "Maximum values", row.maxValues, "How many values fit in this row?", "number") +
        field("link", "Linked records", form.link, "Make record identifiers clickable.", "select", [
          ["yes", "Clickable"],
          ["no", "Plain text"]
        ]),
      deleteAction + applyButtons(),
      () => {
        const label = form.label.trim(),
          predicate = form.predicate.trim(),
          maxValues = Number(form.maxValues);
        if (!label || !validIri(predicate) || !Number.isSafeInteger(maxValues) || maxValues < 1)
          return error(
            "Enter a display name, an HTTP or HTTPS property IRI with a host and a positive whole-number limit."
          );
        const others = rows.filter((_, i) => String(i) !== position).map((r) => r.id);
        const base = slug(label) || "detail";
        let id = form.id.trim() || base;
        if (!form.id.trim()) for (let n = 2; others.includes(id); n++) id = base + "-" + n;
        if (others.includes(id)) return error("Use a different ID for each detail.");
        const entry = { id, label, predicate, maxValues, link: form.link === "yes" };
        if (position === "") rows.push(entry);
        else rows[Number(position)] = entry;
        applyDraft();
      },
      (action) => {
        if (action === "remove-detail" && position !== "") {
          rows.splice(Number(position), 1);
          applyDraft();
        }
      }
    );
  }
  function confirmRemoval() {
    show(
      "Remove Explorer settings?",
      "",
      "<p>Saving this change removes the Explorer configuration for this graph from the open package.</p>",
      cancel + button("Remove settings", "apply", "", "ld-button ui-danger"),
      () => {
        dialog.close();
        remove();
      }
    );
  }
  dialog.addEventListener("input", (event) => {
    const el = event.target;
    if (el.dataset.colorPicker) {
      const key = el.dataset.colorPicker;
      body.querySelector(`[data-color-text="${key}"]`).value = form[key] = el.value;
    } else if (el.dataset.settingField) {
      form[el.dataset.settingField] = el.value;
      if (el.dataset.colorText && CSS.supports("color", el.value))
        body.querySelector(`[data-color-picker="${el.dataset.colorText}"]`).value = pickerColor(el.value);
    }
  });
  dialog.addEventListener("click", (event) => {
    const target = event.target.closest("[data-setting-action]");
    if (!target) return;
    const { settingAction: action, settingValue: value } = target.dataset;
    if (action === "cancel") dialog.close();
    else if (action === "apply") apply();
    else extra?.(action, value);
  });
  return { limits, scheme, properties, popupField, confirmRemoval };
}
