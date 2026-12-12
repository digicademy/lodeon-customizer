const assert = require("node:assert/strict");

const fs = require("node:fs/promises");
const path = require("node:path");

async function editExpertSettings(page) {
  const button = (name) => page.getByRole("button", { name, exact: true });
  const advanced = page.locator("#advanced");
  await advanced.getByText("Namespace prefixes", { exact: true }).click();
  await button("Add prefix").click();
  await advanced.getByLabel("Prefix", { exact: true }).last().fill("arc");
  await advanced.getByLabel("Namespace IRI", { exact: true }).last().fill("https://example.test/archive/");
  await advanced.getByText("Search datasources", { exact: true }).click();
  await button("Add datasource").click();
  await advanced.getByLabel("Datasource ID").fill("places");
  await advanced
    .getByLabel("SPARQL search query")
    .fill("SELECT ?uri ?label WHERE { ?uri <https://example.test/archive/preferredName> ?label }");
  await advanced.getByLabel("Fields in the visual query builder").selectOption("all");
  await page.getByRole("button", { name: "Record", exact: true }).first().click();
  const detail = page.locator("#class-detail");
  await detail.getByText("Class settings", { exact: true }).click();
  await detail.getByLabel("Icon name").fill("fa-book");
  await detail.getByLabel("Display order").first().fill("2");
  await detail.getByLabel(/^Visible/).selectOption("true");
  await detail.getByText("Translated names", { exact: true }).first().click();
  await detail.getByRole("button", { name: "Add language", exact: true }).first().click();
  const translation = detail.locator("details[open] details[open]").first();
  await translation.getByLabel("Language", { exact: true }).fill("de");
  await translation.getByLabel("Name", { exact: true }).fill("Datensatz");
  await detail.getByRole("button", { name: "Recorded at", exact: true }).click();
  const field = detail.getByText("Field settings", { exact: true });
  await field.click();
  const controls = detail
    .locator("details[open]")
    .filter({ has: page.getByText("Field settings", { exact: true }) })
    .last();
  await controls.getByLabel("Search datasource").selectOption("places");
  await controls.getByLabel("Minimum count").fill("1");
  await controls.getByLabel("Allow optional matches").selectOption("true");
  await controls.getByLabel("Allow negation").selectOption("false");
  await button("Remove datasource").click();
  await page.getByText("Choose another datasource for the fields using this one first.").waitFor();
}

async function editGuidedConnection(page, guided) {
  const button = (name) => page.getByRole("button", { name, exact: true });
  const graph = page.locator("#route-board");
  const terms = page.locator("#vocab-items");
  await page.goto(guided + "#edit/new");
  await button("Apply to draft").click();
  await page.getByText("Choose a starting term and at least one relationship.").waitFor();
  await terms.locator("button").filter({ hasText: "Record" }).first().click();
  await terms.getByRole("button", { name: /Recorded at/ }).click();
  await terms
    .getByRole("button", { name: /Place/ })
    .dragTo(graph.getByRole("button", { name: /Destination term/ }));
  await graph.locator(".kg-edge button").first().click();
  await button("Add alternative").click();
  await page.locator("#manual-term summary").click();
  await page.locator("#term-label").fill("Holds record");
  await page.locator("#term-iri").fill("https://example.test/archive/holdsRecord");
  await button("Use this term").click();
  await graph.locator(".kg-edge button").nth(1).click();
  await button("Reverse direction").click();
  await graph.getByRole("button", { name: /Next relationship/ }).click();
  await terms.getByRole("button", { name: /Recorded at/ }).click();
  await graph.locator(".kg-edge button").last().click();
  await button("Move earlier").click();
  await graph.locator(".kg-edge button").first().click();
  await button("Remove step").click();
  await page.getByLabel("Path name").fill("Documented place");
  await button("Apply to draft").click();
  await page.locator("#review-description").filter({ hasText: "Documented place" }).waitFor();
  await page.locator("#output-files details").first().locator("summary").click();
  await page.locator("#output-files").getByText("Changes from this edit", { exact: true }).first().waitFor();
  await button("Save to local package").click();
  await page.getByText("Saved to your local package.", { exact: true }).waitFor();
}

