const assert = require("node:assert/strict");

// A compound path, literal picker and reusable lookup must survive one package save together.
async function checkPathOptions(page, local) {
  const button = name => page.getByRole("button", {name, exact: true});
  const field = key => page.locator('[data-qbf-key="' + key + '"]');
  const board = page.locator("[data-draw-board]");
  const close = () => page.locator("[data-qbf-act=close]").click();
  const base = "https://example.test/archive/";
  async function relation(iri) {
    await page.locator("#qbd-relation-search").fill(iri);
    await page.locator('[data-draw=use-term][data-id="' + iri + '"]').click();
  }
  async function connect(from, to, iri) {
    await board.locator('[data-side=out][data-id="' + from + '"]').click();
    await board.locator('[data-side=in][data-id="' + to + '"]').click();
    await relation(iri);
  }
  await page.goto(local + "/graphs/query-builder/archive");
  await button("New path").click();
  const classes = page.locator("[data-draw-classes]");
  await classes.getByText("Record", {exact: true}).click();
  await classes.getByText("Place", {exact: true}).click();
  await page.locator('[data-type=value][data-id="xsd:string"]').click();
  await connect(0, 1, base + "location");
  await connect(1, 2, base + "preferredName");
  const second = board.locator('[data-edge="1"]');
  await second.locator("[data-step]").click();
  await button("Add alternative").click();
  await relation("http://www.w3.org/2000/01/rdf-schema#label");
  await second.locator('[title="' + base + 'preferredName"]').click();
  await button("Use explicit IRI").click();
  await button("Path settings").click();
  await field("label").fill("Names of recorded places");
  await field("label").press("Tab");
  await button("Offered from").click();
  await page.locator('[data-qbf-key=optional]').check();
  await page.locator('[data-qbf-key=negation]').check();
  await close();
  await board.locator('[data-side=in][data-id="2"]').click();
  await page.locator('[data-qbf-val="widget|list"]').click();
  await button("New lookup").click();
  assert.match(await field("queryString").inputValue(), /SELECT/i);
  await close();
  await button("Value requirements").click();
  await field("minCount").fill("1");
  await field("minCount").press("Tab");
  await close();
  await button("Save Query Builder").click();
  await page.getByText("Saved to this package.", {exact: true}).waitFor();
  await button("All paths").click();
  await page.reload();
  const saved = await page.locator("#query-builder").evaluate(el => JSON.parse(el.dataset.state).profile);
  const path = saved.properties.find(p => p.label === "Names of recorded places");
  assert(path, "The named path must be in the reloaded package");
  assert.deepEqual(path.path, [base + "location", {alternative: [
    {raw: "<" + base + "preferredName>"}, "http://www.w3.org/2000/01/rdf-schema#label",
  ]}]);
  assert.equal(path.kind, "literal");
  assert.equal(path.minCount, 1);
  assert(path.optional && path.negation && path.widget === "list");
  assert(saved.datasources.some(s => s.id === path.datasource && /SELECT/i.test(s.queryString)));
  await button("Edit path · Names of recorded places").click();
  await board.getByText("Either", {exact: true}).waitFor();
  // An extra class without a connection must not overwrite the saved path.
  await classes.getByRole("button").filter({hasText: /^Record$/}).press("Enter");
  await button("Save Query Builder").click();
  await page.locator("#footnote").filter({hasText: /Connect the remaining nodes|Connect all nodes/}).waitFor();
  await button("All paths").click();
  const discard = page.locator("#qb-discard[open]");
  await discard.locator("[data-qb-confirm]").click();
  await page.reload();
  assert.deepEqual(await page.locator("#query-builder").evaluate(el => JSON.parse(el.dataset.state).profile), saved);
}
module.exports = {checkPathOptions};
