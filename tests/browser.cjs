// Drive one user workflow against the desktop started by browser_qa.py.
const assert = require("node:assert/strict");
const { chromium, firefox, webkit } = require("../build/qa/browser/node_modules/playwright-core");

async function main() {
  const [scenario, engine, local, providerURL] = process.argv.slice(2);
  const browserType = { chromium, firefox, webkit }[engine];
  const browser = await browserType.launch({
    executablePath: engine === "chromium" ? process.env.CHROMIUM_PATH : undefined,
  });
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    context.setDefaultTimeout(15000);
    const errors = [];
    context.on("page", page => page.on("pageerror", error => errors.push(error.message)));
    const coverageDir = process.env.CUSTOMIZER_COVERAGE_DIR;
    let finishCoverage;
    if (coverageDir) {
      finishCoverage = await require("./frontend-coverage.cjs").startCapture(context);
    }
    const page = await context.newPage();
    if (scenario === "connection") {
      await require("./browser-connection.cjs").checkConnection({ context, page, local });
    } else if (scenario === "models") {
      await require("./browser-models.cjs").modelAndBrokerForms(page, {
        local, providerURL, apiKey: process.env.QA_PROVIDER_KEY,
      });
    } else if (scenario === "path") {
      await require("./browser-path.cjs").checkPath(page, local);
    } else if (scenario === "prompt-drafts") {
      await require("./browser-prompt-drafts.cjs").checkPromptDrafts(page, local);
    } else if (scenario === "designer") {
      await require("./browser-designer.cjs").checkDesigner(page, local);
    } else if (scenario === "path-options") {
      await require("./browser-path-options.cjs").checkPathOptions(page, local);
    } else if (scenario === "workspace") {
      await require("./browser-workspace.cjs").checkWorkspace(page, local, process.env.QA_WORKSPACE);
    } else if (scenario === "search-explorer") {
      await require("./browser-exploration.cjs").checkExploration(page, local);
    } else if (scenario === "graph-sources") {
      await require("./browser-graph-sources.cjs").checkGraphSources(page, local);
    } else if (scenario === "authoring") {
      await require("./browser-graph-authoring.cjs").checkAuthoring(page, local, providerURL);
    } else if (scenario === "stories" || scenario === "documents") {
      const { checkStories, checkDocuments } = require("./browser-sync.cjs");
      await (scenario === "stories" ? checkStories : checkDocuments)(page, local);
    } else {
      throw Error("Unknown browser scenario " + scenario);
    }
    assert.deepEqual(errors, [], "Uncaught errors in the browser: " + errors.join(", "));
    if (finishCoverage) await finishCoverage(scenario, coverageDir);
    console.log(`PASS ${scenario} · ${engine} ${browser.version()}`);
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