async function verifyGeneratedOutput(page, local, guided) {
  const directory = path.join(process.env.QA_GRAPH_PACKAGE, "profiles/archive/generated");
  const filename = path.join(directory, "assistant-schema.json");
  const original = JSON.parse(await fs.readFile(filename, "utf8"));
  await fs.writeFile(
    filename,
    JSON.stringify({ ...original, description: "Independent editorial note" }),
    "utf8"
  );
  await page.goto(guided + "#model");
  await page.reload();
  await page.locator("#model-guidance").fill("Return the public identifier for each place.");
  await page.locator("#test-wording").fill("Compare the places.");
  await page.locator("#model-input summary").click();
  await page.locator("#model-records").fill("<urn:doc> <urn:location> <urn:place> .");
  await page.locator("#model-reference").fill("SELECT ?place WHERE { ?record <urn:location> ?place }");
  await page.locator("#run-model").click();
  await page.locator("#author-input-dialog[open] [data-author-send]:enabled").click();
  await page.locator("#guided-result").getByText("1 of 1 expected rows", { exact: true }).waitFor();
  await page.locator("#baseline-result").getByText("Missing rows", { exact: true }).click();
  await page.locator("#baseline-result").getByText("place = <urn:place>", { exact: true }).waitFor();
  await page.locator("#stage-guidance").click();
  await page
    .locator("#output-files")
    .getByText("Saving would replace independent edits to this file.")
    .waitFor();
  await page.getByRole("button", { name: "Save to local package", exact: true }).click();
  await page.getByText("Confirm replacement of the independently edited output to save.").waitFor();
  assert.equal(JSON.parse(await fs.readFile(filename, "utf8")).description, "Independent editorial note");
  await page.locator("#allow-replacement").check();
  await page.getByRole("button", { name: "Save to local package", exact: true }).click();
  await page.getByText("Saved to your local package.", { exact: true }).waitFor();
  await page.goto(local + "/graphs/details/archive");
  const profile = JSON.parse(await page.locator("#designer").getAttribute("data-state")).profile;
  assert.equal(profile.classes.find((c) => c.label === "Record").labels.de, "Datensatz");
  assert.equal(profile.properties.find((p) => p.label === "Recorded at").datasource, "places");
  assert.deepEqual(profile.properties.find((p) => p.label === "Documented place").path, {
    alternative: [
      "https://example.test/archive/location",
      { inverse: "https://example.test/archive/holdsRecord" }
    ]
  });
  assert(profile.assistant.guidance.includes("Return the public identifier for each place."));
  assert(
    !JSON.stringify(JSON.parse(await fs.readFile(filename, "utf8"))).includes("Independent editorial note")
  );
  await page.goto(guided + "#start");
  await page.locator("#working-question").fill("Find records for a place.");
  await page.locator("#suggest-path").click();
  await page.locator("#author-input-dialog[open] [data-author-send]:enabled").click();
  await page.locator("#suggested-diagram").getByText("Record", { exact: true }).waitFor();
  await page.locator("#inspect-suggestion").click();
  await page.locator("#preview-content").filter({ hasText: "holdsRecord" }).waitFor();
  await page.keyboard.press("Escape");
  await page.locator("#edit-suggestion").click();
  await page.locator("#review-route").click();
  await page.locator("#save-draft").click();
  await page.getByText("Saved to your local package.", { exact: true }).waitFor();
  await page.goto(local + "/graphs/details/archive");
  const saved = JSON.parse(await page.locator("#designer").getAttribute("data-state")).profile;
  assert(saved.assistant.guidance.includes("Follow the declared location of the record."));
}

