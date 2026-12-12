const assert = require("node:assert/strict");

async function checkPromptInheritance(page, local) {
  await page.goto(local + "/graphs/prompts/archive");
  const action = (name, value) => page.locator('[data-act="pwork-' + name + '"]' +
    (value === undefined ? "" : '[data-val="' + value + '"]')).last();
  const body = page.locator("#pw-prompt-wording");
  const save = async () => {
    await page.locator('.kg-footer button[form="pw-save"]').click();
    await page.getByText("Saved prompts to this package.", {exact: true}).waitFor();
    await page.reload();
  };
  const flow = name => action("flow", name).click();
  const assignments = () => page.locator(".pw-row").evaluateAll(rows => rows.map(row => ({
    prompt: row.querySelector(".pw-title").dataset.pwTitle,
    role: row.querySelector(".pw-placement-role").value,
    condition: row.querySelector(".pw-condition").value || "",
  })));
  const base = await body.inputValue();
  const baseFile = await page.locator("[data-pw-source-path]").innerText();

  // Wording overrides must not change the selected base or the inherited step.
  await flow("finalSynthesis");
  const finalDefaults = await assignments();
  assert(finalDefaults.length > 1);
  await flow("toolCallingProbe");
  const probe = await assignments();
  assert(probe.length > 0);
  await action("base").click();
  await body.fill("# Archive assistant\nUse the archive citation.");
  await save();
  assert.equal(await body.inputValue(), "# Archive assistant\nUse the archive citation.");
  assert.match(await page.locator("[data-pw-origin]").innerText(), /Overrides Core/);
  await flow("finalSynthesis");
  assert.deepEqual(await assignments(), finalDefaults);
  await action("base").click();
  await action("lib-manage").click();
  await action("lib-confirm").click();
  await save();
  assert.equal(await body.inputValue(), base);
  assert.equal(await page.locator("[data-pw-source-path]").innerText(), baseFile);

  // The graph replaces one whole step, including ordering, roles and conditions.
  await flow("finalSynthesis");
  const flowName = "finalSynthesis";
  const first = page.locator(".pw-row").first();
  const newRole = finalDefaults[0].role === "system" ? "user" : "system";
  await first.locator(".pw-placement-role").selectOption(newRole);
  const condition = first.locator(".pw-condition");
  const when = await condition.locator('option:not([value=""])').first().getAttribute("value");
  await condition.selectOption(when);
  await action("move-menu", flowName + "|0").click();
  await action("down", flowName + "|0").click();
  await action("detach", flowName + "|0").click();
  const expected = [...finalDefaults.slice(0, 1), ...finalDefaults.slice(2)];
  expected[0] = {...expected[0], role: newRole, condition: when};
  await save();
  await flow(flowName);
  assert.deepEqual(await assignments(), expected);

  await action("step-reset", flowName).click();
  const dialog = page.locator("dialog[open]");
  assert.equal(await dialog.locator(".pw-step-defaults li").count(), finalDefaults.length);
  await dialog.getByRole("button", {name: "Cancel"}).click();
  assert.deepEqual(await assignments(), expected);
  await action("step-reset", flowName).click();
  await action("step-reset-confirm", flowName).click();
  await save();
  await flow(flowName);
  assert.deepEqual(await assignments(), finalDefaults);
  assert.equal(await action("step-reset", flowName).count(), 0);

  // Editing shared wording changes its existing uses without duplicating their placements.
  // Choose an actual instruction used by both steps in the installed registry.
  await flow("chat");
  const shared = (await assignments()).find(row => finalDefaults.some(item => item.prompt === row.prompt));
  assert(shared, "The fixture needs an instruction shared by initial research and the final answer.");
  const openShared = async step => {
    await flow(step);
    await page.locator('.pw-row [data-pw-title="' + shared.prompt + '"]').first().click();
  };
  await openShared(flowName);
  const oldWording = await body.inputValue();
  const oldTitle = await page.locator("#pw-prompt-title").inputValue();
  await action("customize").click();
  await page.locator("#pw-prompt-title").fill("Archive citation guidance");
  await body.fill("# Archive citation guidance\nKeep the archive call number in citations.");
  await save();
  await openShared("chat");
  assert.equal(await page.locator("#pw-prompt-title").inputValue(), "Archive citation guidance");
  assert.match(await body.inputValue(), /Keep the archive call number/);
  await action("library").click();
  await action("lib-select", shared.prompt).click();
  await action("lib-manage", shared.prompt).click();
  await action("lib-confirm", shared.prompt).click();
  await save();
  await openShared("chat");
  assert.equal(await page.locator("#pw-prompt-title").inputValue(), oldTitle);
  assert.equal(await body.inputValue(), oldWording);

  // Choosing a different file clears inherited editorial steps. The technical probe retains its list.
  await action("base").click();
  await action("base-choose").click();
  await page.locator("#pw-base-name").fill("Independent system prompt");
  await action("base-create").click();
  await body.fill("# Independent system prompt\nOnly use facts from the graph.");
  await save();
  await flow(flowName);
  assert.deepEqual(await assignments(), []);
  await flow("toolCallingProbe");
  assert.deepEqual(await assignments(), probe);
  await action("base").click();
  await action("base-only").click();
  await page.locator("dialog[open]").getByRole("button", {name: "Cancel"}).click();
  await flow("chat");
  assert((await assignments()).length > 0, "Cancel keeps the graph's explicit step assignments.");
  await action("base").click();
  await action("base-only").click();
  await action("base-only-confirm").click();
  await save();
  await flow("chat");
  assert.deepEqual(await assignments(), []);
  await flow("toolCallingProbe");
  assert.deepEqual(await assignments(), probe);
  await action("base").click();
  await action("base-choose").click();
  await action("base-inherit").click();
  await save();
  assert.equal(await body.inputValue(), base);
  await flow(flowName);
  assert.deepEqual(await assignments(), finalDefaults);
}

