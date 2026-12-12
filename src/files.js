(() => {
  const search = document.querySelector("#pf-search");
  if (!search) return;
  const groups = document.querySelectorAll("[data-pf-category]");
  const filters = document.querySelectorAll(".pf-filters [data-category]");
  let category =
    Array.from(filters).find((button) => button.getAttribute("aria-pressed") === "true")?.dataset.category ||
    "";
  const searchParams = new URLSearchParams(location.search);
  const remembered = window.workspaceDrafts.get("file-filters");
  if (remembered && !searchParams.has("q") && !searchParams.has("category")) {
    search.value = remembered.query;
    if (Array.from(filters).some((button) => button.dataset.category === remembered.category))
      category = remembered.category;
  }
  function filter() {
    const term = search.value.trim().toLowerCase();
    let total = 0,
      visible = 0;
    for (const group of groups) {
      let matches = 0;
      for (const row of group.querySelectorAll("[data-pf-find]")) {
        row.hidden =
          Boolean(category && category !== group.dataset.pfCategory) || !row.dataset.pfFind.includes(term);
        total++;
        if (!row.hidden) matches++;
      }
      group.hidden = matches === 0;
      group.querySelector(".pf-total").textContent = matches + (matches === 1 ? " file" : " files");
      visible += matches;
    }
    for (const button of filters)
      button.setAttribute("aria-pressed", String(button.dataset.category === category));
    document.querySelector("#pf-count").textContent =
      (visible === total ? total : visible + " of " + total) + (total === 1 ? " file" : " files");
    document.querySelector("#pf-empty").hidden = visible !== 0;
    const location = new URL(window.location.href);
    for (const [key, value] of [
      ["q", search.value],
      ["category", category]
    ]) {
      if (value) location.searchParams.set(key, value);
      else location.searchParams.delete(key);
    }
    history.replaceState(null, "", location);
    if (search.value || category)
      window.workspaceDrafts.set("file-filters", { query: search.value, category });
    else window.workspaceDrafts.remove("file-filters");
  }
  search.addEventListener("input", filter);
  for (const button of filters)
    button.addEventListener("click", () => {
      category = button.dataset.category;
      filter();
    });
  document.addEventListener("click", (event) => {
    const link = event.target.closest(".pf-list a");
    if (!link) return;
    const target = new URL(link.href);
    const current = new URLSearchParams(location.search);
    for (const key of ["q", "category"]) {
      if (current.has(key)) target.searchParams.set(key, current.get(key));
      else target.searchParams.delete(key);
    }
    link.href = target.href;
  });
  filter();
})();
