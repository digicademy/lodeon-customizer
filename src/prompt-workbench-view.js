const pwConditions = {
  requiredToolUse: "When tool use is requested",
  storyProposalsEnabled: "When Story Proposals is on",
  storyContentAvailable: "With story content",
  projectKnowledgeAvailable: "With project memory",
  resultSetSelectionAvailable: "With selected result rows",
  ontologyContextAvailable: "With an ontology summary",
  turnToolEventsAvailable: "With tool results or errors",
  queryHandoffPending: "With a pending query handoff",
  suggestionToolContextAvailable: "With tool context for suggestions",
  toolTraceAvailable: "With the current tool trace",
  competencyQuestionsAvailable: "With competency questions"
};
const pwGroups = [
  ["Answers a question", ["chat", "synthesisContinuation", "finalSynthesis"]],
  ["Retries a story proposal", ["proposalRetry"]],
  ["Suggests questions", ["starterSuggestions", "followupSuggestions"]],
  ["Checks a model", ["toolCallingProbe"]]
];
const pwPurpose = {
  chat: "The Assistant reads the question and decides what to look up first.",
  synthesisContinuation:
    "The Assistant can refine a query or search again. Instructions here apply each time research continues.",
  finalSynthesis:
    "The Assistant writes the reply using what it found. Set any requirements for the answer here, such as how to cite a record.",
  proposalRetry:
    "The Assistant is asked to try a story proposal again. Guide how it uses the evidence to prepare the proposal.",
  starterSuggestions:
    "The Assistant is generating questions to start a conversation. Guide what it should suggest about this graph.",
  followupSuggestions:
    "The Assistant has a conversation to build on. Guide which questions it should suggest next.",
  toolCallingProbe:
    "LODEON tests a specific tool call separately. Only the instructions listed here and the technical test input are sent."
};
function pwButton(label, act, val = "", style = "ld-button", extra = "") {
  const content =
    act === "use-remove" || act === "var-remove"
      ? pwDialogEl.querySelector(".ui-close-control").innerHTML
      : pwEscape(label);
  return `<button type="button" class="${style}" data-act="pwork-${act}" data-val="${pwEscape(val)}" ${extra}>${content}</button>`;
}
const pwMessageRoles = [
  ["system", "System"],
  ["user", "User"]
];
function pwHelpButton(topic, label) {
  return pwButton("i", topic, "", "info", `aria-label="Help for ${pwEscape(label)}" aria-haspopup="dialog"`);
}
function pwTurnHelp() {
  pwDialog(
    "How an Assistant turn works",
    `<div class="pw-help-body">
    <p>A <b>turn</b> runs from a reader’s question to the Assistant’s reply. The steps in the menu tell you <b>when</b> your prompt will be used.</p><p>Suppose someone asks, “Which records have a date?”</p><ol class="pw-turn-steps">
    <li><strong>Initial research</strong>The Assistant reads the question and can ask the graph for records with dates.</li><li><strong>Continue research</strong>If a search returns too few records, the Assistant can revise its query and search again. This step can repeat.</li><li><strong>Final answer</strong>The Assistant writes the reply using the records it found. It can cite them here. Searching has finished.</li></ol><p>The model reads the system prompt on each of these calls. An instruction added to <b>Final answer</b> might ask for a table of dates. It applies only when the reply is written.</p><dl class="pw-turn-others">
    <div>
    <dt>Retry a proposal</dt>
    <dd>Used when the Assistant makes another attempt at a story proposal.</dd></div><div>
    <dt>Suggested questions</dt>
    <dd>Requested separately, before a conversation starts or after a reply.</dd></div><div>
    <dt>Test tool calling</dt>
    <dd>Checks whether a model can use a tool. This test has its own instructions.</dd></div></dl></div>`,
    pwCloseButton("Close")
  );
}
function pwRoleExample(role) {
  const system = role === "system",
    extra = "<strong>Cite records.</strong>";
  return `<dl class="pw-api-example">
    <div>
    <dt><code>system</code></dt>
    <dd>Use the graph.${system ? `<br>${extra}` : ""}</dd></div><div>
    <dt><code>messages[0]</code> · <code>role: user</code></dt>
    <dd>${system ? "" : extra + "<br>"}Which records have dates?<br>Model task: plan</dd></div></dl><p>${
      system
        ? "Claude receives “Cite records.” in its system field as an instruction from the application."
        : "Claude receives “Cite records.” in a user message alongside the reader’s question. The package supplied the first sentence."
    }</p>`;
}
function pwRoleHelp() {
  const role =
    document.querySelector(".pw-step:has(.pw-editor) .pw-placement-role")?.value === "user"
      ? "user"
      : "system";
  pwDialog(
    "Message role",
    `<div class="pw-help-body">
    <p>This setting tells LODEON how to send this prompt to the model API. Choose <b>System</b> for an instruction the model should follow. Choose <b>User</b> to send the text as a request on the user side of the conversation.</p><p><b>Example · Claude API.</b> Your prompt says “Cite records.” It comes immediately after the system prompt. Switch roles to see where that sentence goes in the same research request.</p><div class="pw-actions" role="group" aria-label="Try a role in the example">${pwMessageRoles
      .map(([value, title]) =>
        pwButton(title, "role-example", value, "ld-button ui-segment", `aria-pressed="${role === value}"`)
      )
      .join(
        ""
      )}</div><div id="pw-role-example" aria-live="polite">${pwRoleExample(role)}</div><p>In this example, OpenAI Responses sends the system text in <code>instructions</code>. Ollama Chat uses <code>role: system</code> and <code>role: user</code> on its messages.</p></div>`,
    pwCloseButton("Close")
  );
}
function pwField(id, label, help, control) {
  return `<div class="pw-field"><span class="pw-help-label"><label for="${id}">${pwEscape(label)}</label>${pwInfo(label, help)}</span>${control}</div>`;
}
const pwUsageHelp =
  "Select a step to open its prompt table and change the message role. Use + Add use to share the wording with another step. The × removes just that use.";
