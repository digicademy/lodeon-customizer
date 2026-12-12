const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const path = require("node:path");

async function checkWorkspace(page, local, directory) {
  const button = name => page.getByRole("button", {name, exact: true});
  const nav = name => page.getByRole("navigation", {name: "Package", exact: true}).getByRole("link", {name, exact: true}).click();
  const read = name => fs.readFile(path.join(directory, "package", name), "utf8");
  const source = path.join(directory, "source");
  const manifest = page.locator('[name="packageId"]');
  await page.goto(local);
  const original = await read("lodeon.package.yml");
  await manifest.fill("example/browser-qa");
  await page.locator('[name="version"]').fill("1.2.3");
  await nav("Files");
  await nav("Home");
  assert.equal(await manifest.inputValue(), "example/browser-qa");
  assert.equal(await read("lodeon.package.yml"), original);
  await button("Save package details").click();
  await page.locator('[data-saved-draft="home"]').waitFor({state: "attached"});
  assert.match(await read("lodeon.package.yml"), /example\/browser-qa/);
  await nav("Files");
  const sample = page.locator(".pf-list a").filter({hasText: "sample.rq"});
  const search = page.locator("#pf-search");
  const category = await page.locator(".pf-group").filter({has: sample}).getAttribute("data-pf-category");
  await page.locator(`.pf-filters [data-category="${category}"]`).click();
  await search.fill("missing file");
  await page.locator("#pf-empty").waitFor();
  await search.fill("sample");
  async function editFile() {
    await sample.click();
    await page.getByRole("link", {name: "Edit file", exact: true}).click();
  }
  await editFile();
  const contents = page.locator("#pf-form textarea");
  const updated = "SELECT ?resource WHERE { ?resource ?p ?o } LIMIT 4";
  await contents.fill(updated);
  await nav("Home");
  await nav("Files");
  assert.equal(await search.inputValue(), "sample");
  await editFile();
  assert.equal(await contents.inputValue(), updated);
  await page.locator("a[data-discard-draft]").click();
  await page.getByRole("link", {name: "Edit file", exact: true}).click();
  assert.match(await contents.inputValue(), /^ASK/);
  await contents.fill(updated);
  await button("Save file").first().click();
  await page.locator("[data-saved-draft]").waitFor({state: "attached"});
  assert.equal((await read("sample.rq")).trim(), updated);

  await page.getByRole("link", {name: "Edit file", exact: true}).click();
  await contents.fill("SELECT * WHERE { ?s ?p ?o }");
  const external = "ASK { <urn:changed> ?p ?o }";
  await fs.writeFile(path.join(directory, "package", "sample.rq"), external, "utf8");
  await button("Save file").first().click();
  const conflict = page.locator("#draft-conflict[open]");
  await conflict.waitFor();
  assert.equal(await read("sample.rq"), external);
  await conflict.locator("[data-reload-saved]").click();
  await page.waitForFunction(value => document.querySelector("#pf-text")?.value === value, external);

  async function review(area, input, name) {
    await page.goto(local + "/import/" + area);
    await page.getByLabel("Package path", {exact: true}).fill(input);
    await button("Select definitions").click();
    await page.getByRole("checkbox", {name}).check();
    await button("Review import").click();
    await button("Back").click();
    assert(await page.getByRole("checkbox", {name}).isChecked());
    await button("Review import").click();
  }
  await review("models", source, /Imported worker/);
  await page.getByRole("link", {name: "Cancel", exact: true}).click();
  assert(!(await read("config.yml")).includes("Imported worker"));
  await review("models", source, /Imported worker/);
  await page.getByRole("button", {name: /Import into/}).click();
  await page.waitForURL("**/models?imported");
  await page.getByRole("link", {name: /Imported worker.*Edit model/}).click();
  assert.equal(await page.getByLabel("Provider model name", {exact: true}).inputValue(), "fixture");
  await review("graphs", path.join(directory, "source.zip"), /Imported archive/);
  await page.getByText(/Associated files \(/).click();
  await page.locator(".import-files").getByText("terms.ttl", {exact: true}).waitFor();
  await page.getByRole("button", {name: /Import into/}).click();
  await page.waitForURL("**/graphs?imported");
  assert.equal(await read("terms.ttl"), await fs.readFile(path.join(source, "terms.ttl"), "utf8"));
  await nav("Home");
  async function openFolder(folder) {
    await button("Choose folder…").click();
    await page.getByRole("dialog").getByLabel("Package folder", {exact: true}).fill(path.join(directory, folder));
    await button("Open folder").click();
    await page.locator(".folder-value").filter({hasText: folder}).waitFor();
  }
  await openFolder("second");
  assert.notEqual(await manifest.inputValue(), "example/browser-qa");
  await openFolder("package");
  await button("Reload configuration").click();
  assert.equal(await manifest.inputValue(), "example/browser-qa");
  await page.locator(".home-tile").getByText("1 knowledge graph", {exact: true}).waitFor();
  await page.locator(".home-tile").getByText("1 model", {exact: true}).waitFor();
}
module.exports = {checkWorkspace};
