// Instrument only first-party modules in a temporary copy of the installed desktop.
const fs = require("node:fs");
const path = require("node:path");
const { createHash } = require("node:crypto");
const { createRequire } = require("node:module");

const root = path.resolve(__dirname, "..");
const ui = path.join(root, "build/qa/ui");
const qa = createRequire(path.join(root, "build/qa/browser/package.json"));
const { createInstrumenter } = qa("istanbul-lib-instrument");
const { createCoverageMap } = qa("istanbul-lib-coverage");
const thresholds = { statements: 84, branches: 71, functions: 83, lines: 85 };
const read = (file) => fs.readFileSync(file, "utf8").replace(/\r\n?/g, "\n");

function inventory(installed) {
  const digest = createHash("sha256");
  const baseline = createCoverageMap({});
  const files = fs
    .readdirSync(path.join(root, "src"), { recursive: true })
    .filter((name) => /\.(js|ts)$/.test(name))
    .sort();
  for (const name of files) {
    const relative = "src/" + name.split(path.sep).join("/");
    const source = read(path.join(root, relative));
    const instrumenter = createInstrumenter({
      coverageGlobalScope: "globalThis",
      coverageGlobalScopeFunc: false,
      esModules: name.endsWith(".ts"),
      parserPlugins: ["typescript"]
    });
    const instrumented = instrumenter.instrumentSync(source, relative);
    baseline.addFileCoverage(instrumenter.lastFileCoverage());
    digest.update(relative).update("\0").update(source).update("\0");
    if (!installed) continue;
    if (name.endsWith(".js")) {
      const file = path.join(installed, name);
      if (read(file) !== source) throw Error(`Installed ${relative} differs from its source.`);
      fs.writeFileSync(file, instrumented);
    } else {
      if (name !== "desktop-theme.ts") throw Error(`Missing desktop entry point for ${relative}`);
      const file = path.join(installed, "desktop-theme.js");
      const staged = path.join(ui, relative);
      const esbuild = createRequire(path.join(ui, "package.json"))("esbuild");
      const options = {
        absWorkingDir: ui,
        entryPoints: [relative],
        bundle: true,
        minify: true,
        format: "iife",
        write: false
      };
      if (read(staged) !== source || read(file) !== esbuild.buildSync(options).outputFiles[0].text) {
        throw Error("Installed theme differs from the release entry point. Run QA setup again.");
      }
      // Instrument the TS entry before bundling so locations refer to the author's typescript.
      // Imported Core theme code and upstream icon libraries remain uninstrumented.
      const optionsWithEntry = {
        ...options,
        stdin: { contents: instrumented, loader: "ts", resolveDir: path.dirname(staged), sourcefile: name }
      };
      delete optionsWithEntry.entryPoints;
      fs.writeFileSync(file, esbuild.buildSync(optionsWithEntry).outputFiles[0].contents);
    }
  }
  return { revision: digest.digest("hex"), baseline };
}

