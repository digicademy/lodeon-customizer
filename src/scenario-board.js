// The feature owner supplies the exact source span of this scenario. The board keeps
// comments, indentation and description lines as it rearranges the editable steps.
function scenarioBlocks(source) {
  const lines = source.split(/\r?\n/);
  const at = lines.findIndex((line) => /^\s*Scenario:/.test(line));
  const heading = at < 0 ? "  Scenario: " : lines[at];
  const before = at < 0 ? [] : lines.slice(0, at);
  const scene = {
    before,
    heading: heading.match(/^(\s*Scenario:\s*)/)[1],
    title: heading.replace(/^\s*Scenario:\s*/, ""),
    prefix: [],
    conditions: [],
    trigger: null,
    actions: [],
    indent: heading.match(/^\s*/)[0] + "  "
  };
  let previous;
  for (const line of lines.slice(at + 1)) {
    const step = /^(\s*)(Given|And|When|Then|But)\s+(.+?)\s*$/.exec(line);
    if (!step) {
      (previous?.rest || scene.prefix).push(line);
      continue;
    }
    previous = { indent: step[1], text: step[3], rest: [] };
    scene.indent = step[1];
    if (step[2] === "When") scene.trigger = previous;
    else (scene.trigger ? scene.actions : scene.conditions).push(previous);
  }
  return scene;
}

function scenarioSource(scene) {
  const step = (block, keyword) => [block.indent + keyword + " " + block.text, ...block.rest];
  return [
    ...scene.before,
    scene.heading.trimEnd() + " " + scene.title,
    ...scene.prefix,
    ...scene.conditions.flatMap((block, index) => step(block, index ? "And" : "Given")),
    ...(scene.trigger ? step(scene.trigger, "When") : []),
    ...scene.actions.flatMap((block, index) => step(block, index ? "And" : "Then"))
  ].join("\n");
}

function scenarioDefinitions(grammar) {
  return grammar.map((def) => {
    const keys = [...def.pattern.matchAll(/\{(\w+)\}/g)].map((match) => match[1]);
    const pattern = def.pattern
      .split(/(\{\w+\})/)
      .map((piece) => {
        if (piece === "{count}" || piece === "{positive}") return "(\\d+)";
        if (piece.startsWith("{")) return piece === "{pattern}" ? "(.+)" : '([^"\n]*)';
        return piece.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      })
      .join("");
    return { ...def, keys, expression: new RegExp("^" + pattern + "$") };
  });
}

function scenarioSpec(definitions, block) {
  const text = block.text === "offer only tools" ? "offer only tools:" : block.text;
  for (const def of definitions) {
    const match = def.expression.exec(text);
    if (match)
      return { def, args: Object.fromEntries(def.keys.map((key, index) => [key, match[index + 1]])) };
  }
  return { args: {} };
}

function scenarioSentence(pattern, args) {
  return pattern.replace(/\{(\w+)\}/g, (_token, key) => args[key]);
}

function scenarioCode(source, escape) {
  return escape(source).replace(
    /^([ \t]*)(Feature:|Rule:|Scenario:|Given|When|Then|And|But)(?=\s|$)/gm,
    "$1<strong>$2</strong>"
  );
}