const pwSourceHelp =
  "Core supplies the default wording. Package means the wording comes from a package. To adapt a Core prompt, open it and choose Customize for this graph.";
function pwWithTitle(body, title) {
  const heading = "# " + title.trim();
  return /^# +[^\n]+/m.test(body) ? body.replace(/^# +[^\n]+/m, () => heading) : heading + "\n\n" + body;
}
function pwPlacement(draft, id, flow) {
  const when = ["", ...pwApp.state.conditions[flow]].find(
    (condition) => !pwCompatiblePlacement(draft, id, flow, condition)
  );
  return when === undefined ? null : { prompt: id, role: "system", ...(when ? { when } : {}) };
}
function pwPhase(flow) {
  return pwSteps[flow] || flow;
}
function pwCondition(when) {
  return pwConditions[when] || when || "Always";
}

function pwUses(draft, view, key, places = pwPlacements(draft, key)) {
  if (key === draft.base)
    return '<div class="pw-uses"><span class="pw-use-label">Used in</span><span class="pw-use-list"><button type="button" data-act="pwork-base" class="chip pw-use-readonly">System prompt</button></span></div>';
  const open = view.usePicker === key;
  const available = Object.keys(pwApp.state.conditions).filter(
    (flow) => !places.some((p) => p.flow === flow)
  );
  const chips = places
    .map(({ flow, i }) => {
      const repeated = places.some((p) => p.flow === flow && p.i !== i);
      const name = pwPhase(flow) + (repeated ? " · #" + (i + 1) : "");
      const reason = "Remove from " + name;
      return `<span class="chip pw-use-chip">${pwButton(
        name,
        "use-open",
        flow + "|" + i,
        "pw-use-open",
        'title="' + pwEscape("Edit this use in " + name) + '"'
      )}${pwButton(
        "×",
        "use-remove",
        flow + "|" + i,
        "ld-icon-button ui-close-control pw-use-remove",
        `aria-label="${pwEscape(reason)}" title="${pwEscape(reason)}"`
      )}</span>`;
    })
    .join("");
  const toggle = available.length
    ? pwButton(
        open ? "Cancel" : "+ Add use",
        "use-toggle",
        key,
        "ld-button pw-use-add",
        `aria-expanded="${open}"`
      )
    : "";
  const picker =
    open && available.length
      ? `<div class="pw-use-picker" role="group" aria-label="Choose when to use this prompt">${available
          .map((flow) => {
            const reason = pwPlacement(draft, key, flow) ? "" : pwCompatiblePlacement(draft, key, flow);
            if (!reason) return pwButton(pwPhase(flow), "use-add", flow);
            const hint = "pw-unavailable-" + flow;
            return `<div class="pw-use-unavailable">${pwButton(
              pwPhase(flow),
              "use-add",
              flow,
              "ld-button",
              `disabled aria-describedby="${hint}"`
            )}<small id="${hint}">${pwEscape(reason)}</small></div>`;
          })
          .join("")}</div>`
      : "";
  const inCatalog = view.mode === "library" && !view.libraryKey;
  return `<div class="pw-uses" data-pw-uses="${pwEscape(key)}" role="group" aria-label="Used in"><span class="pw-use-label pw-help-label">Used in${inCatalog ? "" : pwInfo("Used in", pwUsageHelp)}</span>
    <div class="pw-use-list">${chips || "<small>Available to add</small>"}${toggle}</div>${picker}</div>`;
}
function pwEditor(draft, view, filePicker = "") {
  const item = draft.items[draft.promptId];
  if (!item) return '<p class="pw-empty">The registered prompt wording is unavailable in this package.</p>';
  const editable = !draft.state.readOnly && (item.local || view.mode === "base") && item.text != null;
  const target = pwDestination(draft, item.key);
  const placement = view.mode === "chain" ? draft.steps[view.flow]?.[view.index] : null;
  const lower = item.inherited;
  const source =
    item.local && lower
      ? "Package · Overrides " + (lower.origin === "Core" ? "Core" : "inherited text")
      : item.origin;
  const base = view.mode === "base";
  const sourceHelp = base
    ? "This is the file the model reads as its system prompt. The graph’s prompt registry chooses the file. It can be called assistant.md or have another Markdown filename."
    : "";
  const metadata = `<div class="pw-source"><span class="pw-help-label">${base ? "System prompt file · " : ""}<span data-pw-origin>${pwEscape(source)}</span>${pwInfo("Source", base ? sourceHelp : pwSourceHelp)}</span> <code data-pw-source-path>${pwEscape(item.path)}</code>${
    base
      ? pwButton(
          view.chooseBase ? "Cancel" : "Choose a different file…",
          "base-choose",
          "",
          "ld-button",
          `aria-expanded="${Boolean(view.chooseBase)}"`
        )
      : ""
  }</div>${filePicker}${
    item.local && target !== item.path ? `<small>Save to <code>${pwEscape(target)}</code></small>` : ""
  }${item.problem ? `<p>${pwEscape(item.problem)}</p>` : ""}${view.mode === "base" ? "" : pwUses(draft, view, item.key)}${
    placement?.when === "requiredToolUse"
      ? "<small>Included when Force Tool Use or Story Proposals is on in the Editor.</small>"
      : ""
  }`;
  return `<section class="pw-editor" aria-label="Edit ${pwEscape(pwTitle(item))}">${metadata}${pwField(
    "pw-prompt-title",
    "Prompt title",
    "The first Markdown heading names this prompt. Renaming it updates that heading wherever the prompt is used.",
    `<input id="pw-prompt-title" type="text" required data-bind="pwork.title" value="${pwEscape(pwTitle(item))}" ${editable ? "" : "readonly"}>`
  )}${pwField(
    "pw-prompt-wording",
    "Prompt wording",
    base
      ? "Write what should apply across this graph, for example how to cite a record. Editing the text keeps the instructions you have assigned to individual steps and rules."
      : "Write what you want the model to do. If a reader asks “Which records have a date?”, the model receives that question as typed. When a search returns dates, LODEON sends those results too.",
    `<textarea id="pw-prompt-wording" data-pw-document="${pwEscape(item.key)}" rows="6" spellcheck="false" data-bind="pwork.body" ${editable ? "" : "readonly"}>${pwEscape(item.text || "")}</textarea>`
  )}${pwVariables(draft, view, editable)}<div class="pw-actions">${
    editable
      ? pwButton("Suggest wording", "assistant", "", "ld-button", `aria-expanded="${Boolean(view.assist)}"`) +
        pwInfo(
          "Suggest wording",
          "Ask the authoring model for a targeted addition. You can edit, apply or discard its draft before saving."
        )
      : (draft.state.readOnly || item.text == null ? "" : pwButton("Customize for this graph", "customize")) +
        pwInfo(
          "Customize for this graph",
          "Start a graph-specific copy of the inherited wording. Use it when this graph needs different instructions from the Core default."
        )
  }${
    view.mode === "base" && item.local && lower && !item.sharedRegistration
      ? pwButton("Restore inherited wording", "lib-manage", item.key)
      : ""
  }</div>${view.assist && editable ? pwAssist(view) : ""}</section>`;
}
function pwPicker(draft, view) {
  const addHelp = pwInfo(
    "Add prompt",
    "Write a new prompt for a separate instruction, or reuse an existing prompt to share its wording across steps. The prompt is added at the end of this step. Drag it to change its position."
  );
  if (!view.add)
    return `<div class="pw-add pw-help-label">${pwButton("Add prompt", "add", "", "ld-button")}${addHelp}</div>`;
  const choice =
    pwButton(
      "Write a new prompt",
      "new",
      "",
      "ld-button ui-segment",
      `aria-pressed="${view.add === "new"}"`
    ) +
    pwButton(
      "Use an existing prompt",
      "existing",
      "",
      "ld-button ui-segment",
      `aria-pressed="${view.add === "existing"}"`
    ) +
    pwButton("Cancel", "cancel-add");
  let body = "";
  if (view.add === "new") {
    const target = view.name.trim() ? pwDestination(draft, pwNewId(draft, view.name)) : "";
    body = `<div class="pw-new">${pwField(
      "pw-new-prompt-name",
      "Name",
      "Give the prompt a name you can find again under All prompts. Its initial name also determines the Markdown file path shown below.",
      `<input id="pw-new-prompt-name" data-bind="pwork.name" value="${pwEscape(view.name)}">`
    )}${
      pwApp.state.conditions[view.flow].length
        ? pwField(
            "pw-new-condition",
            "Include",
            "Choose when the model receives this instruction. A condition can also make an extra variable available.",
            `<select id="pw-new-condition" data-bind="pwork.newWhen">${pwOptions(
              [["", "Always"], ...pwApp.state.conditions[view.flow].map((k) => [k, pwCondition(k)])],
              view.newWhen || ""
            )}</select>`
          )
        : ""
    }${pwField(
      "pw-new-prompt-wording",
      "Prompt wording",
      "Write the extra guidance the model should receive in this step. Use Add variable to insert a value supported here.",
      `<textarea id="pw-new-prompt-wording" data-pw-document="new:${pwEscape(view.flow)}" data-bind="pwork.newbody" rows="5">${pwEscape(view.newbody)}</textarea>`
    )}<small data-pw-new-source>${pwEscape(target)}</small>${pwVariables(draft, view, true)}<div class="pw-actions">${pwButton("Add to " + pwPhase(view.flow), "create", "", "kg-primary")}${pwButton("Suggest wording", "assistant")}</div>${view.assist ? pwAssist(view) : ""}</div>`;
  } else if (view.add === "existing") {
    const prompts = Object.values(draft.items)
      .filter((p) => pwStepChoice(draft, p.key))
      .sort((a, b) => pwTitle(a).localeCompare(pwTitle(b)));
    body = `<div class="pw-picker">${pwField(
      "pw-find-existing",
      "Find a prompt",
      "Search by title, identifier or file path. Choose a match to use its existing wording in this step. Future wording edits apply wherever this graph uses the prompt.",
      `<input id="pw-find-existing" type="search" data-bind="pwork.find" value="${pwEscape(view.find)}">`
    )}<div class="pw-pick-list">${prompts
      .map((p) =>
        pwButton(
          pwTitle(p),
          "attach",
          p.key,
          "ui-list-row pw-pick",
          `data-pw-find="${pwEscape((pwTitle(p) + " " + p.key + " " + p.path).toLowerCase())}"`
        )
      )
      .join("")}<p data-pw-no-match hidden>No matching prompts.</p></div></div>`;
  }
  return `<section class="pw-add">
    <h3 class="pw-help-label">Add a prompt to ${pwEscape(pwPhase(view.flow))}${addHelp}</h3>
    <div class="pw-add-options">${choice}</div>${body}</section>`;
}
function pwNav(view) {
  return `<nav class="pw-nav" aria-label="Prompt settings">
    <section>
    <h3>Across the turn</h3>${pwButton("System prompt", "base", "", "pw-jump", view.mode === "base" ? 'aria-current="page"' : "")}</section><h2 class="pw-help-label pw-step-label">Step instructions${pwHelpButton("turn-help", "Step instructions")}</h2>${pwGroups
      .map(
        ([label, ids]) =>
          `<section>
          <h3>${pwEscape(label)}</h3>${ids
            .map((flow) =>
              pwButton(
                pwPhase(flow),
                "flow",
                flow,
                "pw-jump",
                view.mode === "chain" && flow === view.flow ? 'aria-current="page"' : ""
              )
            )
            .join("")}</section>`
      )
      .join("")}</nav>`;
}
function pwBaseProblem(draft, id, inherit = false) {
  const item = draft.items[id];
  if (!item) return "This instruction belongs to another use.";
  const steps = draft.overlay.steps || {};
  const conflict = Object.keys(pwApp.state.conditions).some((flow) => {
    const list =
      steps[flow] ?? (inherit || flow === "toolCallingProbe" ? draft.state.instance.steps?.[flow] || [] : []);
    return list?.some((entry) => entry.prompt === id);
  });
  if (conflict) return "Remove its step assignments first.";
  if ([...(item.variables || []), ...pwTokens(item.text)].some((name) => name !== "model_task"))
    return "This prompt needs a value that is available only in a specific step.";
  return "";
}
function pwBase(draft, view) {
  const id = draft.base,
    own = Object.hasOwn(draft.overlay, "systemPrompt");
  const { stepCount, ruleCount, summary } = pwExtraInstructions(draft);
  let picker = "";
  if (view.chooseBase) {
    const eligible = pwPublicPrompts(draft).filter(
      (item) => item.key !== id && !pwBaseProblem(draft, item.key)
    );
    picker = `<section class="pw-base-picker">
      <h3>System prompt file for this graph</h3><p>${pwEscape(
        own
          ? "This graph chooses its own file."
          : "The instance chooses the current file. You can edit its wording for this graph without changing that choice."
      )} Choosing a different file keeps this graph’s own step and rule instructions. It stops using the ones inherited from the instance.</p>${pwField(
        "pw-base-name",
        "New prompt title",
        "Create a Markdown file in this graph, then write its instructions below.",
        `<input id="pw-base-name" data-bind="pwork.baseName" value="${pwEscape(view.baseName || "")}">`
      )}${pwButton("Create prompt file", "base-create")}${
        eligible.length
          ? `<h4>Or choose a registered file</h4>
          <div class="pw-pick-list">${eligible
            .map(
              (item) =>
                `<div>${pwButton(pwTitle(item), "base-select", item.key, "ui-list-row pw-pick")} <code>${pwEscape(item.path)}</code></div>`
            )
            .join("")}</div>`
          : ""
      }${
        own
          ? `<p>Choose the instance default to use its file selection and inherit its step and rule instructions wherever this graph has none of its own.</p>${pwButton("Use the instance default", "base-inherit")}`
          : ""
      }</section>`;
  }
  return `<section class="pw-content">
    <header class="pw-chain-head">
    <h2>System prompt</h2>
    <p>The model reads this first whenever it researches a question, retries a story proposal, writes an answer or suggests questions.</p></header>${pwEditor(draft, view, picker)}${
      stepCount || ruleCount
        ? `<div class="pw-extra-summary"><span>Extra instructions apply in ${pwEscape(summary)}.</span>${pwButton("Remove extra instructions…", "base-only")}</div>`
        : ""
    }</section>`;
}
function pwExtraInstructions(draft) {
  const stepCount = Object.entries(draft.steps).filter(
    ([key, list]) => key !== "toolCallingProbe" && list.length
  ).length;
  const ruleCount = Object.keys(draft.rules).length;
  const summary = [
    stepCount && stepCount + " step" + (stepCount === 1 ? "" : "s"),
    ruleCount && ruleCount + " rule" + (ruleCount === 1 ? "" : "s")
  ]
    .filter(Boolean)
    .join(" and ");
  return { stepCount, ruleCount, summary };
}
function pwConditionSelect(flow, i, step, title) {
  const permitted = pwApp.state.conditions[flow];
  if (!permitted.length) return '<span class="pw-condition pw-fixed-condition">Always</span>';
  return `<select class="pw-condition" aria-label="Include ${pwEscape(title)}" data-bind="pwork.when" data-pw-place="${flow}|${i}" data-conditional="${!!step.when}" title="${pwEscape(
    step.when === "requiredToolUse"
      ? "When Force Tool Use or Story Proposals is on in the Editor."
      : pwCondition(step.when)
  )}">${pwOptions([["", "Always"], ...permitted.map((k) => [k, pwCondition(k)])], step.when || "")}</select>`;
}
function pwStepDefault(draft, flow) {
  const startsEmpty = flow !== "toolCallingProbe" && Object.hasOwn(draft.overlay, "systemPrompt");
  return { startsEmpty, entries: startsEmpty ? [] : draft.state.instance.steps?.[flow] || [] };
}
function pwStepResetHelp(draft, flow) {
  const { startsEmpty, entries } = pwStepDefault(draft, flow);
  const label = pwPhase(flow),
    title = startsEmpty
      ? "Clear extra prompts for " + label + "?"
      : "Use the instance prompts for " + label + "?";
  const explanation = startsEmpty
    ? "This graph has its own system prompt. Clearing the list removes all extra prompts assigned to this step."
    : "This replaces the graph’s list for this step with the prompts, order, roles and conditions set by the instance.";
  const list = entries.length
    ? `<p><b>Prompts after saving</b></p>
      <ol class="pw-step-defaults">${entries
        .map((e) => {
          const item = draft.items[e.prompt];
          return `<li>${pwEscape(item ? pwTitle(item) : e.prompt)} · ${pwEscape(e.role)}${e.when ? " · " + pwEscape(pwCondition(e.when)) : ""}</li>`;
        })
        .join("")}</ol>`
    : "<p>After saving, this step has no extra prompts.</p>";
  pwDialog(
    title,
    `<div class="pw-help-body"><p>${explanation}</p>${list}<p>Your prompt files keep their wording. Choose <b>Save prompts</b> to apply the change.</p></div>`,
    pwCloseButton("Cancel") +
      pwButton(
        startsEmpty ? "Clear this step" : "Use instance prompts",
        "step-reset-confirm",
        flow,
        "kg-primary"
      )
  );
}
function pwChain(draft, view) {
  const chain = draft.steps[view.flow] || [];
  const own = Object.hasOwn(draft.overlay.steps || {}, view.flow),
    probe = view.flow === "toolCallingProbe";
  const { startsEmpty: fresh } = pwStepDefault(draft, view.flow);
  const rows = chain
    .map((entry, i) => {
      const item = draft.items[entry.prompt],
        title = item ? pwTitle(item) : entry.prompt;
      const target = view.flow + "|" + i,
        selected = view.index === i,
        source = item ? item.origin : "Unresolved";
      const remove = "Remove “" + title + "” from " + pwPhase(view.flow);
      const grip = "Move " + title + ". Drag, or use the Up and Down arrow keys.";
      return `<li class="pw-step" data-pw-row="${i}">
        <div class="pw-row">${pwButton(
          "⠿",
          "move-menu",
          target,
          "ld-icon-button pw-grip",
          `draggable="true" aria-expanded="${selected && !!view.moveMenu}" data-pw-grip="${i}" title="${pwEscape(grip)}" aria-label="${pwEscape(grip)}"`
        )}<span class="pw-number">${i + 1}</span>${pwButton(
          title,
          "at",
          target,
          "pw-title",
          `data-pw-title="${pwEscape(entry.prompt)}" aria-expanded="${selected}"`
        )}<span class="pw-step-role">${pwPlacementRoleSelect(view.flow, i, entry)}</span><span class="pw-origin">${pwEscape(source)}</span>${pwConditionSelect(view.flow, i, entry, title)}<button type="button" class="ld-icon-button pw-remove" data-act="pwork-detach" data-val="${target}" aria-label="${pwEscape(remove)}" title="${pwEscape(remove)}" >${pwTrashIcon}</button></div>${
          selected && view.moveMenu
            ? `<div class="pw-actions">${pwButton("Move earlier", "up", target, "ld-button", i ? "" : "disabled")}${pwButton("Move later", "down", target, "ld-button", i + 1 < chain.length ? "" : "disabled")}</div>`
            : ""
        }${selected && !view.moveMenu ? pwEditor(draft, view) : ""}</li>`;
    })
    .join("");
  return `<section class="pw-content">
    <header class="pw-chain-head">
    <h2>${pwEscape(pwPhase(view.flow))}</h2><p>${pwEscape(pwPurpose[view.flow])}</p></header><div class="pw-step-meta"><span>${pwEscape(
      own
        ? "Prompts chosen for this graph"
        : fresh
          ? "No inherited prompts for this step"
          : "Prompts chosen by the instance"
    )}</span>${
      own
        ? pwButton(
            fresh ? "Clear this step…" : "Use instance prompts for this step…",
            "step-reset",
            view.flow
          )
        : ""
    }${!probe ? "<small>Sent after the system prompt.</small>" : ""}</div>${
      chain.length
        ? `<div class="pw-columns"><span></span><span></span><strong class="pw-help-label">Prompt${pwInfo(
            "Prompt order",
            "The model receives the included prompts from top to bottom. Drag a handle or move it with the arrow keys to put context before an instruction that refers to it. The bin removes the prompt from this step only."
          )}</strong><strong class="pw-help-label">Message role${pwHelpButton("role-help", "Message role")}</strong><strong class="pw-help-label">Source${pwInfo("Source", pwSourceHelp)}</strong><strong class="pw-help-label">Include${pwInfo(
            "Include",
            pwApp.state.conditions[view.flow].length
              ? "Always sends this prompt each time this step runs. Choose a condition to send it only when relevant, for example when project memory is available. Other uses of the same prompt keep their own conditions."
              : "The tool test uses each listed prompt every time it runs. There are no optional conditions for this step."
          )}</strong><span></span></div><ol class="pw-rows" aria-label="Prompts in reading order">${rows}</ol>`
        : '<p class="pw-empty">No extra prompt is assigned to this step.</p>'
    }${pwPicker(draft, view)}</section>`;
}
const pwSteps = {
  chat: "Initial research",
  synthesisContinuation: "Continue research",
  finalSynthesis: "Final answer",
  proposalRetry: "Retry a proposal",
  starterSuggestions: "First suggestions",
  followupSuggestions: "Follow-up suggestions",
  toolCallingProbe: "Test tool calling"
};
const pwTrashIcon =
  '<svg class="ld-lucide-icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18 M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2 M5 6l1 14h12l1-14 M10 10v6 M14 10v6"/></svg>';
