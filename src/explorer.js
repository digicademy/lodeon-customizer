(() => {
  const root = document.getElementById("explorer-workbench");
  const controls = document.getElementById("explorer-settings");
  const footer = document.getElementById("explorer-footer");
  const form = document.getElementById("explorer-save");
  const note = document.getElementById("footnote");
  const { escape, section, button, choices, choice, line } = graphSettingsUi;
  let saved = JSON.parse(root.dataset.state);
  let draft = structuredClone(saved.settings);
  let complete = saved.complete;
  let revision = saved.revision;
  let panel = "Neighborhood";
  let saving = false;
  const draftKey = "explorer/" + saved.key;
  const post = graphAuthoringPost(saved.key, () => revision, "explorer");
  const live = createExplorerLive(document.getElementById("explorer-live"), post);
  const dialogs = createExplorerDialogs(document.getElementById("explorer-dialog"), {
    config: () => draft,
    update: changed,
    remove() {
      draft = null;
      complete = false;
      changed();
    },
    post,
    conflict
  });
  const panels = ["Neighborhood", "Labels & colors", "Record popup"];
  const flags = {
    includeLiterals: "Text and numbers",
    includeBlankNodes: "Unnamed records",
    showTypes: "Record types",
    showPredicateLabels: "Relationship labels"
  };
  function dirty() {
    return JSON.stringify(draft) !== JSON.stringify(saved.settings);
  }
  function conflict() {
    window.workspaceDrafts.conflict(() => {
      window.workspaceDrafts.remove(draftKey);
      location.reload();
    });
  }
  function changed() {
    if (dirty()) window.workspaceDrafts.set(draftKey, { settings: draft, complete, panel, revision });
    else window.workspaceDrafts.remove(draftKey);
    draw();
  }
  function neighborhood() {
    const directions = [
      ["incoming", "Incoming"],
      ["both", "Both directions"],
      ["outgoing", "Outgoing"]
    ];
    const detail = {
      incoming: "Show records that point to the selected record.",
      both: "Show records on either end of its links.",
      outgoing: "Follow links from the selected record to their targets."
    };
    return (
      section(
        "Which connections should open?",
        choices(
          "Direction of links",
          directions
            .map(([id, label]) => choice(label, "direction", id, draft.defaultDirection === id))
            .join("")
        ) +
          `<p class="small snug">${detail[draft.defaultDirection]}</p>` +
          line(
            "Expansion limits",
            draft.maxNodes + " records · " + draft.maxEdgesPerNode + " links per record",
            button("Adjust limits", "limits", "", "ld-button", "pencil")
          ),
        "The Explorer loads immediate neighbors of each resource you open. A click on a neighbor expands the graph from there."
      ) +
      section(
        "What appears in the view?",
        choices(
          "Visible elements",
          Object.entries(flags)
            .map(([id, label]) => choice(label, "flag", id, draft[id], "chip ui-filter"))
            .join("")
        ) +
          '<p class="small snug">The current Explorer shows available record types in the popup even when Record types is off.</p>'
      ) +
      `<div class="setting-actions">${button("Remove Explorer settings", "remove", "", "ld-button ui-danger")}</div>`
    );
  }
  function propertyLine(key, label, values) {
    return line(
      label,
      values.map(explorerShortIri).join(" → ") || "No property selected",
      button("Edit", "properties", key, "ld-button", "pencil")
    );
  }
  function colors() {
    const scheme = draft.colorSchemes[draft.defaultColorScheme];
    const swatches = explorerColors
      .filter(([group, key]) => Object.hasOwn(scheme[group], key))
      .map(
        ([group, key, label]) =>
          `<li><svg width="15" height="15" aria-hidden="true"><rect width="15" height="15" fill="${escape(scheme[group][key])}"/></svg>${escape(label)}</li>`
      )
      .join("");
    return (
      section(
        "Default color scheme",
        choices(
          "Default color scheme",
          Object.entries(draft.colorSchemes)
            .map(([id, s]) => choice(s.label, "scheme", id, id === draft.defaultColorScheme))
            .join("")
        ) +
          `<ul class="explorer-swatches">${swatches}</ul><div class="setting-actions">${button("Edit scheme", "scheme-edit", "", "ld-button", "pencil")}${button("Add scheme", "scheme-add", "", "ld-button", "plus")}</div>`,
        "Choose the colors readers see when opening the graph. Each scheme defines colors for records and links."
      ) +
      section(
        "Properties used for labels",
        Object.entries(explorerPropertyLabels)
          .filter(([id]) => id !== "typeLabelProperties")
          .map(([id, label]) => propertyLine(id, label, draft[id]))
          .join("") +
          '<p class="small snug">Description properties are saved in the package. The current Explorer does not fetch descriptions.</p>',
        "List the properties that supply each kind of label, with your preferred property first."
      )
    );
  }
  function popup() {
    const settings = draft.nodePopup;
    let details = "";
    if (settings.enabled) {
      details =
        propertyLine("typeLabelProperties", "Type names", settings.typeLabelProperties) +
        settings.properties
          .map((p, i) =>
            line(
              p.label,
              explorerShortIri(p.predicate) + " · up to " + p.maxValues + " values",
              '<div class="tools">' +
                (i ? button("Move up", "popup-up", i) : "") +
                button("Edit detail", "popup-field", i, "ld-button", "pencil") +
                "</div>"
            )
          )
          .join("") +
        '<div class="setting-actions">' +
        button("Add a detail", "popup-field", "", "ld-button", "plus") +
        "</div>";
    }
    return section(
      "Extra details on hover",
      choices(
        "Load extra details",
        choice("On", "popup-enabled", "yes", settings.enabled) +
          choice("Off", "popup-enabled", "no", !settings.enabled)
      ) +
        '<p class="small snug">The popup shows available names, resource identifiers and types. Turn on extra details to fetch type names and additional property values.</p>' +
        details
    );
  }
  function restoreFocus(trigger) {
    if (!trigger || trigger.isConnected) return;
    const { settingAction: action, settingValue: value } = trigger.dataset;
    const replacement = controls.querySelector(
      `[data-setting-action="${CSS.escape(action)}"][data-setting-value="${CSS.escape(value)}"]`
    );
    (replacement || controls.querySelector("button"))?.focus({ preventScroll: true });
  }
  function draw() {
    const focused =
      controls.contains(document.activeElement) && document.activeElement.closest("[data-setting-action]");
    if (complete) {
      controls.innerHTML =
        choices(
          "Settings to edit",
          panels.map((label) => choice(label, "panel", label, panel === label)).join("")
        ) + (panel === panels[0] ? neighborhood() : panel === panels[1] ? colors() : popup());
    } else {
      const description = draft
        ? "This package supplies only part of the Explorer settings. To run it independently, fill the missing values with the starting settings."
        : "Set up the Explorer to browse connections from a resource in this graph.";
      controls.innerHTML = section(
        "Explorer settings",
        `<p>${description}</p><div class="setting-actions">${button(draft ? "Complete settings" : "Set up Graph Explorer", "setup", "", "kg-primary")}</div>`
      );
    }
    const changed = dirty();
    footer.innerHTML =
      (saved.settings ? '<a href="/files?path=config.yml" class="ld-button">View saved YAML</a>' : "") +
      (draft || changed ? button("Save Explorer settings", "save", "", "kg-primary") : "");
    live.render(saved, complete, changed);
    note.textContent = changed ? "Unsaved Explorer settings · config.yml" : "config.yml";
    note.classList.remove("error");
    form.elements.changes.value = changed ? "changed" : "";
    form.elements.changes.dispatchEvent(new Event("change", { bubbles: true }));
    restoreFocus(focused);
  }
  async function save() {
    if (saving || !dirty()) return;
    saving = true;
    controls.inert = true;
    footer.inert = true;
    try {
      saved = await post("save", { settings: draft });
      window.workspaceDrafts.remove(draftKey);
      revision = saved.revision;
      draft = structuredClone(saved.settings);
      complete = saved.complete;
      draw();
      note.textContent = "Saved Explorer settings · config.yml";
    } catch (failure) {
      note.textContent = failure.message;
      note.classList.add("error");
      if (failure.status === 409) conflict();
    } finally {
      saving = false;
      controls.inert = false;
      footer.inert = false;
    }
  }
  controls.addEventListener("click", (event) => {
    const target = event.target.closest("[data-setting-action]");
    if (!target || saving) return;
    const { settingAction: action, settingValue: value } = target.dataset;
    if (action === "setup") {
      draft = structuredClone(saved.completeSettings);
      complete = true;
    } else if (action === "remove") return dialogs.confirmRemoval();
    else if (action === "panel") {
      panel = value;
      draw();
      return;
    } else if (action === "direction") draft.defaultDirection = value;
    else if (action === "flag") draft[value] = !draft[value];
    else if (action === "scheme") draft.defaultColorScheme = value;
    else if (action === "scheme-edit" || action === "scheme-add")
      return dialogs.scheme(action === "scheme-add");
    else if (action === "limits") return dialogs.limits();
    else if (action === "properties") return dialogs.properties(value);
    else if (action === "popup-enabled") draft.nodePopup.enabled = value === "yes";
    else if (action === "popup-field") return dialogs.popupField(value);
    else if (action === "popup-up") {
      const index = Number(value),
        rows = draft.nodePopup.properties;
      if (index > 0 && index < rows.length) [rows[index - 1], rows[index]] = [rows[index], rows[index - 1]];
    } else return;
    changed();
  });
  let activeDialogTrigger = null;
  controls.addEventListener("click", (event) => {
    if (document.getElementById("explorer-dialog").open) activeDialogTrigger = event.target.closest("button");
  });
  document.getElementById("explorer-dialog").addEventListener("close", () => {
    restoreFocus(activeDialogTrigger);
    activeDialogTrigger = null;
  });
  footer.addEventListener("click", (event) => {
    if (event.target.closest('[data-setting-action="save"]')) save();
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    save();
  });
  window.addEventListener("pagehide", (event) => {
    if (!event.persisted) live.destroy();
  });
  const previous = window.workspaceDrafts.get(draftKey);
  if (previous) {
    draft = previous.settings;
    complete = previous.complete;
    panel = previous.panel;
    revision = previous.revision;
  }
  draw();
  if (previous && revision !== saved.revision) conflict();
})();