const scenarioCopy = {
  tool: "The last tool called was {tool}.",
  status: "The last tool reported {status}.",
  rows: "The last tool returned exactly {count} rows.",
  "min-rows": "The last tool returned at least {positive} rows.",
  phase: "The current phase is {phase}.",
  task: "The model is working on the {task} task.",
  message: "The user’s message matches this pattern: {pattern}",
  "message-except": "The user’s message does not match this pattern: {pattern}",
  argument: "The last tool received {value} for its {argument} argument.",
  previous: "The Assistant has not called {tool} earlier in this turn.",
  "previous-ok": "No earlier call to {tool} has succeeded in this turn.",
  "retries-below": "There have been fewer than {positive} tool-call retries.",
  "retries-above": "There have been at least {positive} tool-call retries.",
  continue: "Ask the Assistant to continue its research.",
  worker: "Continue the research with the {worker} worker.",
  retry: "Ask the model to try again.",
  final: "Ask the Assistant to write its final answer.",
  "final-alt": "Ask the Assistant to write its final answer.",
  stop: "Stop evaluating further follow-up rules.",
  proposal: "Ask the Assistant for one story proposal after gathering evidence.",
  filter: "Remove the proposed story tool calls.",
  scope: "Offer the model only these tools.",
  execute: "Run {tool} using the {template} query template.",
  bind: "Fill the query variable {variable} with the last tool’s {argument} argument.",
  fail: "End this turn with the error {error}."
};
const scenarioFacts = {
  "current tool calls do not exist": "The model has no pending tool calls.",
  "current tool calls exist": "The model has pending tool calls.",
  "evidence tool events exist": "An evidence tool has already run in this turn.",
  "no evidence tool events exist": "No evidence tool has run yet in this turn.",
  "proposal tool events exist": "A story proposal tool has already run in this turn.",
  "no proposal tool events exist": "No story proposal tool has run yet in this turn.",
  "current tool calls contain proposal tools": "At least one pending call is for a story proposal.",
  "current tool calls contain only proposal tools": "All pending calls are for story proposals.",
  "current tool calls contain evidence tools": "At least one pending call requests evidence.",
  "current tool calls contain only evidence tools": "All pending calls request evidence.",
  "current tool calls contain content fallback calls":
    "A tool call was recovered from the model’s answer text.",
  "current content fallback calls contain planning tools":
    "The calls recovered from the answer text include a planning tool.",
  "current content fallback calls contain proposal tools":
    "The calls recovered from the answer text include a story proposal tool.",
  "proposal retry has not been attempted": "The Assistant has not retried the story proposal.",
  "proposal retry has been attempted": "The Assistant has already retried the story proposal."
};
const scenarioSwitches = [
  [
    "Story proposals",
    [
      ["story proposals are enabled", "enabled"],
      ["story proposals are disabled", "disabled"]
    ]
  ],
  [
    "Pending tool calls",
    [
      ["current tool calls exist", "exist"],
      ["current tool calls do not exist", "none"]
    ]
  ],
  [
    "Evidence gathered by tools",
    [
      ["evidence tool events exist", "present"],
      ["no evidence tool events exist", "absent"]
    ]
  ],
  [
    "Earlier story proposal calls",
    [
      ["proposal tool events exist", "present"],
      ["no proposal tool events exist", "absent"]
    ]
  ],
  [
    "Tool use",
    [
      ["tool use is required", "required"],
      ["tool use is not required", "optional"]
    ]
  ],
  [
    "A story proposal retry",
    [
      ["proposal retry has been attempted", "already attempted"],
      ["proposal retry has not been attempted", "not attempted"]
    ]
  ]
];
const scenarioOperandNames = {
  tool: "Tool name",
  worker: "Worker task",
  task: "Model task",
  template: "Query template",
  count: "Number of rows",
  positive: "Number",
  argument: "Tool argument",
  value: "Argument value",
  pattern: "Message pattern",
  phase: "Turn phase",
  variable: "Query variable",
  error: "Error code",
  status: "Tool status"
};

