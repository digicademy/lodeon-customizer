const assert = require("node:assert/strict");

const button = (view, name) => view.getByRole("button", { name, exact: true });

async function openAnotherStory(page, dialog) {
  await button(page, "Repositories").click();
  await button(dialog, "Edit Reading room").click();
  await dialog.getByLabel("GitLab token", { exact: true }).fill("different-account");
  await button(dialog, "Save repository").click();
  await dialog.getByRole("alert").filter({hasText: /different token or account/}).waitFor();
  await dialog.getByLabel("GitLab token", { exact: true }).fill("");
  await dialog.getByLabel("Display name", { exact: true }).fill("Archive repository");
  await button(dialog, "Save repository").click();
  await button(dialog, "Edit Archive repository").waitFor();

  await button(dialog, "Open story from Git…").click();
  const folder = dialog.getByLabel("Story folder", { exact: true });
  const include = dialog.getByLabel("Include saved chats from this revision", { exact: true });
  await include.check();
  await folder.fill("stories/library-guide");
  assert.equal(await include.isChecked(), false);
  await button(dialog, "Review story").click();
  await dialog.getByText("Saved chats and tool evidence are excluded from this copy.").waitFor();
  await button(dialog, "Open in Editor").click();
  await dialog.waitFor({ state: "hidden" });
  await page.reload();
  const original = page.getByRole("row").filter({hasText: "Archive notes"});
  await original.getByText("Archive repository", { exact: true }).waitFor();
  await original.getByText("Included", { exact: true }).waitFor();
  await original.getByText(/Last sync [0-9a-f]{8}/).waitFor();
  await page.getByRole("row").filter({hasText: "Library guide"}).getByText("No repository selected").waitFor();
}

async function checkStories(page, local) {
  await page.goto(local + "/stories");
  await page.getByRole("link", { name: /Open Git sync/ }).click();
  await page.getByRole("heading", { name: "Story list" }).waitFor();
  const dialog = page.locator("#sync-dialog");
  const settings = button(page, "Sync settings for Archive notes");
  const review = button(page, "Review sync for Archive notes");
  const consent = dialog.getByLabel("Include saved chats", { exact: true });
  await settings.click();
  await button(dialog, "Add repository").click();
  await dialog
    .getByLabel("Repository URL", { exact: true })
    .fill("https://gitlab.example.test/readers/stories");
  await dialog.getByLabel("Display name", { exact: true }).fill("Reading room");
  await dialog.getByLabel("Credential name", { exact: true }).fill("Reader");
  await dialog.getByLabel("GitLab token", { exact: true }).fill(process.env.QA_GIT_KEY);
  await button(dialog, "Test access").click();
  await dialog.getByText("Read access confirmed. Branches: main.").waitFor();
  await button(dialog, "Save repository").click();
  assert.equal(await consent.isChecked(), false);
  await button(dialog, "Save settings").click();
  await review.click();
  await dialog.getByText("This Git folder already contains this story.", { exact: false }).waitFor();
  assert.equal(await dialog.getByLabel("Skip for now").isChecked(), true);
  await dialog.getByLabel("Use Git version").check();
  await dialog.getByText(/The Editor keeps its saved chats/).waitFor();
  await button(dialog, "Cancel").click();
  await page.reload();
  await page.getByText("First sync", { exact: true }).waitFor();
  await settings.click();
  await consent.check();
  await button(dialog, "Save settings").click();
  await review.click();
  await dialog.getByLabel("Use Git version").check();
  await dialog.getByText(/will be replaced by 1 saved chat from Git/).waitFor();
  await button(dialog, "Confirm sync").click();
  await dialog.waitFor({ state: "hidden" });
  await page.reload();
  await page.getByText(/Last sync [0-9a-f]{8}/).waitFor();
  await page.getByText("Included", { exact: true }).waitFor();
  await review.click();
  await dialog.locator("[data-direction], [data-sync-error]:not([hidden])").first().waitFor();
  assert.equal(await dialog.getByRole("alert").count(), 0, await dialog.innerText());
  assert.equal(await dialog.locator("[data-direction]").innerText(), "Up to date", await dialog.innerText());
  await button(dialog, "Close").click();
  await settings.click();
  await dialog.getByLabel("HTML website", { exact: true }).check();
  await dialog.getByLabel("Downloadable story ZIP", { exact: true }).check();
  await button(dialog, "Save settings").click();
  await review.click();
  await dialog.getByText("site/index.html", { exact: true }).waitFor();
  await dialog.getByText("story.lodeon.zip", { exact: true }).waitFor();
  await button(dialog, "Cancel").click();
  await review.click();
  async function approvePush() {
    await dialog.getByLabel("Commit message", { exact: true }).fill("Publish the reviewed story");
    await dialog.getByLabel("Commit name", { exact: true }).fill("Fixture Reader");
    await dialog.getByLabel("Commit email", { exact: true }).fill("reader@example.test");
    await button(dialog, "Confirm sync").click();
  }
  await approvePush();
  assert.match(await dialog.getByRole("alert").innerText(), /branch changed after this review/i);
  await button(dialog, "Review again").click();
  await dialog.getByText("story.lodeon.zip", { exact: true }).waitFor();
  await approvePush();
  await dialog.waitFor({ state: "hidden" });
  await page.reload();
  await review.click();
  await dialog.getByText("Up to date", { exact: true }).waitFor();
  await button(dialog, "Close").click();
  await settings.click();
  await dialog.getByLabel("HTML website", { exact: true }).uncheck();
  await button(dialog, "Save settings").click();
  await button(page, "Sync all stories").click();
  const include = dialog.getByLabel("Include in sync", { exact: true });
  await include.uncheck();
  assert.equal(await button(dialog, "Confirm sync").isEnabled(), false);
  await include.check();
  await dialog.getByText("site/index.html", { exact: true }).waitFor();
  await dialog.getByText("Commit as Fixture Reader <reader@example.test>").waitFor();
  await dialog.getByLabel("Commit message", { exact: true }).fill("Remove the published website");
  await button(dialog, "Confirm sync").click();
  await dialog.getByText("Sync results", { exact: true }).waitFor();
  await dialog.getByText("Pushed", { exact: true }).waitFor();
  await button(dialog, "Close").click();
  await page.reload();
  await review.click();
  await dialog.getByText("Up to date", { exact: true }).waitFor();
  await button(dialog, "Close").click();
  await openAnotherStory(page, dialog);
}

