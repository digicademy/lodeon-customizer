const pwRoot = document.getElementById("prompt-workbench");
const pwDialogEl = document.getElementById("pw-dialog");
const pwForm = document.getElementById("pw-save");
const pwApp = {
  state: JSON.parse(pwRoot.dataset.state),
  screen: {
    mode: "base",
    flow: "chat",
    index: -1,
    libraryFind: "",
    libraryKey: "",
    goal: "",
    add: "",
    find: ""
  }
};
const pwPost = graphAuthoringPost(pwApp.state.key, () => pwApp.state.revision, "prompts");
const pwAuthor = createGraphAuthoring({
  state: pwApp.state.authoring,
  post: pwPost,
  onSelection() {
    pwWording.clear();
    pwShow();
  }
});
const pwWording = createPromptWording(pwAuthor, pwReport);
const pwDraftKey = "prompts/" + pwApp.state.key;
function pwRemember(event) {
  const d = pwApp;
  const proposal = pwWording.draft();
  if (
    !proposal &&
    !Object.keys(pwChanges(d)).length &&
    !(d.screen.creating && (d.screen.name || d.screen.newbody))
  ) {
    window.workspaceDrafts.remove(pwDraftKey);
    return;
  }
  const saved = window.workspaceDrafts.set(pwDraftKey, {
    revision: d.state.revision,
    instance: d.state.instance,
    originalOverlay: d.state.overlay,
    overlay: d.overlay,
    screen: d.screen,
    promptId: d.promptId,
    proposal,
    edits: [...d.touched].map((id) => [id, d.items[id] ?? null, d.state.items[id] ?? null])
  });
  if (!saved && event?.type === "beforeunload") {
    event.preventDefault();
    event.returnValue = "";
  }
}
function pwConflict() {
  window.workspaceDrafts.conflict(() => {
    window.removeEventListener("pagehide", pwRemember);
    window.removeEventListener("beforeunload", pwRemember);
    window.workspaceDrafts.remove(pwDraftKey);
    location.reload();
  });
}
function pwReport(message, error = false) {
  const note = document.getElementById("footnote");
  note.textContent = message;
  note.classList.toggle("error", error);
}
function pwReadState(draft, state) {
  draft.state = state;
  draft.items = Object.assign(Object.create(null), structuredClone(state.items));
  draft.overlay = structuredClone(state.overlay);
  draft.touched = new Set();
  pwRefreshPolicy(draft);
}
function pwRefreshPolicy(draft) {
  const instance = draft.state.instance,
    own = Object.hasOwn(draft.overlay, "systemPrompt");
  draft.base = own ? draft.overlay.systemPrompt : instance.systemPrompt;
  draft.steps = {};
  for (const name of Object.keys(draft.state.conditions)) {
    const inherited = !own || name === "toolCallingProbe" ? instance.steps?.[name] : [];
    draft.steps[name] = structuredClone(draft.overlay.steps?.[name] ?? inherited ?? []);
  }
  const scenarios = new Set(draft.state.scenarios);
  draft.rules = Object.fromEntries(
    Object.entries({ ...(!own && instance.rulePrompts), ...draft.overlay.rulePrompts }).filter(
      ([id, binding]) => binding && scenarios.has(id)
    )
  );
}
function pwSetBase(draft, id) {
  if (id == null) delete draft.overlay.systemPrompt;
  else draft.overlay.systemPrompt = id;
  pwRefreshPolicy(draft);
}
function pwSetStep(draft, name, entries) {
  if (entries == null) {
    if (draft.overlay.steps) delete draft.overlay.steps[name];
  } else (draft.overlay.steps ??= {})[name] = structuredClone(entries);
  pwRefreshPolicy(draft);
}
function pwPlacements(draft, id) {
  return Object.entries(draft.steps).flatMap(([flow, entries]) =>
    entries.flatMap((step, i) => (step.prompt === id ? [{ flow, step, i }] : []))
  );
}
function pwPublicPrompts(draft) {
  return Object.values(draft.items).filter((item) => !pwScenarioPrompt(draft, item.key));
}
function pwScenarioPrompt(draft, id) {
  return Object.values(draft.rules).some((assignment) => assignment.prompt === id);
}
function pwStepChoice(draft, id) {
  return id && id !== draft.base && Object.hasOwn(draft.items, id) && !pwScenarioPrompt(draft, id);
}
function pwNewId(draft, title) {
  const taken = new Set([...draft.state.reservedIds, ...Object.keys(draft.items)]);
  const slug =
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "") || "graph-prompt";
  const base = /^[a-z]/.test(slug) ? slug : "graph-" + slug;
  let id = base;
  for (let n = 2; taken.has(id); n++) id = base + "-" + n;
  return id;
}
function pwDestination(draft, id) {
  return draft.items[id]?.destination || draft.state.folder + "/" + id + ".md";
}
function pwCreateItem(draft, title, body) {
  const key = pwNewId(draft, title),
    path = pwDestination(draft, key),
    text = pwWithTitle(body, title);
  const item = {
    key,
    text,
    path,
    registry: draft.state.registry,
    destination: path,
    local: true,
    origin: "Package",
    inherited: null,
    variables: pwTokens(text)
  };
  draft.items[key] = item;
  draft.touched.add(key);
  return item;
}
function pwOwnWording(draft, item) {
  if (!item.local) {
    item.inherited = structuredClone(item);
    item.local = true;
  }
  item.origin = "Package";
  item.registry = draft.state.registry;
  item.path = item.destination;
  draft.touched.add(item.key);
  const origin = document.querySelector("[data-pw-origin]"),
    path = document.querySelector("[data-pw-source-path]");
  if (origin)
    origin.textContent = item.inherited ? "Package · Overrides " + item.inherited.origin : "Package";
  if (path) path.textContent = item.path;
}
function pwChangeWording(draft, item, text) {
  pwOwnWording(draft, item);
  const old = item.text;
  item.text = text;
  pwSyncVars(draft, draft.screen, item, old, text);
  pwDirtyRegistry(draft);
}
function pwSelect(draft, view, key) {
  draft.promptId = key;
  Object.assign(view, {
    assist: false,
    goal: "",
    creating: false,
    add: "",
    find: "",
    moveMenu: false,
    usePicker: "",
    varPicker: false
  });
  pwWording.clear();
}
function pwChanges(draft) {
  const changes = {},
    previous = draft.state.overlay;
  if (previous.systemPrompt !== draft.overlay.systemPrompt)
    changes.systemPrompt = draft.overlay.systemPrompt ?? null;
  for (const flow of Object.keys(draft.state.conditions)) {
    const before = previous.steps?.[flow],
      next = draft.overlay.steps?.[flow];
    if (JSON.stringify(before) !== JSON.stringify(next)) (changes.steps ??= {})[flow] = next ?? null;
  }
  if (Object.keys(previous.rulePrompts || {}).length && !draft.overlay.rulePrompts)
    changes.clearRulePrompts = true;
  for (const id of draft.touched) {
    const original = draft.state.items[id],
      item = draft.items[id];
    if (item?.local && (!original?.local || item.text !== original.text))
      (changes.wording ??= Object.create(null))[id] = item.text;
    else if (!item?.local && original?.local) (changes.remove ??= []).push(id);
  }
  return changes;
}
function pwDirtyRegistry(draft) {
  const dirty = Object.keys(pwChanges(draft)).length > 0;
  pwForm.elements.changes.value = dirty ? "edited" : "";
  pwForm.elements.changes.dispatchEvent(new Event("change", { bubbles: true }));
  document.querySelector('.kg-footer [form="pw-save"]').disabled = !dirty || draft.state.readOnly;
  pwReport(dirty ? "Unsaved prompt changes in this package" : "Edits apply to this graph");
}
function pwShow() {
  const draft = pwApp,
    view = draft.screen,
    library = view.mode === "library";
  if (view.mode === "base") draft.promptId = draft.base;
  const control = library
    ? pwButton(
        view.returnMode === "chain" ? "Back to " + pwPhase(view.flow) : "Back to system prompt",
        view.returnMode === "chain" ? "flow" : "base",
        view.flow
      )
    : pwButton("All prompts (" + pwPublicPrompts(draft).length + ")", "library");
  const warnings = draft.state.issues.map((issue) => `<p class="feedback">${pwEscape(issue)}</p>`).join("");
  const surface = document.getElementById("pw-screen");
  const previousEditor = surface.querySelector("textarea[data-pw-document]");
  surface.innerHTML = `<div class="pw-head">
    <div>
    <h1>Prompts</h1>
    <p class="kg-lead">Edit the instructions the Assistant follows when it answers questions about this graph.</p></div>
    <div class="pw-actions">${control}</div></div>${warnings}${
      library
        ? pwLibrary(draft, view)
        : `<div class="pw-workspace">${pwNav(view)}${view.mode === "base" ? pwBase(draft, view) : pwChain(draft, view)}</div>`
    }`;
  const editor = surface.querySelector("textarea[data-pw-document]");
  if (
    editor &&
    previousEditor?.dataset.pwDocument === editor.dataset.pwDocument &&
    previousEditor.value === editor.value
  ) {
    editor.setSelectionRange(previousEditor.selectionStart, previousEditor.selectionEnd);
  }
  const model = surface.querySelector("[data-author-name]");
  if (model)
    model.textContent =
      pwAuthor.selected()?.label || (draft.state.authoring.model ? "Model unavailable" : "Manual editing");
  if (view.assist && (view.creating || draft.items[draft.promptId]))
    pwWording.render(pwWordingContext(draft, view));
  if (draft.state.readOnly) {
    for (const input of surface.querySelectorAll(
      "input:not([type=search]),textarea,select,button[data-act]"
    )) {
      if (input.matches("input,textarea")) input.readOnly = true;
      else if (
        ![
          "base",
          "flow",
          "library",
          "lib-list",
          "lib-select",
          "role-help",
          "turn-help",
          "use-open",
          "at"
        ].includes(input.dataset.act?.replace(/^pwork-/, ""))
      )
        input.disabled = true;
    }
  }
}
function pwWordingContext(draft, view) {
  const editor = document.querySelector(view.creating ? "#pw-new-prompt-wording" : "#pw-prompt-wording");
  const item = view.creating ? null : draft.items[draft.promptId];
  const { available, uses } = pwVarsState(draft, view);
  return {
    key: view.creating ? "new:" + view.flow : draft.promptId,
    title: view.creating ? view.name : pwTitle(item),
    editor,
    goal: view.goal,
    variables: available,
    uses: uses.map((u) => u.label),
    apply(text) {
      if (!editor?.isConnected || editor.readOnly) return;
      editor.value = text;
      if (view.creating) {
        const old = view.newbody;
        view.newbody = text;
        pwSyncVars(draft, view, null, old, text);
      } else {
        pwChangeWording(draft, item, text);
        const title = document.querySelector("#pw-prompt-title");
        if (title) title.value = pwTitle(item);
      }
    }
  };
}

