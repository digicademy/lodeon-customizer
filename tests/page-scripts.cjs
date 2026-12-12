// A classic script sees only this page's declarations. Separately loaded scripts execute in order.
const fs = require("node:fs");
const { createRequire } = require("node:module");
const path = require("node:path");
const localRequire = createRequire(path.resolve(__dirname, "../build/qa/browser/package.json"));
const { Linter } = localRequire("eslint");
const globals = localRequire("globals");

// A later lexical initialization is unavailable during top-level execution, including a direct IIFE.
function runsImmediately(node) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (!["FunctionExpression", "FunctionDeclaration", "ArrowFunctionExpression"].includes(parent.type))
      continue;
    if (parent.parent.type !== "CallExpression" || parent.parent.callee !== parent) return false;
  }
  return true;
}

const linter = new Linter();
const pages = JSON.parse(fs.readFileSync(0, "utf8"));
const src = path.join(__dirname, "../src");
const authored = fs
  .readdirSync(src)
  .filter((name) => name.endsWith(".js"))
  .map((name) => ({
    name,
    content: fs.readFileSync(path.join(src, name), "utf8").replace(/\r\n/g, "\n")
  }));
function diagnosticLocation(source, line, column) {
  for (const { name, content } of authored) {
    const offset = source.indexOf(content);
    if (offset < 0) continue;
    const before = source.slice(0, offset).split("\n").length - 1;
    if (line > before && line <= before + content.split("\n").length) {
      return `${name}:${line - before}:${column}`;
    }
  }
  return `inline:${line}:${column}`;
}
const checked = new Set();
for (const [page, scripts] of Object.entries(pages)) {
  const source = scripts.join("\n;\n");
  if (checked.has(source)) continue;
  checked.add(source);
  const starts = [0];
  for (const script of scripts) starts.push(starts.at(-1) + script.length + 3);
  const scriptAt = (index) => starts.findLastIndex((start) => start <= index);
  const order = {
    create(context) {
      const published = new Map();
      const uses = [];
      return {
        MemberExpression(node) {
          if (
            node.object.type !== "Identifier" ||
            !["window", "globalThis"].includes(node.object.name) ||
            node.computed
          )
            return;
          const name = node.property.name;
          if (Object.hasOwn(globals.browser, name)) return;
          const owner = node.parent;
          if (owner.type === "AssignmentExpression" && owner.operator === "=" && owner.left === node) {
            published.set(name, node.range[0]);
          } else {
            uses.push(node);
          }
        },
        "Program:exit"() {
          for (const use of uses) {
            const name = use.property.name;
            const definition = published.get(name);
            if (definition === undefined || (use.range[0] < definition && runsImmediately(use))) {
              context.report({ node: use, message: `No prior publication of window.${name} on this page.` });
            }
          }
          for (const variable of context.sourceCode.scopeManager.globalScope.variables) {
            const definition = variable.defs[0];
            if (!definition) continue;
            for (const reference of variable.references) {
              const use = reference.identifier;
              if (!reference.isRead() || use.range[0] >= definition.name.range[0] || !runsImmediately(use))
                continue;
              if (
                definition.type === "FunctionName" &&
                scriptAt(use.range[0]) === scriptAt(definition.name.range[0])
              )
                continue;
              context.report({
                node: use,
                message: `Uses '${variable.name}' before its script initializes it.`
              });
            }
          }
        }
      };
    }
  };
  const messages = linter.verify(source, {
    languageOptions: { ecmaVersion: "latest", sourceType: "script", globals: globals.browser },
    plugins: { page: { rules: { order } } },
    rules: { "no-undef": "error", "no-redeclare": "error", "page/order": "error" }
  });
  for (const diagnostic of messages) {
    console.error(
      `${page} ${diagnosticLocation(source, diagnostic.line, diagnostic.column)} ${diagnostic.message}`
    );
    process.exitCode = 1;
  }
}
