// Exercise the shipped desktop controls and the authorized browser-to-loopback exchange.
const assert = require("node:assert/strict");

const approved = "https://stories.example.org";
const foreign = "https://other.example.org";

async function hostedPage(context, origin = approved) {
  const page = await context.newPage();
  const url = origin + "/lodeon/";
  // Only the hosted HTML is supplied by the test. Requests to the desktop use the network.
  await page.route(url, route => route.fulfill({ contentType: "text/html", body: "<title>Test Editor</title>" }));
  await page.goto(url);
  assert.equal(await page.evaluate(() => isSecureContext && location.origin), origin);
  if (context.browser().browserType().name() === "chromium") {
    await context.grantPermissions(["local-network-access"], { origin });
  }
  return page;
}

async function connectModels(page, local) {
  return page.evaluate(async base => {
    const options = { credentials: "omit", redirect: "error", referrerPolicy: "no-referrer" };
    const pair = await fetch(base + "/v1/connect", { ...options, method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ models: true, knowledgeGraphs: false, instance: new URL(".", location.href).href }) });
    if (!pair.ok) throw Error("Connect failed " + pair.status);
    const { grant, connectionId } = await pair.json();
    const headers = { Authorization: "Bearer " + grant };
    const update = await fetch(base + "/v1/update", { ...options, method: "POST",
      headers: { ...headers, "Content-Type": "application/json" },
      body: JSON.stringify({ models: [], stories: [], storyWorkspaceId: crypto.randomUUID() }) });
    if (!update.ok) throw Error("Update failed " + update.status);
    const catalog = await fetch(base + "/v1/targets", { ...options, headers });
    if (!catalog.ok) throw Error("Catalog failed " + catalog.status);
    return { ...await catalog.json(), grant, connectionId };
  }, local);
}

async function disconnect(page, local, grant) {
  return page.evaluate(async ({ base, grant }) =>
    (await fetch(base + "/v1/disconnect", { method: "POST", credentials: "omit",
      headers: { Authorization: "Bearer " + grant } })).status, { base: local, grant });
}