const scenarioToolNames = {
  run_sparql: "a SPARQL query",
  run_sparql_result_set: "a paged SPARQL query",
  run_sparql_count: "a SPARQL count",
  get_classes: "a class lookup",
  get_class_profile: "a class profile lookup",
  search_entities: "an entity search",
  search_identifiers: "an identifier search",
  get_predicates: "a property lookup",
  describe_entity: "an entity lookup",
  validate_sparql: "SPARQL validation"
};
// A short reading of a rule for the overview. The complete conditions stay on its board.
function scenarioSummary(definitions, scenario) {
  const scene = scenarioBlocks(scenario.source);
  const conditions = scene.conditions.map((block) => ({
    text: block.text,
    ...scenarioSpec(definitions, block)
  }));
  const has = (text) => conditions.some((condition) => condition.text === text);
  const value = (id, name) => conditions.find((condition) => condition.def?.id === id)?.args[name];
  const tool = value("tool", "tool"),
    status = value("status", "status");
  const rows = value("rows", "count"),
    minimum = value("min-rows", "positive"),
    task = value("task", "task");
  let trigger;
  if (tool || rows !== undefined || minimum !== undefined || status) {
    const owner =
      scenarioToolNames[tool] || (tool ? "the " + tool.replaceAll("_", " ") + " tool" : "the last tool");
    let result = "";
    if (rows !== undefined) result = rows === "0" ? "returns no rows" : `returns exactly ${rows} rows`;
    else if (minimum !== undefined)
      result = minimum === "1" ? "returns at least one row" : `returns at least ${minimum} rows`;
    const outcome =
      status === "success" ? "succeeds" : status === "error" ? "fails" : status ? `reports ${status}` : "";
    const conjunction = outcome && result ? (rows === "0" ? " but " : " and ") : "";
    trigger = `${owner} ${outcome + conjunction + result || "was used"}`;
  } else if (
    has("current tool calls contain only proposal tools") ||
    has("current tool calls contain proposal tools")
  ) {
    trigger = has("story proposals are disabled")
      ? "the model requests a disabled story proposal"
      : "the model requests a story proposal";
    if (has("no evidence tool events exist")) trigger += " before gathering evidence";
  } else if (has("tool use is required") && has("current tool calls do not exist")) {
    trigger = "the model omits a required tool call";
  } else if (
    has("evidence tool events exist") &&
    has("no proposal tool events exist") &&
    has("story proposals are enabled") &&
    !task
  ) {
    trigger = "the Assistant has gathered evidence and can still propose a story change";
  } else if (task) {
    const workers = {
      plan: "the Assistant plans its research",
      query: "the Assistant prepares a query",
      propose: "the Assistant prepares a story proposal",
      retry: "the Assistant retries a tool call"
    };
    trigger = workers[task] || `the Assistant starts the ${task} task`;
    if (has("no evidence tool events exist")) trigger += " before gathering evidence";
    else if (has("evidence tool events exist")) trigger += " after gathering evidence";
  } else if (value("message", "pattern")) {
    trigger = "the question matches the configured wording";
  } else {
    const first = conditions.find((condition) => condition.def?.id !== "phase") || conditions[0];
    const brief = first && (scenarioFacts[first.text] || first.text);
    trigger = brief
      ? brief.charAt(0).toLowerCase() + brief.slice(1).replace(/[.]$/, "")
      : "follow-ups are evaluated";
  }
  if (value("retries-above", "positive") === "1") trigger += " after a retry";
  const effects = scene.actions
    .map((block) => {
      const { def, args } = scenarioSpec(definitions, block);
      if (def?.id === "scope") {
        const tools = block.rest.flatMap((line) => line.match(/^\s*\|\s*([^|]+?)\s*\|\s*$/)?.slice(1) || []);
        if (tools.length === 1) return "offer only " + tools[0].replaceAll("_", " ");
        return tools.length
          ? `offer only the ${tools.length} tools listed for this scenario`
          : "restrict the choice of tools";
      }
      if (def?.id === "execute")
        return `run ${scenarioToolNames[args.tool] || args.tool.replaceAll("_", " ")} using the saved query`;
      if (def?.id === "worker") return `continue with the ${args.worker} worker`;
      if (def?.id === "bind") return "";
      const labels = {
        continue: "continue the research",
        retry: "retry the model call",
        final: "write the final answer",
        "final-alt": "write the final answer",
        stop: "stop checking further scenarios",
        proposal: "request a story proposal",
        filter: "remove the proposal calls",
        fail: "end the turn with an error"
      };
      return labels[def?.id] || block.text.replace(/[.]$/, "");
    })
    .filter(Boolean);
  return `When ${trigger}, ${effects.join(" and ") || "take no further action"}.`;
}