function pwEscape(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]
  );
}
function pwInfo(label, explanation) {
  return `<button class="info" type="button" aria-haspopup="dialog" aria-label="Help for ${pwEscape(label)}" data-help-label="${pwEscape(label)}" data-help-text="${pwEscape(explanation)}">i</button>`;
}
function pwOptions(pairs, chosen) {
  return pairs
    .map(
      ([key, label]) =>
        `<option value="${pwEscape(key)}"${chosen === key ? " selected" : ""}>${pwEscape(label)}</option>`
    )
    .join("");
}
function pwCloseButton(label) {
  return `<button type="button" class="ld-button" data-dialog-close>${pwEscape(label)}</button>`;
}
function pwDialog(title, body, actions) {
  pwDialogEl.querySelector("h2").textContent = title;
  pwDialogEl.querySelector("[data-pw-dialog-body]").innerHTML = body;
  pwDialogEl.querySelector("[data-pw-dialog-actions]").innerHTML = actions;
  if (!pwDialogEl.open) pwDialogEl.showModal();
}
function pwTitle(item) {
  const heading = item.text?.match(/^# +([^\r\n]+)/m);
  if (heading) return heading[1].trim();
  const label = item.key.replaceAll("-", " ");
  return label.charAt(0).toUpperCase() + label.slice(1);
}
function pwAssist(view) {
  const modelControl = document.getElementById("pw-model-control").innerHTML;
  return `<section class="pw-assist">
    <header>
    <h3>Suggest wording</h3>
    <div class="pw-model-help pw-help-label">${modelControl}${pwInfo(
      "Authoring model",
      "Choose a personal model or a model shared by the connected workbench. Review exactly what each request sends before asking for suggestions."
    )}</div></header><div class="pw-compose">${pwField(
      "pw-wording-goal",
      "What should change? (optional)",
      "Leave this blank for a suggestion based on the prompt and where it is used. Select text in the prompt to choose where to insert the addition.",
      `<input id="pw-wording-goal" data-bind="pwork.goal" value="${pwEscape(view.goal)}" placeholder="Put a source link beside each claim">`
    )}${pwButton("Suggest wording", "suggest")}</div>
    <div data-pw-wording-offers></div></section>`;
}
