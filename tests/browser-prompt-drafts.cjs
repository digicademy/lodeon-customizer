const assert = require("node:assert/strict");

async function checkPromptDrafts(page, local) {
  const url = local + "/graphs/prompts/archive";
  const act = (name, value) => page.locator('[data-act="pwork-' + name + '"]' +
    (value === undefined ? "" : '[data-val="' + value + '"]')).last();
  const body = page.locator("#pw-prompt-wording");
  const save = page.locator('.kg-footer button[form="pw-save"]');
  const saved = page.getByText("Saved prompts to this package.", {exact: true});
  await page.goto(url);

  // The rejected stale write cannot replace another tab’s saved system wording.
  const second = await page.context().newPage();
  try {
    await second.goto(url);
    await body.fill("# Unpublished draft\nOnly in this tab.");
    await page.reload();
    assert.match(await body.inputValue(), /Only in this tab/);
    await second.locator("#pw-prompt-wording").fill("# Published instruction\nFrom the second tab.");
    await second.locator('.kg-footer button[form="pw-save"]').click();
    await second.getByText("Saved prompts to this package.", {exact: true}).waitFor();
    await page.bringToFront();
    const response = page.waitForResponse(r => r.url() === url && r.request().method() === "POST");
    await save.click();
    assert.equal((await response).status(), 409);
    await page.locator("dialog[open] [data-reload-saved]").click();
    await page.waitForFunction(() => document.querySelector("#pw-prompt-wording")?.value.includes("second tab"));
  } finally {
    await second.close();
  }

  // A prompt with an unbound variable is rejected before the package is written.
  await act("flow", "chat").click();
  await act("add").click();
  await act("new").click();
  await page.locator("#pw-new-prompt-name").fill("Read archive dates");
  await page.locator("#pw-new-condition").selectOption("requiredToolUse");
  await page.locator("#pw-new-prompt-wording").fill("Check {{no_such_variable}}.");
  await act("create").click();
  await page.locator("#footnote").filter({hasText: /cannot supply/}).waitFor();
  await page.locator("#pw-new-prompt-wording").fill("Check the record date.");
  await act("create").click();
  await body.fill("Explain {{no_such_variable}}.");
  await save.click();
  await page.locator("#footnote").filter({hasText: /cannot supply/}).waitFor();
  await body.fill("# Read archive dates\nCheck the date in this record.");
  await save.click();
  await saved.waitFor();
  await page.reload();
  await act("flow", "chat").click();
  const matches = page.locator('[data-pw-title="read-archive-dates"]');
  const rows = page.locator(".pw-step[data-pw-row]");
  const ids = () => rows.locator(".pw-title").evaluateAll(items => items.map(item => item.dataset.pwTitle));
  const before = await ids();
  const index = before.indexOf("read-archive-dates");
  assert(index > 0);
  await matches.locator("xpath=ancestor::*[@data-pw-row][1]").locator("[data-pw-grip]").dragTo(
    rows.first().locator(".pw-row"), {targetPosition: {x: 25, y: 1}});
  await save.click();
  await saved.waitFor();
  await page.reload();
  await act("flow", "chat").click();
  assert.deepEqual(await ids(), ["read-archive-dates", ...before.filter(key => key !== "read-archive-dates")]);

  // A second use refers to the same Markdown file and keeps its own position.
  await act("flow", "synthesisContinuation").click();
  await act("add").click();
  await act("existing").click();
  const find = page.locator("#pw-find-existing");
  await find.fill("unmatched-prompt-name");
  await page.locator("[data-pw-no-match]").waitFor();
  await find.fill("read-archive-dates");
  await act("attach", "read-archive-dates").click();
  await save.click();
  await saved.waitFor();
  await page.reload();
  await act("library").click();
  await page.locator("#pw-library-search").fill("read-archive-dates");
  const visible = page.locator("[data-pw-prompt]:visible");
  assert.equal(await visible.count(), 1);
  assert.match(await visible.innerText(), /Initial research/);
  assert.match(await visible.innerText(), /Continue research/);
}
module.exports = {checkPromptDrafts};
