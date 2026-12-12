function createScenarioEditor({
  root,
  author,
  post,
  changed,
  draw,
  note,
  button,
  escape,
  getState,
  getSelection,
  appendScenarios
}) {
  const definitions = scenarioDefinitions(getState().grammar);
  const help = rwHelp,
    field = rwField;
  const options = (pairs, selected) =>
    pairs
      .map(
        ([value, label]) =>
          `<option value="${escape(value)}" ${value === selected ? "selected" : ""}>${escape(label)}</option>`
      )
      .join("");
  const assistance = createScenarioAssistance({
    root,
    author,
    escape,
    button,
    draw,
    getSelection,
    getState,
    note,
    apply: applySuggestions
  });
  const drafts = new WeakMap();
  function draft() {
    const { scenario } = getSelection();
    if (!drafts.has(scenario))
      drafts.set(scenario, {
        picker: "",
        search: "",
        testing: false,
        result: null,
        example: "",
        testNumber: 0
      });
    return drafts.get(scenario);
  }
  function selectionOptions(key) {
    if (key === "template") return Object.keys(getState().templates);
    if (key === "worker") return getState().workerTasks;
    if (key === "task") return getState().tasks;
    if (key === "status") return ["success", "error"];
    if (key === "phase") return ["tool-loop", "model-call"];
    return [];
  }
  function moment(scene) {
    const conditions = scene.conditions.map((b) => b.text);
    if (scene.actions.some((b) => /^offer only tools:?$/.test(b.text)))
      return "Checked before the next model call to decide which tools the Assistant can use.";
    if (conditions.some((text) => /^the last tool (status|result)/.test(text)))
      return "Checked after a tool result, while the Assistant is still researching.";
    if (conditions.some((text) => /^current (tool calls|content fallback calls) (exist|contain)/.test(text)))
      return "Checked before LODEON runs the tools requested by the Assistant.";
    if (conditions.includes("the last assistant message has no tool calls"))
      return "Checked when the Assistant replies without asking to use a tool.";
    return "Checked during research, as LODEON decides what to do next.";
  }
  function inline(key, value, ref, editable) {
    if (!editable) return `<code>${escape(value || '""')}</code>`;
    const attr = `class="rw-inline-value${key === "pattern" ? " rw-inline-pattern" : ""}" data-rw-input="value" data-rw-ref="${ref}" data-rw-operand="${key}" aria-label="${scenarioOperandNames[key]}"`;
    const choices = selectionOptions(key);
    if (choices.length)
      return `<select ${attr}>${options(
        [...new Set([value, ...choices])].map((v) => [v, v]),
        value
      )}</select>`;
    if (key === "pattern") return `<textarea ${attr} rows="2" spellcheck="false">${escape(value)}</textarea>`;
    const inputType = ["count", "positive"].includes(key)
      ? 'type="number" min="0" step="1"'
      : `type="text" spellcheck="false" size="${Math.min(28, Math.max(4, value.length + 1))}"`;
    return `<input ${attr} ${inputType} ${key === "tool" ? 'list="rw-known-tools"' : ""} value="${escape(value)}">`;
  }
  function card(block, lane, index, length, editable) {
    const ref = `${lane}/${index}`,
      { def, args } = scenarioSpec(definitions, block);
    const choice = scenarioSwitches.find(([, pairs]) => pairs.some(([value]) => value === block.text));
    let sentence;
    if (choice && editable)
      sentence = `${escape(choice[0])} <select class="rw-inline-value" data-rw-input="switch" data-rw-ref="${ref}" aria-label="${escape(choice[0])}">${options(choice[1], block.text)}</select>`;
    else if (scenarioCopy[def?.id])
      sentence = scenarioCopy[def.id]
        .split(/(\{\w+\})/)
        .map((piece) =>
          piece.startsWith("{")
            ? inline(piece.slice(1, -1), args[piece.slice(1, -1)], ref, editable)
            : escape(piece)
        )
        .join("");
    else sentence = escape(scenarioFacts[block.text] || def?.label || block.text);
    const rows = block.rest
      .filter((line) => /^\s*\|/.test(line))
      .map((line) => line.trim().slice(1, -1).trim());
    let table = rows.length
      ? `<span class="rw-values">${rows.map((row) => `<span>${escape(row)}</span>`).join("")}</span>`
      : "";
    if (editable && def?.id === "scope")
      table = `<textarea class="rw-inline-tools" rows="3" aria-label="Allowed tools, one per line" data-rw-input="tools" data-rw-ref="${ref}">${escape(rows.join("\n"))}</textarea>`;
    const attrs = `data-rw-lane="${lane}" data-rw-index="${index}"`;
    const control = (label, action, title, disabled) =>
      button(
        label,
        action,
        ref,
        "ld-icon-button rw-tiny",
        `aria-label="${title}" title="${title}" ${disabled ? "disabled" : ""}`
      );
    const grip = editable
      ? `<span class="rw-grip" draggable="true" data-rw-block="${ref}" ${attrs} aria-hidden="true" title="Drag to reorder">⠿</span>`
      : "";
    const tools = editable
      ? `<div class="rw-card-tools">${control("↑", "up", "Move block up", index === 0)}${control("↓", "down", "Move block down", index + 1 === length)}${control("×", "remove", "Remove block", false)}</div>`
      : "";
    return `<div class="rw-card" tabindex="-1" ${attrs}>${grip}<span class="rw-card-body"><span class="rw-block-keyword">${lane === "actions" ? index + 1 : index ? "And" : "If"}</span><span class="rw-card-label">${sentence}</span>${table}</span>${tools}</div>`;
  }
  function palette(lane) {
    const d = draft();
    if (d.picker !== lane) return "";
    const title = lane === "conditions" ? "Choose a condition" : "Choose an action";
    const items = definitions
      .filter((def) => def.lane === lane)
      .map((def) =>
        button(
          def.label,
          "insert",
          def.id,
          "token rw-picker-item",
          `draggable="true" data-rw-template="${escape(def.id)}" data-rw-label="${escape((def.label + " " + def.pattern).toLowerCase())}" title="Click to add or drag to a position"`
        )
      )
      .join("");
    return `<section class="rw-picker" aria-label="${title}"><div class="rw-palette-head"><label for="rw-find-block">${title}</label>${button("Close", "picker", lane)}</div>
      <input id="rw-find-block" type="search" placeholder="Search available ${lane}…" data-rw-input="filter" value="${escape(d.search)}"><div class="rw-picker-groups">${items}</div><p data-rw-no-block hidden>No matching ${lane}.</p></section>`;
  }
  function laneView(scene, lane, editable) {
    const conditions = lane === "conditions",
      blocks = scene[lane];
    return `<section class="rw-lane rw-${lane}" data-rw-lane="${lane}"><header><h3>${conditions ? "If all of these are true" : "Then LODEON will"}</h3>
      ${conditions ? help("Conditions", "Every condition must match at the same evaluation point.") : help("Action order", "LODEON reads actions from top to bottom. A model request hands control back to the Assistant.")}</header>
      <div class="rw-stack">${blocks.map((b, i) => card(b, lane, i, blocks.length, editable)).join("")}</div>${editable ? button(conditions ? "+ Add a condition" : "+ Add an action", "picker", lane, "ui-drop rw-drop", `data-rw-lane="${lane}" aria-expanded="${draft().picker === lane}"`) + palette(lane) : ""}</section>`;
  }
  function featureContext({ feature, scenario, creating, newFeature }) {
    if (newFeature)
      return `<section class="rw-feature-create"><h2>New feature</h2>
      ${field("rw-new-feature-title", "Feature title", "Name the behavior shared by the scenarios in this file.", `<input id="rw-new-feature-title" required data-rw-input="feature-title" value="${escape(feature.title)}">`)}
      ${field("rw-new-feature-description", "Feature description (optional)", "Describe when or why this set of scenarios is useful.", `<textarea id="rw-new-feature-description" rows="2" data-rw-input="feature-description">${escape(feature.description)}</textarea>`)}</section>`;
    const groups = [...new Set(feature.scenarios.map((s) => s.group).filter(Boolean))];
    const group =
      creating && groups.length
        ? field(
            "rw-group",
            "Group within this feature",
            "Place this scenario under an existing Gherkin Rule, or directly under the feature.",
            `<select id="rw-group" data-rw-input="group">${options([["", "No group"], ...groups.map((g) => [g, g])], scenario.group)}</select>`
          )
        : "";
    return `<div class="rw-feature-context"><dl><div><dt>Feature</dt><dd><strong>${escape(feature.title)}</strong>${feature.description ? `<p>${escape(feature.description)}</p>` : ""}</dd></div>
      ${!creating && scenario.group ? `<div><dt>Rule group ${help("Rule group", "A Gherkin Rule groups scenarios within this feature.")}</dt><dd>${escape(scenario.group)}</dd></div>` : ""}</dl>${group}</div>`;
  }
  function promptActions(scene) {
    return scene.actions
      .map((block) => scenarioSpec(definitions, block).def?.id)
      .filter((id) => ["continue", "worker", "retry", "proposal", "final", "final-alt"].includes(id));
  }
  function promptPanel(scene, { feature, scenario, creating, editable }) {
    const instruction = scenario.instruction,
      actions = promptActions(scene);
    const saved = getState()
      .features.find((f) => f.id === feature.id)
      ?.scenarios.find((s) => s.id === scenario.id);
    const others = [...(saved?.retainedInstructions || []), saved?.instruction].filter(
      (other) => other && other.id !== instruction?.id
    );
    const canAssign = (creating || feature.enabled) && actions.length === 1;
    if (!instruction && !others.length && !canAssign) return "";
    const heading = `<header class="rw-instruction-head ui-section-heading"><h2>Instruction for the next model call</h2>${help("Instruction for the next model call", "When this scenario matches, LODEON takes the configured action. Its optional instruction tells the model how to handle the next call.")}</header>`;
    const vars = ["continue", "worker", "final", "final-alt"].includes(actions[0])
      ? ["model_task", "completion_reason"]
      : ["model_task"];
    const base = scenario.inheritedInstruction;
    const dormant = instruction?.active === false;
    const differs =
      base &&
      (instruction?.text !== base.text ||
        instruction?.role !== base.role ||
        instruction?.id !== base.id ||
        dormant);
    const restore =
      editable && base && feature.enabled && !dormant
        ? button(
            "Restore instance instruction",
            "instruction-restore",
            "",
            "ld-button",
            differs && scenario.instructionEdit !== "inherit" ? "" : "hidden"
          )
        : "";
    let content;
    if (!instruction)
      content =
        editable && canAssign
          ? button("Add instruction", "instruction-add")
          : "<p>This scenario uses the usual instructions for the next model call.</p>";
    else
      content = `${dormant ? '<p class="small">Not in use · This instruction is saved with the scenario.</p>' : ""}<textarea id="rw-wording" aria-label="Instruction for the next model call" rows="5" data-rw-input="instruction-text" ${editable ? "" : "readonly"}>${escape(instruction.text)}</textarea>
      <span class="pw-help-label"><label for="rw-role">Message role</label>${help("Message role", "System sends these words as instructions for the model. User sends them as a request alongside the turn’s user messages. For example, a System instruction can say “Explain what you checked”, while a User request can say “Give me a short list”.")}</span>
      <select id="rw-role" data-rw-input="instruction-role" ${editable ? "" : "disabled"}>${options(
        [
          ["system", "System"],
          ["user", "User"]
        ],
        instruction.role
      )}</select>
      ${editable && actions.length === 1 ? `<div class="rw-variables"><span>Insert variable ${help("Insert a value", "Insert the task name or, when available for this action, the reason the research is continuing or ending.")}</span>${vars.map((v) => button(v === "model_task" ? "Model task" : "Completion reason", "instruction-variable", v, "ld-button pw-var-row")).join("")}</div>` : ""}
      ${actions.length !== 1 ? '<p role="status">This instruction needs exactly one model action. Adjust the actions or remove the instruction.</p>' : ""}
      ${instruction.path ? `<small>${escape(instruction.origin)} · <code>${escape(instruction.path)}</code></small>` : ""}${editable && !dormant ? button("Remove instruction", "instruction-remove") : ""}
      ${editable && dormant && canAssign ? button("Use instruction", "instruction-use") : ""}`;
    const links = others
      .map((other) =>
        button(
          (other.active ? "In use" : "Not in use") + " · " + (other.path || other.id),
          "open-instruction",
          other.id
        )
      )
      .join("");
    return `<section class="rw-instruction">${heading}${content}${restore}${links ? `<div class="pw-actions">${links}</div>` : ""}</section>`;
  }
  function trial(scene, enabled) {
    const d = draft();
    const tool =
      scene.conditions
        .map((block) => scenarioSpec(definitions, block))
        .find((part) => part.def?.id === "tool")?.args.tool || "run_sparql";
    const instruction = getSelection().scenario.instruction;
    let message = d.result?.message || "";
    if (d.result?.match) {
      const actions = scene.actions.map((block) => scenarioSpec(definitions, block).def?.label || block.text);
      message = "Matches → " + actions.join(" → ") + ".";
      if (enabled && instruction?.active && promptActions(scene).length === 1)
        message += " The model would receive this scenario’s instruction.";
    }
    return `<section class="rw-trial"><div><h3>Example tool result</h3><small>${escape(tool)} · story proposals off · no pending calls</small></div>
      <div class="rw-cases">${[
        ["empty", "0 rows"],
        ["rows", "3 rows"],
        ["error", "Endpoint error"]
      ]
        .map(([id, label]) =>
          button(label, "example", id, "ld-button ui-segment rw-case", `aria-pressed="${d.example === id}"`)
        )
        .join("")}</div>
      ${d.result ? `<p role="status">${escape(message)}${enabled ? "" : " This file is inactive in the graph."}</p>` : ""}</section>`;
  }
  function html() {
    const selection = getSelection(),
      { feature, scenario, creating, newFeature, editable, inherited } = selection;
    const scene = scenarioBlocks(scenario.source),
      d = draft();
    const origin = creating
      ? "New in this graph"
      : inherited && editable
        ? "Customized for this graph"
        : scenario.origin;
    const heading = creating ? (newFeature ? "New feature and first scenario" : "New scenario") : scene.title;
    const tools = new Set(
      getState().features.flatMap((f) =>
        Array.from(
          (f.text || "").matchAll(/(?:tool call is|execute tool) "([\w-]+)"|^\s*\|\s*([\w-]+)\s*\|\s*$/gm),
          (m) => m[1] || m[2]
        )
      )
    );
    const control = editable
      ? button("Suggest with AI", "ai-toggle", "", "ld-button", `aria-expanded="${assistance.isOpen()}"`)
      : button("Customize for this graph", "customize", "", "kg-primary");
    const lifecycle =
      creating || !editable
        ? ""
        : inherited
          ? button("Restore inherited scenario", "restore")
          : button("Delete scenario", "delete");
    const path = feature.path || "";
    return `<div class="rw-editor"><header class="rw-editor-head">${button("← All scenarios", "all", "", "ld-button rw-back")}
      <div class="rw-editor-title"><h1 data-rw-scenario-heading>${escape(heading)}</h1><span class="rw-origin">${escape(origin)}</span></div><div class="rw-editor-toolbar">${control}${lifecycle}</div></header>
      <div class="rw-scenario-fields pw-editor">${featureContext(selection)}${field("rw-scenario-title", "Scenario title", "This is the Scenario heading in the Gherkin feature file. Its model instruction stays linked when you rename the scenario.", `<input id="rw-scenario-title" type="text" required data-rw-input="title" value="${escape(scene.title)}" ${editable ? "" : "readonly"}>`)}</div>
      ${editable ? assistance.html() : ""}<div class="rw-editor-grid"><section class="rw-builder"><header><h2>Scenario designer</h2>${help("Scenario designer", "Choose when this scenario applies and what LODEON should do. Drag a block by its handle or use the arrows to reorder it.")}</header>
      <p class="rw-phase">${escape(moment(scene))}</p>${laneView(scene, "conditions", editable)}${laneView(scene, "actions", editable)}<datalist id="rw-known-tools">${[
        ...tools
      ]
        .sort()
        .map((v) => `<option value="${escape(v)}"></option>`)
        .join("")}</datalist></section>
      <aside class="rw-source"><header class="ui-section-heading"><h2>Gherkin preview</h2>${help("Gherkin preview", "These are the exact conditions and actions for this scenario. The preview updates as you edit. Its optional model instruction is stored separately.")}</header>
      <pre class="rw-code" aria-label="Gherkin for this scenario">${scenarioCode(scenario.source, escape)}</pre><p>${path ? `<code data-rw-path>${escape(path)}</code>` : "The new feature file will be listed here after saving."} ${!creating && feature.origin === "Package" && path ? `<a class="kg-link" href="/files?path=${encodeURIComponent(path)}">View file</a>` : ""}</p></aside></div>
      ${promptPanel(scene, selection)}<div class="rw-editor-extras">${button("Try this scenario", "toggle-test", "", "ld-button rw-aux-toggle", `aria-expanded="${d.testing}"`)}${d.testing ? trial(scene, feature.enabled || newFeature) : ""}</div></div>`;
  }
  function updateSource(scene, redraw = true) {
    const { scenario, creating } = getSelection(),
      d = draft();
    scenario.title = scene.title;
    scenario.source = scenarioSource(scene);
    d.testNumber++;
    d.result = null;
    d.example = "";
    changed();
    if (redraw) {
      draw();
      return;
    }
    root.querySelector(".rw-source pre").innerHTML = scenarioCode(scenario.source, escape);
    root.querySelector(".rw-phase").textContent = moment(scene);
    if (!creating) root.querySelector("[data-rw-scenario-heading]").textContent = scene.title;
    root.querySelector('.rw-trial [role="status"]')?.remove();
    root.querySelector(".rw-proposal")?.remove();
  }
  function focusBlock(lane, index, action) {
    const card = root.querySelector(`.rw-card[data-rw-lane="${lane}"][data-rw-index="${index}"]`);
    const focus =
      (action && card?.querySelector(`[data-rw-action="${action}"]:enabled`)) ||
      card ||
      root.querySelector(`.rw-drop[data-rw-lane="${lane}"]`);
    focus?.focus({ preventScroll: true });
  }
  function insert(id, at) {
    const def = definitions.find((def) => def.id === id);
    if (!def || !getSelection().editable) return;
    const scene = scenarioBlocks(getSelection().scenario.source),
      list = scene[def.lane];
    const values = {
      tool: "run_sparql",
      status: "success",
      count: "0",
      positive: "1",
      phase: "model-call",
      task: "plan",
      worker: "query",
      argument: "query",
      pattern: "data",
      value: "",
      variable: "query",
      error: "assistant.tool_call_required",
      template: selectionOptions("template")[0]
    };
    if (def.keys.includes("template") && !values.template) {
      note("This action needs a registered query template in this graph.");
      return;
    }
    const block = {
      text: scenarioSentence(def.pattern, values),
      indent: scene.indent,
      rest: def.id === "scope" ? [scene.indent + "  | run_sparql |"] : []
    };
    const index = at ?? list.length;
    list.splice(index, 0, block);
    draft().picker = "";
    updateSource(scene);
    focusBlock(def.lane, index);
  }
  function move(lane, from, to) {
    const scene = scenarioBlocks(getSelection().scenario.source),
      list = scene[lane];
    if (!getSelection().editable || !list || from === to || to < 0 || to >= list.length || !list[from])
      return;
    list.splice(to, 0, list.splice(from, 1)[0]);
    updateSource(scene);
    focusBlock(lane, to, to > from ? "down" : "up");
  }
  function editInstruction(next, mode, redraw = true) {
    const { scenario } = getSelection();
    scenario.instruction = next;
    scenario.instructionEdit =
      mode === "inherit"
        ? "inherit"
        : next
          ? {
              ...(next.id ? { id: next.id } : {}),
              text: next.text,
              role: next.role,
              active: next.active !== false
            }
          : null;
    changed();
    if (redraw) draw();
    else {
      const reset = root.querySelector('[data-rw-action="instruction-restore"]'),
        base = scenario.inheritedInstruction;
      if (reset && base)
        reset.hidden = next?.id === base.id && next?.role === base.role && next?.text === base.text;
    }
  }
  function applySuggestions(suggestions, { append }) {
    const { scenario } = getSelection();
    const submitted = suggestions.map((s) => ({
      title: s.title,
      source: s.source,
      group: scenario.group,
      instruction: null
    }));
    if (!append) {
      const first = submitted.shift();
      // Retain original indentation, tags and author comments around a replacement.
      const old = scenarioBlocks(scenario.source),
        replacement = scenarioBlocks(first.source);
      const base = old.heading.match(/^\s*/)[0];
      for (const step of [...replacement.conditions, replacement.trigger, ...replacement.actions].filter(
        Boolean
      )) {
        step.indent = base + step.indent;
        step.rest = step.rest.map((line) => line && base + line);
      }
      replacement.before = old.before;
      replacement.heading = old.heading;
      replacement.prefix = [...old.prefix, ...replacement.prefix];
      const oldSteps = [...old.conditions, old.trigger, ...old.actions].filter(Boolean);
      replacement.prefix.push(...oldSteps.flatMap((b) => b.rest.filter((line) => /^\s*#/.test(line))));
      scenario.title = first.title;
      scenario.source = scenarioSource(replacement);
      const d = draft();
      d.testNumber++;
      d.example = "";
      d.result = null;
    }
    if (submitted.length) appendScenarios(submitted);
    changed();
  }
  async function click(action, value) {
    const selection = getSelection();
    if (!selection) return false;
    const { scenario, editable } = selection,
      d = draft();
    if (action === "toggle-test") {
      d.testing = !d.testing;
      draw();
      return true;
    }
    if (action === "example") {
      const sequence = ++d.testNumber;
      d.example = value;
      d.result = null;
      draw();
      try {
        const result = await post("try-example", { source: scenario.source, example: value });
        if (sequence === d.testNumber && getSelection()?.scenario === scenario) {
          d.result = result;
          draw();
        }
      } catch (error) {
        if (sequence === d.testNumber && getSelection()?.scenario === scenario) throw error;
      }
      return true;
    }
    if (!editable) return false;
    if (action.startsWith("ai-")) return assistance.click(action);
    if (action === "picker") {
      d.picker = d.picker === value ? "" : value;
      d.search = "";
      draw();
      (d.picker
        ? root.querySelector("#rw-find-block")
        : root.querySelector(`.rw-drop[data-rw-lane="${value}"]`)
      )?.focus();
    } else if (action === "insert") insert(value);
    else if (["up", "down", "remove"].includes(action)) {
      const [lane, rawIndex] = value.split("/"),
        index = Number(rawIndex);
      if (action === "remove") {
        const scene = scenarioBlocks(scenario.source),
          [removed] = scene[lane].splice(index, 1);
        scene.prefix.push(...removed.rest.filter((line) => /^\s*#/.test(line)));
        updateSource(scene);
        focusBlock(lane, Math.min(index, scene[lane].length - 1), "remove");
      } else move(lane, index, index + (action === "up" ? -1 : 1));
    } else if (action === "instruction-add") {
      editInstruction({ text: "", role: "system" });
      root.querySelector("#rw-wording")?.focus();
    } else if (action === "instruction-remove") editInstruction(null);
    else if (action === "instruction-restore")
      editInstruction({ ...scenario.inheritedInstruction, active: true }, "inherit");
    else if (action === "instruction-use") editInstruction({ ...scenario.instruction, active: true });
    else if (action === "instruction-variable") {
      const target = root.querySelector("#rw-wording");
      target.setRangeText("{{" + value + "}}", target.selectionStart, target.selectionEnd, "end");
      target.focus();
      input(target);
    } else return false;
    return true;
  }
  function filterPalette(text) {
    const items = [...root.querySelectorAll("[data-rw-label]")];
    for (const item of items) item.hidden = !item.dataset.rwLabel.includes(text.trim().toLowerCase());
    const empty = root.querySelector("[data-rw-no-block]");
    if (empty) empty.hidden = items.some((item) => !item.hidden);
  }
  function input(el) {
    const k = el.dataset.rwInput,
      selection = getSelection();
    if (!selection?.editable || !k) return false;
    if (assistance.input(el)) return true;
    const { feature, scenario } = selection,
      value = el.value;
    if (k === "filter") {
      draft().search = value;
      filterPalette(value);
      return true;
    }
    if (k === "feature-title" || k === "feature-description") {
      feature[k === "feature-title" ? "title" : "description"] = value;
      changed();
      return true;
    }
    if (k === "group") {
      scenario.group = value;
      changed();
      return true;
    }
    if (k === "instruction-text" || k === "instruction-role") {
      editInstruction(
        { ...scenario.instruction, [k === "instruction-text" ? "text" : "role"]: value },
        undefined,
        false
      );
      return true;
    }
    const scene = scenarioBlocks(scenario.source);
    if (k === "title") {
      scene.title = value;
      updateSource(scene, false);
      return true;
    }
    if (!["value", "switch", "tools"].includes(k)) return false;
    const [lane, index] = el.dataset.rwRef.split("/"),
      block = scene[lane][Number(index)];
    if (!block) return false;
    let error = "";
    if (k === "switch") block.text = value;
    if (k === "tools") {
      const tools = value
        .split(/\r?\n/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (
        !tools.length ||
        tools.some((tool) => !/^[A-Za-z_][\w-]*$/.test(tool)) ||
        new Set(tools).size !== tools.length
      )
        error = "Enter a different tool name on each line.";
      else
        block.rest = [
          ...tools.map((tool) => `${block.indent}  | ${tool} |`),
          ...block.rest.filter((line) => !/^\s*\|/.test(line))
        ];
    }
    if (k === "value") {
      const key = el.dataset.rwOperand,
        { def, args } = scenarioSpec(definitions, block);
      if (!def) return false;
      if (!value && key !== "value") error = "Enter a value.";
      else if (/[\r\n]/.test(value) || (key !== "pattern" && value.includes('"')))
        error = "Enter a single value.";
      else if (["count", "positive"].includes(key) && !/^\d+$/.test(value))
        error = "Enter a whole number of zero or more.";
      else if (key === "tool" && !/^[A-Za-z_][\w-]*$/.test(value)) error = "Enter a tool name.";
      else if (["variable", "argument"].includes(key) && !/^[A-Za-z_]\w*$/.test(value))
        error = "Enter a valid argument or variable name.";
      else if (key === "error" && !/^[A-Za-z]\w*(?:\.\w+)+$/.test(value))
        error = "Enter a dotted error code.";
      else block.text = scenarioSentence(def.pattern, { ...args, [key]: value });
    }
    el.setCustomValidity(error);
    el.setAttribute("aria-invalid", String(!!error));
    if (!error) updateSource(scene, false);
    return true;
  }
  function attach() {
    const board = root.querySelector(".rw-builder");
    if (!board || !getSelection().editable) return;
    filterPalette(draft().search);
    let dragging = null;
    function clear() {
      board.querySelectorAll(".rw-over,[data-rw-insert]").forEach((node) => {
        node.classList.remove("rw-over");
        delete node.dataset.rwInsert;
      });
    }
    function target(event) {
      const zone = event.target.closest(".rw-card,.rw-drop");
      return dragging && zone?.dataset.rwLane === dragging.lane ? zone : null;
    }
    function side(event, zone) {
      const rect = zone.getBoundingClientRect();
      return event.clientY < rect.top + rect.height / 2 ? "before" : "after";
    }
    board.ondragstart = (event) => {
      const item = event.target.closest("[data-rw-template],[data-rw-block]");
      if (!item) return;
      const id = item.dataset.rwTemplate;
      dragging = id
        ? { id, lane: definitions.find((def) => def.id === id).lane }
        : { lane: item.dataset.rwLane, index: Number(item.dataset.rwIndex) };
      event.dataTransfer.effectAllowed = id ? "copy" : "move";
      event.dataTransfer.setData("text/plain", id || item.dataset.rwBlock);
    };
    board.ondragover = (event) => {
      const zone = target(event);
      clear();
      if (!zone) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = dragging.id ? "copy" : "move";
      if (zone.classList.contains("rw-card")) zone.dataset.rwInsert = side(event, zone);
      else zone.classList.add("rw-over");
    };
    board.ondrop = (event) => {
      const zone = target(event);
      if (!zone) return;
      event.preventDefault();
      const data = dragging;
      dragging = null;
      clear();
      const at = zone.classList.contains("rw-card")
        ? Number(zone.dataset.rwIndex) + (side(event, zone) === "after" ? 1 : 0)
        : board.querySelectorAll(`.rw-card[data-rw-lane="${data.lane}"]`).length;
      if (data.id) insert(data.id, at);
      else move(data.lane, data.index, at - (data.index < at ? 1 : 0));
    };
    board.ondragend = () => {
      dragging = null;
      clear();
    };
  }
  return {
    html,
    attach,
    click,
    input,
    draftAssistance: assistance.snapshot,
    restoreAssistance: assistance.restore,
    summary: (scenario) => scenarioSummary(definitions, scenario)
  };
}
