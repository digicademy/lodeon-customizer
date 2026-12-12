const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");
const { approved, hostedPage, disconnect } = require("./browser-connection.cjs");

async function checkOntologyRecovery(page, local) {
  await page.goto(local + "/graphs/ontologies/archive");
  const add = page.getByRole("button", { name: "Add another ontology…" });
  const modal = page.locator("#ontology-picker[open]");
  const turtle = Array.from(
    { length: 10 },
    (_, index) => `<urn:Added${index}> a <http://www.w3.org/2002/07/owl#Class> .`
  ).join("\n");
  const upload = (name) =>
    modal.locator("input[type=file]").setInputFiles({
      name,
      mimeType: "text/turtle",
      buffer: Buffer.from(turtle)
    });
  const original = await page.locator(".ontology-source h3").allTextContents();
  await add.click();
  await upload("subjects.ttl");
  await modal.getByRole("alert").filter({ hasText: "already exists" }).waitFor();
  await upload("additions.ttl");
  const card = page
    .locator(".ontology-source")
    .filter({ has: page.getByRole("heading", { name: "additions.ttl" }) });
  await card.waitFor();
  // Simulate the browser evicting an uncommitted upload but retaining its form draft.
  await page.evaluate(async () => {
    for (const name of await caches.keys())
      if (name.startsWith("lodeon-ontology-uploads-")) await caches.delete(name);
  });
  await page.reload();
  await card.getByText(/This upload is unavailable/).waitFor();
  await page.locator("#ontology-finish").click();
  await page.getByRole("alert").filter({ hasText: "Unlink the unavailable upload" }).waitFor();
  await card.locator("[data-unlink]").click();
  await add.click();
  await upload("additions.ttl");
  await card.waitFor();
  await page.locator("#ontology-finish").click();
  await page.waitForURL("**/graphs");
  await page.goto(local + "/graphs/ontologies/archive");
  assert.deepEqual(await page.locator(".ontology-source h3").allTextContents(), [
    ...original,
    "additions.ttl"
  ]);
  await card.getByRole("button", { name: "Show all 10 matches", exact: true }).click();
  await card.getByRole("button", { name: /Added9$/ }).click();
  await card.getByRole("link", { name: "Use this class in Query Builder" }).waitFor();
  // A package edited in another application can lose the file while its graph still links it.
  const absolute = path.join(process.env.QA_GRAPH_PACKAGE, "profiles/archive/ontologies/additions.ttl");
  await fs.rename(absolute, absolute + ".moved");
  await page.reload();
  await card.getByText(/File missing from this package/).waitFor();
  await add.click();
  const transfer = await page.evaluateHandle((content) => {
    const data = new DataTransfer();
    data.items.add(new File([content], "additions.ttl", { type: "text/turtle" }));
    return data;
  }, turtle);
  const zone = modal.locator(".file-drop");
  await zone.dispatchEvent("dragover", { dataTransfer: transfer });
  await zone.dispatchEvent("drop", { dataTransfer: transfer });
  await modal.waitFor({ state: "hidden" });
  await page.locator("#ontology-finish").click();
  await page.waitForURL("**/graphs");
  assert.equal(await fs.readFile(absolute, "utf8"), turtle);
}

async function checkModelRecovery(page, local) {
  await page.goto(local);
  await page.getByLabel("Instance connection", { exact: true }).fill(approved + "/lodeon/");
  await page.getByRole("button", { name: "Save instance connection" }).click();
  await page.getByText("Instance saved.").waitFor();
  const remote = await hostedPage(page.context());
  try {
    const grant = await remote.evaluate(async (url) => {
      async function post(name, body, token) {
        const headers = { "Content-Type": "application/json" };
        if (token) headers.Authorization = "Bearer " + token;
        const response = await fetch(url + "/v1/" + name, {
          method: "POST",
          headers,
          body: JSON.stringify(body)
        });
        if (!response.ok) throw Error(response.status + " " + name);
        return response.status === 204 ? null : response.json();
      }
      const { grant } = await post("connect", {
        instance: new URL(".", location.href).href,
        models: true,
        knowledgeGraphs: true
      });
      await post(
        "update",
        {
          models: [{ id: "catalog-worker", label: "Fixture model", provider: "ollama", sampling: {} }],
          knowledgeGraphs: []
        },
        grant
      );
      // The authorized tab receives only calls the author actually sends.
      window.call = (async () => {
        for (let poll = 0; poll < 3; poll++) {
          const result = await post("graph-authoring/next", {}, grant);
          if (result) {
            await post("graph-authoring/result", { callId: result.callId, error: "denied" }, grant);
            return result;
          }
        }
        throw Error("No reviewed request arrived at the connected Editor.");
      })();
      return grant;
    }, local);
    await page.goto(local + "/graphs/query-builder/archive");
    const chooser = page.locator("#author-model-dialog[open]");
    const choose = page.locator("[data-author-choose]");
    const start = page.getByRole("button", { name: "Suggest paths", exact: true });
    const review = page.locator("#author-input-dialog[open]");
    await choose.click();
    await chooser.getByRole("button", { name: /Fixture model.*Instance model.*catalog-worker/ }).click();
    await start.click();
    await review.locator("[data-author-instance]").filter({ hasText: approved }).waitFor();
    await review.getByRole("button", { name: "Cancel", exact: true }).click();
    await start.click();
    const send = review.locator("[data-author-send]:enabled");
    await send.waitFor();
    const reviewed = await review.locator("[data-author-messages] pre").allTextContents();
    await send.click();
    const call = await remote.evaluate(() => window.call);
    assert.equal(call.modelProfileId, "catalog-worker");
    assert.deepEqual(
      call.messages.map((m) => m.content),
      reviewed
    );
    await page.getByText("The instance no longer permits this model for graph authoring.").waitFor();
    assert.equal(await disconnect(remote, local, grant), 204);
    await choose.click();
    const unavailable = chooser.getByRole("button", { name: /Instance model.*Unavailable/ });
    await unavailable.waitFor();
    assert(await unavailable.isDisabled());
    await chooser.getByRole("button", { name: /Manual editing/ }).click();
    await choose.filter({ hasText: "Manual editing" }).waitFor();
    await choose.click();
    await chooser.getByRole("button", { name: /Personal model/ }).click();
    await start.click();
    await review.locator("[data-author-recipient]").filter({ hasText: "Personal model" }).waitFor();
    assert(!(await review.locator("[data-author-instance]").isVisible()));
    await review.getByRole("button", { name: "Cancel", exact: true }).click();
  } finally {
    await remote.close();
  }
}

async function checkAuthoringRecovery(page, local) {
  await checkOntologyRecovery(page, local);
  await checkModelRecovery(page, local);
}
module.exports = { checkAuthoringRecovery };
