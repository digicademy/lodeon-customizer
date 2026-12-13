// Run a saved desktop path in the connected Editor's SPARQL node.
const assert = require("node:assert/strict");
const { selectGlassHarbour } = require("./browser-path.cjs");

const archive = "https://example.test/archive/";
const expectedRecords = 16_384;

async function checkEditorQuery(editor) {
  const nodes = editor.locator(".ld-sparnatural-node");
  const previous = await nodes.evaluateAll(items => items.map(item => item.dataset.nodeId));
  await editor.locator("[data-node-insert-select]").selectOption("sparql");
  const node = editor.locator(".ld-sparnatural-node" + previous.map(id => `:not([data-node-id="${id}"])`).join(""));
  await node.getByRole("button", { name: "Open visual query builder" }).click();
  const modal = editor.locator("[data-sparnatural-modal]");
  await modal.getByText("Visual query builder ready", { exact: true }).waitFor();
  await selectGlassHarbour(modal.frameLocator("iframe"));
  const preview = modal.locator("[data-sparnatural-query-preview]");
  await preview.filter({ hasText: archive + "p7" }).waitFor();
  assert((await preview.textContent()).includes(archive + "location"), "The saved path must supply its RDF predicate");
  await modal.locator("[data-sparnatural-save]").click();

  const [response] = await Promise.all([
    editor.waitForResponse(reply => {
      const request = reply.request();
      return request.method() === "POST" && new URL(reply.url()).pathname === "/v1/graph"
        && request.postDataJSON().action === "query";
    }),
    node.getByRole("button", { name: "Run query", exact: true }).click(),
  ]);
  assert.equal(response.status(), 200, "The connected graph must answer the node's query");
  const data = await response.body();
  assert(data.length > 1024 * 1024, "The connected result must exceed the desktop preview's byte limit");
  const {head, results} = JSON.parse(data);
  assert.equal(results.bindings.length, expectedRecords);
  const column = head.vars[0];
  const identifiers = new Set(results.bindings.map(row => row[column].value));
  for (let id = 1; id <= expectedRecords; id++)
    assert(identifiers.has(archive + "record-" + id), "Missing fixture record " + id);

  const table = node.locator(".ld-sparql-result");
  const rows = table.locator("tbody tr");
  await rows.first().waitFor();
  const pageSize = Number(await table.locator("select").inputValue());
  const lastPage = Math.ceil(expectedRecords / pageSize);
  const pager = table.getByRole("spinbutton");
  assert.equal(await pager.getAttribute("max"), String(lastPage), "The node must paginate its full result");
  await pager.fill(String(lastPage));
  await pager.press("Tab");
  await rows.last().getByRole("link", { name: results.bindings.at(-1)[column].value, exact: true }).waitFor();
  const lastFixtureRecord = archive + "record-" + expectedRecords;
  await table.getByRole("searchbox").fill(lastFixtureRecord);
  await rows.first().getByRole("link", { name: lastFixtureRecord, exact: true }).waitFor();
  assert.equal(await rows.count(), 1);
  return { path: "Record to Place", selectedValue: "Glass Harbour", bytes: data.length,
    rows: results.bindings.length, lastPage, lastFixtureRecord };
}

module.exports = { checkEditorQuery };