async function changeCollection(page) {
  const second = await page.context().newPage();
  try {
    await second.goto(page.url());
    await button(page, "Preview sync").click();
    await page.getByRole("dialog").getByText("No changes to apply.").waitFor();
    await button(second, "Edit Zotero connection").click();
    const form = second.getByRole("dialog");
    await form.getByLabel("API key", { exact: true }).fill("expired");
    await button(form, "Test connection").click();
    await form.getByRole("alert").filter({hasText: /Zotero denied access/}).waitFor();
    assert.equal(await button(form, "Use library").isEnabled(), false);
    await button(form, "Cancel").click();
    await button(second, "Edit Zotero connection").click();
    // Reuse the saved session key after rejecting the failed credential.
    await button(form, "Test connection").click();
    await form.getByLabel("Collection", { exact: true }).selectOption({label: "Uncatalogued"});
    await button(form, "Use library").click();
    await second.locator('[data-doc-source="zotero"]').getByText(/Uncatalogued/).waitFor();
    await page.getByRole("link", {name: "Reload connections"}).waitFor();
    assert.equal(await page.getByRole("dialog").count(), 0);
    assert.equal(await button(page, "Preview sync").isEnabled(), false);
    await page.getByRole("link", {name: "Reload connections"}).click();
    await button(page, "Browse library").click();
    await page.getByRole("dialog").getByText("This collection is empty.").waitFor();
    await page.getByRole("dialog").press("Escape");
    await button(page, "Browse documents").click();
    await page.getByRole("dialog").getByText("2 documents", { exact: true }).waitFor();
    await page.getByRole("dialog").press("Escape");
    await button(page, "Edit Zotero connection").click();
    await button(page.getByRole("dialog"), "Disconnect").click();
    await button(page, "Connect Zotero").waitFor();
    assert.equal(await button(page, "Preview sync").isEnabled(), false);
    await page.locator('[data-doc-source="ragflow"]').getByText("Connected").waitFor();
  } finally {
    await second.close();
  }
}

async function checkDocuments(page, local) {
  await page.goto(local + "/graphs/tools/archive");
  await page.getByRole("link", { name: /RAGFlow/i }).click();
  const dialog = page.locator("#doc-review");
  const preview = button(page, "Preview sync");
  for (const [provider, field, value, submit] of [
    ["RAGFlow", "Server URL", "https://rag.example.test", "Use dataset"],
    ["Zotero", "Library ID", "123", "Use library"]
  ]) {
    assert.equal(await preview.isEnabled(), false);
    await button(page, "Connect " + provider).click();
    const form = page.getByRole("dialog");
    await form.getByLabel(field, { exact: true }).fill(value);
    await form.getByLabel("API key", { exact: true }).fill(process.env[`QA_${provider.toUpperCase()}_KEY`]);
    await button(form, "Test connection").click();
    if (provider === "RAGFlow") {
      await form.getByLabel("Dataset", { exact: true }).selectOption({ label: "Reading room" });
    }
    await button(form, submit).click();
    await form.waitFor({ state: "hidden" });
    await page
      .locator('[data-doc-source="' + provider.toLowerCase() + '"]')
      .getByText("Connected")
      .waitFor();
  }
  await button(page, "Browse library").click();
  const browse = page.getByRole("dialog");
  await browse.getByText("Draft catalogue title").waitFor();
  await browse.getByRole("listitem").filter({ hasText: "archived-scan.pdf" })
    .getByText("Parent item in trash", { exact: true }).waitFor();
  await browse.press("Escape");
  await preview.click();
  const checkCard = dialog.getByRole("button", { name: /Check original for .*catalogue title/i });
  await checkCard.click();
  const title = dialog.getByLabel("Use RAGFlow title · Reviewed catalogue title");
  await title.check();
  await dialog.getByText("2 of 2 entries selected.", { exact: true }).waitFor();
  await button(dialog, "Cancel").click();
  await preview.click();
  await checkCard.click();
  await title.check();
  await dialog.getByText("2 of 2 entries selected.", { exact: true }).waitFor();
  await button(dialog, "Apply selected changes").click();
  await button(dialog, "Retry").waitFor();
  assert.match(await dialog.getByRole("alert").innerText(), /did not acknowledge/);
  await button(dialog, "Close").click();
  await page.reload();
  await button(page, "Resume sync").click();
  await button(dialog, "Retry").click();
  await dialog.getByRole("heading", { name: "Sync complete" }).waitFor();
  await dialog.getByText("2 of 2 entries completed.", { exact: true }).waitFor();
  await button(dialog, "Done").click();
  await preview.click();
  await dialog.getByText("No changes to apply.", { exact: true }).waitFor();
  await button(dialog, "Done").click();
  await button(page, "Browse library").click();
  await browse.getByText("Reviewed catalogue title").waitFor();
  assert.equal(await browse.getByText("Draft catalogue title").count(), 0);
  await browse.press("Escape");
  await changeCollection(page);
}

module.exports = { checkStories, checkDocuments };
