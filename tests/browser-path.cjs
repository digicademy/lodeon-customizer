const assert = require("node:assert/strict");

async function saveArchivePath(page, local) {
  await page.goto(local + "/graphs/query-builder/archive");
  await page.getByText("No paths yet.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "New path", exact: true }).click();

  const canvas = page.locator("[data-draw-board]");
  const palette = page.locator("[data-draw-classes]");
  const { width, height } = await canvas.boundingBox();
  for (const [name, position] of [["Record", 0.18], ["Place", 0.80]]) {
    await palette.locator("button").filter({ hasText: new RegExp(`^${name}$`) }).dragTo(canvas, {
      targetPosition: { x: Math.round(width * position), y: Math.round(height / 2) },
    });
  }
  await canvas.getByRole("button", { name: "Connect to the next node · Record" }).dragTo(
    canvas.getByRole("button", { name: "Connect here · Place" }),
  );
  await page.locator("[data-draw-options]").getByText("Recorded at", { exact: true }).click();
  await page.getByRole("button", { name: "Save Query Builder", exact: true }).click();
  await page.getByText("Saved to this package.", { exact: true }).waitFor();
  await page.getByRole("button", { name: "All paths", exact: true }).click();
  await page.reload();
  await page.getByRole("button", { name: "Edit path · Record to Place" }).click();
  await canvas.getByText("Recorded at", { exact: true }).waitFor();
}

async function selectGlassHarbour(frame) {
  await frame.locator(".open li.enabled").getByText("Record", { exact: true }).click();
  await frame.locator(".open li.enabled").getByText("Place", { exact: true }).click();
  const relationship = frame.locator(".open li.enabled").getByText("Record to Place", { exact: true });
  if (await relationship.isVisible()) await relationship.click();

  const search = frame.locator("input.awesomplete");
  await search.pressSequentially("Glass");
  const matches = frame.locator(".awesomplete li");
  await matches.filter({ hasText: /^Glass Harbour$/ }).waitFor();
  assert.deepEqual(await matches.allTextContents(), ["Glass Harbour"]);
  await matches.filter({ hasText: /^Glass Harbour$/ }).click();
}

async function checkPath(page, local) {
  await saveArchivePath(page, local);
  const canvas = page.locator("[data-draw-board]");
  const frame = page.frameLocator('iframe[title="Sparnatural query builder"]');
  await frame.getByRole("button", { name: "Choose a starting class" }).click();
  await selectGlassHarbour(frame);
  await page.locator("[data-qb-sparql]").filter({ hasText: "https://example.test/archive/p7" }).waitFor();
  await page.getByRole("button", { name: "Run query", exact: true }).click();
  await page.locator("[data-qb-query-status]").getByText("100 results", { exact: true }).waitFor();
  const results = page.getByRole("table", { name: "Query results" }).locator("tbody tr");
  assert.equal(await results.count(), 100);
  assert.equal(await results.filter({ hasText: "https://example.test/archive/record-" }).count(), 100);

  const act = name => page.getByRole("button", {name, exact: true});
  const inspector = page.locator("[data-qbf-editor]");
  await canvas.locator("[data-draw=node]").filter({hasText: "Record"}).click();
  await act("Choose icon").click();
  await page.getByRole("searchbox", {name: "Search icons"}).fill("book");
  await act("Use book icon").click();
  await act("Translations").click();
  await inspector.getByLabel("Language code").fill("de");
  await inspector.locator("[data-qbf-act=add-lang]").click();
  await inspector.locator('[data-qbf-map=labels]').fill("Eintrag");
  await inspector.locator("[data-qbf-act=close]").click();
  await act("Path settings").click();
  await act("Offered from").click();
  await act("Translations").click();
  await inspector.locator("[data-qbf-act=close]").click();
  await act("All paths").click();
  await act("Designer settings").click();
  await act("Assistant guidance").click();
  await inspector.locator('[data-qbf-key=guidance]').fill("Use recorded locations for this archive.");
  await inspector.locator("[data-qbf-act=close]").click();
  await act("Save Query Builder").click();
  await page.getByText("Saved to this package.", {exact: true}).waitFor();
  await page.reload();
  await act("Designer settings").click();
  await act("Assistant guidance").click();
  assert.equal(await inspector.locator('[data-qbf-key=guidance]').inputValue(), "Use recorded locations for this archive.");
  await inspector.locator("[data-qbf-act=close]").click();
  await act("Edit path · Record to Place").click();
  await canvas.locator("[data-draw=node]").filter({hasText: "Record"}).click();
  await act("Translations").click();
  assert.equal(await inspector.locator('[data-qbf-map=labels]').inputValue(), "Eintrag");
  await inspector.locator("[data-qbf-act=close]").click();
  await act("Delete path · Record to Place").click();
  const confirm = page.locator("#qb-delete");
  await confirm.getByRole("button", {name: "Cancel", exact: true}).click();
  await canvas.getByText("Recorded at", {exact: true}).waitFor();
  await act("All paths").click();
  await act("Delete path · Record to Place").press("Enter");
  await confirm.getByRole("button", {name: "Delete path", exact: true}).click();
  await page.getByText("No paths yet.", {exact: true}).waitFor();
  await act("Save Query Builder").click();
  await page.getByText("Saved to this package.", {exact: true}).waitFor();
  await page.reload();
  await page.getByText("No paths yet.", {exact: true}).waitFor();

}

module.exports = { checkPath, saveArchivePath, selectGlassHarbour };
