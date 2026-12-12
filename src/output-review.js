function showGraphOutputReview(result) {
  const el = (tag, text = "") => Object.assign(document.createElement(tag), { textContent: text });
  const container = document.getElementById("output-files");
  const folder = result.files[0].path.split("/").slice(0, -1).join("/") + "/";
  container.replaceChildren(el("p", "Profile folder  /  " + folder));
  const effects = [
    "Editable source for the approved terms, connections and guidance.",
    "Makes the approved classes, paths and guidance available to the Assistant.",
    result.visual
      ? "Defines the fields and connections in the visual query builder."
      : "The generated visual definition stays unregistered in this package."
  ];

  function row(title, description, badge, details) {
    const wrapper = el(details ? "details" : "div");
    wrapper.className = "kg-output-row";
    const line = el(details ? "summary" : "div");
    line.className = "kg-output-line";
    const symbol = document.querySelector("#kg-file-symbol > span");
    if (symbol) line.append(symbol.cloneNode(true));
    const body = el("span");
    body.append(el("strong", title), el("span", description));
    const status = el("small", badge);
    status.className = "kg-tag";
    status.dataset.change = badge;
    line.append(body, status);
    wrapper.append(line);
    container.append(wrapper);
    return wrapper;
  }
  result.files.forEach((file, i) => {
    const badge =
      file.change === "Keep"
        ? "No change"
        : file.change === "Create"
          ? "New"
          : i === 0
            ? "Changed"
            : "Regenerated";
    const name = file.path.startsWith(folder) ? file.path.slice(folder.length) : file.path;
    const d = row(name, effects[i], badge, file.diff || file.divergent);
    if (file.existingDiff)
      d.append(el("h3", "Independent changes already in the file"), el("pre", file.existingDiff));
    if (file.diff) d.append(el("h3", "Changes from this edit"), el("pre", file.diff));
    if (file.divergent) {
      d.open = true;
      d.append(el("p", "Saving would replace independent edits to this file."));
    }
  });
  row(
    "config.yml · package root",
    result.visual
      ? "Registers the Assistant schema and visual query configuration."
      : "Registers the Assistant schema for this graph.",
    result.registrationChanged ? "Changed" : "Linked",
    false
  );
  document.getElementById("replacement").hidden = !result.files.some((f) => f.divergent);
  document.getElementById("allow-replacement").checked = false;
  document.getElementById("output-review").hidden = false;
}