async function checkScenarioConflict(page, local) {
  await page.goto(local + "/graphs/scenarios/archive");
  // Use one existing Core scenario with a rule group. The UI provides its identity and Gherkin.
  const row = page.locator(".sf-feature").filter({has: page.locator(".sf-feature-meta", {hasText:"Core"})})
    .locator(".sf-rule-group:has(.sf-rule-title) .sf-entry").first();
  await row.click();
  const scenarioURL = page.url();
  const source = page.locator("pre[aria-label='Gherkin for this scenario']");
  const original = await source.innerText();
  const title = await page.locator("#rw-scenario-title").inputValue();
  const currentTitle = "Archive override of " + title;
  const button = (view, name) => view.getByRole("button", {name, exact:true});

  // Both tabs read the same revision. The first user's unsaved draft must survive the 409.
  await button(page, "Customize for this graph").click();
  await page.locator("#rw-scenario-title").fill("My unsaved draft");
  const other = await page.context().newPage();
  try {
    await other.goto(scenarioURL);
    await button(other, "Customize for this graph").click();
    await other.locator("#rw-scenario-title").fill(currentTitle);
    await other.locator('[data-rw-action="save"]').click();
    await other.locator("#footnote").filter({hasText:"Saved scenario."}).waitFor();
  } finally { await other.close(); }

  await page.locator('[data-rw-action="save"]').click();
  const conflict = page.locator("#draft-conflict[open]");
  await conflict.getByRole("button", {name:"Keep editing"}).click();
  assert.equal(await page.locator("#rw-scenario-title").inputValue(), "My unsaved draft");
  await page.locator('[data-rw-action="save"]').click();
  await conflict.getByRole("button", {name:"Reload saved settings"}).click();
  await page.waitForFunction(title => document.querySelector("#rw-scenario-title")?.value === title, currentTitle);
  await button(page, "Restore inherited scenario").click();
  const restore = page.getByRole("dialog", {name:"Restore inherited scenario?"});
  await restore.getByRole("button", {name:"Cancel"}).click();
  assert.equal(await page.locator("#rw-scenario-title").inputValue(), currentTitle);
  await button(page, "Restore inherited scenario").click();
  await restore.getByRole("button", {name:"Restore inherited scenario", exact:true}).click();
  await page.locator("#footnote").filter({hasText:"Restored inherited scenario."}).waitFor();
  await page.goto(scenarioURL);
  assert.equal(await source.innerText(), original);
  assert.equal(await page.locator("#rw-scenario-title").inputValue(), title);
  await button(page, "Customize for this graph").waitFor();
}

module.exports = {checkPromptInheritance, checkScenarioConflict};
