const assert = require("node:assert/strict");
const { checkPrompts, checkQuestions, checkScenarios } = require("./browser-graph-editorial.cjs");

const { checkPromptInheritance, checkScenarioConflict } = require("./browser-graph-inheritance.cjs");

const ontology = `@prefix ex: <https://example.test/archive/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
ex:Subject a owl:Class; rdfs:label "Subject" .
ex:topic a owl:ObjectProperty; rdfs:label "topic"; rdfs:range ex:Subject .
ex:heading a owl:DatatypeProperty; rdfs:label "heading" .
`;

async function checkGraphConnection(page, local) {
  await page.goto(local + "/graphs/edit/archive");
  const test = page.getByRole("button", { name: "Test connection" });
  const endpoint = page.locator("[name=endpoint]");
  const address = await endpoint.inputValue();
  await endpoint.fill("");
  await test.click();
  await page.locator('#endpoint-status[role=alert]').getByText(/Enter the full HTTP/).waitFor();
  await endpoint.fill(address);
  await page.getByRole("button", { name: "GET", exact: true }).press("Enter");
  await test.click();
  await page.getByText("The endpoint returned a SPARQL result.").waitFor();
  await page.locator("[name=description]").fill("Browse the archive.");
  await page.getByRole("button", { name: "Save connection", exact: true }).last().click();
  await page.waitForURL("**/edit/archive?saved");
  await page.reload();
  assert.equal(await page.locator("[name=description]").inputValue(), "Browse the archive.");
  assert.equal(await page.locator("[data-method=GET]").getAttribute("aria-pressed"), "true");
}

async function checkOntologies(page) {
  await page.locator("[data-kg-view=ontologies]").click();
  const open = page.getByRole("button", { name: "Add another ontology…" });
  await open.click();
  await page.locator("dialog[open] input[type=file]").setInputFiles({
    name: "subjects.ttl", mimeType: "text/turtle", buffer: Buffer.from(ontology),
  });
  const source = page.locator(".ontology-source").filter({ has: page.getByRole("heading", { name: "subjects.ttl" }) });
  await source.getByRole("button", { name: "Subject", exact: true }).click();
  await source.getByRole("link", { name: "Use this class in Query Builder" }).click();
  await page.getByText("Subject", { exact: true }).first().waitFor();
  await page.locator("[data-kg-view=ontologies]").click();
  await source.getByRole("link", { name: "Use this class in Query Builder" }).waitFor();
  await source.getByRole("button", { name: /Properties/ }).click();
  await source.getByRole("searchbox").fill("topic");
  await source.getByRole("button", { name: "topic", exact: true }).press("Enter");
  await source.getByRole("link", { name: "Use this property in Query Builder" }).waitFor();
  await source.locator('[data-move="-1"]').press("Enter");
  assert.equal(await page.locator(".ontology-source h3").first().innerText(), "subjects.ttl");
  const ontologiesURL = page.url();
  await page.locator("#ontology-finish").click();
  await page.waitForURL("**/graphs");
  await page.goto(ontologiesURL);
  await page.getByRole("heading", { name: "subjects.ttl" }).waitFor();
  assert.deepEqual(await page.locator(".ontology-source h3").allTextContents(), ["subjects.ttl", "archive.ttl"]);
}

async function checkSuggestedPaths(page, local) {
  await page.goto(local + "/graphs/query-builder/archive");
  // The earlier ontology handoff created a draft against the previous revision.
  await page.getByRole("button", { name: "Reload saved settings" }).click();
  await page.getByRole("button", { name: "Suggest paths", exact: true }).click();
  await page.locator("#author-input-dialog[open] [data-author-send]:enabled").click();
  const proposals = page.locator("#qb-proposals");
  const choices = proposals.getByRole("checkbox");
  await choices.first().waitFor();
  assert.equal(await choices.count(), 3);
  const add = proposals.getByRole("button", { name: /Add selected/i });
  assert(await add.isDisabled());
  await choices.nth(0).check();
  await choices.nth(1).check();
  await choices.nth(1).uncheck();
  await choices.nth(2).check();
  await add.click();
  const gallery = page.locator("[data-qb-path-list]");
  const edit = (name) => gallery.getByRole("button", { name: "Edit path · " + name, exact: true });
  await edit("Location").click();
  await page.getByRole("button", { name: "Path settings", exact: true }).click();
  const label = page.locator('[data-qbf-key="label"]');
  await label.fill("Archive location");
  await label.press("Tab");
  await page.getByRole("button", { name: "Edit Record", exact: true }).click();
  await page.getByRole("button", { name: "Suggest description and icon with AI" }).click();
  await page.locator("#author-input-dialog[open] [data-author-send]:enabled").click();
  const description = page.locator('[data-qbf-suggestion="description"]');
  await description.check();
  assert.equal(await page.locator('[data-qbf-suggestion="icon"]').isChecked(), false);
  await page.locator('[data-qbf-act="apply"]').click();
  assert.equal(await page.locator('[data-qbf-key="description"]').inputValue(), "A catalogued archive entry.");
  await page.getByRole("button", {name: "Translations", exact: true}).click();
  await page.getByLabel("Language code").fill("de");
  await page.getByRole("button", {name: "Add language", exact: true}).click();
  await page.locator('[data-qbf-lang="de"][data-qbf-map="labels"]').fill("Verzeichniseintrag");
  await page.getByRole("button", { name: "Save Query Builder", exact: true }).click();
  await page.getByText("Saved to this package.", { exact: true }).waitFor();
  assert.match(await proposals.innerText(), /Subject/);
  await page.getByRole("button", { name: "All paths", exact: true }).click();
  await page.reload();
  await edit("Archive location").waitFor();
  assert(await edit("Subject name").isVisible());
  assert.equal(await edit("Subject").count(), 0);
  await edit("Archive location").click();
  await page.getByRole("button", { name: "Edit Record", exact: true }).click();
  assert.equal(await page.locator('[data-qbf-key="description"]').inputValue(), "A catalogued archive entry.");
  await page.getByRole("button", {name: "Translations", exact: true}).click();
  assert.equal(await page.locator('[data-qbf-lang="de"][data-qbf-map="labels"]').inputValue(), "Verzeichniseintrag");
  await page.getByRole("button", { name: "All paths", exact: true }).click();
}

async function checkAuthoring(page, local, fixture) {
  await checkGraphConnection(page, local);
  await checkOntologies(page);
  await checkSuggestedPaths(page, local);
  await checkPrompts(page, local, fixture);
  await checkPromptInheritance(page, local);
  await checkQuestions(page, local);
  await checkScenarios(page, local);
  await checkScenarioConflict(page, local);
  await require("./browser-authoring-recovery.cjs").checkAuthoringRecovery(page, local);
}

module.exports = { checkAuthoring };
