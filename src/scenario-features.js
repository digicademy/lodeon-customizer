// Display and edit the feature a scenario belongs to. Keep the rest of its source verbatim.
function rwEscape(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}
function rwButton(label, action, value = "", cls = "ld-button", attributes = "") {
  const content =
    action === "remove"
      ? '<svg class="ui-close-mark" width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="m3 3 10 10m0-10L3 13"/></svg>'
      : rwEscape(label);
  return `<button type="button" class="${rwEscape(cls)}${action === "remove" ? " ui-close-control" : ""}" data-rw-action="${rwEscape(action)}"
    data-rw-value="${rwEscape(value)}" ${attributes}>${content}</button>`;
}
function rwHelp(label, explanation) {
  return `<button type="button" class="info" aria-haspopup="dialog" aria-label="Help for ${rwEscape(label)}"
    data-help-label="${rwEscape(label)}" data-help-text="${rwEscape(explanation)}">i</button>`;
}
function rwField(id, label, explanation, control) {
  return `<div class="pw-field"><div class="pw-help-label"><label for="${rwEscape(id)}">${rwEscape(label)}</label>
    ${rwHelp(label, explanation)}</div>${control}</div>`;
}
function rwFeatureList(state, search, summarize) {
  const match = search.trim().toLowerCase();
  const byId = new Map(state.features.map((feature) => [feature.id, feature]));
  const order = new Set([...state.order, ...byId.keys()]);
  let total = 0,
    visible = 0,
    featureCount = 0;
  const cards = [];
  for (const id of order) {
    const feature = byId.get(id);
    if (!feature) continue;
    const status = feature.enabled ? "Active" : "Inactive";
    const tags = [feature.title, feature.description, id, feature.path, feature.origin, status]
      .join(" ")
      .toLowerCase();
    const groups = [];
    feature.scenarios.forEach((scenario, index) => {
      total++;
      const summary = summarize(scenario);
      if (
        ![tags, scenario.group, scenario.title, summary, scenario.source]
          .join(" ")
          .toLowerCase()
          .includes(match)
      )
        return;
      visible++;
      if (!groups.length || groups.at(-1).name !== scenario.group)
        groups.push({ name: scenario.group, rows: [] });
      groups.at(-1).rows.push(`<button type="button" class="ui-list-row sf-entry" data-rw-action="pick"
        data-rw-value="${rwEscape(JSON.stringify([id, index]))}"><span class="sf-entry-copy">
        <strong>${rwEscape(scenario.title)}</strong><span>${rwEscape(summary)}</span></span>
        <span class="sf-entry-arrow" aria-hidden="true">›</span></button>`);
    });
    if (!groups.length && !tags.includes(match)) continue;
    featureCount++;
    cards.push(`<section class="sf-feature" aria-labelledby="sf-feature-${featureCount}">
      <header class="sf-feature-head ui-section-heading"><div class="sf-feature-copy">
      <h3 id="sf-feature-${featureCount}">${rwEscape(feature.title || id)}</h3>
      <small class="sf-feature-meta"><span title="${rwEscape(feature.path)}">${rwEscape(feature.origin)}</span><span>${status}</span></small></div>
      <div class="sf-feature-actions">${rwButton("Edit feature", "feature-edit", id)}${rwButton("+ Scenario", "new-in-feature", id)}</div>
      ${feature.description ? `<p class="sf-feature-description">${rwEscape(feature.description)}</p>` : ""}</header>
      ${
        groups
          .map(
            (
              group
            ) => `<div class="sf-rule-group">${group.name ? `<h4 class="sf-rule-title"><span>Rule</span> ${rwEscape(group.name)}</h4>` : ""}
        ${group.rows.join("")}</div>`
          )
          .join("") || '<p class="sf-empty-feature">This feature has no scenarios yet.</p>'
      }
      </section>`);
  }
  const empty = state.features.length
    ? "No matching features or scenarios."
    : "No features yet. Create a feature to add its first scenario.";
  return {
    count: `${visible === total ? total : visible + " of " + total} in ${featureCount} feature${featureCount === 1 ? "" : "s"}`,
    html: cards.join("") || `<p class="pw-lib-empty">${empty}</p>`
  };
}
function rwOverview(state, search, summarize) {
  const rows = rwFeatureList(state, search, summarize);
  return `<h1>Scenarios</h1><p class="kg-lead">A scenario tells the Assistant what to do when its conditions are met. A feature groups related scenarios.</p>
    <section class="pw-library rw-overview sf-catalog"><header class="pw-lib-head">
    <h2 class="pw-help-label">All scenarios <small data-rw-count role="status">${rows.count}</small>
    ${rwHelp("Features and scenarios", "A feature is one file. Its description explains the scenarios to the people editing them. LODEON checks each active scenario’s conditions during the Assistant turn and applies its actions when they match. A Rule heading can group scenarios within the feature. Only a separately assigned model instruction is sent as a prompt for the matching scenario.")}</h2>
    <div class="rw-overview-actions">${rwButton("New feature", "new-feature", "", "kg-primary")}</div></header>
    <div class="pw-lib-search"><label for="rw-overview-search">Find a scenario</label><input id="rw-overview-search" type="search"
    value="${rwEscape(search)}" placeholder="Scenario, feature, rule or file name"></div><div class="sf-feature-list">${rows.html}</div></section>`;
}
const rwChildHeading =
  /^\s*(?:@|(?:Rule|Background|Scenario(?: Outline| Template)?|Example|Examples|Scenarios):)/;