async function checkGraphSaveWarning(page) {
  const navigation = page.getByRole("navigation", { name: "Package", exact: true });
  await navigation.getByRole("link", { name: "Knowledge Graphs", exact: true }).click();
  await page.getByRole("button", { name: "Add graph", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Add a knowledge graph" });
  await dialog.getByLabel("Graph name", { exact: true }).fill("Connection fixture");
  await dialog.getByLabel("SPARQL endpoint", { exact: true }).fill("https://example.org/query");
  await dialog.getByRole("button", { name: "Add graph", exact: true }).click();
  const endpoint = page.getByLabel("SPARQL endpoint", { exact: true });
  const save = page.locator(".kg-footer").getByRole("button", { name: "Save connection" });
  const rejected = "ftp://example.org/query";
  await endpoint.fill(rejected);
  await save.click();
  await page.getByRole("status").filter({ hasText: "Enter the full HTTP or HTTPS address" }).waitFor();

  // The actual server rejected the edit. Trying to leave must still offer to keep it.
  await Promise.all([
    page.waitForEvent("dialog", { timeout: 5000 }).then(async warning => {
      assert.equal(warning.type(), "beforeunload");
      await warning.dismiss();
    }),
    page.getByRole("link", { name: "Ontologies", exact: true }).click(),
  ]);
  assert.equal(await endpoint.inputValue(), rejected);
  const corrected = "https://example.org/revised-query";
  await endpoint.fill(corrected);
  await save.click();
  await page.getByRole("status").filter({ hasText: "Graph saved to the open package." }).waitFor();
  await page.reload();
  assert.equal(await endpoint.inputValue(), corrected);
}

async function checkConnection({ context, page, local }) {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto(local);
  await page.getByRole("button", { name: "Help", exact: true }).click();
  const help = page.getByRole("dialog", { name: "LODEON Customizer Help" });
  await help.getByRole("heading", { name: "Build information" }).waitFor();
  await help.getByText("Customizer revision", { exact: true }).waitFor();
  await page.keyboard.press("Escape");
  await help.waitFor({ state: "hidden" });
  await page.getByRole("button", { name: "Switch to day theme" }).click();
  await page.reload();
  await page.getByRole("button", { name: "Switch to night theme" }).waitFor();
  const header = page.locator("header.ld-topbar");
  const field = header.getByRole("textbox", { name: "Instance connection", exact: true });
  const label = await header.locator('label[for="field-instance"]').boundingBox();
  const input = await field.boundingBox();
  assert(label.x + label.width <= input.x && Math.abs(label.y + label.height / 2 - input.y - input.height / 2) <= 1);
  const save = await header.getByRole("button", { name: "Save instance connection" }).boundingBox();
  const quit = await header.getByRole("button", { name: "Quit Customizer" }).boundingBox();
  assert.equal(save.y, quit.y);
  assert.equal(save.height, quit.height);
  const tiles = page.locator(".home-tiles .home-tile");
  assert.equal(await tiles.count(), 3);
  assert.equal((await tiles.nth(0).boundingBox()).y, (await tiles.nth(2).boundingBox()).y);
  await field.fill(approved + "/lodeon/");
  await header.getByRole("button", { name: "Save instance connection" }).click();
  await page.getByText("Instance saved.").waitFor();

  const allowed = await hostedPage(context);
  const blocked = await hostedPage(context, foreign);
  async function checkCatalog(expected) {
    const { grant, models } = await connectModels(allowed, local);
    assert.deepEqual(models.map(model => model.label), expected);
    await page.bringToFront();
    const status = header.locator(".ld-utility-actions");
    await status.getByText("Connected", { exact: true }).waitFor();
    assert.equal(await disconnect(allowed, local, grant), 204);
    await status.getByText("Disconnected", { exact: true }).waitFor();
  }
  await assert.rejects(connectModels(blocked, local), /fetch|network|load failed/i);
  await checkCatalog([]);

  const navigation = page.getByRole("navigation", { name: "Package", exact: true });
  await navigation.getByRole("link", { name: "Models", exact: true }).click();
  await page.getByRole("link", { name: "Add model" }).click();
  await page.getByLabel("Display name", { exact: true }).fill("Personal Ollama");
  await page.getByLabel("Provider model name", { exact: true }).fill("fixture-model");
  await page.getByLabel("Use as my default model", { exact: true }).check();
  await page.locator(".kg-footer").getByRole("button", { name: "Save model", exact: true }).click();
  // Save returns to Models. Open the saved model as a user would.
  await page.getByRole("link", { name: /Personal Ollama/ }).click();
  await page.getByText("Advanced settings", { exact: true }).click();
  await page.getByLabel("Temperature", { exact: true }).fill("0.4");
  await header.getByRole("button", { name: "Save model", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "Model saved." }).waitFor();
  await checkCatalog(["Personal Ollama"]);
  await allowed.close();
  await blocked.close();

  await navigation.getByRole("link", { name: "Brokers", exact: true }).click();
  await page.getByRole("link", { name: "Add broker" }).click();
  await page.getByRole("checkbox", { name: /Personal Ollama/ }).check();
  const pool = page.locator("[data-pool]");
  const source = pool.getByRole("button", { name: /Personal Ollama/ });
  const fallbacks = page.locator('[data-task="plan"] [data-role="fallbacks"]');
  await fallbacks.scrollIntoViewIfNeeded();
  await source.dragTo(fallbacks);
  const assigned = fallbacks.locator("[data-model]");
  await assigned.waitFor();
  await assigned.dragTo(pool);
  await assigned.waitFor({ state: "detached" });
  await page.getByRole("checkbox", { name: /Personal Ollama/ }).uncheck();
  await checkGraphSaveWarning(page);
  await page.getByRole("button", { name: "Quit Customizer" }).click();
}

module.exports = { checkConnection, hostedPage, connectModels, disconnect, approved };
