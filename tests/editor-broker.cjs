const assert = require("node:assert/strict");
const {randomUUID} = require("node:crypto");
const {saveFixedBroker} = require("./browser-models.cjs");

async function runBrokerTurn(editor) {
  const picker = editor.locator("[data-assistant-profile]");
  const option = picker.locator("option").filter({hasText: "Fixed team"});
  await option.waitFor({state: "attached"});
  const brokerId = await option.getAttribute("value");
  assert.match(brokerId, /^personal:[^:]+:fixed-team$/);
  await picker.selectOption(brokerId);

  // The graph query is checked in its own node. Exercise a reader's ordinary chat here.
  for (const selector of ["[data-assistant-use-proposals]", "[data-assistant-use-tools]"]) {
    const toggle = editor.locator(selector);
    if (await toggle.getAttribute("aria-pressed") === "true") {
      const menu = editor.locator(".ld-assistant-menu").filter({has: toggle});
      await menu.locator(".ld-assistant-menu-trigger").click();
      await toggle.click();
    }
  }
  const receipt = randomUUID();
  const question = "Please confirm archive receipt " + receipt + ".";
  const expected = "The archive receipt is confirmed: " + receipt + ".";
  await editor.locator("[data-assistant-input]").fill(question);
  const [http] = await Promise.all([
    editor.waitForResponse(r => r.request().method() === "POST" && new URL(r.url()).pathname === "/api/assistant/chat"),
    editor.locator("[data-assistant-send]").click(),
  ]);
  const reply = await http.json();
  assert.equal(http.status(), 200, "Assistant chat: " + (reply.code || reply.error?.code || http.status()));
  assert.equal(reply.modelId, brokerId);
  assert.equal(reply.message, expected);
  assert.equal(reply.answerSource, "model");
  assert.match(reply.traceId, /^[A-Za-z0-9._-]+$/);
  assert.match(reply.turnId, /^[A-Za-z0-9._-]+$/);
  assert(reply.modelCalls.some(call => call.task === "answer" && call.producedFinalAnswer &&
    call.strategy === "fixed" && call.selectedModelId === "keyed-worker" && call.executionSource === "personal"),
  "The API must attribute the final answer to the fixed broker’s personal worker");
  await editor.locator('.ld-assistant-message[data-role="assistant"] .ld-assistant-message-body')
    .getByText(expected, {exact: true}).waitFor();
  return {traceId: reply.traceId, turnId: reply.turnId, brokerId, answer: expected};
}

module.exports = {runBrokerTurn, saveFixedBroker};
