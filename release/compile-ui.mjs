// Run from the isolated editor tool directory prepared by build_ui.py.
import { readFile, writeFile } from "node:fs/promises";
import { resolve, join, dirname } from "node:path";
import postcss from "postcss";
import { build } from "esbuild";
import config from "./postcss.config.js";

const [desktopStyles, output] = process.argv.slice(2);
const editorStyles = resolve("src/styles.css");
const sheets = [editorStyles, desktopStyles, ...["workspace.css", "home.css", "files.css", "gui-library.css", "overview.css", "broker.css", "import.css", "graph-connection.css", "ontology.css"]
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