async function startCapture(context) {
  const prefix = "customizer-qa-document:";
  const frames = new Map();
  context.on("console", (message) => {
    const text = message.text();
    if (text.startsWith(prefix)) {
      const [id, counters] = JSON.parse(text.slice(prefix.length));
      frames.set(id, counters);
    }
  });
  await context.addInitScript((prefix) => {
    // Absolute counters per document allow repeated flushes without double counting.
    const id = crypto.getRandomValues(new Uint32Array(4)).join("-");
    window.__saveFinalCoverage = () => {
      if (!globalThis.__coverage__) return;
      const counters = Object.fromEntries(
        Object.entries(globalThis.__coverage__).map(([name, { s, f, b }]) => [name, { s, f, b }])
      );
      if (window === window.top) {
        // This survives navigation and closing secondary tabs in the isolated test context.
        localStorage.setItem(prefix + id, JSON.stringify(counters));
      } else {
        // The sandboxed Sparnatural frame cannot access storage.
        console.debug(prefix + JSON.stringify([id, counters]));
      }
    };
    addEventListener("pagehide", window.__saveFinalCoverage);
  }, prefix);
  return async (scenario, dir) => {
    for (const page of context.pages()) {
      for (const frame of page.frames()) await frame.evaluate(() => window.__saveFinalCoverage?.());
    }
    const { origins } = await context.storageState();
    const documents = origins.flatMap(({ localStorage }) =>
      localStorage.filter(({ name }) => name.startsWith(prefix)).map(({ value }) => JSON.parse(value))
    );
    const total = createCoverageMap({});
    const baseline = JSON.parse(fs.readFileSync(process.env.CUSTOMIZER_COVERAGE_BASELINE, "utf8"));
    for (const snapshot of [...documents, ...frames.values()]) {
      for (const [name, counters] of Object.entries(snapshot || {})) {
        if (!baseline.files[name]) throw Error(`Unexpected coverage source: ${name}`);
        total.addFileCoverage({ ...baseline.files[name], ...counters });
      }
    }
    if (!total.files().length) throw Error(`No instrumented desktop scripts for ${scenario}`);
    // These functions run before later navigation or in an opaque widget frame.
    // A collector that only sees the last document must fail on these workflows.
    const expected = {
      connection: ["src/broker-policy.js", "brokerSlotAssignment"],
      workspace: ["src/files.js", "filter"],
      path: ["src/sparnatural-frame.js", "startSparnatural"]
    }[scenario];
    if (expected) {
      const [file, name] = expected;
      const { fnMap, f } = total.fileCoverageFor(file).data;
      if (!Object.entries(fnMap).some(([id, fn]) => fn.name === name && f[id] > 0)) {
        throw Error(`Missing cross-document measurement for ${file}: ${name}`);
      }
    }
    const { revision } = baseline;
    fs.mkdirSync(dir, { recursive: true });
    fs.writeFileSync(
      path.join(dir, `${scenario}.coverage.json`),
      JSON.stringify({ revision, files: total.toJSON() })
    );
    console.log(`Captured ${total.files().length} shipped sources for ${scenario}`);
  };
}

function report(directory, output) {
  const { baseline: map, revision } = inventory();
  const cases = fs
    .readdirSync(directory)
    .filter((name) => name.endsWith(".coverage.json"))
    .sort();
  for (const name of cases) {
    const capture = JSON.parse(fs.readFileSync(path.join(directory, name), "utf8"));
    if (capture.revision !== revision) throw Error(`Stale coverage capture: ${name}`);
    map.merge(capture.files);
  }
  const totals = map.getCoverageSummary().toJSON();
  const perFile = Object.fromEntries(
    map
      .files()
      .sort()
      .map((key) => {
        const file = map.fileCoverageFor(key);
        return [key, { ...file.toSummary().toJSON(), uncoveredLines: file.getUncoveredLines().map(Number) }];
      })
  );
  fs.mkdirSync(path.dirname(output), { recursive: true });
  fs.writeFileSync(output, JSON.stringify({ thresholds, totals, cases, files: perFile }, null, 2) + "\n");
  console.log(`Desktop frontend · ${map.files().length} sources · ${cases.length} workflows · ${output}`);
  for (const [metric, threshold] of Object.entries(thresholds)) {
    const { covered, total, pct } = totals[metric];
    const ok = total > 0 && covered * 100 >= threshold * total;
    console.log(`${ok ? "PASS" : "FAIL"} ${metric}: ${covered}/${total} (${pct}%, target ${threshold}%)`);
    if (!ok) process.exitCode = 1;
  }
}

module.exports = { startCapture };
if (require.main === module) {
  const [command, directory, output] = process.argv.slice(2);
  if (command === "instrument") {
    const { baseline, revision } = inventory(directory);
    fs.writeFileSync(output, JSON.stringify({ revision, files: baseline.toJSON() }));
  } else if (command === "report") report(directory, output);
  else
    throw Error(
      "Expected instrument <copied installation> <revision file> or report <capture directory> <output JSON>"
    );
}
