const assert = require("node:assert/strict");

// Component contracts which also apply to imported profiles. The browser uses the
// installed Path designer; the test controls when the authoring provider replies.
async function checkDesigner(page, local) {
  await page.goto(local + "/graphs/query-builder/archive");
  const source = {
    schemaVersion: 1, title: "Catalog", prefixes: {ex: "https://example.test/"},
    classes: [
      {id: "A", label: "Archive", iri: "ex:Archive", role: "start"},
      {id: "B", label: "Collection", iri: "ex:Collection", role: "target"},
    ],
    properties: [
      {id: "members", label: "Members", source: ["A", "B"], target: "B", kind: "iri",
        path: [{inverse: "ex:belongsTo"}, {alternative: ["ex:item", {raw: "<https://example.test/part>"}]}],
        widget: "autocomplete", datasource: "names"},
    ],
    datasources: [{id: "names", type: "sparql", queryString: "SELECT ?uri ?label WHERE { ?uri ex:name ?label }"}],
  };
  await page.evaluate(initial => {
    const host = document.createElement("main");
    document.body.replaceChildren(host);
    const test = window.designerCase = {messages: [], changes: [], questions: [], requests: []};
    test.mount = (profile, readonly = false) => {
      const area = document.createElement("div");
      host.replaceChildren(area);
      test.designer = createPathDesigner(area, {
        profile, ontology: {}, readonly,
        report: message => test.messages.push(message),
        onChange: profile => test.changes.push(profile),
        onQuestion: wording => test.questions.push(wording),
        onSuggest: (kind, entry) => {
          test.requests.push({kind, id: entry.id});
          return new Promise(resolve => { test.reply = resolve; });
        },
        confirmDiscard: async () => true, confirmDelete: async () => true,
      });
    };
    test.mount(initial);
  }, source);
  const api = key => page.evaluate(key => window.designerCase.designer[key](), key);
  const button = name => page.getByRole("button", {name, exact: true});
  const field = key => page.locator('[data-qbf-key="' + key + '"]');
  const message = () => page.evaluate(() => window.designerCase.messages.at(-1));
  async function setId(id) {
    await field("id").fill(id);
    await field("id").press("Tab");
  }
  async function reply(values) {
    await page.evaluate(values => window.designerCase.reply({model: "Test author", values}), values);
  }
  // An inherited compound expression must survive UI-only edits and lookup renames.
  await button("Edit path · Members").click();
  await button("Incoming connection · Collection").click();
  await button("Edit lookup").click();
  await button("Remove lookup query").click();
  assert.match(await message(), /Used by Members/);
  await setId("memberNames");
  await button("Back").click();
  assert.equal(await field("datasource").inputValue(), "memberNames");
  await button("Close").click();
  await button("Edit Collection").click();
  await button("Suggest description and icon with AI").click();
  await reply({description: "Proposed description", icon: "fa-solid fa-book"});
  await page.locator("[data-qbf-suggestion=description]").check();
  await button("Apply selected").click();
  await button("Dismiss").click();
  const afterAI = (await api("getProfile")).classes[1];
  assert.equal(afterAI.description, "Proposed description");
  assert.equal(afterAI.icon, undefined);
  // A proposal received after the author changed the text must not replace the edit.
  await button("Suggest description and icon with AI").click();
  await field("description").fill("Author's wording");
  await reply({description: "Late result"});
  assert.equal(await page.locator(".qbf-proposal").count(), 0);
  await button("Use as").click();
  await setId("A");
  assert.match(await message(), /unique ID/);
  await setId("Holding");
  await button("Delete class from package").click();
  assert.match(await message(), /Used by Members/);
  await button("Close").click();
  await button("Path settings").click();
  await button("Create a competency question from this path").click();
  assert.deepEqual(await page.evaluate(() => window.designerCase.questions), ["Which Archive or Collection records have Members?"]);
  const updated = await api("getProfile");
  assert.deepEqual(updated.properties[0], {...source.properties[0], source: ["A", "Holding"], target: "Holding", datasource: "memberNames"});
  assert.equal(updated.classes[1].description, "Author's wording");
  assert.equal(updated.datasources[0].id, "memberNames");

  await button("All paths").click();
  await button("Designer settings").click();
  await button("Prefixes").click();
  await page.locator('[data-qbf-act=prefix-remove][data-qbf-val=ex]').click();
  assert.match(await message(), /prefix is used/);
  await button("Add prefix").click();
  const prefix = part => page.locator('[data-qbf-prefix=ns][data-qbf-part=' + part + ']');
  await prefix("uri").fill("https://data.example/");
  await prefix("name").fill("newdata");
  await prefix("name").press("Tab");
  assert.equal((await api("getProfile")).prefixes.newdata, "https://data.example/");
  await page.locator('[data-qbf-act=prefix-remove][data-qbf-val=newdata]').click();
  await button("Lookup queries").click();
  await button("New lookup").click();
  await button("Remove lookup query").click();
  await button("Keep").click();
  assert.equal((await api("getProfile")).datasources.length, 2);
  await button("Remove lookup query").click();
  await button("Remove").click();
  assert.deepEqual(await api("getProfile"), updated);

  // Returning to a preview after navigation may resume the draft, but must never
  // turn a discarded suggestion into a package change.
  const proposal = {
    from: {iri: "https://example.test/Archive", label: "Archive"},
    to: {iri: "https://example.test/Collection", label: "Collection"},
    label: "Catalogued in", path: ["ex:index", "ex:catalog"],
  };
  const propose = () => page.evaluate(p => window.designerCase.designer.openSuggestion(p, "Test author"), proposal);
  await propose();
  assert.match(await api("issue"), /Use path or Discard/);
  const draft = await api("snapshot");
  await page.evaluate(({source, draft}) => {
    window.designerCase.mount(source);
    window.designerCase.designer.restore(draft);
  }, {source: updated, draft});
  await button("Discard").click();
  assert.deepEqual(await api("getProfile"), updated);
  await propose();
  const edge = page.locator("[data-edge='0']");
  await edge.locator('[title="ex:catalog"]').click();
  await button("Move earlier").click();
  await edge.locator('[title="ex:catalog"]').click();
  await button("Reverse direction").click();
  await edge.locator('[title="ex:index"]').click();
  await button("Suggest steps").click();
  await reply({steps: ["ex:holding", "ex:part"]});
  await button("Insert").click();
  await button("Use path").click();
  await api("acceptSaved");
  const kept = (await api("getProfile")).properties.at(-1);
  assert.deepEqual(kept.path, [{inverse: "ex:catalog"}, ["ex:holding", "ex:part"]]);
  assert.equal(kept.target, "Holding");
  assert.equal(kept.source, "A");
  // Dropping an existing class between relationships affects the on-screen
  // waypoint, while the saved path continues to express the same RDF traversal.
  await page.locator('[data-draw=place][data-id=A]').dragTo(edge.locator('[data-slot=":1"]'));
  assert.equal(await page.locator("[data-draw-node]").count(), 3);
  assert.deepEqual((await api("getProfile")).properties.at(-1).path,
    [{inverse: "ex:catalog"}, "ex:holding", "ex:part"]);
  await api("acceptSaved");
  await button("All paths").click();
  await button("Edit path · Catalogued in").click();
  assert.equal(await page.locator("[data-draw-node]").count(), 3);

  // Reject cycles and unused classes, and keep endpoint edits connected to the
  // correct property after a package ID is changed.
  const board = page.locator("[data-draw-board]");
  const port = (side, id) => board.locator('[data-side="' + side + '"][data-id="' + id + '"]');
  await port("out", 1).click();
  await port("in", 0).click();
  assert.match(await message(), /cannot loop/);
  await board.getByRole("button", {name: "Edit Archive", exact: true}).first().press("Escape");
  await button("Path settings").click();
  await button("Offered from").click();
  await page.locator('[data-qbf-source="A"]').evaluate(el => el.click());
  assert.match(await message(), /at least one source/);
  await page.locator('[data-qbf-source="*"]').check();
  assert.equal((await api("getProfile")).properties.at(-1).source, "*");
  await page.locator('[data-qbf-source="*"]').uncheck();
  await page.locator('[data-qbf-source="Holding"]').check();
  await setId("catalogRoute");
  assert.deepEqual((await api("getProfile")).properties.at(-1).source, ["A", "Holding"]);
  await button("Close").click();
  await button("All paths").click();
  await button("New path").click();
  await button("Add class").click();
  const form = page.locator("[data-draw-class]");
  await form.locator("[name=name]").fill("Folder");
  await form.locator("[name=iri]").fill("invalid");
  await form.getByRole("button", {name: "Add class"}).click();
  assert.match(await message(), /valid IRI/);
  await form.locator("[name=iri]").fill("ex:Archive");
  await form.getByRole("button", {name: "Add class"}).click();
  assert.match(await message(), /already exists/);
  await form.locator("[name=iri]").fill("ex:Folder");
  const inProgress = await api("snapshot");
  await page.evaluate(({source, draft}) => {
    window.designerCase.mount(source);
    window.designerCase.designer.restore(draft);
  }, {source: updated, draft: inProgress});
  assert.equal(await form.locator("[name=iri]").inputValue(), "ex:Folder");
  await form.getByRole("button", {name: "Add class"}).click();
  assert.match(await api("issue"), /Connect the remaining nodes/);
  await button("Edit Folder").click();
  await button("Delete class from package").click();
  await button("Remove").click();
  assert.equal(await api("issue"), null);
  assert(!(await api("getProfile")).classes.some(c => c.iri === "ex:Folder"));
  await page.evaluate(() => window.designerCase.designer.seed({type: "properties", iri: "ex:tag"}));
  await page.getByRole("searchbox", {name: "Find a class"}).fill("Archive");
  await page.locator('[data-draw=place][data-id=A]').click();
  await page.locator('[data-draw=place][data-id="xsd:date"]').click();
  await port("out", 0).click();
  await port("in", 1).click();
  const datePath = (await api("getProfile")).properties.at(-1);
  assert.equal(datePath.path, "ex:tag");
  assert.equal(datePath.datatype, "http://www.w3.org/2001/XMLSchema#date");
  await board.locator("[data-draw-node='1'] button").first().press("Delete");
  assert.match(await api("issue"), /Connect the remaining nodes/);
  await button("All paths").click();
  assert(!(await api("getProfile")).properties.some(p => p.path === "ex:tag"));
  assert((await api("getProfile")).properties.some(p => p.id === "catalogRoute"));

  // The same public view in read-only mode must permit inspection without mutation.
  await page.evaluate(profile => window.designerCase.mount(profile, true), updated);
  await button("Edit path · Members").click();
  await button("Path settings").click();
  assert.equal(await field("label").getAttribute("readonly"), "");
  assert.equal(await page.getByRole("button", {name: "Delete path · Members"}).count(), 0);
  assert.deepEqual(await api("getProfile"), updated);
}
module.exports = {checkDesigner};
