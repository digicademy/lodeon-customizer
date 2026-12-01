// Shared by the visual query builder and the competency question editor.
function renderQueryResults(results, result) {
  results.replaceChildren();
  if (typeof result.rdf === "string") {
    const source = document.createElement("pre");
    source.textContent = result.rdf;
    results.append(source);
    return result.rdf.trim() ? "RDF result (Turtle)" : "Empty RDF result";
  }
  if (typeof result.boolean === "boolean") {
    const output = document.createElement("output");
    output.textContent = result.boolean ? "True" : "False";
    results.replaceChildren(output);
    return "ASK result";
  }
  const columns = result.variables ?? result.head.vars;
  const rows = result.rows ?? result.results.bindings;
  if (!rows.length) return "0 results";
  const table = document.createElement("table");
  table.setAttribute("aria-label", "Query results");
  const head = table.createTHead().insertRow();
  for (const name of columns) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = name;
    head.append(th);
  }
  const body = table.createTBody();
  for (const binding of rows) {
    const row = body.insertRow();
    for (const name of columns) {
      const cell = row.insertCell(), term = binding[name];
      cell.textContent = term == null ? "—" : (term.type === "bnode" ? "_:" : "") + term.value;
      if (term?.["xml:lang"]) cell.lang = term["xml:lang"];
      if (term?.datatype || term?.["xml:lang"]) cell.title = term.datatype || "@" + term["xml:lang"];
    }
  }
  results.replaceChildren(table);
  return rows.length + (rows.length === 1 ? " result" : " results");
}
