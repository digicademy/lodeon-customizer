function pwPlacementRoleSelect(flow, index, entry) {
  const label = "Message role for " + entry.prompt + " in " + pwPhase(flow) + ", position " + (index + 1);
  return `<select class="pw-placement-role" aria-label="${pwEscape(label)}" data-bind="pwork.placementRole" data-pw-place="${pwEscape(flow + "|" + index)}">${pwOptions(pwMessageRoles, entry.role)}</select>`;
}
function pwLibrary(draft, view) {
  const item = draft.items[view.libraryKey];
  if (item) {
    const inherited = item.inherited;
    const action = inherited ? "Restore inherited text" : "Delete prompt from package";
    const manage = item.local
      ? pwButton(action, "lib-manage", item.key) +
        pwInfo(
          action,
          inherited
            ? "Restore the wording this graph inherited wherever it uses this prompt. You can review the affected uses before you confirm and save."
            : "Use this to remove a prompt you no longer need from the package. Review its uses first. You can jump to each step that still uses it."
        )
      : "";
    return `<section class="pw-library">
      <div class="pw-lib-head">
      <h2 data-pw-title="${pwEscape(item.key)}">${pwEscape(pwTitle(item))}</h2>${pwButton("← All prompts", "lib-list")}</div>${pwEditor(draft, view)}<div class="pw-lib-actions">${manage}</div></section>`;
  }
  const entries = pwPublicPrompts(draft).sort((a, b) => pwTitle(a).localeCompare(pwTitle(b)));
  const needle = (view.libraryFind || "").trim().toLowerCase();
  let matches = 0;
  const rows = entries
    .map((item) => {
      const uses = pwPlacements(draft, item.key);
      const source = item.origin,
        name = pwTitle(item);
      const terms = [
        name,
        item.key,
        item.path,
        source,
        item.key === draft.base ? "System prompt" : "",
        ...uses.map(({ flow, step }) => pwPhase(flow) + " " + step.role)
      ]
        .join(" ")
        .toLowerCase();
      const visible = terms.includes(needle);
      if (visible) matches++;
      return `<div class="pw-lib-row" data-pw-prompt="${pwEscape(item.key)}" data-lib-terms="${pwEscape(terms)}"${visible ? "" : " hidden"}><button type="button" class="pw-lib-select" data-act="pwork-lib-select" data-val="${pwEscape(item.key)}"><strong>${pwEscape(name)}</strong></button>${pwUses(draft, view, item.key, uses)}<span class="pw-origin">${pwEscape(source)}</span></div>`;
    })
    .join("");
  return `<section class="pw-library">
    <div class="pw-lib-head">
    <h2>All prompts <small>${entries.length}</small></h2></div><div class="pw-lib-search"><span class="pw-help-label"><label for="pw-library-search">Find a prompt</label>${pwInfo(
      "Find a prompt",
      "Search titles, steps, roles, files and sources. For example, enter “Final answer” to find prompts assigned to that step."
    )}</span><input id="pw-library-search" type="search" data-bind="pwork.libraryFind" value="${pwEscape(view.libraryFind || "")}" placeholder="Name, step, role, file or source"></div><div class="pw-lib-list">
    <div class="pw-lib-columns"><span>Prompt</span><span class="pw-help-label">Used in ${pwInfo("Used in", pwUsageHelp)}</span><span class="pw-help-label">Source ${pwInfo("Source", pwSourceHelp)}</span></div>${rows}</div>
    <p class="pw-lib-empty"${matches ? " hidden" : ""}>No matching prompts.</p></section>`;
}
function pwLibraryFilter(value) {
  const needle = value.trim().toLowerCase();
  let count = 0;
  for (const el of document.querySelectorAll("[data-lib-terms]")) {
    el.hidden = !el.dataset.libTerms.includes(needle);
    if (!el.hidden) count++;
  }
  const empty = document.querySelector(".pw-lib-empty");
  if (empty) empty.hidden = Boolean(count);
}

function pwLibraryUses(draft, item) {
  const key = item.key;
  const uses = pwPlacements(draft, key).map((p) =>
    pwButton(pwPhase(p.flow) + " · position " + (p.i + 1), "lib-placement", p.flow + "|" + p.i)
  );
  if (key === draft.base) uses.unshift(pwButton("System prompt", "lib-base"));
  return uses;
}
function pwManagePrompt(draft, item) {
  const inherited = item.inherited,
    uses = pwLibraryUses(draft, item);
  const title = inherited ? "Restore inherited text" : "Delete prompt from package";
  const broker = Object.entries(draft.state.routers).find(([, id]) => id === item.key);
  const blocked = item.sharedRegistration || (!inherited && (uses.length || broker));
  let body = `<p><strong>${pwEscape(pwTitle(item))}</strong><br><code>${pwEscape(item.path)}</code></p>`;
  if (item.sharedRegistration) body += "<p>Another graph uses this package registration.</p>";
  else if (inherited)
    body += `<p>Restore the wording from <code>${pwEscape(inherited.path)}</code> for all uses in this graph.</p>`;
  else if (broker) body += `<p>This prompt is used by broker ${pwEscape(broker[0])}.</p>`;
  else if (uses.length) body += "<p>Remove these uses before deleting this prompt.</p>";
  else body += "<p>Remove this prompt definition from the open package.</p>";
  if (uses.length) body += `<ul class="pw-lib-uses">${uses.map((use) => `<li>${use}</li>`).join("")}</ul>`;
  if (item.sharedFile) body += "<p>Another registration uses this file. The file stays in the package.</p>";
  pwDialog(
    title,
    body,
    pwCloseButton(blocked ? "Close" : "Cancel") +
      (blocked ? "" : pwButton(title, "lib-confirm", item.key, "kg-primary"))
  );
}
function pwLibraryAction(action, key, draft, view) {
  if (action === "lib-list") {
    pwSelect(draft, view, "");
    view.libraryKey = "";
    return pwShow();
  }
  if (action === "lib-select" && Object.hasOwn(draft.items, key)) {
    pwSelect(draft, view, key);
    view.libraryKey = key;
    return pwShow();
  }
  if (action === "lib-base") {
    pwDialogEl.close();
    return pwBaseAction("base", "", draft, view);
  }
  if (action === "lib-placement") {
    pwDialogEl.close();
    return pwEditUses("use-open", key, draft, view);
  }
  const item = draft.items[key];
  if (!item?.local || draft.state.readOnly) return;
  if (action === "lib-manage") return pwManagePrompt(draft, item);
  if (
    action !== "lib-confirm" ||
    item.sharedRegistration ||
    (!item.inherited && pwLibraryUses(draft, item).length)
  )
    return;
  if (item.inherited) {
    draft.items[key] = {
      ...structuredClone(item.inherited),
      key,
      local: false,
      inherited: null,
      destination: item.destination
    };
  } else delete draft.items[key];
  draft.touched.add(key);
  pwDialogEl.close();
  view.libraryKey = item.inherited ? key : "";
  pwSelect(draft, view, view.libraryKey);
  pwDirtyRegistry(draft);
  pwShow();
}
