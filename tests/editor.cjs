// Drive the real Editor and the installed desktop in two tabs of an empty browser profile.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { chromium } = require("../build/qa/browser/node_modules/playwright-core");
const { saveFixedBroker, runBrokerTurn } = require("./editor-broker.cjs");
const { saveArchivePath } = require("./browser-path.cjs");
const { checkEditorQuery } = require("./editor-query.cjs");

const [instance, local, providerURL, resultsFile] = process.argv.slice(2);
const models = "[data-assistant-profile]";
const graphs = "#knowledge-graph-picker";
const dialog = "[data-personal-models-dialog]";

async function login(page, token, allowed) {
  await page.locator('[data-auth-button][data-authenticated="false"]').click();
  await page.locator("[data-auth-token]").fill(token);
  const permissions = page.waitForResponse(async response => {
    if (new URL(response.url()).pathname !== "/api/assistant/status" || !response.ok()) return false;
    try {
      const status = await response.json();
      return status.authenticated === true && status.customizer?.allowed === allowed;
    } catch { return false; } // A navigation can cancel the preceding status request.
  });
  await Promise.all([permissions, page.locator('[data-auth-form] button[type="submit"]').click()]);
  await page.locator('[data-auth-button][data-authenticated="true"]').waitFor();
}

async function logout(page) {
  await page.locator('[data-auth-button][data-authenticated="true"]').click();
  await page.locator('[data-auth-button][data-authenticated="false"]').waitFor();
}

async function toggleConnection(page, expectedState) {
  const panel = page.locator("[data-assistant-panel]");
  if (await panel.getAttribute("data-collapsed") === "true") {
    await page.locator("[data-assistant-toggle]").click();
  }
  await page.locator("[data-assistant-settings]").click();
  await page.locator("[data-personal-models-settings]").click();
  await page.locator("[data-personal-models-action]").click();
  await page.locator(`${dialog}[data-state="${expectedState}"]`).waitFor();
  await page.keyboard.press("Escape");
}

function personalOption(page, picker, id) {
  return page.locator(`${picker} option[value^="personal:"][value$=":${id}"]:not([disabled])`);
}

async function main() {
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || undefined});
  const evidence = {browser: `Chromium ${browser.version()}`};
  function stage(name) {
    evidence.stage = name;
    console.log("Connected Editor · " + name);
  }
  try {
    const context = await browser.newContext({viewport: {width: 1440, height: 1000}, locale: "en-US"});
    context.setDefaultTimeout(25000);
    const desktop = await context.newPage();
    const editor = await context.newPage();
    const origin = new URL(instance).origin;
    await context.grantPermissions(["local-network-access"], {origin});
    // Change only the test desktop's port. Chromium handles the real network, CORS and responses.
    await editor.addInitScript(({origin, local}) => {
      if (location.origin !== origin) return;
      const send = window.fetch.bind(window);
      window.fetch = (url, options) => {
        const base = "http://127.0.0.1:8765";
        if (typeof url === "string" && url.startsWith(base + "/v1/")) url = local + url.slice(base.length);
        return send(url, options);
      };
    }, {origin, local});

    let grants = 0;
    editor.on("response", response => {
      if (response.url() === local + "/v1/connect" && response.ok()) grants++;
    });

    stage("connect the two applications");
    await desktop.goto(local);
    await desktop.getByLabel("Instance connection", {exact: true}).fill(instance);
    await desktop.getByRole("button", {name: "Save instance connection", exact: true}).click();
    await desktop.getByText("Instance saved.", {exact: true}).waitFor();
    await editor.goto(instance);
    await login(editor, process.env.QA_EDITOR_AUTHOR, true);
    await toggleConnection(editor, "connected");
    const graph = personalOption(editor, graphs, "archive");
    const broker = personalOption(editor, models, "fixed-team");
    await graph.waitFor({state: "attached"});
    assert.equal(await broker.count(), 0);
    const graphId = await graph.getAttribute("value");
    await editor.locator(graphs).selectOption(graphId);

    stage("save a fixed broker and observe the live catalog");
    await saveFixedBroker(desktop, {providerURL, apiKey: process.env.QA_PROVIDER_KEY});
    await broker.waitFor({state: "attached"});
    const worker = personalOption(editor, models, "keyed-worker");
    await worker.waitFor({state: "attached"});
    evidence.liveCatalog = {worker: "keyed-worker", broker: "fixed-team", graph: "archive"};

    stage("save and use a visual graph path");
    await saveArchivePath(desktop, local);
    evidence.query = await checkEditorQuery(editor);
    assert.equal(grants, 1, "The saved broker and path must be usable on the original connection");
    evidence.liveCatalog.connectionsDuringEdits = grants;

    stage("run the broker through the Assistant");
    evidence.broker = await runBrokerTurn(editor);

    stage("disconnect and reconnect");
    await toggleConnection(editor, "disconnected");
    await broker.waitFor({state: "detached"});
    await graph.waitFor({state: "detached"});
    await toggleConnection(editor, "connected");
    await broker.waitFor({state: "attached"});
    await graph.waitFor({state: "attached"});
    evidence.explicitReconnect = true;

    stage("withdraw session access and check the restricted account");
    await logout(editor);
    await login(editor, process.env.QA_EDITOR_READER, false);
    await editor.locator("[data-personal-models-settings][hidden]").waitFor({state: "attached"});
    await broker.waitFor({state: "detached"});
    await graph.waitFor({state: "detached"});
    await desktop.bringToFront();
    await desktop.locator("[data-connection-status]").filter({hasText: /^Disconnected$/}).waitFor();
    await editor.bringToFront();
    evidence.restrictedAccountHasAccess = false;

    stage("restore the authorized session");
    await logout(editor);
    await login(editor, process.env.QA_EDITOR_AUTHOR, true);
    await editor.locator(`${dialog}[data-state="connected"]`).waitFor({state: "attached"});
    await broker.waitFor({state: "attached"});
    await graph.waitFor({state: "attached"});
    evidence.rememberedReconnect = true;
    delete evidence.stage;
  } finally {
    fs.writeFileSync(resultsFile, JSON.stringify(evidence));
    await browser.close();
  }
}

main().catch(error => {
  let message = error.message;
  for (const key of ["QA_EDITOR_AUTHOR", "QA_EDITOR_READER", "QA_PROVIDER_KEY"]) {
    if (process.env[key]) message = message.replaceAll(process.env[key], "[fixture credential]");
  }
  console.error(message);
  process.exitCode = 1;
});
