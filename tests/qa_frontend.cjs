// The same lock supplies the tools for local checks and CI, independently of Core QA.
const { createRequire } = require("node:module");
const { spawnSync } = require("node:child_process");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const qa = createRequire(path.join(root, "build/qa/browser/package.json"));
const { ESLint } = qa("eslint");
const recommended = qa("@eslint/js").configs.recommended.rules;

async function lint() {
  const eslint = new ESLint({
    cwd: root,
    overrideConfigFile: true,
    overrideConfig: [
      {
        files: ["src/**/*.js", "src/**/*.ts"],
        languageOptions: { sourceType: "script", globals: qa("globals").browser },
        rules: {
          ...recommended,
          // Scripts share top-level declarations. The page composition check resolves their uses.
          "no-undef": "off",
          "no-unused-vars": ["error", { vars: "local", args: "after-used", caughtErrors: "none" }],
          "no-duplicate-imports": "error",
          "no-self-compare": "error",
          "no-unreachable-loop": "error",
          complexity: ["error", 70]
        }
      },
      {
        files: ["src/**/*.ts"],
        languageOptions: { parser: qa("@typescript-eslint/parser"), sourceType: "module" },
        // TypeScript checks unused declarations, including type-only names.
        rules: { "no-unused-vars": "off" }
      }
    ]
  });
  const results = await eslint.lintFiles(["src/**/*.js", "src/**/*.ts"]);
  const report = (await eslint.loadFormatter("stylish")).format(results);
  if (report) process.stderr.write(report);
  if (results.some((file) => file.errorCount || file.warningCount)) throw Error("ESLint failed.");
  console.log(`ESLint passed for ${results.length} production scripts.`);
}

function run(script, ...args) {
  const { status, error } = spawnSync(process.execPath, [qa.resolve(script), ...args], {
    cwd: root,
    stdio: "inherit"
  });
  if (error) throw error;
  if (status !== 0) throw Error(`${script} failed.`);
}

async function main() {
  await lint();
  run("prettier/bin/prettier.cjs", "--check", "src/**/*.{js,ts,html,css}");
  run("typescript/bin/tsc", "--project", "tests/tsconfig.json");
  console.log("Strict frontend type checks passed.");
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