function rwCheckFeatureHeader(title, description) {
  if (!title.trim() || /[\r\n]/.test(title)) throw Error("Give the feature a title on one line.");
  if (
    description
      .split(/\r?\n/)
      .some(
        (line) =>
          rwChildHeading.test(line) ||
          /^\s*(?:Feature:|#|\||"""|`{3}|(?:Given|When|Then|And|But|\*)(?:\s|$))/.test(line)
      )
  )
    throw Error(
      "Use plain text for the description. Add scenarios and their steps in the scenario designer."
    );
}
function rwFeatureText(feature, title, description) {
  rwCheckFeatureHeader(title, description);
  const newline = feature.text?.includes("\r\n") ? "\r\n" : "\n";
  const lines = (feature.text || "").split(newline);
  const heading = lines.findIndex((line) => /^\s*Feature:/.test(line));
  if (heading < 0)
    throw Error("The feature file has no Feature heading. Open its Gherkin source to correct it.");
  const indent = lines[heading].match(/^\s*/)[0];
  if (title !== feature.title) lines[heading] = indent + "Feature: " + title;
  if (description !== feature.description) {
    const prose = [];
    for (let i = heading + 1; i < lines.length && !rwChildHeading.test(lines[i]); i++)
      if (lines[i].trim() && !/^\s*#/.test(lines[i])) prose.push(i);
    const start = prose[0] ?? heading + 1,
      end = prose.length ? prose.at(-1) + 1 : start;
    const originalIndent = prose.length ? lines[start].match(/^[ \t]*/)[0] : indent + "  ";
    const words = description ? description.split(/\r?\n/).map((line) => line && originalIndent + line) : [];
    lines.splice(
      start,
      end - start,
      ...words,
      ...lines.slice(start, end).filter((line) => /^\s*#/.test(line))
    );
  }
  return lines.join(newline);
}
function rwReplaceSource(text, scenario, source) {
  const newline = text.includes("\r\n") ? "\r\n" : "\n";
  const lines = text.split(newline);
  const replacement = source == null ? [] : source.split(/\r?\n/);
  lines.splice(scenario.start, scenario.end - scenario.start, ...replacement);
  return lines.join(newline);
}
function rwAppendSource(text, scene) {
  const newline = text.includes("\r\n") ? "\r\n" : "\n";
  const lines = text.split(newline);
  const groups = lines.flatMap((line, index) => {
    const match = line.match(/^(\s*)Rule:\s*(.*?)\s*$/);
    return match ? [{ index, indent: match[1], name: match[2] }] : [];
  });
  const group = scene.group ? groups.findIndex((row) => row.name === scene.group) : -1;
  if (scene.group && group < 0) throw Error("Choose a group from this feature.");
  let at = groups[group + 1]?.index ?? lines.length;
  while (at > 0 && /^\s*(?:$|#|@)/.test(lines[at - 1])) at--;
  const source = scene.source.trimEnd().split(/\r?\n/);
  const oldIndent = source[0].match(/^[ \t]*/)[0],
    indent = group < 0 ? "  " : groups[group].indent + "  ";
  const body = source.map((line) =>
    !line.trim() ? "" : indent + (line.startsWith(oldIndent) ? line.slice(oldIndent.length) : line)
  );
  lines.splice(at, 0, "", ...body, ...(at < lines.length && lines[at].trim() ? [""] : []));
  return lines.join(newline) + (lines.at(-1) ? newline : "");
}
function rwSlug(title) {
  return (
    title
      .trim()
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "") || "unnamed"
  );
}
function rwScenarioId(feature, scene) {
  return [feature.title, scene.group, scene.title].filter(Boolean).map(rwSlug).join("-");
}
function rwFeatureModal(form, feature) {
  const title = rwField(
    "sf-title",
    "Feature title",
    "This heading groups the scenarios in this feature file.",
    `<input id="sf-title" data-sf="title" value="${rwEscape(form.title)}" required>`
  );
  const description = rwField(
    "sf-description",
    "Description (optional)",
    "Explain what these scenarios have in common for the people editing the graph.",
    `<textarea id="sf-description" data-sf="description" rows="4">${rwEscape(form.description)}</textarea>`
  );
  return `<p class="block">A feature groups related scenarios. Its description is for the people editing this graph. Changing the description has no effect on which scenarios run or what the Assistant sends to the model.</p>
    ${title}${description}${feature.local ? "" : '<p class="small">Saving an edit creates a feature override in this graph’s package.</p>'}
    <div class="pw-actions">${rwButton("Evaluation settings", "evaluation")}${rwButton("Edit Gherkin source", "feature-source")}</div>`;
}
function rwEvaluation(form, state) {
  const active = `<label class="pw-help-label"><input type="checkbox" data-sf="enabled" ${form.enabled ? "checked" : ""}> Use this feature in Assistant turns</label>`;
  const position = rwField(
    "sf-position",
    "File order",
    "Active features are checked in this order. A matching scenario can stop the checks that follow.",
    `<select id="sf-position" data-sf="position" ${form.enabled ? "" : "disabled"}>
    ${state.order
      .filter((id) => id !== form.id)
      .concat([null])
      .map((id, i) => {
        const title = state.features.find((f) => f.id === id)?.title;
        return `<option value="${i}" ${i === form.position ? "selected" : ""}>${i + 1} · ${title ? "Before " + rwEscape(title) : "Last"}</option>`;
      })
      .join("")}</select>`
  );
  return `<div class="pw-editor">${active}${position}<h3>Limits for this graph</h3>
    ${rwField(
      "sf-max",
      "Maximum matches per turn",
      "Limits how often active scenarios together can match during one Assistant turn.",
      `<input type="number" id="sf-max" min="1" step="1" data-sf="maxMatchesPerTurn" value="${rwEscape(form.limits.maxMatchesPerTurn)}">`
    )}
    <label class="pw-help-label"><input type="checkbox" data-sf="oncePerRulePerTurn" ${form.limits.oncePerRulePerTurn ? "checked" : ""}> Match each scenario only once per turn</label></div>`;
}
