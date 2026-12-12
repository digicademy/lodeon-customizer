const assert = require("node:assert/strict");

async function checkPath(page, local) {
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

  const frame = page.frameLocator('iframe[title="Sparnatural query builder"]');
  await frame.getByRole("button", { name: "Choose a starting class" }).click();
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
  await page.locator("[data-qb-sparql]").filter({ hasText: "https://example.test/archive/p7" }).waitFor();
  await page.getByRole("button", { name: "Run query", exact: true }).click();
  await page.locator("[data-qb-query-status]").getByText("100 results", { exact: true }).waitFor();
  const results = page.getByRole("table", { name: "Query results" }).locator("tbody tr");
  assert.equal(await results.count(), 100);
  assert.equal(await results.filter({ hasText: "https://example.test/archive/record-" }).count(), 100);
}

module.exports = { checkPath };
