const assert = require("node:assert/strict");
const {approved, hostedPage, connectModels, disconnect} = require("./browser-connection.cjs");

const modelName = "Keyed worker";
const brokerName = "Fixed team";
const tasks = ["plan", "query", "retry", "propose", "answer", "probe", "suggest"];

async function modelAndBrokerForms(page, {local, providerURL, apiKey}) {
  await page.goto(local);
  const nav = page.getByRole("navigation", {name: "Package", exact: true});
  const footer = page.locator(".kg-footer");
  await page.getByLabel("Instance connection", {exact: true}).fill(approved + "/lodeon/");
  await page.getByRole("button", {name: "Save instance connection", exact: true}).click();
  await page.getByText("Instance saved.", {exact: true}).waitFor();

  await nav.getByRole("link", {name: "Models", exact: true}).click();
  await page.getByRole("link", {name: "Add model"}).click();
  await page.getByLabel("Display name", {exact: true}).fill(modelName);
  await page.getByLabel("Provider", {exact: true}).selectOption({label: "OpenAI-compatible"});
  await page.getByLabel("Provider model name", {exact: true}).fill("fixture");
  const personalKey = "Use a personal API key";
  await page.getByRole("combobox").filter({has: page.getByRole("option", {name: personalKey})})
    .selectOption({label: personalKey});
  const key = page.getByLabel("Provider API key", {exact: true});
  await key.fill(apiKey);
  await page.getByLabel("Endpoint URL", {exact: true}).fill(providerURL);
  await footer.getByRole("button", {name: "Save model", exact: true}).click();
  await footer.getByText("Model saved.", {exact: true}).waitFor();
  await page.getByRole("link", {name: /Keyed worker.*Edit model/}).click();
  await page.getByText("A key is stored. Enter a new value to replace it.", {exact: true}).waitFor();
  assert.equal(await key.inputValue(), "", "The saved key must not be put back into the form");
  assert(!(await page.content()).includes(apiKey), "The saved key must not be in the page");

  await nav.getByRole("link", {name: "Brokers", exact: true}).click();
  await page.getByRole("link", {name: "Add broker"}).click();
  await page.getByLabel("Broker name", {exact: true}).fill(brokerName);
  const member = page.getByRole("checkbox", {name: modelName, exact: true});
  await member.check();
  const worker = page.locator("[data-pool]").getByRole("button", {name: /Keyed worker/});
  for (const task of tasks) {
    await worker.click();
    await page.getByRole("button", {name: `Assign to ${task} workers`, exact: true}).click();
  }
  const save = footer.getByRole("button", {name: "Save broker", exact: true});
  await save.click();
  await footer.getByText("Broker saved.", {exact: true}).waitFor();
  const brokerLink = page.getByRole("link", {name: /Fixed team.*Edit broker/});
  await brokerLink.click();
  assert(await member.isChecked());
  const query = page.getByRole("region", {name: "Query task", exact: true});
  assert.equal(await query.getByRole("button", {name: "Fixed", exact: true}).getAttribute("aria-pressed"), "true");
  await query.getByRole("button", {name: "Move " + modelName, exact: true}).waitFor();
  await query.getByRole("button", {name: "Routed", exact: true}).click();
  await save.click();
  await page.getByRole("alert").filter({hasText: "Assign a router model to choose candidates for routed tasks."}).waitFor();

  const editor = await hostedPage(page.context());
  try {
    const catalog = await connectModels(editor, local);
    const workerTarget = catalog.models.find(model => model.label === modelName)?.target;
    const brokerTarget = catalog.brokers.find(broker => broker.label === brokerName)?.target;
    assert(workerTarget && brokerTarget, "The confirmed model and broker must be offered to the connected tab");
    const result = await editor.evaluate(async ({local, catalog, workerTarget, brokerTarget}) => {
      async function post(route, body) {
        const response = await fetch(local + route, {
          method: "POST", credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
          headers: {"Content-Type": "application/json", Authorization: "Bearer " + catalog.grant},
          body: JSON.stringify(body),
        });
        if (!response.ok) throw Error(route + " failed with HTTP " + response.status);
        return response.json();
      }
      const {policy} = await post("/v1/broker", {target: brokerTarget, revision: catalog.revision});
      const call = await post("/v1/invoke", {
        target: workerTarget, revision: catalog.revision, connectionId: catalog.connectionId,
        operationId: "browser-model-test", callId: "one", task: "answer", tools: [], generation: {},
        messages: [{role: "user", content: "ping"}],
        bounds: {maxInputCharacters: 1024, maxOutputTokens: 8, modelRequestTimeoutSeconds: 30},
      });
      return {policy, answer: call.completion?.content};
    }, {local, catalog, workerTarget, brokerTarget});
    assert.equal(result.policy.router, undefined);
    for (const task of tasks) {
      assert.equal(result.policy.tasks[task].strategy, "fixed");
      assert.equal(result.policy.tasks[task].model, workerTarget.profileId);
    }
    assert.equal(result.answer, "pong", "The model saved with its key must reach the local provider");
    assert.equal(await disconnect(editor, local, catalog.grant), 204);
  } finally {
    await editor.close();
  }
}

module.exports = {modelAndBrokerForms};
