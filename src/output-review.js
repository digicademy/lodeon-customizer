function showGraphOutputReview(result) {
  const byId = id => document.getElementById(id);
  const el = (tag, text = "") => Object.assign(document.createElement(tag), {textContent:text});
  const titles = ["Editable vocabulary","Assistant query guidance","Visual query builder"];
  const files = byId("output-files");
  files.replaceChildren();
  result.files.forEach((file,i) => {
    const d = el("details");
    d.append(el("summary",titles[i] + " · " + file.change),el("code",file.path));
    if (file.existingDiff) d.append(el("h3","Independent changes already in the file"), el("pre",file.existingDiff));
    if (file.diff) d.append(el("h3","Changes from this edit"), el("pre",file.diff));
    if (i===2 && !result.visual) d.append(el("p","This package keeps this visual configuration unregistered."));
    if (file.divergent) { d.open = true; d.append(el("p","The existing file differs from the saved vocabulary. Saving would replace its independent edits.")); }
    files.append(d);
  });
  byId("replacement").hidden = !result.files.some(f=>f.divergent);
  byId("allow-replacement").checked = false;
  byId("output-review").hidden = false;
}