function pwEditUses(action, value, draft, view) {
  const chains = draft.steps,
    [flow, position] = value.split("|"),
    at = Number(position);
  const key =
    action === "use-toggle" ? value : action === "use-add" ? view.usePicker : chains[flow]?.[at]?.prompt;
  if (!pwStepChoice(draft, key)) return;
  const focusUse = (selector) => {
    const row = document.querySelector(`[data-pw-uses="${CSS.escape(key)}"]`);
    const target =
      row && !row.closest("[hidden]")
        ? row.querySelector(selector) || row.querySelector(".pw-use-add")
        : null;
    (target || document.querySelector('[data-bind="pwork.libraryFind"]'))?.focus({ preventScroll: true });
  };
  if (action === "use-toggle") {
    view.usePicker = view.usePicker === key ? "" : key;
    pwShow();
    focusUse(view.usePicker ? '[data-act="pwork-use-add"]:enabled' : ".pw-use-add");
    return;
  }
  if (!Object.hasOwn(pwApp.state.conditions, flow)) return;
  const chain = chains[flow] || [];
  if (action === "use-open") {
    pwSelect(draft, view, key);
    view.index = at;
    view.flow = flow;
    view.mode = "chain";
    pwShow();
    document.querySelector('.pw-title[aria-expanded="true"]')?.focus();
    return;
  } else if (action === "use-add") {
    if (chain.some((p) => p.prompt === key)) return;
    const reason = pwPlacement(draft, key, flow) ? "" : pwCompatiblePlacement(draft, key, flow);
    if (reason) return pwReport(reason);
    chain.push(pwPlacement(draft, key, flow));
  } else if (action === "use-remove") {
    if (!Number.isInteger(at) || chain[at]?.prompt !== key) return;
    chain.splice(at, 1);
    if (view.mode === "chain" && view.flow === flow) {
      if (at === view.index) {
        view.index = chain.findIndex((step, i) => i >= at && step.prompt === key);
        if (view.index === -1) view.index = chain.findLastIndex((step) => step.prompt === key);
        if (view.index === -1) {
          view.mode = "library";
          view.libraryKey = key;
        }
      } else if (at < view.index) view.index--;
    }
  } else return;
  pwSetStep(draft, flow, chain);
  view.usePicker = "";
  pwDirtyRegistry(draft);
  pwShow();
  const available = Object.keys(pwApp.state.conditions).some(
    (id) => !(chains[id] || []).some((step) => step.prompt === key)
  );
  focusUse(available ? ".pw-use-add" : ".pw-use-remove:not(:disabled)");
}
function pwBaseAction(action, value, draft, view) {
  if (action === "base-choose") {
    view.chooseBase = !view.chooseBase;
    view.baseName = "";
    pwShow();
    document
      .querySelector(view.chooseBase ? "#pw-base-name" : '[data-act="pwork-base-choose"]')
      ?.focus({ preventScroll: true });
    return;
  }
  if (action === "base-only") {
    return pwDialog(
      "Remove extra instructions?",
      `<p>Remove the extra wording assigned to ${pwEscape(pwExtraInstructions(draft).summary)}. The prompt files and their registrations stay in the package for reuse.</p><p>Rules still run their actions. The model’s tool test keeps its own instructions.</p>`,
      pwCloseButton("Cancel") + pwButton("Remove extra instructions", "base-only-confirm", "", "kg-primary")
    );
  }
  if (action === "base-only-confirm") {
    const ov = draft.overlay,
      probe = ov.steps?.toolCallingProbe;
    if (probe !== undefined) ov.steps = { toolCallingProbe: probe };
    else delete ov.steps;
    delete ov.rulePrompts;
    pwSetBase(draft, draft.base);
    pwDialogEl.close();
  } else if (action === "base-create") {
    const title = (view.baseName || "").trim();
    if (!title) return pwReport("Enter a title for the new system prompt.");
    const item = pwCreateItem(draft, title, "");
    pwSetBase(draft, item.key);
  } else if (action === "base-inherit" || action === "base-select") {
    const id = action === "base-inherit" ? draft.state.instance.systemPrompt : value,
      issue = pwBaseProblem(draft, id, action === "base-inherit");
    if (issue) return pwReport(issue);
    if (action === "base-inherit" && draft.state.overlay.rulePrompts && !draft.overlay.rulePrompts) {
      draft.overlay.rulePrompts = structuredClone(draft.state.overlay.rulePrompts);
    }
    pwSetBase(draft, action === "base-inherit" ? null : id);
  } else if (action !== "base") return;
  if (action !== "base") pwDirtyRegistry(draft);
  view.mode = "base";
  view.chooseBase = false;
  view.libraryKey = "";
  pwSelect(draft, view, draft.base);
  pwShow();
}
function pwInsert(draft, view, key, placement) {
  const chain = (draft.steps[view.flow] ??= []);
  const entry = placement || pwPlacement(draft, key, view.flow);
  if (!entry) return pwReport(pwCompatiblePlacement(draft, key, view.flow));
  chain.push(entry);
  pwSetStep(draft, view.flow, chain);
  view.index = chain.length - 1;
  pwSelect(draft, view, key);
  pwDirtyRegistry(draft);
  pwShow();
}
function pwMove(draft, from, to) {
  const view = draft.screen,
    chain = draft.steps[view.flow];
  if (draft.state.readOnly || !chain?.[from] || !chain[to] || from === to) return;
  const selected = chain[view.index];
  chain.splice(to, 0, chain.splice(from, 1)[0]);
  view.index = chain.indexOf(selected);
  view.moveMenu = false;
  pwSetStep(draft, view.flow, chain);
  pwDirtyRegistry(draft);
  pwShow();
  document.querySelector(`[data-pw-grip="${to}"]`)?.focus({ preventScroll: true });
}
function promptWorkbenchAction(action, value, draft) {
  if (action === "turn-help") return pwTurnHelp();
  if (action === "role-help") return pwRoleHelp();
  if (action === "role-example") {
    const example = pwDialogEl.querySelector("#pw-role-example");
    if (!example || !pwMessageRoles.some(([role]) => role === value)) return;
    for (const b of pwDialogEl.querySelectorAll('[data-act="pwork-role-example"]'))
      b.setAttribute("aria-pressed", String(b.dataset.val === value));
    example.innerHTML = pwRoleExample(value);
    return;
  }
  const view = draft.screen;
  if (action === "base" || action.startsWith("base-")) return pwBaseAction(action, value, draft, view);
  if (action === "step-reset") return pwStepResetHelp(draft, view.flow);
  if (action === "step-reset-confirm" && value === view.flow) {
    pwSetStep(draft, view.flow, null);
    pwDirtyRegistry(draft);
    view.index = -1;
    pwSelect(draft, view, "");
    pwDialogEl.close();
    pwShow();
    document.querySelector('.pw-nav [aria-current="page"]')?.focus({ preventScroll: true });
    return;
  }
  if (action.startsWith("use-")) return pwEditUses(action, value, draft, view);
  if (action.startsWith("var-")) return pwVarAction(action, value, draft, view);
  if (action.startsWith("lib-")) return pwLibraryAction(action, value, draft, view);
  if (action === "library") {
    view.returnMode = view.mode;
    view.mode = "library";
    view.libraryKey = "";
    view.libraryFind = "";
    pwSelect(draft, view, "");
    return pwShow();
  }
  if (action === "flow") {
    if (!Object.hasOwn(pwApp.state.conditions, value)) return;
    view.mode = "chain";
    view.flow = value;
    view.index = -1;
    pwSelect(draft, view, "");
    return pwShow();
  }
  if (action === "add" || action === "existing" || action === "new" || action === "cancel-add") {
    view.index = -1;
    pwSelect(draft, view, "");
    view.add = action === "cancel-add" ? "" : action;
    view.creating = action === "new";
    view.name = "";
    view.newbody = "";
    view.newWhen = "";
    pwShow();
    document
      .querySelector(view.creating ? '[data-bind="pwork.name"]' : '[data-bind="pwork.find"]')
      ?.focus({ preventScroll: true });
    return;
  }
  if (action === "create") {
    if (!view.name.trim() || !view.newbody.trim())
      return pwReport("Enter a name and wording for the new prompt.");
    const missing = pwTokens(view.newbody).find(
      (name) => !pwPlacementVars(view.flow, view.newWhen).includes(name)
    );
    if (missing)
      return pwReport(
        pwPhase(view.flow) + " cannot supply {{" + missing + "}}. Choose a variable offered for this step."
      );
    const { key } = pwCreateItem(draft, view.name, view.newbody);
    return pwInsert(draft, view, key, {
      prompt: key,
      role: "system",
      ...(view.newWhen ? { when: view.newWhen } : {})
    });
  }
  if (action === "attach") {
    if (!pwStepChoice(draft, value)) return;
    if (!pwPlacement(draft, value, view.flow))
      return pwReport(pwCompatiblePlacement(draft, value, view.flow));
    return pwInsert(draft, view, value);
  }
  const item = draft.items[draft.promptId];
  if (action === "customize" && item) {
    if (item.local || item.text == null) return;
    pwOwnWording(draft, item);
    pwDirtyRegistry(draft);
    pwShow();
    document.querySelector('[data-bind="pwork.body"]')?.focus({ preventScroll: true });
    return;
  }

  if (action === "assistant") {
    view.assist = !view.assist;
    pwShow();
    if (view.assist) document.querySelector('[data-bind="pwork.goal"]')?.focus({ preventScroll: true });
    return;
  }
  if (action === "suggest" && (view.creating || item))
    return pwWording.request(pwWordingContext(draft, view));
  const [flow, pos] = value.split("|"),
    i = Number(pos),
    chain = draft.steps[flow];
  if (!Number.isInteger(i) || !chain?.[i]) return;
  if (action === "at" || action === "move-menu") {
    const toggle =
      view.mode === "chain" &&
      view.flow === flow &&
      view.index === i &&
      view.moveMenu === (action === "move-menu");
    view.mode = "chain";
    view.flow = flow;
    view.index = toggle ? -1 : i;
    pwSelect(draft, view, chain[i].prompt);
    view.moveMenu = action === "move-menu" && !toggle;
    pwShow();
    return;
  }
  if (flow !== view.flow) return;
  if (action === "up" || action === "down") return pwMove(draft, i, i + (action === "up" ? -1 : 1));
  if (action === "detach") {
    chain.splice(i, 1);
    if (view.index === i) {
      view.index = -1;
      pwSelect(draft, view, "");
    } else if (view.index > i) view.index--;
    pwSetStep(draft, flow, chain);
    pwDirtyRegistry(draft);
    pwShow();
  }
}
function promptWorkbenchInput(key, value, el, draft) {
  key = key.replace(/^pwork\./, "");
  const view = draft.screen,
    item = draft.items[draft.promptId];
  if (key === "libraryFind") {
    view.libraryFind = value;
    return pwLibraryFilter(value);
  }
  if (key === "title" && item && !el.readOnly) {
    const title = value.trim();
    el.setCustomValidity(title ? "" : "Enter a prompt title.");
    if (!title || title === pwTitle(item)) return;
    pwWording.clear();
    pwChangeWording(draft, item, pwWithTitle(item.text, title));
    const body = document.querySelector('[data-bind="pwork.body"]');
    if (body) body.value = item.text;
    for (const caption of document.querySelectorAll(`[data-pw-title="${CSS.escape(item.key)}"]`))
      caption.textContent = title;
    el.closest(".pw-editor").setAttribute("aria-label", "Edit " + title);
    return;
  }
  if (key === "baseName") {
    view.baseName = value;
    return;
  }
  if (key === "find") {
    view.find = value;
    const query = value.trim().toLowerCase(),
      buttons = [...document.querySelectorAll(".pw-pick")];
    for (const b of buttons) b.hidden = !b.dataset.pwFind.includes(query);
    const empty = document.querySelector("[data-pw-no-match]");
    if (empty) empty.hidden = buttons.some((b) => !b.hidden);
    return;
  }
  if (key === "newWhen") {
    if (value && !pwApp.state.conditions[view.flow].includes(value)) return;
    view.newWhen = value;
    pwShow();
    document.getElementById("pw-new-condition")?.focus();
    return;
  }
  if (key === "name" || key === "newbody") {
    const previous = view[key];
    view[key] = value;
    if (key === "newbody") {
      pwWording.clear();
      pwSyncVars(draft, view, null, previous, value);
    }
    if (key === "name") {
      const target = document.querySelector("[data-pw-new-source]");
      if (target) target.textContent = value.trim() ? pwDestination(draft, pwNewId(draft, value)) : "";
    }
    return;
  }
  if (key === "goal") {
    view.goal = value;
    pwWording.clear();
    return;
  }
  if (key === "body" && item && !el.readOnly) {
    pwWording.clear();
    pwChangeWording(draft, item, value);
    const title = document.querySelector('[data-bind="pwork.title"]');
    if (title) title.value = pwTitle(item);
    for (const caption of document.querySelectorAll(`[data-pw-title="${CSS.escape(item.key)}"]`))
      caption.textContent = pwTitle(item);
    return;
  }
  if (!["when", "placementRole"].includes(key)) return;
  const [flow, pos] = el.dataset.pwPlace.split("|"),
    i = Number(pos),
    step = draft.steps[flow]?.[i];
  if (!step) return;
  if (key !== "when") {
    if (!["system", "user"].includes(value) || value === step.role) return;
    step.role = value;
  } else {
    if (value && !pwApp.state.conditions[flow]?.includes(value)) return;
    const issue = pwCompatiblePlacement(draft, step.prompt, flow, value);
    if (issue) {
      el.value = step.when || "";
      return pwReport(issue);
    }
    if (value) step.when = value;
    else delete step.when;
  }
  pwSetStep(draft, flow, draft.steps[flow]);
  pwDirtyRegistry(draft);
  const scrollY = window.scrollY;
  pwShow();
  const control = document.querySelector(`[data-bind="pwork.${key}"][data-pw-place="${flow}|${i}"]`);
  control?.focus({ preventScroll: true });
  if (window.scrollY !== scrollY) window.scrollTo({ top: scrollY, behavior: "instant" });
}
let pwDragging = null;
function pwClearDrop() {
  document
    .querySelectorAll(".pw-before,.pw-after")
    .forEach((el) => el.classList.remove("pw-before", "pw-after"));
}
document.addEventListener("dragstart", (event) => {
  const grip = event.target.closest("[data-pw-grip]");
  if (!grip) return;
  const row = grip.closest("[data-pw-row]");
  pwDragging = { row, index: Number(grip.dataset.pwGrip) };
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", String(pwDragging.index));
  event.dataTransfer.setDragImage?.(row.querySelector(".pw-row"), 18, 12);
});
document.addEventListener("dragover", (event) => {
  const row = event.target.closest("[data-pw-row]");
  if (!pwDragging || !row || row.parentNode !== pwDragging.row.parentNode) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "move";
  const box = row.getBoundingClientRect();
  pwClearDrop();
  row.classList.add(event.clientY < box.top + box.height / 2 ? "pw-before" : "pw-after");
});
document.addEventListener("drop", (event) => {
  const row = event.target.closest("[data-pw-row]");
  if (!pwDragging || !row || row.parentNode !== pwDragging.row.parentNode) return;
  event.preventDefault();
  const from = pwDragging.index,
    box = row.getBoundingClientRect();
  const boundary = Number(row.dataset.pwRow) + (event.clientY >= box.top + box.height / 2 ? 1 : 0);
  pwDragging = null;
  pwClearDrop();
  pwMove(pwApp, from, boundary - (from < boundary ? 1 : 0));
});
document.addEventListener("dragend", () => {
  if (pwDragging) {
    pwDragging = null;
    pwClearDrop();
  }
});
document.addEventListener("keydown", (event) => {
  const grip = event.target.closest("[data-pw-grip]");
  if (!grip || !["ArrowUp", "ArrowDown"].includes(event.key)) return;
  event.preventDefault();
  const from = Number(grip.dataset.pwGrip);
  pwMove(pwApp, from, from + (event.key === "ArrowUp" ? -1 : 1));
});
pwRoot.addEventListener("click", (event) => {
  const button = event.target.closest('button[data-act^="pwork-"]');
  if (!button || button.disabled) return;
  promptWorkbenchAction(button.dataset.act.slice(6), button.dataset.val || "", pwApp);
});
function pwHandleInput(event) {
  const control = event.target;
  if (!control.dataset.bind?.startsWith("pwork.")) return;
  if (control.tagName === "SELECT" ? event.type !== "change" : event.type !== "input") return;
  promptWorkbenchInput(control.dataset.bind, control.value, control, pwApp);
}
pwRoot.addEventListener("input", pwHandleInput);
pwRoot.addEventListener("change", pwHandleInput);
pwForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const draft = pwApp,
    changes = pwChanges(draft);
  if (draft.saving || draft.state.readOnly || !Object.keys(changes).length) return;
  const title = document.getElementById("pw-prompt-title");
  if (title && !title.reportValidity()) {
    queueMicrotask(() => pwForm.elements.changes.dispatchEvent(new Event("change", { bubbles: true })));
    return;
  }
  const edited = new Set([
    ...Object.keys(changes.wording || {}),
    ...Object.keys(changes.steps || {}).flatMap((step) => draft.steps[step].map((row) => row.prompt))
  ]);
  if (Object.hasOwn(changes, "systemPrompt")) edited.add(draft.base);
  for (const id of edited) {
    const entry = draft.items[id];
    if (!entry) continue;
    const problem = pwVarProblem(entry.text, pwVarUses(draft, entry.key));
    if (problem) {
      pwSelect(draft, draft.screen, entry.key);
      draft.screen.mode = "library";
      draft.screen.libraryKey = entry.key;
      pwShow();
      queueMicrotask(() => pwForm.elements.changes.dispatchEvent(new Event("change", { bubbles: true })));
      pwReport(pwTitle(entry) + " · " + problem, true);
      return;
    }
  }
  draft.saving = true;
  const surface = document.getElementById("pw-screen");
  surface.inert = true;
  try {
    const next = await pwPost("save", { changes });
    // The chooser keeps its object across renders. Refresh it from the saved graph roster.
    Object.assign(draft.state.authoring, next.authoring);
    next.authoring = draft.state.authoring;
    pwReadState(draft, next);
    pwDirtyRegistry(draft);
    pwShow();
    pwReport("Saved prompts to this package.");
  } catch (error) {
    pwReport(error.message, true);
    if (error.status === 409) pwConflict();
  } finally {
    surface.inert = false;
    draft.saving = false;
    pwForm.elements.changes.dispatchEvent(new Event("change", { bubbles: true }));
  }
});
const pwPrevious = window.workspaceDrafts.get(pwDraftKey);
const pwLatest = pwApp.state;
pwReadState(
  pwApp,
  pwPrevious
    ? {
        ...pwLatest,
        items: { ...pwLatest.items },
        revision: pwPrevious.revision,
        instance: pwPrevious.instance,
        overlay: pwPrevious.originalOverlay
      }
    : pwLatest
);
if (pwPrevious) {
  pwApp.overlay = pwPrevious.overlay;
  for (const [id, item, original] of pwPrevious.edits) {
    pwApp.touched.add(id);
    if (item) pwApp.items[id] = item;
    else delete pwApp.items[id];
    if (original) pwApp.state.items[id] = original;
    else delete pwApp.state.items[id];
  }
  pwRefreshPolicy(pwApp);
  pwApp.screen = pwPrevious.screen;
  pwApp.promptId = pwPrevious.promptId;
  pwWording.restore(pwPrevious.proposal);
}
if (
  pwLatest.initialPrompt &&
  pwLatest.initialPrompt !== pwApp.base &&
  Object.hasOwn(pwApp.items, pwLatest.initialPrompt)
) {
  pwApp.screen.mode = "library";
  pwApp.promptId = pwApp.screen.libraryKey = pwLatest.initialPrompt;
}
pwShow();
pwDirtyRegistry(pwApp);
if (pwPrevious && pwPrevious.revision !== pwLatest.revision) pwConflict();
window.addEventListener("pagehide", pwRemember);
window.addEventListener("beforeunload", pwRemember);