async function reviseExpertPath(page, local) {
  const button = (name) => page.getByRole("button", { name, exact: true });
  const classes = page.locator("#class-list");
  const detail = page.locator("#class-detail");
  const save = async () => {
    await button("Save profile").click();
    await page.getByText("Saved profile.yml, assistant-schema.json and sparnatural.ttl.").waitFor();
    await page.reload();
    return JSON.parse(await page.locator("#designer").getAttribute("data-state")).profile;
  };
  await page.goto(local + "/graphs/details/archive");
  const old = JSON.parse(await page.locator("#designer").getAttribute("data-state")).profile;
  const recordId = old.classes.find((c) => c.label === "Record").id;
  await classes.getByRole("button", { name: "Place", exact: true }).click();
  await button("Remove class").click();
  await page.getByText("Remove or reassign the fields that use this class first.").waitFor();
  await detail.getByText("Class settings", { exact: true }).click();
  const id = detail.getByLabel("Stable ID", { exact: true });
  await id.fill(recordId);
  await id.press("Tab");
  assert(await id.evaluate((n) => !n.validity.valid));
  await id.fill("archive-place");
  await id.press("Tab");
  await button("Move Place down").click();
  await classes.getByRole("button", { name: "Record", exact: true }).click();
  await button("Add field").click();
  await detail.getByLabel("Field name").fill("Place label");
  const mode = detail
    .locator("select")
    .filter({ has: page.getByRole("option", { name: "Sequence", exact: true }) });
  await mode.first().selectOption("sequence");
  const predicates = detail.getByLabel("Predicate IRI or prefix:name");
  await predicates.nth(0).fill("arc:preferredName");
  await predicates.nth(1).fill("arc:location");
  await button("Move up").last().click();
  await button("Add path step").click();
  await button("Remove step").last().click();
  await mode.nth(1).selectOption("inverse");
  const stored = await save();
  assert.equal(stored.properties.find((p) => p.label === "Recorded at").target, "archive-place");
  assert.deepEqual(stored.properties.find((p) => p.label === "Place label").path, {
    sequence: [{ inverse: "arc:location" }, "arc:preferredName"]
  });
  await classes.getByRole("button", { name: "Record", exact: true }).click();
  await detail.getByRole("button", { name: "Place label", exact: true }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await button("Remove field").click();
  await button("Add class").click();
  await detail.getByLabel("Class name").fill("Unused class");
  page.once("dialog", (dialog) => dialog.accept());
  await button("Remove class").click();
  const after = await save();
  assert(!after.classes.some((c) => c.label === "Unused class"));
  assert(!after.properties.some((p) => p.label === "Place label"));
}

// These separately served views read and write the same source as the main graph workbenches.
async function checkGraphSources(page, local) {
  const button = (name) => page.getByRole("button", { name, exact: true });
  const terms = page.locator("#term-list");
  await page.goto(local + "/graphs/details/archive");
  await button("Read ontologies").click();
  for (const name of ["Place", "Record"]) await terms.getByRole("button", { name, exact: true }).click();
  await page.getByLabel("Term type").selectOption("properties");
  await terms.getByRole("button", { name: "Recorded at", exact: true }).click();
  await page
    .getByRole("combobox")
    .filter({ has: page.getByRole("option", { name: "Linked resource", exact: true }) })
    .selectOption("iri");
  await page.getByLabel("Target class").selectOption({ label: "Place" });
  await page.getByLabel("Search widget").selectOption("autocomplete");
  await page.getByText("Profile settings", { exact: true }).click();
  await page.getByLabel("Profile title").fill("Archive links");
  await page.getByLabel("Assistant guidance · one instruction per line").fill("Use recorded locations.");
  await editExpertSettings(page);
  await page.getByText("Try a SPARQL query", { exact: true }).click();
  await page
    .getByLabel("Read-only query")
    .fill("SELECT ?place WHERE {VALUES ?place { <https://example.test/archive/p7> }}");
  await button("Run query").click();
  await page.getByRole("cell", { name: "https://example.test/archive/p7", exact: true }).waitFor();
  await button("Save profile").click();
  await page.getByText("Saved profile.yml, assistant-schema.json and sparnatural.ttl.").waitFor();
  await page.goto(local + "/graphs/query-builder/archive");
  await button("Edit path · Recorded at").click();
  await page.locator("[data-draw-board]").getByText("Place", { exact: true }).waitFor();

  const guided = local + "/graphs/design/archive";
  await editGuidedConnection(page, guided);
  await verifyGeneratedOutput(page, local, guided);
  await reviseExpertPath(page, local);
  await page.goto(guided);
  await page.locator("#browse-search").fill("Place");
  await page.locator("#browse-list tr").filter({ hasText: "Place" }).first().waitFor();
  await page.getByRole("link", { name: "Start with a question", exact: true }).click();
  await page.getByLabel("Your question").fill("Where was this record created?");
  await button("Choose a connection").click();
  const savedPath = page.locator("#path-list a").filter({ hasText: "Recorded at" });
  await savedPath.click();
  await button("View RDF terms").click();
  await page.locator("#preview-content").filter({ hasText: "location" }).waitFor();
  await page.keyboard.press("Escape");
  await page.goto(guided + "#question");
  const question = "Which places have records?";
  await page.getByLabel("What should the Assistant answer?").fill(question);
  await page.getByLabel("What should a good answer establish?").fill("Identify the recorded place.");
  await page.getByLabel("Use as a suggested question").check();
  await button("View Markdown").click();
  await page.locator("#preview-content").filter({ hasText: question }).waitFor();
  await page.keyboard.press("Escape");
  await button("Save question to draft").click();
  await page.locator("#question-review").filter({ hasText: question }).waitFor();
  await button("Save to local package").click();
  await page.getByText("Saved to your local package.", { exact: true }).waitFor();
  await page.goto(local + "/graphs/questions/archive");
  await page.getByText(question, { exact: true }).first().waitFor();
  await page.goto(local + "/graphs/resources/archive?kind=prompts&new=1");
  const resource = page.locator("#resource-area");
  await resource.getByLabel("Name", { exact: true }).fill("Place notes");
  await resource.getByLabel("What should the Assistant do?").fill("Cite the place identifier.");
  await resource.locator("[data-placement]").click();
  await resource.locator("[name=step]").selectOption("chat");
  await resource.getByLabel("Message role").selectOption("user");
  await button("Preview model text").click();
  assert.equal(await page.locator("#preview-content").textContent(), "Cite the place identifier.");
  await page.keyboard.press("Escape");
  await button("Add prompt to draft").click();
  await page.locator("#resource-review").filter({ hasText: "Place notes" }).waitFor();
  await button("Save to local package").click();
  await page.getByText("Saved to your local package.", { exact: true }).waitFor();
  await page.goto(local + "/graphs/prompts/archive");
  await page.locator('[data-act="pwork-flow"][data-val="chat"]').click();
  await page.getByText("Place notes", { exact: true }).first().waitFor();
}
module.exports = { checkGraphSources };
