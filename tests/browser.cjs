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
    const page = await context.newPage();
    if (scenario === "connection") {
      await require("./browser-connection.cjs").checkConnection({ context, page, local });
    } else if (scenario === "models") {
      await require("./browser-models.cjs").modelAndBrokerForms(page, {
        local, providerURL, apiKey: process.env.QA_PROVIDER_KEY,
      });
    } else if (scenario === "path") {
      await require("./browser-path.cjs").checkPath(page, local);
    } else {
      throw Error("Unknown browser scenario " + scenario);
    }
    assert.deepEqual(errors, [], "Uncaught errors in the browser: " + errors.join(", "));
    console.log(`PASS ${scenario} · ${engine} ${browser.version()}`);
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
