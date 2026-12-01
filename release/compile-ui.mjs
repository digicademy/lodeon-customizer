// Run from the isolated editor tool directory prepared by build_ui.py.
import { copyFile, mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve, join, dirname } from "node:path";
import postcss from "postcss";
import { build } from "esbuild";
import config from "./postcss.config.js";

const [desktopStyles, output] = process.argv.slice(2);
const editorStyles = resolve("src/styles.css");
const sheets = [editorStyles, desktopStyles, ...["workspace.css", "home.css", "files.css", "gui-library.css", "overview.css", "broker.css", "import.css", "graph-connection.css", "ontology.css", "graph-authoring.css", "query-builder.css", "qb-gallery.css", "qb-fields.css", "qb-drawing.css", "qb-preview.css", "prompt-workbench.css", "questions-workbench.css", "scenario-workbench.css", "graph-settings.css", "search-workbench.css", "explorer.css"]
  .map(name => join(dirname(desktopStyles), name))];
const css = (await Promise.all(sheets.map(file => readFile(file, "utf8")))).join("\n");
process.env.NODE_ENV = "production";
const plugins = await Promise.all(Object.entries(config.plugins).map(async ([name, options]) =>
  (await import(name)).default(options)
));
const compiled = await postcss(plugins).process(css, { from: editorStyles });
await writeFile(join(output, "desktop.css"), compiled.css);
await build({ entryPoints: ["src/desktop-theme.ts"], bundle: true, minify: true,
  format: "iife", outfile: join(output, "desktop-theme.js") });

await build({ entryPoints: ["src/nodes/graph-explorer/viewer.ts"], bundle: true, minify: true,
  format: "iife", globalName: "LodeonExplorer", outfile: join(output, "graph-explorer-viewer.js") });

// Ship the same standalone widget and icon sets as the pinned Core Editor.
const widget = join(output, "sparnatural");
await mkdir(widget, { recursive: true });
for (const file of ["sparnatural.js", "sparnatural.css", "sparnatural.js.LICENSE.txt"]) {
  await copyFile(join("node_modules/sparnatural/dist/browser", file), join(widget, file));
}
await copyFile("node_modules/sparnatural/LICENSE.md", join(widget, "LICENSE.md"));
const rules = [];
const names = new Set();
for (const [style, prefix] of [["solid", "fas"], ["regular", "far"]]) {
  const pkg = "@fortawesome/free-" + style + "-svg-icons";
  const { [prefix]: definitions } = await import(pkg);
  const seen = new Set();
  for (const definition of Object.values(definitions)) {
    const { iconName, icon: [width, height, aliases, , paths] } = definition;
    if (seen.has(iconName)) continue;
    seen.add(iconName);
    const labels = [iconName, ...aliases.filter(alias => typeof alias === "string")];
    if (style === "solid") names.add(iconName);
    const selectors = labels.map(name => `i:is(.fa-${style},.${prefix}${style === "solid" ? ",.fa" : ""}).fa-${name}::before`);
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + width + " " + height + '">' +
        [].concat(paths).map(d => '<path d="' + d + '"/>').join("") + "</svg>";
    rules.push(selectors.join(",") + '{content:"";display:inline-block;vertical-align:-.125em;width:1em;height:1em;background:currentColor;mask:url("data:image/svg+xml;base64,' +
        Buffer.from(svg).toString("base64") + '") center/contain no-repeat}');
  }
  await copyFile(join("node_modules", pkg, "LICENSE.txt"), join(widget, "fontawesome-" + style + ".LICENSE.txt"));
}
await writeFile(join(widget, "icons.css"), rules.join("\n"));
await writeFile(join(widget, "icon-names.json"), JSON.stringify([...names].sort()));
