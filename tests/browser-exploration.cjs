const assert = require("node:assert/strict");

async function submit(page, action, click, status = 200) {
  const [response] = await Promise.all([
    page.waitForResponse(r => r.request().method() === "POST" && r.request().postDataJSON()?.action === action),
    click(),
  ]);
  assert.equal(response.status(), status, await response.text());
  return response.json();
}

async function keepNewerSearchSettings(page) {
  const other = await page.context().newPage();
  try {
    await other.goto(page.url());
    await other.getByRole("button", {name: "Edit values"}).click();
    await other.getByLabel("Default hit limit", {exact: true}).fill("9");
    await other.getByRole("button", {name: "Apply to draft"}).click();
    await submit(other, "save", () => other.getByText("Save search settings", {exact: true}).click());
  } finally {
    await other.close();
  }
  await page.getByRole("button", {name: "Edit rule"}).click();
  await page.getByRole("button", {name: "Remove rule"}).click();
  await page.getByRole("button", {name: "Edit rule"}).waitFor({state: "hidden"});
  await submit(page, "save", () => page.getByText("Save search settings", {exact: true}).click(), 409);
  const conflict = page.getByRole("dialog", {name: "Saved settings have changed"});
  await conflict.getByRole("button", {name: "Reload saved settings"}).click();
  await page.getByText(/Default limit 9/).waitFor();
  await page.getByRole("button", {name: "Match identifiers", exact: true}).click();
  await page.getByText("Linked record", {exact: true}).waitFor();
}

async function checkExploration(page, local) {
  const button = name => page.getByRole("button", {name, exact: true}).last();
  const field = name => page.getByRole("dialog").getByLabel(name, {exact: true});
  const base = "https://example.test/archive/";

  await page.goto(local + "/graphs/search/archive");
  await button("On").click();
  await page.getByRole("searchbox", {name: "Word or name"}).fill("Harbour");
  const results = page.getByRole("table", {name: "Query results"});
  await submit(page, "test", () => button("Test search").click());
  await results.getByText("Glass Harbour", {exact: true}).first().waitFor();
  assert.equal(await results.locator("tbody tr").count(), 2);
  await page.getByRole("radio", {name: "Text values"}).check();
  await submit(page, "test", () => button("Test search").click());
  await results.getByText("Harbour register 42", {exact: true}).waitFor();
  await button("Edit values").click();
  await field("Default hit limit").fill("7");
  await button("Apply to draft").click();
  await button("Use the results").click();
  await page.getByRole("button", {name: "Edit next step"}).first().click();
  await field("Recommendation").fill("Follow the archive record.");
  await button("Apply to draft").click();
  await button("Match identifiers").click();
  await page.locator('[data-setting-action="match"][data-setting-value="yes"]').click();
  await button("Add a matching rule").click();
  await field("Rule name").fill("Linked record");
  await field("Connection pattern").fill("?candidate <" + base + "next> ?identifier .");
  await button("Apply to draft").click();
  await submit(page, "save", () => button("Save search settings").click());
  await page.reload();
  await page.getByText(/Default limit 7/).waitFor();
  await button("Use the results").click();
  await page.getByText("Follow the archive record.", {exact: true}).waitFor();
  await button("Match identifiers").click();
  await page.getByText("Linked record", {exact: true}).waitFor();
  await keepNewerSearchSettings(page);

  await page.getByRole("link", {name: "Graph Explorer", exact: true}).click();
  await button("Set up Graph Explorer").click();
  await button("Outgoing").click();
  await button("Labels & colors").click();
  await button("Add scheme").click();
  await field("Scheme name").fill("Archive colors");
  await field("Named record").fill("#498877");
  await button("Apply to draft").click();
  await button("Record popup").click();
  await button("On").click();
  await button("Add a detail").click();
  await field("Display name").fill("Archive note");
  await field("Property IRI").fill(base + "note");
  await button("Apply to draft").click();
  await submit(page, "save", () => button("Save Explorer settings").click());
  await page.reload();
  assert.equal(await button("Outgoing").getAttribute("aria-pressed"), "true");
  await button("Labels & colors").click();
  assert.equal(await button("Archive colors").getAttribute("aria-pressed"), "true");
  await button("Record popup").click();
  await page.getByText("Archive note", {exact: true}).waitFor();

  await button("SPARQL query").click();
  await page.getByLabel("Query for starting resources").fill("SELECT ?resource WHERE { VALUES ?resource { <" + base + "first> } }");
  const initial = await submit(page, "expand", () => button("Open graph").click());
  assert.equal(initial.request.direction, "outgoing");
  const start = page.locator(".ld-graph-viewer-node-start").first();
  await start.getByText("Glass Harbour", {exact: true}).waitFor();
  assert.equal(await start.locator("circle").getAttribute("fill"), "#498877");
  await start.locator("circle").hover();
  await page.locator(".ld-graph-node-popover").getByText("Harbour register 42", {exact: true}).waitFor();
  const neighbor = page.locator(".ld-graph-viewer-node").filter({hasText: "Harbour archive"}).first();
  const next = await submit(page, "expand", () => neighbor.locator("circle").click());
  assert(next.edges.some(e => e.target === base + "third"));
  await page.locator(".ld-graph-viewer-node").filter({hasText: "Third record"}).first().waitFor();
  await button("Zoom in").click();
  await button("Reset zoom").click();
  await button("Toggle relationship labels").click();
  await button("Enter fullscreen").click();
  await button("Exit fullscreen").click();
  await button("Labels & colors").click();
  await button("Edit scheme").click();
  await button("Remove scheme").click();
  await button("Cancel").click();
  assert.equal(await button("Archive colors").getAttribute("aria-pressed"), "true");
  await button("Edit scheme").click();
  await button("Remove scheme").click();
  await button("Remove scheme").click();
  assert.equal(await button("Basic").getAttribute("aria-pressed"), "true");

  const recordName = page.locator(".setting-line").filter({has: page.getByText("Record name", {exact: true})});
  await recordName.getByRole("button", {name: "Edit"}).click();
  await field("Property IRI").fill(base + "note");
  await button("Add property").click();
  await button("Move up").click();
  await button("Apply order").click();
  await recordName.getByText("note → label", {exact: true}).waitFor();
  // The graph still uses its saved style and label until the user saves the draft.
  await start.getByText("Glass Harbour", {exact: true}).waitFor();
  const refreshed = await submit(page, "expand", () => button("Save Explorer settings").click());
  assert.equal(refreshed.nodes.find(n => n.start && n.iri === base + "first").label, "Harbour register 42");
  await start.getByText("Harbour register 42", {exact: true}).waitFor();
  assert.equal(await start.locator("circle").getAttribute("fill"), "#0072B2");
  await page.locator(".ld-graph-viewer-node-label").filter({hasText: /^Harbour archive$/}).first().waitFor();
  await button("Resource IRIs").click();
  await page.getByLabel("Starting resource IRIs").fill(base + "second");
  const fromIri = await submit(page, "expand", () => button("Open graph").click());
  assert(fromIri.nodes.some(n => n.start && n.iri === base + "second"));
}
module.exports = {checkExploration};
