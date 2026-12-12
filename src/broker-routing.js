// The form values are the ordered policy saved to the package.
(() => {
  const form = document.querySelector("#broker-editor");
  if (!form) return;
  const pool = form.querySelector("[data-pool]");
  const zones = [...form.querySelectorAll("[data-zone]")];
  const checks = [...form.querySelectorAll("[data-model-name]")];
  const status = form.querySelector("[data-routing-status]");
  const close = form.querySelector("#broker-remove-icon");
  const members = new Map();
  let selected = null;
  let dragged = null;

  const zoneOf = (el) => el.closest("[data-zone]");
  const values = (zone) =>
    zone
      .querySelector("input")
      .value.split(",")
      .map((id) => id.trim())
      .filter(Boolean);
  const workerSlot = (zone) => zone.dataset.role === "workers";
  const fixed = (zone) =>
    workerSlot(zone) && zone.closest("[data-task]").querySelector('[name$="-strategy"]').value === "fixed";
  const describe = (zone) => zone.dataset.zone.replace("-", " ");
  function notify(text) {
    status.textContent = text;
    form.dispatchEvent(new Event("input", { bubbles: true }));
  }
  function chip(id, zone) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = zone ? "placed-name" : "token";
    button.textContent = members.get(id) || id;
    button.title = id;
    button.draggable = true;
    button.dataset.model = id;
    button.setAttribute("aria-pressed", "false");
    return button;
  }
  function render(zone, ids) {
    zone.querySelector(".broker-slot-message").textContent = "";
    const placeholder = zone.querySelector(".slot-target span");
    if (workerSlot(zone)) {
      zone.querySelector("strong").textContent = fixed(zone) ? "Worker" : "Candidates";
      placeholder.textContent = fixed(zone) ? "Drop one model" : "Drop candidate models";
    }
    placeholder.hidden = ids.length > 0;
    const list = zone.querySelector("[data-assignments]");
    list.replaceChildren();
    list.classList.toggle("placed-list", ids.length > 0);
    ids.forEach((id, index) => {
      const holder = document.createElement("span");
      holder.className = "placed-chip chip";
      holder.dataset.before = id;
      const move = chip(id, zone);
      if (zone.dataset.role === "fallbacks") {
        const number = document.createElement("span");
        number.className = "fallback-number";
        number.textContent = String(index + 1);
        move.prepend(number);
      }
      move.setAttribute("aria-label", "Move " + (members.get(id) || id));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "placed-remove ld-icon-button ui-close-control";
      remove.dataset.remove = id;
      remove.title = "Remove " + (members.get(id) || id) + " from " + describe(zone);
      remove.setAttribute("aria-label", remove.title);
      remove.append(close.content.cloneNode(true));
      holder.append(move, remove);
      list.append(holder);
    });
  }
  function update(zone, ids) {
    zone.querySelector("input").value = ids.join(", ");
    if (zone.dataset.role === "router") {
      for (const field of ["objective", "content", "prompt"]) {
        form.elements.namedItem(field).readOnly = !ids.length;
      }
    }
    render(zone, ids);
  }
  function select(model) {
    selected = model;
    for (const button of form.querySelectorAll("[data-model]")) {
      const picked = !!model && button.dataset.model === model.id && zoneOf(button) === model.source;
      button.setAttribute("aria-pressed", String(picked));
      button.classList.toggle("chosen", picked);
    }
  }
  function place(model, zone, before) {
    if (!model || !members.has(model.id)) return;
    const { id, source } = model;
    if (!zone && !source) return;
    if (zone && source === zone && before === id) return;
    if (zone) {
      const current = values(zone);
      const next = brokerSlotAssignment(
        current,
        id,
        source === zone,
        zone.dataset.role === "router" || fixed(zone),
        before
      );
      if (!next) {
        zone.querySelector(".broker-slot-message").textContent = "This model is already in that slot.";
        return;
      }
      update(zone, next);
    }
    if (source && source !== zone)
      update(
        source,
        values(source).filter((value) => value !== id)
      );
    select(null);
    notify(
      zone
        ? "Assigned " + members.get(id) + " to " + describe(zone) + "."
        : "Removed " + members.get(id) + " from " + describe(source) + "."
    );
  }
  function refreshMembers() {
    members.clear();
    const palette = pool.querySelector("[data-palette]");
    palette.replaceChildren();
    for (const input of checks) {
      const key = input.name.slice("member.".length);
      const card = input.closest(".member-card");
      card.dataset.selected = String(input.checked);
      card.querySelector(".member-hint").hidden = !input.checked;
      if (input.checked) {
        members.set(key, input.dataset.modelName);
        palette.append(chip(key, null));
      }
    }
    if (!members.size) {
      const empty = document.createElement("span");
      empty.className = "small";
      empty.textContent = "Select a member above to make it available here.";
      palette.append(empty);
    }
    pool.querySelector(".pool-tip").hidden = !members.size;
    zones.forEach((zone) =>
      update(
        zone,
        values(zone).filter((id) => members.has(id))
      )
    );
    select(null);
  }

  form.addEventListener("change", (event) => {
    if (event.target.matches("[data-model-name]")) {
      if (!event.target.checked)
        event.target.closest(".member-card").querySelector(".member-hint input").value = "";
      refreshMembers();
    }
  });
  form.addEventListener("click", (event) => {
    const target = event.target.closest("button");
    if (!target) return;
    const zone = zoneOf(target);
    if (target.matches("[data-model]")) {
      const id = target.dataset.model;
      if (selected && zone && selected.source === zone && selected.id !== id) {
        place(selected, zone, id);
        zone.querySelector(".slot-target").focus({ preventScroll: true });
      } else select(selected?.id === id && selected.source === zone ? null : { id, source: zone });
    } else if (target.matches("[data-remove]")) {
      place({ id: target.dataset.remove, source: zone }, null);
      zone.querySelector(".slot-target").focus({ preventScroll: true });
    } else if (target.matches(".slot-target")) {
      if (!selected) zone.querySelector(".broker-slot-message").textContent = "Select a model first.";
      else place(selected, zone);
    } else if (target.matches("[data-strategy]")) {
      const task = target.closest("[data-task]");
      const input = task.querySelector('[name$="-strategy"]');
      if (input.value === target.dataset.strategy) return;
      input.value = target.dataset.strategy;
      for (const option of task.querySelectorAll("[data-strategy]"))
        option.setAttribute("aria-pressed", String(option === target));
      const workers = task.querySelector('[data-role="workers"]');
      const ids = values(workers);
      const needsWorker = fixed(workers) && ids.length > 1;
      update(workers, needsWorker ? [] : ids);
      if (needsWorker)
        workers.querySelector(".broker-slot-message").textContent =
          "Choose one fixed worker for " + task.querySelector("h4").textContent + ".";
      select(null);
      notify(task.dataset.task + " now uses the " + input.value + " strategy.");
    }
  });
  form.addEventListener("keydown", (event) => {
    const button = event.target.closest(".placed-name");
    if (!button || !["ArrowLeft", "ArrowRight", "Delete"].includes(event.key)) return;
    const zone = zoneOf(button);
    const id = button.dataset.model;
    event.preventDefault();
    if (event.key === "Delete") {
      place({ id, source: zone }, null);
      zone.querySelector(".slot-target").focus({ preventScroll: true });
      return;
    }
    const ids = values(zone);
    const old = ids.indexOf(id);
    const next = old + (event.key === "ArrowLeft" ? -1 : 1);
    if (next < 0 || next >= ids.length) return;
    [ids[old], ids[next]] = [ids[next], ids[old]];
    update(zone, ids);
    select(null);
    zone.querySelector('[data-model="' + CSS.escape(id) + '"]').focus({ preventScroll: true });
    notify(members.get(id) + " is now number " + (next + 1) + " in " + describe(zone) + ".");
  });
  form.addEventListener("dragstart", (event) => {
    const button = event.target.closest("[data-model]");
    if (!button) return;
    dragged = { id: button.dataset.model, source: zoneOf(button) };
    event.dataTransfer.effectAllowed = dragged.source ? "move" : "copy";
    event.dataTransfer.setData("text/plain", dragged.id);
  });
  function clearHighlight() {
    form.querySelector(".over")?.classList.remove("over");
  }
  function dropTarget(event) {
    return dragged && (zoneOf(event.target) || (dragged.source && event.target.closest("[data-pool]")));
  }
  form.addEventListener("dragover", (event) => {
    const target = dropTarget(event);
    clearHighlight();
    if (!target) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = dragged.source ? "move" : "copy";
    target.classList.add("over");
  });
  form.addEventListener("dragleave", (event) => {
    if (!event.target.closest(".over")?.contains(event.relatedTarget)) clearHighlight();
  });
  form.addEventListener("drop", (event) => {
    const target = dropTarget(event);
    if (!target) return;
    event.preventDefault();
    clearHighlight();
    place(dragged, target === pool ? null : target, event.target.closest("[data-before]")?.dataset.before);
    dragged = null;
  });
  form.addEventListener("dragend", () => {
    clearHighlight();
    dragged = null;
  });
  refreshMembers();
})();
