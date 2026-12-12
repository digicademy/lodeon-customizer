function showStoryDestination(ui, settings, story) {
  const target = Object.hasOwn(settings.destinations, story.id) ? settings.destinations[story.id] : null;
  const repositories = settings.repositories;
  if (!repositories.length) {
    const view = ui.show("needs-repository", "Sync settings");
    view.querySelector("[data-story-title]").textContent = story.title;
    view.querySelector('[data-action="add"]').onclick = () =>
      editStoryRepository(ui, settings, null, (updated) => showStoryDestination(ui, updated, story));
    return;
  }
  const view = ui.show("destination", "Sync settings");
  view.querySelector("[data-story-title]").textContent = story.title;
  const form = view.querySelector("form");
  const control = (name) => form.elements.namedItem("dest-" + name);
  const repo = control("repo"),
    branch = control("branch"),
    folder = control("folder");
  const chats = control("chats"),
    html = control("html"),
    zip = control("zip");
  const selectedRepo = () => repositories.find((item) => item.id === repo.value);
  const remove = form.querySelector('[data-action="remove"]');
  const save = form.querySelector('[type="submit"]');
  repo.replaceChildren(...repositories.map((item) => new Option(item.name, item.id)));
  if (target) repo.value = target.repo;
  const suggested =
    story.title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "") || "story";
  folder.value = target?.folder || "stories/" + suggested;
  chats.checked = Boolean(target?.chats);
  html.checked = Boolean(target?.html);
  zip.checked = Boolean(target?.zip);
  remove.hidden = !target;
  let consent;
  const destination = () => ({
    repo: repo.value,
    branch: branch.value,
    folder: folder.value.trim().replace(/\/+$/, "")
  });
  function fillBranches(preferred) {
    const branches = selectedRepo().branches;
    branch.replaceChildren(...branches.map((value) => new Option(value, value)));
    if (preferred) branch.value = preferred;
    const note = form.querySelector("[data-branch-note]");
    note.hidden = branch.value !== "";
    note.textContent = branches.length
      ? "The saved branch is no longer listed. Choose an available branch."
      : "No branches were listed for this repository. Open Repositories and save its connection after a branch is available.";
    // If the saved branch has disappeared, require an explicit new selection and consent.
    if (!branch.value) chats.checked = false;
    save.disabled = !branch.value;
  }
  function chatHelp() {
    const note = form.querySelector("#dest-chat-help");
    note.textContent = chats.checked
      ? "Pushing shares saved chats with repository readers." +
        (zip.checked ? " Anyone who receives the ZIP can also read them." : "") +
        " Pulling applies the saved chats from Git."
      : "The next push omits chats. Pulling preserves this Editor’s saved chats.";
  }
  function destinationChanged() {
    folder.setCustomValidity("");
    consent = undefined;
    chats.checked = false;
    chatHelp();
  }
  repo.onchange = () => {
    fillBranches();
    destinationChanged();
  };
  branch.onchange = () => {
    form.querySelector("[data-branch-note]").hidden = Boolean(branch.value);
    save.disabled = !branch.value;
    destinationChanged();
  };
  folder.oninput = destinationChanged;
  chats.onchange = () => {
    consent = chats.checked ? destination() : undefined;
    chatHelp();
  };
  chats.setAttribute("aria-describedby", "dest-chat-help");
  zip.onchange = chatHelp;
  form.querySelector('[data-action="cancel"]').onclick = ui.close;
  if (target)
    remove.onclick = () => {
      const currentRepo = repositories.find((item) => item.id === target.repo);
      ui.confirmRemoval(
        "Unlink repository?",
        `Unlink ${currentRepo.name} · ${target.branch} · ${target.folder} from this story? Its files stay in Git.`,
        () => showStoryDestination(ui, settings, story),
        () => ui.save("unlink", { revision: settings.revision, storyId: story.id }),
        () => {
          ui.close();
          ui.notify("Repository unlinked.");
        }
      );
    };
  form.onsubmit = (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const dest = destination();
    const fields = {
      revision: settings.revision,
      storyId: story.id,
      ...dest,
      chats: chats.checked,
      html: html.checked,
      zip: zip.checked
    };
    if (consent && chats.checked) fields.consent = consent;
    ui.run(
      view,
      () => ui.save("save-destination", fields),
      () => {
        ui.close();
        ui.notify("Sync settings saved.");
      }
    );
  };
  fillBranches(target?.branch);
  chatHelp();
}
