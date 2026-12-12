const assert = require("node:assert/strict");

async function reviewedInput(page, expected) {
  const review = page.locator("#author-input-dialog[open]");
  const send = review.locator("[data-author-send]:enabled");
  await send.waitFor();
  assert.match(await review.locator("[data-author-messages]").innerText(), expected);
  await send.click();
}

async function comparePrompts(page, fixture) {
  // The independently approved package mockup supplies layout and palette values.
  const reference = await page.context().newPage();
  try {
    await reference.route("**/*", route => {
      if (route.request().url().startsWith(fixture + "/approved")) return route.continue();
      return route.abort();
    });
    await reference.goto(fixture + "/approved#graphs/rism/prompts");
    const facts = view => view.evaluate(() => ({
      steps: [...document.querySelectorAll(".pw-jump")].map(node => node.textContent.trim()),
      panels: [".pw-nav", ".pw-content", ".pw-editor"].map(selector => {
        const node = document.querySelector(selector);
        const style = getComputedStyle(node);
        return [style.backgroundColor, style.borderLeftColor, Math.round(node.getBoundingClientRect().width)];
      }),
    }));
    for (const view of [reference, page]) await view.locator("#pw-prompt-wording").waitFor();
    assert.deepEqual(await facts(page), await facts(reference));
    for (const view of [reference, page]) await view.locator("[data-theme-toggle]").click();
    assert.equal(await page.locator("html").getAttribute("data-theme"), "night");
    assert.deepEqual(await facts(page), await facts(reference));
    await page.locator("[data-theme-toggle]").click();
    await page.setViewportSize({ width: 390, height: 844 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  } finally {
    await page.setViewportSize({ width: 1440, height: 1000 });
    await reference.close();
  }
}

async function checkPrompts(page, local, fixture) {
  await page.goto(local + "/graphs/prompts/archive");
  await comparePrompts(page, fixture);
  const action = (name, value) => page.locator('[data-act="pwork-' + name + '"]' +
    (value === undefined ? "" : '[data-val="' + value + '"]')).last();
  await action("flow", "chat").click();
  await action("role-help").press("Enter");
  await action("role-example", "user").click();
  assert.match(await page.locator("dialog[open] .pw-api-example").innerText(), /messages\[0\]/);
  await page.keyboard.press("Escape");
  await action("add").click();
  await action("new").click();
  await page.locator("#pw-new-prompt-name").fill("Verification wording");
  await page.locator("#pw-new-prompt-wording").fill("Open the reference in {{model_task}}.");
  await action("var-remove", "model_task").click();
  assert.doesNotMatch(await page.locator("#pw-new-prompt-wording").inputValue(), /model_task/);
  await action("var-pick").press("Enter");
  await action("var-insert", "model_task").press("Enter");
  assert.match(await page.locator("#pw-new-prompt-wording").inputValue(), /model_task/);
  await action("create").click();

  const current = page.locator(".pw-step:has(.pw-editor)");
  await current.locator(".pw-placement-role").selectOption("user");
  await current.locator(".pw-condition").selectOption("requiredToolUse");
  const original = Number(await current.getAttribute("data-pw-row"));
  assert(original >= 1);
  await current.locator("[data-pw-grip]").press("ArrowUp");
  assert.equal(Number(await current.getAttribute("data-pw-row")), original - 1);
  const body = page.locator("#pw-prompt-wording");
  await body.evaluate(field => {
    field.focus();
    const start = field.value.indexOf("reference");
    field.setSelectionRange(start, start + "reference".length);
  });
  await action("assistant").click();
  await page.locator("#pw-wording-goal").fill("Explain the source link.");
  await action("suggest").click();
  await reviewedInput(page, /Explain the source link/);
  const offers = page.locator("[data-pw-wording-offers]");
  const choices = offers.getByRole("checkbox");
  await choices.first().waitFor();
  assert.equal(await choices.count(), 3);
  await choices.nth(0).check();
  await choices.nth(2).check();
  await offers.getByRole("button", { name: "Apply selected (2)" }).click();
  assert.match(await body.inputValue(), /Distinguish the place/);
  assert.doesNotMatch(await body.inputValue(), /archive code/);
  await page.locator('.kg-footer button[form="pw-save"]').click();
  await page.getByText("Saved prompts to this package.", { exact: true }).waitFor();

  await page.reload();
  await action("flow", "chat").click();
  await action("at", "chat|" + (original - 1)).click();
  assert.equal(await current.locator(".pw-placement-role").inputValue(), "user");
  assert.equal(await current.locator(".pw-condition").inputValue(), "requiredToolUse");
  assert.match(await body.inputValue(), /Include the source URL/);
  await action("library").click();
  const row = page.locator('[data-pw-prompt="verification-wording"]');
  assert.match(await row.innerText(), /Initial research/);
  await row.getByRole("button", { name: "+ Add use" }).click();
  await row.getByRole("button", { name: "Continue research", exact: true }).click();
  await row.getByRole("button", { name: "Remove from Initial research" }).click();
  await page.locator('.kg-footer button[form="pw-save"]').click();
  await page.getByText("Saved prompts to this package.", { exact: true }).waitFor();
  await page.reload();
  await action("library").click();
  assert.match(await row.innerText(), /Continue research/);
  assert.doesNotMatch(await row.innerText(), /Initial research/);
  const title = "Verification wording";
  await row.getByRole("button", { name: title, exact: true }).click();
  await action("lib-manage").click();
  const dialog = page.getByRole("dialog", { name: "Delete prompt from package" });
  await dialog.getByText("Remove these uses before deleting this prompt.").waitFor();
  assert.equal(await dialog.getByRole("button", { name: "Delete prompt from package" }).count(), 0);
  await dialog.getByRole("button", { name: "Close", exact: true }).click();
  await page.getByRole("button", { name: "Remove from Continue research" }).click();
  await action("lib-manage").click();
  await dialog.getByRole("button", { name: "Delete prompt from package" }).press("Enter");
  await page.locator('.kg-footer button[form="pw-save"]').click();
  await page.getByText("Saved prompts to this package.", { exact: true }).waitFor();
  await page.reload();
  await action("library").click();
  assert.equal(await row.count(), 0);
}

async function checkQuestions(page, local) {
  await page.goto(local + "/graphs/questions/archive");
  const action = name => page.locator('[data-cq-action="' + name + '"]');
  const field = name => page.locator('[data-cq-field="' + name + '"]');
  const filter = name => page.locator('[data-cq-filter="' + name + '"]');
  // Closing an input review must make no model call and add no questions.
  const postedActions = [];
  const recordRequest = req => {
    if (req.method() === "POST" && req.url() === local + "/graphs/questions/archive")
      postedActions.push(req.postDataJSON().action);
  };
  page.on("request", recordRequest);
  const initialCount = await page.locator(".cq-card").count();
  await action("suggest").click();
  const review = page.locator("#author-input-dialog[open]");
  await review.locator("[data-author-send]:enabled").waitFor();
  const cancelled = page.waitForRequest(req =>
    req.method() === "POST" && req.url() === local + "/graphs/questions/archive" && req.postDataJSON().action === "cancel");
  await review.getByRole("button", {name: "Cancel", exact: true}).click();
  await cancelled;
  page.off("request", recordRequest);
  assert(postedActions.includes("prepare"));
  assert(!postedActions.includes("generate"));
  assert.equal(await page.locator(".cq-card").count(), initialCount);
  await action("suggest").click();
  await reviewedInput(page, /Archive/);
  const choices = page.locator("[data-cq-choice]");
  await choices.first().waitFor();
  assert.equal(await choices.count(), 3);
  await choices.nth(0).check();
  await choices.nth(2).check();
  await action("accept").click();
  await page.getByText("Saved 2 questions to this package.", { exact: true }).waitFor();
  assert.match(await page.locator(".cq-proposals").innerText(), /marked beta/);
  await action("new").click();
  const question = "Which places have an archive record?";
  await field("wording").fill("Which record is marked alpha?");
  await action("save").click();
  await page.locator("#footnote").filter({hasText:"already in the portfolio"}).waitFor();
  await field("wording").fill(question);
  await action("expectation").click();
  await reviewedInput(page, /Which places/);
  await choices.first().waitFor();
  await choices.nth(0).check();
  await choices.nth(2).check();
  await action("accept").click();
  assert.equal(await field("guidance").inputValue(), "Cite the place.\n\nShow the record title.");
  await field("starter").check();
  await field("benchmark").check();
  await page.getByText("Additional question settings", { exact: true }).click();
  await field("mentions").fill("Glass Harbour");
  const metadata = page.getByText("Portfolio and benchmark metadata", { exact: true });
  await metadata.click();
  await field("category").fill("Archive places");
  await field("expectedToolsAny").fill("run_sparql\nrun_sparql_result_set");
  await field("maxWarnings").fill("0");
  await field("evaluate").check();
  await field("ordered").check();
  const query = "SELECT DISTINCT ?name WHERE { ?record <https://example.test/archive/location>/<https://example.test/archive/preferredName> ?name }";
  await field("reference").fill(query);
  await action("run").click();
  await page.locator("[data-qb-query-results] td").getByText("Glass Harbour", { exact: true }).waitFor();
  await action("save").click();
  await page.getByText("Saved question to this package.", { exact: true }).waitFor();
  await action("list").click();
  await page.reload();
  await filter("starter").click();
  await filter("benchmark").click();
  assert.equal(await filter("starter").getAttribute("aria-pressed"), "true");
  assert.equal(await filter("benchmark").getAttribute("aria-pressed"), "true");
  await page.locator(".cq-card").filter({ hasText: question }).click();
  assert(await field("starter").isChecked());
  assert(await field("benchmark").isChecked());
  await page.getByText("Additional question settings", { exact: true }).click();
  assert.equal(await field("reference").inputValue(), query);
  await metadata.click();
  assert.equal(await field("category").inputValue(), "Archive places");
  assert.equal(await field("expectedToolsAny").inputValue(), "run_sparql\nrun_sparql_result_set");
  assert.equal(await field("maxWarnings").inputValue(), "0");
  assert(await field("evaluate").isChecked() && await field("ordered").isChecked());
  await page.locator("#cq-to-builder").click();
  await page.waitForFunction(value => document.querySelector("#qb-ask")?.value === value, question);
  await page.getByRole("button", { name: "Edit path · Archive location" }).click();
  await page.getByRole("button", { name: "Path settings", exact: true }).click();
  await page.getByRole("button", { name: "Create a competency question from this path" }).click();
  assert((await field("wording").inputValue()).length > 0);
  assert.equal(await field("guidance").inputValue(), "");
  await action("discard").click();
}

async function checkScenarios(page, local) {
  await page.goto(local + "/graphs/scenarios/archive");
  const button = name => page.getByRole("button", { name, exact: true });
  const action = name => page.locator('[data-rw-action="' + name + '"]:visible').first();
  await button("New feature").click();
  await page.locator("#rw-new-feature-title").fill("Archive checks");
  await button("Suggest with AI").click();
  await page.locator("#rw-goal").fill("Check the archive results");
  await button("Suggest").click();
  await reviewedInput(page, /Check the archive results/);
  const choices = page.locator('[data-rw-input="ai-choice"]');
  await choices.first().waitFor();
  assert.equal(await choices.count(), 3);
  await choices.nth(0).check();
  await choices.nth(2).check();
  await action("ai-apply").click();
  assert.equal(await page.locator("#rw-scenario-title").inputValue(), "Empty report");
  await action("save").click();
  await page.locator("#footnote").filter({ hasText: "Saved 2 scenarios" }).waitFor();
  await button("Try this scenario").click();
  const result = page.locator('.rw-trial [role="status"]');
  await button("0 rows").click();
  await result.filter({ hasText: "Matches → Continue research" }).waitFor();
  await button("3 rows").click();
  await result.filter({ hasText: "No match" }).waitFor();

  const first = page.locator(".rw-conditions .rw-card").first();
  const before = await first.innerText();
  await first.getByRole("button", { name: "Move block down" }).press("Enter");
  assert.notEqual(await first.innerText(), before);
  await button("+ Add a condition").click();
  await page.locator("#rw-find-block").fill("Last tool");
  const tool = page.locator('[data-rw-template="tool"]');
  await tool.dragTo(page.locator('.rw-drop[data-rw-lane="conditions"]'));
  const operand = page.locator('[data-rw-operand="tool"]');
  await operand.fill("run_sparql_result_set");
  await operand.press("Tab");
  await page.locator(".rw-source pre").filter({ hasText: 'the last tool call is "run_sparql_result_set"' }).waitFor();
  await page.locator("#rw-scenario-title").fill("Empty archive results");
  await button("Add instruction").click();
  await page.locator("#rw-wording").fill("Check the source.");
  await page.locator("#rw-role").selectOption("user");
  await action("save").click();
  await page.locator("#footnote").getByText("Saved scenario.", { exact: true }).waitFor();
  await button("← All scenarios").click();
  await page.reload();
  await page.locator("#rw-overview-search").fill("Archive checks");
  assert.equal(await page.locator(".sf-entry").count(), 2);
  assert.equal(await page.locator(".sf-entry").filter({ hasText: "Three rows" }).count(), 0);
  await page.locator(".sf-entry").filter({ hasText: "Empty archive results" }).press("Enter");
  assert.equal(await page.locator("#rw-wording").inputValue(), "Check the source.");
  assert.equal(await page.locator("#rw-role").inputValue(), "user");
  assert.match(await page.locator("pre[aria-label='Gherkin for this scenario']").innerText(), /Then continue model loop/);
  await button("← All scenarios").click();
  const group = page.locator(".sf-feature").filter({ has: page.getByRole("heading", { name: "Archive checks" }) });
  await group.getByRole("button", { name: "Edit feature" }).click();
  await page.locator("#sf-description").fill("Evaluate results returned by this archive.");
  await button("Edit Gherkin source").click();
  const source = await page.locator("#sf-source").inputValue();
  assert.match(source, /Evaluate results returned by this archive/);
  assert.match(source, /Scenario: Five records/);
  const addedGroup = [
    "  Rule: Paired results",
    "    Scenario: Summarise two archive records",
    "      Given the last tool result has 2 rows",
    "      When follow-ups are evaluated",
    "      Then continue model loop",
  ].join("\n");
  await page.locator("#sf-source").fill(source.trimEnd() + "\n\n" + addedGroup + "\n");
  await button("Back to feature").click();
  await button("Evaluation settings").click();
  await page.locator("#sf-max").fill("4");
  await button("Save feature").click();
  await page.locator("#footnote").filter({ hasText: "Saved feature." }).waitFor();
  await page.reload();
  assert.match(await group.innerText(), /Evaluate results returned by this archive/);
  const rule = group.locator(".sf-rule-group").filter({has: page.getByRole("heading", {name:/Paired results/})});
  await rule.locator(".sf-entry").getByText("Summarise two archive records", {exact:true}).waitFor();
  await group.getByRole("button", { name: "Edit feature" }).click();
  await button("Evaluation settings").click();
  assert.equal(await page.locator("#sf-max").inputValue(), "4");
  await button("Back to feature").click();
  await button("Cancel").click();
  await rule.locator(".sf-entry").click();
  await button("Try this scenario").click();
  await button("3 rows").click();
  await result.filter({hasText:"No match"}).waitFor();
  await button("Delete scenario").click();
  const confirm = page.getByRole("dialog", {name:"Delete scenario?"});
  await confirm.getByRole("button", {name:"Delete scenario", exact:true}).click();
  await page.locator("#footnote").filter({hasText:"Deleted scenario."}).waitFor();
  await page.reload();
  assert.equal(await group.locator(".sf-entry").count(), 2);
  assert.equal(await group.locator(".sf-entry").filter({hasText:"Summarise two archive records"}).count(), 0);
}

module.exports = { checkPrompts, checkQuestions, checkScenarios };
