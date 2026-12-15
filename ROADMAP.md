# LODEON Customizer Roadmap

**LODEON Customizer is a desktop app for editing LODEON packages.** The folder chosen on the start page is the one open package and the sole destination for package edits across the app. Its manifest, `config.yml` and full file tree form one workspace. A package may contain models, brokers, knowledge graphs, any combination of these, or further package resources. A LODEON instance connection is optional for local authoring.

**Completed work package.** All seven steps of [Story Git sync](#story-git-sync) are complete. Final acceptance was recorded on 5 December 2026.

## Independent Customizer quality assurance

**Steps 1–6 are accepted. The Step 7 CI gates are implemented. Native release acceptance is open.** Each step ends with a review of its evidence, a proposed commit message and the next step. The starting revisions for the analysis were Customizer `c4b0f2c` and Core `3ee45f30`.

The Customizer repository owns its test runner, tool versions, rules, fixtures, browser tests, CI jobs, reports and release decision. A developer must be able to reproduce its checks from a fresh Customizer checkout. The build already consumes the model runtime, resolver, resources and frontend inputs from a specific Core revision. The QA runner should accept these same inputs from an explicitly selected local checkout or a staged download with a recorded revision. The standard checks use temporary packages and local service fixtures. They require neither a running LODEON deployment nor personal credentials.

The Customizer also owns a separate compatibility check against a real Editor and API. Its report names both revisions. Core keeps its own tests of the public interface and can be tested, accepted and released with the Customizer absent. A defect found on the Core side belongs in Core's own review.

The [local runner](README.md#run-the-customizer-checks) has three entry points. `all` runs offline-capable code, unit, integration, coverage and browser checks after setup. `editor` builds an isolated reference Editor and API from the selected Core revision and tests them with the installed desktop. `audit` checks the resolved dependencies against advisory sources. Local development supplies the Core inputs with `setup --core PATH`. The release workflow requires all three checks.

### Review steps

1. **Establish the baseline and one local entry point.** Inventory the shipped Python, browser scripts, templates, styles and release helpers. Map each user-facing area to the versioned tests, historical walkthroughs and remaining gaps. Reuse `tests/`, the installed-package tests, public build inputs and archive smoke test. Introduce a documented runner, provisionally `python tests/run.py all`, with focused commands and pinned QA dependencies. Record lint, type, architecture and coverage results before choosing any exceptions. **Accept when** a developer can reproduce the baseline in a clean environment with the README alone, outside the Core directory tree. A missing input or failed check produces a named failure and a nonzero exit.

2. **Make the reported user failures repeatable first.** Repair the existing Playwright script's navigation after saving a model. Run the shipped UI with isolated storage, a local HTTP provider and a small RDF dataset. Cover entering and using a key on the first save, reopening the model without displaying the key, saving a fixed broker without a router, and rejecting an incomplete routed broker. Draw, save and reopen a path, find a name through a label subproperty in the actual Sparnatural widget and select it. Verify the limited desktop preview. Reproduce the suspected loss of the unsaved-changes warning on a failed connection save and correct it if confirmed. **Accept when** the tests use the visible controls and fail for the corresponding old behavior. Keep the fixtures for the real Editor check in step 6.

3. **Enforce source quality and architecture.** Run Ruff lint and format checks, ESLint on all shipped first-party scripts and Prettier on the maintained frontend sources. Check the actual per-page script combinations for missing dependencies. Introduce strict Python and frontend type checks in reviewable groups, starting with grants, model and broker policies, graph requests and sync operations. Existing JavaScript can use checked JSDoc. Review the shared `FormError` dependency, the responsibilities of the main HTTP handler and duplicated UI controls. Record allowed dependency directions, enforce zero internal import cycles and detect increasing complexity in reviewed hotspots. **Accept when** the checks cover the owned production sources, and a broken type contract, invalid script dependency or forbidden import fails the relevant check. Keep any justified external typing exceptions narrow and documented.

4. **Cover the remaining features and measure regression protection.** Exercise package selection, reload, Files, folder and ZIP imports, instance model overrides and reset, KG connections, ontologies, AI suggestion selection, Prompts, Questions, Scenarios, Search and Graph Explorer. For each area prove a saved change can be reopened or observed by its consumer. For Story Git and RAGFlow/Zotero, exercise preview, cancellation, confirmation, conflict, interrupted transfer and retry with isolated destinations. Verify chat opt-in, readback and absence of redundant file transfers. Reuse existing domain tests for the detailed cases and use browser tests for outcomes that depend on the UI. Compare changed views with the accepted mockup, including keyboard interaction where relevant. **Accept when** every supported area has a repeatable check at its appropriate level and each critical workflow has an observable outcome.

   Measure all first-party application Python and JavaScript/TypeScript, including files untouched by a test. Attribute browser coverage to the authored sources. Record exclusions for generated assets and third-party code. The proposed final reference is Core's current standard of 75% aggregate Python coverage with branch measurement, and frontend floors of 84% statements, 71% branches, 83% functions and 85% lines. At the step 1 review, agree the final floors and focused minimums for sensitive modules against the measured baseline. Temporary transition floors only increase. Closure requires the agreed final floors as well as the workflow checks.

5. **Verify credentials, dependencies and package contents.** Check loopback access, origin and grant scope, revocation and late replies. Verify with synthetic secrets that the public catalog, package exports, logs and QA reports disclose only the intended data. Audit the Python and frontend dependencies used by the desktop build, record their resolved versions and report advisories separately from package consistency checks. Verify the installed wheel and extracted app contain the required code and assets. Exercise the public protocol examples against the same interface used by the app and check the package manifest and config with the staged resolver. **Accept when** the dependency audit and artifact checks have explicit pass/fail results, unauthorized operations are rejected and the audit identifies the tested dependency set.

6. **Verify the two components together.** From the Customizer runner, start or target an isolated Editor/API of a named revision. Use the actual browser UI and local provider and endpoint fixtures. Save a model, broker or graph in the Customizer, observe the live catalog change in the connected Editor, run the fixed broker through an Assistant turn and inspect the correlated trace. Run the saved path from step 2 in a SPARQL node and verify the full result above 1 MiB, including its last record. Exercise disconnect, access withdrawal and reconnect. **Accept when** the report records both revisions and the visible results. A simulated Editor exchange or successful model probe alone leaves this step open.

7. **Make the checks binding and accept the native release.** Enable checks as they become available. Provide pre-merge feedback in the authoritative GitLab repository. Before publication, require the Customizer checks, dependency audit and real Editor check for the exact release inputs. Resolve Core `main` once for a public build and reuse that revision for the compatibility check and the five existing native jobs. Run the shared browser suite once for the candidate. Each native job keeps its installed-package tests and extracted-archive checks. Retain the automatic `latest` handoff, checksums and existing manual review of signed release candidates for version tags. Publish QA reports as CI artifacts with revisions, tool versions, results and any outstanding findings. **Accept when** a failing mandatory check blocks publication, a passing candidate completes all five native checks, and the maintainer can reproduce the evidence for the published revision. Record the clean source state before and after final acceptance. The human makes the release decision.

### Step 1 · Independent baseline, 12 December 2026

The [local QA instructions](README.md#run-the-customizer-checks) and [feature inventory](tests/README.md) belong to this package. All package-owned tests live under `tests/`, including the browser check and the native archive smoke test invoked by the release build. The runner exercises the installed wheel and the same compiled desktop assets as a native build. It records observations before applying the planned quality gates.

The baseline used the Step 1 working changes on Customizer `793305b8` and Core `3ee45f30`. A separate Linux ARM64 container started from a clean Customizer source snapshot plus those changes. Its only Core files were the public release inputs, mounted read-only outside the Customizer directory. Setup downloaded the prerequisites. A subsequent run with external networking disabled passed all 178 installed-package tests from 31 modules. Native macOS ARM64 passed the same 178 tests against the selected Core checkout. No instance, credentials or native release artifact was needed for either run.

The missing-Core check, an unmatched test pattern and an intentional failing test in the isolated copy each produced a named error and exit status 1. The three new Python QA modules passed their own focused Ruff, format and strict mypy checks.

| Measurement | Result |
| --- | --- |
| Python coverage with branch measurement, all 91 shipped Python modules | 80.52% Linux, 80.50% macOS. On Linux the tests exercised 9,829 of 11,711 statements and 3,600 of 4,966 branches. |
| Examples hidden by that aggregate | On Linux `explorer_views.py` had no executed statements, `profile_page.py` reached 9.9% and `graph_request.py` reached 61.5%. |
| Python source quality | Two Ruff lint findings and 87 files with formatting differences. Strict mypy reported 2,967 diagnostics, including 2,004 calls to untyped functions. Eleven of 762 function and method signatures were fully annotated. |
| Python architecture | 399 distinct static import relationships between the 91 application modules. No import cycle was detected. |
| Frontend | All 46 authored JavaScript files passed Node syntax checks. The inventory also found one TypeScript entry, seven HTML templates and 22 CSS files. Frontend runtime coverage and repeatable browser evidence for the three reported user failures are still outstanding. |

**For the step review.** Keep the proposed final Python and frontend coverage floors from step 4. Python already exceeds the aggregate target. Give graph requests, grants and credential handling explicit module-level checks when setting the step 4 floors. Add the user-visible regressions in step 2 before increasing coverage targets. The proposed step 5 policy is to block publication on an unresolved high or critical dependency advisory or an incomplete audit. Any exception needs a maintainer decision for the specific finding and a date for review. This baseline introduces no suppression or waiver.

### Step 2 · Repeatable desktop browser regressions, 12 December 2026

The [package runner](README.md#run-the-customizer-checks) now includes three Chromium workflows in `all`. Each starts the installed desktop with an isolated package and a free loopback port. A local provider checks the submitted API key, and a local RDF endpoint evaluates the actual SPARQL.

| Workflow | Verified user outcome |
| --- | --- |
| Connection | The existing browser test opens the saved model from the list and edits it. A rejected KG connection save retains the native warning on leaving the page. Dismissing it preserves the input. The corrected endpoint saves and survives reload. |
| Models and brokers | A key entered at creation is hidden on reopen and reaches the local provider exactly once. A fixed broker saves without a router or routing objective. Its seven task assignments survive reopening and selection. Attempting to save a routed task without a router gives a visible error and preserves the saved policy. |
| Query Builder | The user drags two classes onto the canvas, connects them, saves and reopens the path. Sparnatural's autocomplete finds a place whose name is stored only through a subproperty of `rdfs:label`. The user selects it and runs the generated query. The preview displays 100 rows from 105 matching records. |

The connection regression exposed a desktop defect on the Step 1 revision. Submitting the form cleared its leave warning before the asynchronous save returned HTTP 400. The desktop now releases that warning after the save succeeds or the user explicitly discards the draft. Separate runs against the affected implementations from `aa61d75` reproduced the missing key field, the rejected fixed-broker save and the missing autocomplete result. With the old path compiler the browser could still draw and reopen the path, then failed when it looked for the place by name.

**Verification.** On macOS ARM64, `tests/run.py all` passed 178 installed-package tests and all three browser workflows in Chromium 160.0.8195.19, with 80.50% Python coverage. The run used Step 2 working changes on Customizer `ddc06e6` and Core `3ee45f30`. A controlled browser peer exercised the public model protocol. The real Editor Assistant turn and complete SPARQL node result remain scheduled for Step 6.

### Step 3 · Enforced source quality, 12 December 2026

The package's `static` and `all` commands now fail on lint, formatting,
typing or architecture violations. Ruff covers 94 application modules and
four release helpers. ESLint covers 49 shipped scripts. Prettier checks 78
authored scripts, stylesheets and HTML templates. The first strict typing
groups comprise seven Python modules and six frontend sources. Their scope
and dependency directions are recorded in the [test inventory](tests/README.md#source-checks).

The HTTP handler now dispatches local desktop requests separately from the
connected Editor protocol. Domain modules share a small validation exception.
Graph execution and the desktop Graph Explorer share settings and traversal
without importing a screen. Personal model and broker editors share the
controls for saving and removing a definition.

| Acceptance check | Evidence |
| --- | --- |
| Python architecture | 408 internal import edges and zero cycles. Ten reviewed functions have individual complexity limits. An acyclic import from document originals into a view failed, as did a deliberately introduced cycle and one additional branch in the HTTP dispatcher. |
| Types | Substituting text for a SPARQL ASK boolean failed mypy. Returning a number as a broker member ID failed TypeScript. |
| Page composition | Thirty rendered pages, including instance views and the Sparnatural frame, account for all 48 classic scripts. Removing the shared draft helper from the graph connection page or loading the settings helper after Explorer startup failed the page check. The desktop shell preserves its hashed inline script when formatted. |
| Installed app | On macOS ARM64, 178 installed-package tests and all three existing Chromium workflows passed. Python coverage with branch measurement was 80.64%. Verification used the Step 3 working tree on Customizer `aa3c865` and Core `3ee45f30`. |

### Step 4 · Feature regressions and coverage, 12 December 2026

The [test inventory](tests/README.md#features-and-reproducible-evidence) lists the twelve browser cases and the observable result of each. They run against the installed desktop package with isolated model, RDF, Editor, Git and document-provider fixtures. The Path designer also has a browser component case for imported compound paths, reference renames and delayed model suggestions.

- Package and KG authoring checks save and reopen the resulting files. The generated Assistant schema and Sparnatural Turtle are checked separately. Two-tab tests verify draft recovery and stale-write rejection. The approved prompt mockup supplies the day/night comparison.
- A connected Editor peer reads the changed and reset model settings. Tests use saved brokers, resolve a name in Sparnatural, run a reference query, try a Gherkin scenario and inspect the node updated by the Graph Explorer.
- The Story Git check caught a confirmation defect. A single-story review could reject the entered commit identity before a push. The desktop now takes the enabled identity from that review. The browser checks the reviewed contents, conflict, retry, chat opt-in and repository readback.
- The document sync checks verify the two independent connections and recovery from an interrupted upload. The fixture records actual writes, so a second upload or parse for the same document fails the check.

The package runner counts every shipped Python module and every authored frontend script. The pinned QA tools instrument a temporary copy of the desktop and attribute the theme to its TypeScript source before bundling. The coverage reports include code first reached in another tab or inside the sandboxed query builder. The [coverage gates](tests/README.md#coverage-gates) describe the denominators and thresholds.

**Local verification.** A fresh `python3 tests/run.py all` on macOS ARM64 passed the static checks, all 180 installed-package tests and all 12 Chromium 160.0.8195.19 cases. This run used the Step 4 working tree on Customizer `30aa8001` with Core inputs `3ee45f30`.

| Coverage measure | Observed | Required |
| --- | ---: | ---: |
| Python aggregate, 94 modules, including branches | 80.83% | 75% |
| Graph requests / grants / credential handling | 95.33% / 90.13% / 83.53% | 85% / 90% / 83% |
| Frontend statements, 49 sources | 8,098 / 9,595 (84.39%) | 84% |
| Frontend branches | 5,284 / 7,276 (72.62%) | 71% |
| Frontend functions | 1,446 / 1,649 (87.68%) | 83% |
| Frontend lines | 7,312 / 8,282 (88.28%) | 85% |

Step 5 covers credential boundaries, dependency advisories and the contents of the distributable package. The real Editor/API integration and native release checks remain scheduled for Steps 6 and 7.

### Step 5 · Credentials, dependency audit and distributable contents, 13 December 2026

The [package runner](README.md#run-the-customizer-checks) now has an offline installed-wheel check and a separate online dependency audit. The native build checks its installed wheels and then its own extracted archive. Both checks use the selected Core inputs. This review used the Customizer working tree based on `951a3adc` and Core `3ee45f30`.

| Check | Local evidence on macOS ARM64 |
| --- | --- |
| Access and credentials | The HTTP service accepted the documented story-list exchange and denied model and graph access to its story-only grant. It discarded a late provider reply after cancellation. Synthetic provider keys were checked across the Editor, package imports, Git transfer, story ZIPs, subprocess output and QA reports. |
| Standard suite | All static checks, 186 installed-package tests and twelve Chromium workflows passed. Python coverage including branches was 80.85%. Frontend coverage was 84.39% statements, 72.62% branches, 87.68% functions and 88.28% lines. The Explorer test now hovers the visible node circle after it settles. |
| Native app | PyInstaller produced a development archive. Its extracted app started twice with isolated data, contacted the fixture dataset and completed an authenticated model call. The inventory found 94 Customizer and seven runtime modules, 78 package resources and 43 bundled Core resources. The staged resolver accepted the public package defaults. |
| Dependency consistency | Both `pip check` and `npm ls` passed. The audit recorded 75 distinct third-party Python and 663 npm package versions for the desktop runtime and build on this platform. |
| Advisory gate | **Failed.** OSV returned one high, 13 moderate and 27 low advisory IDs. The high finding affects the installed `filelock 3.32.7`. The advisory lists a fix in `4.2.1`. The bundled `litellm 1.104.0` requires `filelock>=3.16.1,<4.0`. Updating the shared runtime needs separate dependency review. [OSV advisory](https://osv.dev/vulnerability/GHSA-v4x8-3wr5-3wq8) |

The advisory remains open for release. Step 6 covers the connected Editor/API. Step 7 covers CI publication and the five native release targets.

### Step 6 · Connected Editor and API, 13 December 2026

The [connected Editor check](README.md#test-with-the-connected-editor) passed on macOS ARM64 with Chromium 160.0.8195.19, the Customizer working tree based on `67a17385` and Core `3ee45f30`. It ran the installed desktop, production Editor and API with two synthetic accounts and local model and SPARQL endpoints. The report in `build/qa/reports/editor.json` records both revisions and the observed results.

| Workflow | Verified result |
| --- | --- |
| Live catalog | The user saved a keyed model, a fixed broker and a graph path in the desktop. The already-connected Editor could use all three on its original connection. |
| Assistant | The fixed broker answered a unique request through its personal worker. The visible answer matched the API result and the traced Answer call for the same turn. |
| SPARQL node | Sparnatural found “Glass Harbour” using the saved path. The query returned all 16,384 expected IDs in 1,348,823 bytes. The browser opened page 1,639 and found `record-16384` in the node's table. |
| Access | Explicit disconnect removed the choices. Reconnect restored them. After logout an authenticated reader outside the permitted group had no Customizer access. Signing in again as the original author restored the remembered connection. |

The standard `all` run also passed the source and artifact checks, 186 installed-package tests, twelve desktop browser workflows and all coverage gates. Step 7 is the remaining CI and native release acceptance step. The dependency advisory from Step 5 remains open.

### Step 7 · CI and native release acceptance, 13 December 2026

GitLab runs the standard suite on merge requests. GitHub runs the shared suite, the connected Editor and the audit once for each release candidate, using one commit of Core `main`. Each of the five native jobs audits its own installed dependencies and verifies its extracted archive. GitLab checks the passing reports and the SHA-256 of each tested archive before publishing. Signed tags also require the existing maintainer review. [Maintainer instructions](README.md#publish-latest)

**Local verification.** The working tree started from clean Customizer `209c5573` and Core `3ee45f30`. The standard suite passed 186 installed-package tests, twelve browser workflows and every coverage gate. The connected Editor and API check also passed. The archive test started and restarted an existing macOS ARM64 development download and recorded its independently verified digest. Local checks of the GitLab import commands accepted matching sample reports and archives for a rolling build and a tag. They rejected a failed audit, a missing report, an incorrect revision or target, and an archive whose contents had changed.

**Dependency correction, 13 December 2026.** The original shared and native audits blocked `filelock 3.32.7`. The reviewed Core runtime supplies `filelock 4.5.3` and `litellm 1.113.4`. The Customizer build and QA environments now install and audit `pip 26.3.1`. Its QA lockfile also incorporates the patched frontend test dependencies. On macOS ARM64, both the shared dependency audit and the native build audit returned zero OSV matches.

The extracted-app test caught a separate packaging error after the runtime update. LiteLLM's Rust extension loads Python host callbacks at runtime, including the callback for its offline model cost table. PyInstaller now includes that callback package. The resulting local `--latest` archive passed startup, restart, dataset discovery and the authenticated provider call from the extracted app. Its SHA-256 was `fd07f34459123a376f2126bcdb5f416589a4cc9b9b128bc6510eb98d550a4423`.

The local Linux ARM64 build also passed its native dependency audit and all 186 installed-package tests. The extracted app passed startup, restart, dataset discovery and the authenticated provider call. The archive's verified SHA-256 was `718ab7b9de389bca15b9eb735cad4b4467b6f502687541c6015a198f758d23be`.

All 186 installed-package tests, twelve desktop browser workflows and coverage gates passed. The connected Editor and API passed with the Customizer working tree based on `0d4cbf77`. Its Core source snapshot was identified by the local candidate digest `769e5f6d6a26daaaa9786a362ab4bcd4e5dc4dab8bbbe04f473591210a70f581`, derived from Core commit `3ee45f30` and the candidate patch.

**Open for acceptance.** Once the verified changes are committed and available on Core and Customizer `main`, record the hosted QA run, all five native results and the GitLab publication for those exact commits.

## RAGFlow and Zotero document sync

**All six steps are complete. The public release was accepted on 6 December 2026.** Open **Knowledge Graphs → selected graph → External Tools**
to see one tile per supported integration. Select **RAGFlow** to open the
connections and sync area for this graph. The graph determines
where the controls appear. Each provider determines what the user's own
credentials allow. There is no additional LODEON group or sync permission.
The desktop connects directly to the chosen RAGFlow REST server and Zotero
library. Each source can be configured, read or disconnected independently.
Once both selected sources have been read, the user can preview changes.
The desktop applies the user's confirmed selection and retains progress locally.

The public HTTPS pilot verified access to a remote dataset and its document
catalogue. A private MCP address configured on a hosted instance is independent
of the REST address reachable from the desktop. Choosing a dataset for the
desktop leaves the Assistant's installed tool assignments unchanged.

| Step | Deliverable | How to accept it |
| --- | --- | --- |
| **2.1 Agree the screens** | English mockup in the existing Customizer style. From External Tools, open the **RAGFlow** tile. Configure independent RAGFlow and Zotero connections, browse either source, then use **Preview sync** and **Apply selected changes**. | Try either connection first and browse it while the other is absent. With both readable, open a preview. An empty collection counts as a successful read. A failed connection identifies the affected source. |
| **2.2 Recognize the graph's tool assignments** | For a local graph, use the open package's assignments. For an instance graph, extend the existing authorized graph list in `/v1/update` with the assigned server and tool IDs. Core handles those IDs generically. The Customizer recognizes the RAGFlow assignment. | Use an installed graph without importing its package. Two tools from a different provider must not activate these controls. Removing the assignment on refresh removes the entry. Only session-authorized instance graphs appear. The exchange carries no endpoints, fixed arguments, dataset names or credentials. |
| **2.3 Connect and browse each source** | In the desktop app, select a RAGFlow REST server and dataset to browse documents and indexing status. Independently select a personal or group Zotero library, optionally a collection, to browse items and attachments. Use the existing Git-sync pattern for separate credentials: session memory by default, optional native credential storage. Save source choices privately for the selected graph. | RAGFlow alone, Zotero alone and both together work. Public Zotero metadata can be read without a key. Revoking or disconnecting one source leaves the other usable. Source choices and keys stay outside public package files and the hosted instance. |
| **2.4 Preview a sync** | Show the selected dataset and library or collection together. The desktop reads both REST APIs and compares the selected records with their last confirmed local state. Link records using verified identities and flag ambiguous matches. Show each proposed change, its direction and any field or file conflict. Let the user select rows, skip changes or resolve conflicts. | Use two isolated sources to review changes in both directions. Preview leaves both sources untouched. Changing either target requires a new preview. If an original cannot be read, identify that failure without presenting a partial comparison as complete. |
| **2.5 Apply the reviewed changes** | The desktop writes confirmed changes directly through the destination's REST API. Keep per-record progress locally and recheck the remote state before retrying an interrupted operation. Confirm selected changes, require explicit approval for deletions or file replacements, and show progress and the outcome. The provider enforces the privileges needed by each operation. | Apply a selected row, verify it on the target and repeat without duplication. Check a denied write, a stale review and an interrupted transfer. Preserve completed work and identify what still needs attention. |
| **2.6 Accept and document the desktop release** | Document setup, separate browsing, credential storage, preview, confirmation and recovery in the User Guide. Verify the feature in the native Customizer builds using the existing release checks. | A packaged app works without a local RAGFlow installation or source checkout. Verify a remote read and a two-way roundtrip using disposable collections. The production pilot remains read-only. |

**Step 2.1 review.** From the Customizer checkout, run
`python3 design/document-sync/build_preview.py` and open
`build/document-sync/index.html`. The English preview opens at External Tools
in the existing sample package. Open **RAGFlow**, connect either source, select **Test connection**
and **Use dataset** or **Use library**, then browse its records. With both
connected, **Preview sync** shows additions in both directions and a title
conflict. Try cancelling, applying a selection and previewing again. The
fixtures include an empty dataset, an empty collection, an expired key and
public Zotero metadata. All records, access checks and changes are simulated
in the tab and reset on reload.

**Step 2.2 delivery.** The desktop offers one RAGFlow tile for an assigned
`ragflow/retrieve`, `ragflow/result_set` or `ragflow/list_documents` tool.
Independent package graphs use their saved assignments. Instance graphs use
the current authorized list, including when their package has never been
imported. An overlay can narrow the tools shared by its source instance.
When the Editor refreshes a removed assignment, both the tile and access
through its direct link disappear. An HTTP test covered this change on the
same grant, an instance graph opened without import and two graphs with the
same ID. Connection setup and catalogue browsing belong to Step 2.3.

**Step 2.3 verification.** The macOS Apple Silicon build used isolated Core
and Customizer sources. All 129 Customizer tests passed, including HTTP
checks for pagination, attachment metadata, empty sources, denied access
and redirects. The extracted app passed launch, restart and provider invocation.
It read 376 bibliographic entries from a public Zotero group without a key
and displayed a document's indexing status from a RAGFlow test server.
Both connections could be disconnected independently. The public group had
no attachments; the HTTP tests verified attachment handling with fixture data.
A read-only check with the build's installed REST client reached the
NFDI4Culture RAGFlow pilot and returned its one accessible dataset and 92
indexed documents. Keys and records are excluded from public package files.

**Step 2.4 delivery.** **Preview sync** compares catalogues and original files
through the two providers' REST APIs. It reads any previously confirmed pairs
and values for the same graph, dataset and Zotero selection. It shows additions
in either direction, individual field and file differences, and the reason a
match is uncertain or outside the selected collection. Changes to a shared
Zotero parent field require a consistent choice across its attachments.
An inaccessible original stops the comparison and identifies the affected file.
Closing the preview before applying discards its choices.

The desktop browser workflow used two isolated HTTP sources. It covered
selection in both directions, a title conflict, a denied file read, recovery,
and invalidation of the open review after disconnecting a source in another tab.
Every provider request in that workflow was a GET.

**Step 2.5 delivery.** The desktop applies the selected review rows directly to the
providers. Each file replacement and removal has its own confirmation. The review
shows the current change, completed work and any provider error. Private progress
allows an interrupted review to resume against its original targets. Each verified
change records the agreed values for subsequent comparisons.

Isolated REST fixtures covered both providers, including refused writes, stale
records, interrupted uploads and recovery of a previously submitted change.
A Chromium run used the desktop routes and two writable test sources. After a
refused Zotero title update, reloading and retrying applied that update once.
The reverse transfer uploaded and indexed one Zotero original in RAGFlow.
Reading back the title, file bytes and index status confirmed both changes,
and a fresh preview returned no differences. Step 2.6 records the two-way
test against the live providers.

**Step 2.6 local acceptance, 6 December 2026.** The macOS Apple Silicon
development build used Customizer `5e1b23ce` and Core `b4084872`.
All 155 Customizer tests passed. The extracted app passed first launch,
restart and a provider call in an isolated user directory. The shared archive
smoke check now also opens the document workspace and lists a dataset from its
loopback test provider. That check passed against the same macOS archive.

The packaged app read 92 indexed documents from the remote RAGFlow pilot.
The write test used a separate local RAGFlow dataset and a temporary collection
in the authorized FINDI Zotero group. One synthetic document reached Zotero
with the expected title, filename and original bytes. A second original
travelled from Zotero to RAGFlow. Its SHA-256 matched and its text was indexed.
The next preview returned zero differences. The test records, temporary Zotero
collection and local dataset were removed and their absence verified.

**Step 2.6 public acceptance, 6 December 2026.** All five native runners passed
the extracted-app check for Windows x64, macOS Intel and Apple Silicon, and
Linux x64 and ARM64. Each archive downloaded anonymously from the release page
matched the SHA-256 published by GitLab job `2552531`. Archive integrity,
executable architecture and the bundled document-sync interface were verified
for all five. Each identifies version `0.2.0`, channel `latest`, build
`47580930841` (attempt 1), Customizer `a009f226` and Core `b4084872`.
[Native build](https://github.com/digicademy/lodeon-customizer/actions/runs/47580930841) · [GitLab publication](https://gitlab.rlp.net/adwmainz/digicademy/lodeon/lodeon-customizer/-/pipelines/868392) · [Build-specific checksums](https://gitlab.rlp.net/api/v4/projects/62371/jobs/2552531/artifacts/dist/SHA256SUMS)

The downloaded Apple Silicon app also passed a local first launch, setup,
restart, RAGFlow dataset discovery and a model call with isolated settings.
The published User Guide at Documentation `5233d400` covers both connections,
credential storage, preview, confirmation and recovery.
[Downloads](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-customizer/) · [Connect and browse](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-documentation/user-guide/customizer/#browse-a-ragflow-dataset-or-zotero-library) · [Review and apply changes](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-documentation/user-guide/customizer/#review-and-apply-document-changes)

**Follow-up after release — entry-based sync.** The Customizer reviews and
applies the selected field differences together for each entry. A test of
three changed bibliographic fields recorded one RAGFlow metadata write and
zero original-file downloads or uploads. A second preview showed no changes.
The desktop detects file changes using each provider’s fingerprint from the
last confirmed comparison. **Check original** resolves uncertain cases for the
selected entry. A read-only check on one direct upload in the live FINDI
dataset confirmed that its RAGFlow detail response supplies a fingerprint
even when the document list omits it. All 167 Customizer tests passed on
macOS. This correction awaits a new app build.

**New documents in shared RAGFlow datasets.** The Customizer uploads new
Zotero attachments under their final filenames. This removes the owner-only
rename from ordinary additions. After an interrupted upload, the Customizer
checks the destination before continuing. A saved transfer whose temporary
document has already been renamed can finish using the recorded document ID.
All 170 Customizer tests passed. A local RAGFlow 0.27.2 test discarded the
successful upload response. Retry recovered the document with its original
Unicode filename and finished with one upload, one indexing request, one
metadata write and no rename. The disposable dataset was removed.

**RAGFlow 1.1.0 REST verification (2026-12-07).** The catalogue and sync now
read the document's ingestion status on 1.1.0 and its existing `run` field
on 0.27.2. A local 1.1.0 dataset indexed a synthetic Zotero PDF, including
a resume after the first wait. One upload added the document, zero uploads
updated its date, and one upload replaced its original. The final document
had the expected SHA-256, filename and metadata. Repeating the comparison
produced no changes. The test used a local Zotero attachment fixture.
Replacement preserves a pinned parsing pipeline version. An isolated REST
fixture verified that a version change during indexing keeps the predecessor.
All 51 document workflow tests passed on macOS.

A subsequent read-only check on RAGFlow 1.1.0 verified saving and browsing
both datasets available to one key. The connection uses the document list’s
total for pagination even when the dataset summary reports a different count.
Sync still checks both totals before comparing missing records.

**Reuploaded documents.** A verified original can reconnect a new RAGFlow
document ID to the same Zotero attachment when the former ID is absent.
The review compares the new document’s actual metadata. Applying the entry
records the new ID and restores the selected fields. A local REST test
verified one metadata update, no file upload and an empty subsequent review.
The sync pauses if the former document reappears before applying the entry.

**Zotero attachments with a parent in the trash (15 December 2026).**
The whole-library browser shows the active attachment with **Parent item in
trash**. The reader checks missing parents by key at the same library
revision. Sync skips the attachment and protects its linked RAGFlow document.
A change approved before the parent moved to the trash pauses on recheck.

**Delivery and ownership.** The desktop owns its REST clients, graph-specific
connections and local sync workflow. Package builds, release CI and the
installed app are independent of the optional LODEON RAGFlow service package.
The user can choose any reachable, compatible RAGFlow server. The connected
Editor supplies the authorized graph assignment. The desktop contacts the
providers directly, using the read or write permission needed by each action.

## Completed work package — delivery of the approved Customizer

**All 13 steps are complete.** The interactive mockup was accepted on 29 November 2026. Final acceptance closed on 2 December 2026 after verification of the desktop workflows, all five public `latest` downloads and the published User Guide.

| Area | Position at handover |
| --- | --- |
| Interaction and visual design | Final English reference for every view, its controls and its behavior. |
| Desktop views delivered for review | Shared shell, Home, Files, Models, Brokers, the three imports, Knowledge Graphs, Connection, Ontologies, External Tools, Query Builder, authoring with personal or authorized instance models, Prompts, Questions, Scenarios, Search and Graph Explorer accepted. The GUI library belongs exclusively to the archived mockup. |
| Package foundation | The first three earlier steps were accepted for opening one package, importing into it and resolving inherited resources. Reuse the manifest, inventory, import, file-writing and conflict checks. |
| Models and graphs | The app edits models, brokers and graphs, runs endpoint checks, compiles graph outputs, persists questions and supports local model-assisted graph work. Step 1 aligned graph instructions and broker prompt handling with Core. Step 3 connects model and broker cards, both model forms and the seven-task broker editor to the open package. Step 4 adds the graph cards, offline connection settings and per-file ontology editing. Step 5 connects the editable path canvas, reviewed personal-model suggestions, generated package files and live Sparnatural. |
| Connected Editor | A remembered connection refreshes the authorized catalogs. The selected personal graph or instance override applies to SPARQL, the visual query builder, Graph Explorer and Assistant operations. Each operation uses the selected source and saved revision. |
| Delivery | All five public `latest` archives passed verification on 2 December 2026. The public Apple Silicon build also passed local startup, path deletion and delegated HTTPS query checks. |

### Binding design reference

The [accepted mockup archive](design/approved-mockup.zip) preserves the original interactive HTML, acceptance notes and local Graph Explorer preview helper under their workspace-relative paths. Open the extracted `tmp/lodeon-customizer-mockups/index.html` for the reference. The same page in the development workspace is served at port 8317. Live Graph Explorer requests use the included helper with the Core checkout and Customizer development environment. The approved HTML has SHA-256 `af9ddc3ea37b6e28ac7d0d6deca387fc0c50ca7c732b42f0d4b26a20d57fee75`.

Match the interactive reference at the **same route, state, viewport and theme**. Its English wording, navigation order, hierarchy, dimensions, spacing, icons, color roles, control placement, dialogs, contextual help, keyboard actions and drag-and-drop behavior define the desktop target. Use the GUI library in the reference, including the Coral left edge on Home tiles and at least 2.5 rem below every panel with a grey header and Coral stripe. Match the empty, populated, inherited, customized, offline and unsaved states where they apply. Resolve a necessary design deviation with the reviewer before implementing it.

Use the open package and the current authorized instance for actual data. Example graphs, canned model replies, simulated saves, the preview server and browser-tab storage are design fixtures. In the app, actions reach their real file, endpoint or provider and report the actual result. Keep the package independent of any reference graph. Core works independently of the Customizer.

Implement the reference through the shared desktop shell and reusable HTML controls. Build a tile, panel, table, field, help dialog or action button once when the first delivered view needs it. Use the same markup on subsequent screens. Keep shared spacing, color roles and interaction states in the desktop stylesheet compiled with the Editor's Tailwind, icons and theme. Bind JavaScript to actions and state on those components. Keep domain behavior such as path drawing in the owning view. Compare the rendered result with the archived reference in Day and Night.

Model assistance starts with the existing authoring actions in Step 1. The desktop owns their system instructions in `src/authoring-prompts/registry.yml` and its adjacent Markdown. Each new assisted view registers its instructions there and presents actual output for review before a package write. Step 6 extends this foundation with the approved model selection, input review and execution workflow, including the separately authorized instance-model path.

Whenever one reply offers independent suggestions, let the author select one or several and apply them to the draft together. Keep the remaining suggestions available while their editing context still applies. The author saves the package explicitly.

### Implementation and review

Each numbered step ends with a usable outcome the reviewer can open. For each handover give the route, a short review action, the verification result, a proposed commit message per changed repository and the next step. Use existing focused checks and one visual comparison per affected view and state. Reserve the cross-platform run for final acceptance.

The top-level navigation is **Home, Models, Brokers, Knowledge Graphs, Files**. Within a graph it is **Connection, Ontologies, Query Builder, Prompts, Questions, Scenarios, Search, Graph Explorer, External Tools**, in that order. Count dialogs, inline editors, import previews, help and error states as part of their parent step. The GUI library is the reference for shared controls and their appearance in both themes.

| Step | What to implement in the desktop app | How to accept it |
| --- | --- | --- |
| **1. Align package reading and writing with Core** | Use the pinned Core's single version-1 prompt contract for graph resource resolution, offline defaults, broker routing prompts, startup and import. Cover `systemPrompt`, definitions and variables, ordered `steps` with role and condition, and `rulePrompts`. Preserve inheritance, explicit empty replacements, package-wide contributions and graph overrides. Follow-up feature ordering retains its own `chain`. Remove old prompt-`chains` assumptions in `src/graph_resources.py`, `configuration.py`, `broker_form.py`, `package_import.py` and their callers. Use current inputs directly. | Open a current graph package offline, edit an inherited instruction locally and import a routed broker. Reopen the destination and load it with the regular Core resolver. Check the resulting instructions, rule binding, broker wording and source paths. |
| **2. App shell, Home and Files** | Reproduce the persistent instance URL, connection state, Save, Quit, Day/Night and Help with build information. Wire the package navigation, sidebar revision, breadcrumbs, contextual help and footers using the mockup’s GUI library. Home selects or reloads the sole working folder, edits identity/version and opens the three counted tiles. Files groups public resources by use and supports category selection, search, file details, text editing where offered and links into the responsible editor. Keep private state and secrets local and outside this inventory. | Switch between two real packages. Counts, paths, file categories and save destination follow the selected folder. Open a rule-only Markdown file from Files and follow its scenario link once Step 9 lands. Edit a public SPARQL file, reopen it and read the saved text. Compare Home and Files in both themes. |
| **3. Models, Brokers and the three import entry points** | Implement the standalone cards, personal model create/edit/remove/default and actual local provider/key forms. Instance models expose the authorized roster, sampling overrides, Customized marker and reset. Reproduce the broker's three steps: choose members and hints, assign the router and instructions, then assign workers/candidates and ordered fallbacks to its seven tasks. Use explicit placement, reordering and removal by drag or keyboard. Wire graph, model and broker import to the same ZIP/folder selection, preview and confirm sequence, including files, optional shared registrations, dependencies and conflicts. | Save a local model and a mixed broker, change and reset an instance model, then reopen. Import from a different location and verify the imported configuration works after the source is moved. Cancel a conflicting import and check destination files, defaults and credentials. |
| **4. Knowledge Graphs, Connection, Ontologies and External Tools** | Use standalone cards for package graphs and graphs shared with the user. Support add, import, open and customize. Connection owns identity, description, default, SPARQL address, GET/POST, explicit connection test and removal. In Ontologies each linked file has its own terms, search, Classes/Properties, import, order and unlink controls. A selected term opens the Path designer. External Tools is the read-only per-graph list with its fixed arguments, technical details and reported or unknown availability. Server credentials and grants remain instance-owned. | Start with just a name and endpoint. Save offline and test on request. Link two different ontology files, find a term in the correct file, reorder and reopen. Inspect a tool assignment and a graph with none. A connected roster exposes permitted metadata. Editable resources come from the open package or an explicit import. |
| **5. Query Builder, generated files and live Sparnatural** | Deliver the graphical path list, single-path canvas, class and value palettes, and the add/edit/remove actions for nodes, intermediate steps and complete paths. Support alternative, inverse and multi-step paths. Match all designer and property inspectors, including identity, labels/icons/translations, class availability, ranges, value selection, widgets, lookups, prefixes and Assistant guidance. Save the optional `profile.yml`, generate the registered Assistant schema and Sparnatural Turtle together, and preserve independently supplied artifacts through the existing comparison. Keep the separate interactive Sparnatural area and the closable Package files reader. | Draw a path, change an icon or lookup, then save. Inspect the three files and reopen them. The saved schema supplies `suggest_query_paths`; Sparnatural refreshes after Save. Build a query, inspect its SPARQL, run it explicitly against the configured endpoint and see its result or error. Opening the designer performs no data sampling. |
| **6. Real authoring-model assistance** | Wire the approved graph-only authoring-model chooser to a real personal model or a permitted instance model. Reuse local execution. Agree the narrow hosted invocation and its permitted inputs before enabling that path. Complete the Query Builder assistance here, including path suggestions on the editable canvas and suggestions in its inspectors. Steps 7–9 use the same choice for their own actions. | Choose a model, request a path, edit a candidate, discard it, then accept another and save. Compare model provenance and actual package changes. Exercise the local and authorized hosted paths as separate outcomes. Cancellation, unavailable models and invalid replies preserve the draft. Manual editing works offline. |
| **7. Prompts** | Reproduce System prompt, Step instructions, all seven named steps, ordered prompt rows and All prompts. Show effective source and use, editable titles/Markdown, variables and their allowed inputs, per-use conditions, System/User role in the step table, and add/remove usage chips. Include the help examples, choose/reset/inherit actions, drag ordering, creation, deletion and suggested wording. Scenario-only instructions belong inline in Scenarios. | Begin with one system prompt. Add a conditional instruction to two steps, change its role in just one, remove a use and reopen. Inspect effective messages and file provenance using Core. Check the independent probe and the effect of choosing or restoring the base prompt. |
| **8. Questions** | Reproduce the competency-question list with multi-select category chips, detail/editor, expected answer, starter/follow-up eligibility, benchmark settings and contextual help. Preserve all supported metadata and Markdown sections. Wire suggested questions and wording to Step 6 and run Reference SPARQL at the point of editing. Connect questions and paths as shown in the mockup. | Save a question with a reference query, run it, reopen and filter it by two uses. Verify suggestion and benchmark choices independently. Exercise Core's selected-question reference handoff, including a reworded follow-up and manually typed text. A question-only save preserves graph outputs. |
| **9. Scenarios** | Group clickable scenarios by editable Gherkin feature. Match file order, source, enabled states, feature text, optional Rule groupings and scenario management. Reproduce the trigger, condition and ordered action cards, drag and keyboard editing, live Gherkin/source editor, example checks and reviewed AI proposals. Preserve tool scopes, query templates, variables and limits. Save an inline rule prompt, its role and registration together with the scenario. | Edit a feature and scenario, move a condition/action, try an example and compare the exact parsed Gherkin. Rename a scenario with an instruction, reopen it from Files and check its binding and source. A preview distinguishes a possible match from an actual turn. |
| **10. Search and Graph Explorer** | Search exposes both supported index providers, tool choices, package search values, guidance, inline queries, identifier reidentification and the read-only test with results. Graph Explorer covers all 16 Core profile settings, including partial configurations, limits/direction, labels and colors, ordered popup properties, and saved YAML. Run an independent interactive Graph Explorer in the app using the saved local configuration and the existing Core traversal/viewer behavior. | Run a search against a configured index. In Explorer start from an IRI and from a SELECT, expand a neighbor, inspect its popup and use the viewer controls. A draft leaves the current graph in place. Save and observe the new settings on the same start. Distinguish values saved for the package from options the current runtime actually uses. |
| **11. Remember the Editor connection and refresh its catalogs** | Agree the scoped protocol changes with Core/Editor, then implement remembered Connect/Disconnect, fresh per-tab grants, change notification and authorized catalog refresh. A successful save or import covers model and broker definitions, graph profiles and referenced-resource-only edits. | Connect once, keep two Editor tabs open, save from the app and see their lists update. Restart the app or browser, revoke a permission, and disconnect in one tab. Verify the other tab follows the preference and each tab rechecks the current user's access. |
| **12. Use a saved personal graph in the connected Editor** | Agree and implement the scoped execution path for a personal or customized graph. Bind selections and operations to their source and saved revision. Apply the actual endpoint, query-builder files, Explorer settings, search and authorized Assistant resources to the next operation. Preserve Core turn and tool ownership, per-graph authorization and provider-key boundaries. | Add a graph and select it in the Editor. Run a query, expand its neighborhood and use it in an Assistant turn. Change its configuration and a referenced file, then verify the next operation uses the new revision. Test a same-ID instance graph and loss of permission. The hosted instance keeps running throughout. |
| **13. Desktop acceptance and release** | Review all delivered routes against the archived reference in Day and Night on a desktop and narrow viewport. Include dialogs, detail views, keyboard and drag actions. Reopen a saved mixed package and assemble it with Core. Update the Customizer README, download/help links and User Guide for the delivered workflow. Use the existing native build and release process. | Run one end-to-end authoring and connected-Editor workflow from the extracted app. Verify current Windows x64, macOS Intel/Apple Silicon and Linux x64/ARM64 artifacts, build identity, checksums and public latest downloads. Record actual platform results and any outstanding exceptions separately. |

**Dependencies.** Steps 2–5 can deliver local editing on the corrected package contracts. Step 6 supplies the shared assistance used in the graph editors. Steps 7–10 can be reviewed locally; the authorized hosted assistance path needs its agreed interface. Step 11 supplies discovery and refresh for Step 12. A new dropdown entry alone does not complete graph execution. Steps 11–12 extend only the agreed interfaces of the independent products. This package owns its desktop implementation and acceptance. The existing [connection and revision requirements](#remembered-connection-and-live-editor-updates) apply. Git story transfer is covered by the separate [Story Git sync](#story-git-sync) work package.

**Final walkthrough.** Time the first useful path on an unfamiliar graph against the two-minute design goal. Review the core flows with an empty package and a mixed package. The two archived example graphs are comparison data. Use an independently named graph to check that the result is generic. Reopen the package after a restart and compare the intended file changes, including preserved external files, credentials and unrelated settings. Local development uses the chosen Core checkout. Public latest uses Customizer main and Core main through the existing release workflow. Versioned publication is optional.

### Step 1 verification — 30 November 2026

The desktop reads the bundled Core and the open package with the current prompt policy. It writes graph-scoped Markdown overrides, keeps role and condition with each ordered step entry and resolves scenario bindings separately from feature order. Broker startup, editing and import use the same registry format and declare the variables actually present in the router's Markdown.

For review, open **Knowledge Graphs → Instructions and rules → + New instruction** for a local graph (`/graphs/resources/<graph-id>?kind=prompts&new=1`). Add it to **Final answer**, select **User** and a condition, then review and save. In Chromium the real desktop form offered different conditions for initial research and final answers. The draft kept the selected step, role, condition and position when reopened.

In an isolated copy of the RISM package, a graph-specific override replaced inherited wording. The regular Core assembler accepted the destination after importing a routed broker and its six configured workers. Core's prompt renderer applied and skipped the new conditional user message in the expected position, resolved its package-relative Markdown path and included the bound scenario instruction. Reloading the broker returned its original routing Markdown. These were offline package checks.

All 26 desktop checks passed. Both shipped authoring prompts were present in the installed wheel and selected by the native bundler. A separate local Ollama run with `ministral-3:14b` suggested a path. The two generated SPARQL drafts, with and without the author's guidance, each returned the expected row on supplied test RDF. Visual delivery starts in Step 2. Native release acceptance remains in Step 13.

### Step 2 verification — 30 November 2026

**Review on Home (`/`).** Open a package, change its ID or version and choose **Save package details**. Reload, then switch folders. The three tiles count definitions in the selected package and open their respective lists. The path field in the folder dialog shows the absolute destination. The persistent shell shows the instance, Save, Quit, connection status, theme, Help and build information. The same header, navigation, dialogs, fields and tiles are reused across views. View styles compile with the Editor's Tailwind into one shipped stylesheet.

**Review in Files (`/files`).** Filter the inventory by file type or search by purpose. Open a source, follow its editor link, or edit an independent Markdown or SPARQL file and save it. On the file edit screen the header Save writes the file unless the instance URL has been changed. A file revision and its destination identify the open draft. A conflicting disk edit or a package switch preserves the newer file. The inventory and its edit operations exclude private settings, credentials and symbolic links. A real Datastories package check found its 13 SPARQL files and resolved a rule-bound Markdown file to its scenario.

**GUI library.** The accepted mockup retains the interactive Day/Night examples for design review. At the user's request the desktop app omits the gallery and displays only its version and revision at the bottom of the sidebar.

All 27 desktop checks passed. A Chromium comparison against the archived design covered Home, the Files category list, file detail and the GUI library in both themes at 1440 × 900. At 390 px all three entry pages fit the viewport. The browser exercised a real manifest edit, a file save from the header and a switch to an empty second package. The existing connection check ran against an isolated local listener. The built wheel contains the compiled desktop assets and authoring prompts. The user’s running desktop was left available on its own port. Native archive and cross-platform release acceptance are due in Step 13.

### Step 3 verification — 30 November 2026

**Review Models (`/models`).** Open a personal model or choose **Add model**. Save its provider settings and package default, reopen it and, for a keyed provider, save its key. **Remove model** shows which brokers still use it. On an authorized instance model, change Temperature or Top P, check the **Customized** marker in the list, then choose **Reset settings** to restore inheritance. Personal definitions use `config.yml`; the key and the instance-specific settings live in the package’s private files.

**Review Brokers (`/brokers`).** Choose personal and instance members. The router and task slots start empty for a new broker. Set up the router, then assign a worker or candidates and optional ordered fallbacks to each of the seven tasks. Drag a chip, or select a model with the keyboard and activate its destination. On a placed chip, Left and Right reorder it and Delete removes the assignment. Save and reopen. The broker policy, local routing Markdown and prompt registration are validated and saved together. The form retains the package default control with the broker identity and Core’s required routing objective beside the router instructions. Those two existing settings were absent from the visual reference.

**Review imports (`/import/models`, `/import/brokers`, `/import/graphs`).** Choose a source folder or ZIP, select the definitions, then review and confirm the copy into the open package. The selector stays available even for a single graph so the author can decide about shared registries. A broker and its workers can be selected together. Shared resources require acknowledgement; conflicting imports can be cancelled from the review.

All 27 desktop checks passed. In Chromium, the instance model list refreshed on connection changes while the overview stayed open. Saving a personal model from the header and saving a key to the private environment file were verified. A mixed broker used a local worker and an instance router, all seven task policies were assigned, candidates and fallbacks were reordered, and reopening returned the registered routing Markdown. Separate checks covered stale edits, shared prompt ownership and rollback. An imported graph and a broker imported with its worker still resolved after their sources moved. The model, broker and import screens were compared with the reference in Day and Night at 1440 × 900 and checked at 390 px. The connection check used an isolated listener. Core catalog synchronization and cross-platform release acceptance have their own later steps.

### Step 4 verification — 30 November 2026

**Knowledge Graphs and Connection** (`/graphs`). Add a named graph with an endpoint, then open its card. Test the address and GET or POST before saving. The test sends an ASK using the draft and leaves the package unchanged. Save, reopen and remove the definition from its confirmation dialog. An explicitly connected Editor can share authorized graph summaries even if its Assistant is disabled. Opening a shared card offers a local package contribution. Keeping the endpoint empty inherits it at assembly. The Editor does not transfer hosted resources.

**Ontologies** (`/graphs/ontologies/<id>`). Select a package file and add a second ontology from disk. Inspect the classes and properties of each file, select a term for the path designer and reorder the files. Save and reopen to see the same order. Unlinking preserves the file on disk. In a separate assembly check Core accepted an authored graph, its endpoint and both ontology files in their saved order.

**External Tools** (`/graphs/tools/<id>`). The [graph workspace](README.md#author-a-knowledge-graph-package) shows a tile for each supported integration assigned to a package graph or shared by the connected instance.

All 29 desktop checks passed. Seven Core discovery and seven Editor connection tests passed. Chromium exercised the four views in Day and Night, compared them with the accepted reference at 1440 × 900 and checked narrow layouts at 360–390 px. The review covered explicit SPARQL tests, package and instance graph cards, two ontology formats, the selected term in the existing path editor, technical details, scope loss after disconnect and mobile navigation. The graphical Query Builder is due in Step 5. Live use of local graphs in the Editor and native archive acceptance are due in Steps 11–13.

### Step 5 verification — 30 November 2026

Open **Knowledge Graphs → a graph → Query Builder** (`/graphs/query-builder/<id>`). Use **Design Paths with AI** or choose **New path** in the **Path designer**. Place classes and values on the canvas, connect them, and edit a relationship to add intermediate, alternative or inverse steps. Open class, path and value settings for icons, translations, constraints and lookup behavior. **Designer settings** edits prefixes, defaults, shared lookups and Assistant guidance. New assistant-authoring instructions live in the desktop prompt registry.

**Save** keeps the current canvas open, writes the editable source and both derived files in the open package, and refreshes **Try the Visual Query Builder** from saved Turtle. Compare independently edited output before replacing it. **Package files** opens the actual saved source, Assistant JSON or Turtle. Choose a path in Sparnatural, inspect its generated SPARQL and use **Run query** to see the endpoint result. Opening the designer loads local files.

Chromium exercised graphical editing, a three-node path ending in a literal, class and lookup changes, deletion, and suggestion review. A real local Ollama `gemma4:12b` call turned a book-author question into a path using the linked ontology. Discard preserved the package. Accept and Save produced all three files. Inspection of 13 existing editable sources covered 195 classes and 554 paths. Core assembled a newly authored package and its registered `suggest_query_paths` tool returned a nested path with inverse and alternative steps. The RISM view was compared with the accepted mockup in Day and Night at 1440 × 900, with a separate 390 px layout check.

All 30 desktop checks passed. In Chromium, opening Sparnatural and composing a query made zero requests to the graph endpoint. **Run query** posted the exact displayed SPARQL to a local RDF dataset. It returned the matching book and excluded the other book. A subsequent HTTP 503 cleared the old rows and showed the endpoint error. New profiles use a shape namespace ending in `#` so Sparnatural can derive legal column names. An existing custom namespace that produces invalid names can be adjusted under **Designer settings → Prefixes**.

Step 12 owns using a personal graph in a connected Editor. Native archive and cross-platform acceptance belong to Step 13.

### Step 6 — personal authoring models, 30 November 2026

Open **Knowledge Graphs → a graph → Query Builder**. Under **Design Paths with AI**, choose **Authoring model**, enter a question and select **Suggest paths**. **Review model input** shows the recipient, provider and the exact messages. **Send to model** starts inference. Edit the proposal on the canvas, discard it, or use it and save. Inspectors and the comparison of two SPARQL drafts share the model chosen for this graph while the desktop app is running. Choose **Manual editing** to work offline.

The paired SPARQL comparison shows the two requests separately before sending. The reference query and test records are used for local evaluation. Each review is bound to the package, graph revision and model. Changing the model or cancelling invalidates the request. Cancelling during a provider call discards the late reply and skips any remaining call.

All 31 desktop checks passed. A Chromium check compared both reviewed messages for each SPARQL draft with the input captured at the provider boundary. It verified a shared model choice across views of one graph, a separate choice for another graph, manual editing, and local-only evaluation. Setting suggestions use only the relevant graph context. A class description or icon request includes the selected class and its ontology label.

In the Query Builder, local Ollama `gemma4:12b` proposed a book-to-author path. The reviewer discarded and then accepted the candidate. The model returned an empty reply for the path description. The same draft stayed open while the reviewer switched to `ministral-3:14b`, applied its description and saved the package. Chromium also verified cancellation before and during inference, Day and Night, and the review dialog at 390 px.

### Step 6 — instance authoring models, 30 November 2026

**Approved and implemented.** Connect through **Settings → Customize Workbench**, then choose an **Instance model** in the graph’s **Authoring model** dialog. Keeping the Editor tab open makes its permitted concrete models available. The input review identifies the instance, provider, and messages. **Send to model** authorizes forwarding that input. Each call uses the existing Editor session and the instance’s model permissions, limits and trace settings. Both model and graph customization must be enabled. Reference queries and test records for the local comparison stay on the computer.

In Chromium, a signed-in Editor and the Customizer opened a graph that existed only in the local package. A personal model had the same ID and label as the instance model. Cancelling the input review sent zero calls. After confirmation the Core received precisely the displayed messages and called the chosen Ollama `ministral-3:14b` once, with no tools or hosted KG. The reviewer opened its book-to-author path on the canvas, accepted it and saved the package. Disconnecting made the selected instance model unavailable. Full trace `1796046004063-90ceb77e4332` records the provider exchange. All 32 desktop checks, 14 focused Editor tests, the Editor production build and 683 Core API tests passed. The paired SPARQL comparison also retained the personal-model workflow. The next review is **Step 7 — Prompts**.

The path suggestion list also supports selecting several proposals from one reply. **Add selected paths** adds them to the shared draft for individual editing in the **Path designer**. **Save** writes the draft and keeps the remaining proposals available on the open page. An existing match opens its path directly.

In Chromium, a reviewer selected two of three proposals from a fixed model reply, renamed one and saved both together. The third stayed available after saving. Reopening the package restored both accepted paths and the edited label. The saved YAML, Assistant JSON and Sparnatural Turtle were checked.

### Step 7 — Prompts

Open **Knowledge Graphs → a graph → Prompts**. Edit the base wording or add a citation instruction in **Final answer**. Add a second use through the chips in **All prompts**, then change the role or condition for just one use. Save and reopen. The editor shows the effective Markdown source and protects shared files when restoring or deleting a graph-specific definition. Instructions reserved for a scenario belong with that scenario. **Suggest wording** lets the author review the model input and select multiple editable additions for the draft.

The bundled Core assembler and prompt renderer verified the package registration, conditional inclusion, message roles, file provenance and the independent tool test. All 36 desktop tests passed. Chromium exercised the RISM view in Day and Night and at 390 px. A reviewer created and reordered an instruction, changed its role and condition, then selected two of three additions from a controlled reply. Saving kept the third available on screen. Reopening restored the chosen text, position, role and condition from the package.

A separate real local Ollama call with `ministral-3:14b` returned editable suggestions. One suggestion misinterpreted a permitted variable. The registry check can verify where a variable is available, while the author judges whether its use makes sense. The extracted macOS arm64 app passed launch, setup, restart and provider invocation. The next implementation step is **8 — Questions**.

### Step 8 — Questions

The starter label is the message the reader selects. The desktop returns only
the label and its question ID for each starter. The full portfolio question
remains editable and is the wording used for benchmarks.

Open **Knowledge Graphs → a graph → Questions**. Combine **Starter question** and **Benchmark case** to find questions with both uses. Open a card, edit its wording and use **Run reference query** on the current text. Save and reopen the card to check its wording, answer expectations and uses. In **Suggest questions**, choose several proposals and save them together. In the question editor, **Suggest an expectation** lets the author edit and apply several criteria before saving. In both places, unselected proposals stay available.

The editor uses the bundled Core Markdown parser and preserves existing portfolio metadata, comments and additional sections. The Query Builder opens a draft question from a path, and opening a question in the Query Builder carries its wording into path design. The two authoring actions have separately registered instructions. A real Ollama run with `ministral-3:14b` proposed four questions and six criteria. One criterion assumed every book had a recorded author, illustrating a decision for the author at review.

Chromium verified both two-of-three selections, reopening, the combined filters, and both links between questions and paths. List and detail were checked against the mockup in Day and Night and at 390 px. A local SPARQL endpoint executed SELECT, ASK, CONSTRUCT and DESCRIBE with both GET and POST. A portfolio save preserved the other graph files. Core checks covered selecting a starter, selecting a reworded follow-up and typing the same wording manually. Only a selected, identified question supplied its reference to the query worker. All 38 desktop tests passed. The extracted macOS arm64 app passed first launch, local setup, restart and provider invocation. The next step is **9 — Scenarios**.

### Corrections before Step 9 — accepted

- **Connection and Questions.** Saving the displayed values preserves inherited connection fields and a shared question portfolio. An actual question edit shows which other graphs use the original file and writes to the selected graph's copy.
- **Prompts and Questions.** Removing extra instructions preserves the registered Markdown. A graph-only instruction detached from its last scenario retains its previous association in the original package's private Customizer data. Portable registries continue to describe the actual runtime assignments. Model suggestions show their insertion point and accept an optional writing goal. Question authors can append selected expectations or replace the existing wording.
- **Working across views.** Return to a question, prompt, canvas or ontology draft in the same tab. Home retains the package details being edited. Files retains the search, category and editable text. Revision conflicts offer **Keep editing** and **Reload saved settings**.
- **Query Builder.** Saving with unchanged Sparnatural Turtle keeps the current expression and results. The query can run again against the saved configuration. Class descriptions and icons can be accepted separately. The unfinished-path dialog names its two actions, and the package file viewer has a labelled **Close** beside the filename.
- **Models, Brokers and imports.** Saving or resetting returns to the list. A model needing credentials links to its key field. The broker editor explains all seven assignments and gives feedback at the affected slot. The three imports retain the selection for the same source. The review identifies conflicting definitions and missing or conflicting files before allowing a copy.

For review, open an ontology term in the Query Builder before saving the ontology, then return and save it. In a shared question portfolio, save once without changes and once after editing. In the import review, select a definition whose ID is already in the destination alongside a second definition and inspect both rows.

All 39 desktop tests passed, including the import review and blocked-copy cases. Isolated Chromium sessions exercised draft recovery, keeping or reloading after conflicts, editing detached scenario wording, and accepting selected model wording. A dropped ontology supplied its class to the canvas before its file was saved. Sparnatural ran the same expression against a local RDF endpoint before and after an Assistant-guidance change. The profile round-trip check covered 13 profiles and 554 paths.

### Step 9 — Scenarios

The graph’s scenario list groups whole clickable rows by feature and optional Rule. The designer edits one scenario at a time, showing its conditions, ordered actions and the corresponding Gherkin. Feature settings retain the full source, active file order and match limits. A graph can override inherited behavior and restore it. Scenario-only model wording and its message role are saved with the scenario. Files opens the owning scenario even after a rename.

**Suggest with AI** reviews the input with the author before sending it to the selected graph-authoring model. New scenarios can be selected together. Editing an existing scenario offers alternative revisions. The three example tool results run through Core’s condition evaluator using only the facts supplied by the example.

**Verification.** All 49 palette entries parsed with the bundled Core grammar. Across the existing Core and package features, 117 scenarios with 892 steps round-tripped through the designer. Two complete Core assemblies before and after a grouped scenario rename kept the second graph’s configuration and features identical. In Chromium, a local HTTP provider returned three suggestions. Selecting two, saving them together, reordering a condition, checking example matches, renaming a scenario and reopening its User instruction from Files all passed.

The list, inherited detail and editable designer were compared with the archived RISM reference at 1440 and 390 px in Day and Night. All twelve views fit the viewport. In the wide editable view the actual path fits on one line, making the preview 19 px shorter than the reference’s two-line example. All 47 desktop tests passed. The extracted macOS arm64 app opened Scenarios and resolved its bundled scenario instruction on restart. The native smoke check also verified first launch, local setup and a provider call. Step 10 is **Search and Graph Explorer**.

### Step 10 — Search and Graph Explorer

**Search** edits the selected graph’s full-text configuration. The author chooses the index and tools, sets guidance for using results and inline syntax, and can configure QLever identifier matching. The read-only index test uses the saved endpoint and method, the selected provider and search tool, and a five-row limit. The page explains the current runtime behavior of the saved limit, language and score.

**Graph Explorer** edits all 16 Core profile settings. For a partial definition, **Complete settings** fills gaps in the draft and keeps the package’s existing choices. The desktop build bundles the Core traversal and interactive Editor viewer. IRIs or a SELECT supply the starting resources. Draft edits leave the open neighborhood available for exploration. Saving reloads the same starting resources with the new settings.

**Verification.** The two provider adapters were exercised for record and text searches. In Chromium, a live QLever endpoint returned five records and five matching text values for the same term. The Explorer opened a SELECT result and a directly entered IRI, expanded a neighbor, showed its popup and responded to zoom, label and fullscreen controls. Saving a direction change refreshed the original starting resource. A local RDF endpoint verified both GET and POST and a changed name property. Assembling a two-graph package with the Core resolver before and after the edits confined the changes to the selected graph’s full-text and Explorer settings.

Search and Explorer were compared to the accepted mockup in Day and Night at 390 and 1440 px. The measured controls and panels in the six main views matched the reference. Dialog positions differed by up to 2 px. All 52 desktop tests passed. The extracted macOS arm64 app opened both new views after restart. An isolated import also verified that the release workflow supplies the Core modules used by both views.

### Step 11 — Remember the Editor connection and refresh its catalogs

Choose **Settings → Customize Workbench → Connect** once. Other tabs for that deployment and account obtain their own expiring grants. Restarting either app restores the connection when access is permitted. **Disconnect** clears consent across those tabs. Source-qualified graph choices distinguish an installed graph from a personal graph with the same ID. The desktop sidebar shows the build information. The interactive GUI library stays in the design reference.

A successful save or import wakes the affected catalog subscriptions. An edit to a referenced file refreshes connected tabs even when the graph's label and configuration file stay the same. Permissions determine which model and graph summaries a tab receives.

**Review.** Open two Editor tabs under the same account. Connect one, then rename a model or add a graph in the desktop app. Check both selectors. Quit and restart the app to see **Waiting for Customizer** return to **Connected**. Disconnect in one tab and reload the other.

**Verification.** Two Chromium tabs connected to an isolated Core API and desktop service. Both selectors refreshed after model and graph saves. A change to a registered SPARQL template refreshed both graph catalogs with identical `config.yml` bytes. Restarting the service and reopening the browser restored access. A second account stayed disconnected and a user without permission received no grant. A selected personal graph became unavailable after Disconnect and kept its identity alongside an installed graph with the same ID. The desktop test suite passed all 54 tests, and the extracted macOS arm64 app passed its release smoke check.

### Step 12 — Use the saved graph in the connected Editor

Select a personal graph in the Editor to use its saved endpoint, visual query builder, Explorer settings and Assistant configuration. An override can use an authorized instance endpoint with local labels, paths or instructions. The next operation picks up saved changes. If a revision expires, access is revoked or the desktop disconnects, that operation cannot continue on another source.

The approved transfer model keeps the package on the desktop. Core coordinates the Assistant turn and receives the inputs and results needed for the current operation. Those can include active instruction text, applicable scenarios and query results. Starter and follow-up suggestions can draw on up to three examples. Their reference SPARQL is requested separately when the Query worker handles a selected question. Model requests and instance traces can therefore contain transferred content. The [protocol](PROTOCOL.md#using-a-saved-graph) lists the individual operations.

**Review.** Connect the Editor and select a personal graph. Run a SPARQL query, open a result in Graph Explorer and ask the Assistant a starter question with a reference query. Save a different endpoint or edit the registered visual-builder file. Repeat the operation in the same tab. Select an installed graph with the same ID to check that it still uses its own settings.

**Verification.** Chromium exercised a real Sparnatural query, autocomplete, graph expansion, a saved builder-file change, an endpoint switch, an override of an installed graph and disconnection. A separate browser turn sent a saved starter question to an authorized instance model backed by Ollama. The local endpoint supplied the expected label. Across six model calls, the Assistant validated and ran the query and proposed a story section. The Analyzer recorded three successful Tools and zero Tool/model errors. It flagged four large inputs and the 44-second chat duration. The observed exchange included the chosen reference query once and excluded an unused local prompt. The desktop suite passed 59 tests. The Core API, MCP and Frontend suites passed 691, 102 and 787 tests respectively, and the Core quality gates passed. The macOS arm64 archive passed extraction, first launch and restart. Windows, Intel macOS, Linux and public downloads remain part of Step 13.

### Step 13 — Local acceptance and release

The local candidate was built from Customizer `cd9365b76aa371f94ac6aeed221341db606a3f33` and Core `58df0adc71a9600bcd6b11b3970ff1b871d6ca51` on macOS arm64. Both worktrees were clean at build time. The 59 desktop checks passed. The app used for the walkthroughs was extracted from the verified development ZIP (SHA-256 `d2f16aa9daaf1129e9cfc60126acdedac25098f3aef6c41af23a5c6f4f349ac5`).

- Starting from an empty package, the browser walkthrough added an independently named graph and ontology, drew and saved a path, generated both graph artifacts and ran the resulting query in Sparnatural. The matching record appeared 2.10 seconds after the scripted start on Home. This measures application responsiveness for a rehearsed sequence. A first-time user's completion time remains unmeasured.
- After adding a model and restarting the app, the selected package reopened and the query returned the same record. All ten package files, including a synthetic credential file and independent notes, matched their saved bytes. The Core resolver assembled and validated the package.
- The extracted app imported a graph from a folder and a routed broker with its worker from a ZIP. Cancelling a model import preserved the destination. After moving the sources, the imported broker retained its routing instructions. The source files, destination credentials, manifest and default model survived the import checks.
- Browser walkthroughs exercised prompt roles, order and conditions, selective AI suggestions, question filters and reference queries, the handoff between Questions and Query Builder, scenario checks, keyboard reordering and reopening an inline rule instruction from Files. The authoring checks used a local provider fixture for repeatable suggestions.
- A live local QLever returned five record matches and five text matches for “Berlin”. The Explorer opened six nodes and five edges, expanded a neighbour and reloaded the starting resource when the changed direction was saved. The saved search limit and direction were verified in the package YAML. The sibling graph retained its settings.
- A connected Editor ran a SPARQL node against the saved endpoint. After changing its name and endpoint in the desktop app, the same selected graph supplied the next starter-question answer through Ollama. The trace recorded one reference-query request, five model calls, two successful tools and zero model or tool errors. Four input-size warnings and one duration warning remained visible.

**First visual review.**

The extracted app and the approved reference were compared in 38 views and dialog states at 1440 × 900 and 390 × 844 in Day and Night. All 152 comparisons completed without JavaScript errors or horizontal page overflow. The edit-path view was repeated in fresh browser contexts. Dragging a router, keyboard worker assignment and returning focus after closing help passed.

- **Query Builder → Package files.** At 1440 × 900 the app showed the same YAML in a 960 × 576 dialog. The approved view was 1024 × 767 and preserved long lines with scrolling.
- **Scenarios → Edit feature.** The app added an inner panel, coral border and extra inset around the form. The approved dialog placed the fields directly in its body.

**Dialog corrections.** Package files uses the approved reading area, with a fixed header and a scrollable source view that preserves long lines. Edit feature places its title and description directly in the dialog and uses the reference field typography. Evaluation settings and Edit Gherkin source remain available below the description.

**Local release decision.** Cleared for merge and push on 1 December 2026. The extracted macOS arm64 development archive was built from the working-tree corrections on Customizer `fdf537d2` and Core `58df0adc` (archive SHA-256 `9d10e694fa43fae0260e6660ec2694cb6c5129e64cd01f6fe1936c7e4bbcc597`). All 59 package checks and the native launch, restart and provider checks passed. Both dialogs passed the eight focused browser comparisons in Day and Night at 1440 × 900 and 390 × 844. The file viewer matched the reference dimensions at both sizes and scrolled on both axes. Both additional feature actions opened and returned to the form.

**Windows release check.** The Windows x64 job initially stopped before packaging when two tests assumed host-specific text and path formats. The shared-feature test now exercises CRLF input on every platform and checks that editing the second graph preserves the first graph’s file byte for byte. The scenario test writes a portable `/` path into its package registry reference and verifies both graphs and editor links. Both failures were reproduced locally. All 59 corrected tests passed on macOS, and the published Windows build passed its native job.

**Public release acceptance, 2 December 2026.** The five download links on the public page delivered Windows x64, macOS Intel and Apple Silicon, and Linux x64 and ARM64 without signing in. Each archive passed its published SHA-256 checksum and archive integrity check. Its executable architecture matched the download label. Each contained version `0.2.0`, channel `latest`, build `46739516056` (attempt 1), Customizer `5db7ad2f` and Core `58df0adc`. On each native runner the extracted app passed first launch, package setup, restart and an HTTP model call against a local test provider. GitLab imported all five archives and published the download page. [Native build](https://github.com/digicademy/lodeon-customizer/actions/runs/46739516056) · [Publication pipeline](https://gitlab.rlp.net/adwmainz/digicademy/lodeon/lodeon-customizer/-/pipelines/864212) · [Build-specific checksums](https://gitlab.rlp.net/api/v4/projects/62371/jobs/2536927/artifacts/dist/SHA256SUMS)

The downloaded Apple Silicon app also passed a second native run on the review machine. In the Query Builder, deleting paths from the list and the detail view, cancelling a deletion, saving and reopening produced the expected paths in the YAML, Assistant schema and Sparnatural file. A direct graph query and the delegated Assistant tool `run_sparql` each returned ten GND resources from the DNB endpoint. The app rejected an untrusted test certificate.

**Documentation and final acceptance, 2 December 2026.** The published User Guide now explains how to test and save full-text search settings, open and expand a real record in Graph Explorer, and use a saved graph in the connected Editor and Assistant. All three sections were verified on the public page after publication of Documentation revision `db5fe5d8`. This completes Step 13. [Public User Guide](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-documentation/user-guide/customizer/)

### User testing corrections · 12 December 2026

The personal model form saves a new model and its provider key in one action. A Chromium walkthrough verified creation and reopening with a test key. A broker with fixed workers can be saved, reopened and selected in the connected Assistant without a router. The routing objective is optional. The updated Editor's broker selection was exercised in Chromium with controlled HTTP responses.

Generated Sparnatural autocomplete searches names on the selected path, including declared subproperties of the standard label predicates. On an isolated copy of the GND package, the desktop preview returned 100 people for Berlin. The connected Editor found both Berlin and Eisenach by name and executed both queries. Its Berlin query retrieved all 42,819 bindings from the DNB endpoint. The Query node displayed a paged result. The desktop preview retains its size limit.

## Earlier package-editor work and evidence

The first three steps of the following sequence were accepted. Later work verified individual authoring workflows in the earlier desktop design. The completed delivery sequence above replaces its screen layout and step numbering. The records below identify reusable behavior and prior evidence.

| User action | What opens | Where changes go |
| --- | --- | --- |
| **Local package → Choose folder…** on the start page | Open the chosen package in full. Show its identity and path, its models and brokers under **Models**, its graphs under **Knowledge Graphs**, and its other files in the package inventory. An empty folder can start a package. | All package edits, including edits to existing files, are relative to this root until another folder is opened on the start page. **Reload configuration** rereads this same package. |
| **Knowledge Graphs → Import graph…** | Read a local package ZIP or a local source folder and select its graph configuration. | Add the selected graph and its associated resources to the open package. Continue editing the imported copy there. |
| **Models → Import model configuration…** | Use the same ZIP or folder selection to choose model profiles or a broker definition. | Add the selected definitions and required local resources to the same open package. Resolve credentials locally through the existing key settings. |
| **Customize Workbench → Connect** in the Editor | Remember the user's choice for this instance until **Disconnect**. Restore the live connection automatically when both sides are available and authorized. Saved graphs, models and brokers from the open package refresh in connected Editor dropdowns. | The package remains the sole authoring destination. Connected selections are personal to the user. Publishing a package for all users continues to use ordinary instance assembly. |

### Earlier implementation sequence

| Step | What we will deliver | What the reviewer can verify |
| --- | --- | --- |
| 1. Open the whole package | Make the start-page selection the entry point for the manifest, configuration and complete package inventory. Display the actual package definitions, including offline and when a capability is disabled. Show registered and additional files. Allow complete packages and partial package contributions to open, with unresolved dependencies identified where relevant. | Open a mixed package. Both areas show their entries from the same folder. Edit a model and a graph, reload, then switch packages on the start page. Each edit belongs to its original package and other files survive. |
| 2. Import graphs and model configurations | Give the two editors one import sequence: choose a ZIP or folder, select entries, review affected definitions/files and confirm the open package as destination. For a graph include its graph-specific Node settings and sources. For a broker show member dependencies and include its referenced local routing prompt. | Import a graph into a package that already has a model and a model into a package that already has a graph. Reopen after removing the import source. A collision, missing required source file or cancelled preview cannot produce a partial import. Check a routed broker once through the same flow. |
| 3. Display Core defaults and package overrides | Bundle standard prompt and follow-up registries and their resources from the desktop build's recorded Core revision. Resolve the open package's runtime contributions and graph overrides with the existing Core rules. Show provenance and unresolved external dependencies. | Open a package rule that uses a Core prompt while offline. Read the inherited text. Customize it for one graph and inspect the local file and registration. |
| 4. Author questions and connections | Build the approved English question-guided editor. Accept a written or stored competency question. Use its wording or the profile's own labels on the canvas. Offer drag, click and keyboard editing of paths. Keep suggestion, benchmark and reference settings independently editable. | Create or edit a question, connect two terms and inspect what changes in the Assistant schema and visual builder. Also open a new graph with just an endpoint. The first connection should be understandable within two minutes and opening the editor performs no data sampling. |
| 5. Edit instructions and follow-up rules | Provide full-width Markdown editing, prompt registration, workflow position, role and condition. Translate the supported Gherkin grammar into editable conditions and ordered actions with links to their actual prompt or query template. | Starting from the behavior you want to change, add a final-answer instruction and inspect its scope. Follow a rule from a tool result to the instruction selected for the next model call. Identify the stage, phase, trigger and effect in plain English. Edit, save, reopen and edit again with technical details folded throughout. Check which conditions a question satisfies, which need turn state and what a trace confirms. |
| 6. Try the intended model | Make model assistance optional. Compare two drafts with the same model, question and authorized inputs. Distinguish local preview from a hosted run. Agree any necessary hosted model-call interface before including that execution path. | Inspect the generated queries, evidence and missed cases. Keep the reference query with the reviewer. Accept or discard a suggestion explicitly. Package editing works offline. |
| 7. Save, synchronize and reopen | Show changes to the open package and save them consistently. Implement remembered connections and live catalog updates as described below. Agree the scoped Core/Editor interface for using a personal graph. Document the finished workflow. | With both windows open, connect once, add a graph and run a query from the Editor. Rename it and edit a resource on the selected graph. Verify that the next operation uses the saved version. Repeat a catalog change with a model. Restart the Editor and app, then explicitly disconnect in one of two Editor tabs. Also reopen and assemble the mixed package, preserve a divergent Turtle on a question-only save and verify the two-minute first-connection target. |

#### Remembered connection and live Editor updates

- **Connect once.** Remember the preference in the Editor's browser profile for the exact instance URL (including deployment path) and the current user where accounts apply. All its Editor tabs observe the same choice. Each tab keeps its own expiring credentials in memory. The instance's current authorization and the Customizer's configured instance still govern every connection. Reload, tab close, browser or app restart, sleep and credential expiry are recoverable events. When allowed again, reconnect automatically with a fresh grant. An unavailable app shows **Waiting for Customizer**. Show **Connected** only after a successful handshake.
- **Disconnect once.** Clear the preference for that instance and user across open Editor tabs, stop retries and in-flight reconnects, release live grants, and remove the connected offerings. Reopening the Editor stays disconnected until the next explicit **Connect**. A logout or permission change stops unauthorized use immediately. Never restore one user's connection for a different account.
- **Refresh after save.** After a successful local save or import, notify connected tabs that the permitted catalog has changed. Include edits to referenced resources as well as changes to IDs and labels. Refresh through the authenticated loopback connection. The proposed transport is one ordinary HTTP request per connected tab that waits for a change after the last seen revision, then returns. Recheck the current revision after resuming a suspended tab. Failed or cancelled saves emit no change. A late response from an earlier connection cannot restore entries after disconnect.
- **Use the updated graph.** Merge the current authorized instance list with the permitted personal graph offers in each Editor tab. Identify personal targets by their source and stable identity. An edit updates the existing entry and preserves its selection. An added graph becomes selectable immediately. Removing the active target makes its unavailability explicit. Assistant and graph-backed Editor actions must resolve a personal selection to its saved graph. A change applies to subsequent operations. Never substitute a same-ID installed graph or switch a running turn to another revision.
- **Core boundary.** Local import supplies the editable files. The [connection protocol](PROTOCOL.md) defines the scoped summary catalogs and change notification used by the Editor picker. Step 12 supplies the execution path for a selected personal graph. Hosted resources continue to use the instance's capability and per-graph access checks.

The [authoring design and configuration inventory](GRAPH-PROFILE-AUTHORING.md) describes the import contents, provenance, graph settings and source audit. Review each step through its user-facing outcome. Report the result and the next step before proceeding.

**Step 1 verification.** The local HTTP checks open a mixed package with the Assistant and graph customization disabled, a partial broker and an external default model. They edit a model and a graph, retain an externally supplied ontology reference, reload the package, switch to a manifest-only package, reject a stale save and reopen the original. The ontology, prompt registry, Markdown, extra file and local key file retain their original bytes. The inventory is available only in the local management interface. The 16 Customizer checks pass.

**Step 2 verification.** The local desktop checks import a graph from a folder into a model package, then a worker and routed broker from a ZIP into that mixed package. After the sources are removed, the graph files and broker prompt remain usable. The checks cover cancellation, changed source content after preview, a conflicting file, a missing query template, rollback on failed configuration validation and local-only management access. The destination manifest and defaults survive. Neither a source key file nor an inline provider key is copied. Additional offline imports exercised the Culture Portal, RISM, GeMeA, FactGrid and LODEON broker packages in temporary destinations. The native macOS arm64 build passed all 18 checks and its extracted archive passed first launch, local setup, restart and provider invocation.

**Step 3 verification.** An offline desktop check follows a package rule to its inherited Core prompt, edits it, reopens the saved registration and confirms that a second graph keeps the original. A shared rule registry can be customized for one graph while retaining its relative references, chain and limits. The checks distinguish a file-only override from its Core registration and identify missing dependencies. Core assembled a temporary two-graph package with both a prompt and a rule override and loaded the saved rule through its normal follow-up loader. The offline reader also resolved the Culture Portal, RISM and NFDI4Culture Datastories packages, including the latter’s 13 referenced query templates. All 20 desktop checks passed. The extracted macOS arm64 app read its bundled instructions and rules on restart in an isolated user folder and completed its provider check.

**Step 4 verification.** The desktop app saves an endpoint offline. Authors can keep a working question on screen, save it to the graph’s Markdown portfolio and independently review the effects of a connection on its source, Assistant schema and visual query builder. The Core parser read back edited suggestion, benchmark and reference settings. Checks covered a shared portfolio, stale edits, preservation of unrelated sections and explicit replacement of an independently edited Turtle file. All 20 desktop checks passed. Chromium exercised drag-and-drop, keyboard selection, a narrow viewport, save and reopen. Temporary package copies offered all 51 questions and 70 connections from NFDI4Culture Data Stories and all 9 questions and 30 connections from RISM. Both produced a review from an edited connection without querying an endpoint. The macOS arm64 archive passed its native launch and restart checks. The two-minute first-use target remains for human review.

**Desktop authoring review.** The four guided steps and the six authoring destinations use the approved English layouts. The desktop offers a separate reading view and editable connection diagram, reader suggestions and benchmark settings, a scenario editor, inherited and local instructions, workflow placement, and a review of the actual package files. The optional model comparison runs on the selected personal model. Authors can supply constructed RDF and a reference query for local evaluation. Browser verification used temporary copies of two published packages, an endpoint-only graph, and a local Ollama model. The desktop preserved question, prompt, scenario and connection edits through saving and reopening. A real path suggestion was inspected and accepted. Both generated queries returned the two reference rows on the supplied test records. The saved-question screen fitted both 390 and 1400 pixels. The macOS arm64 build passed 21 package checks, archive extraction, first launch, restart and provider invocation. Hosted model execution and Editor graph synchronization belong to their separate roadmap steps. Visual and first-use acceptance remains with the reviewer.

## Personal model delegation — release scope and delivery record

A user opens the desktop app, enters their LODEON instance URL, configures personal
models through the existing model-profile YAML structure and supplies secrets
locally. In a compatible LODEON instance, **Settings → Connect personal
models** explicitly connects that service. Its approved model offers appear
alongside installed targets. Both Ollama and personal hosted-provider access
are included. No separate Editor, KG service or renderer runs locally.

```text
LODEON backend <-> browser <-> LODEON Customizer <-> provider or Ollama
  orchestration     relay       profiles/credentials     model inference
  tools/evidence
```

The browser relays individual model invocations and results. The backend keeps
prompt composition, task dispatch, the Tool Loop, Query handoff, SPARQL/MCP,
Follow-Ups, proposals and the mandatory final Answer Stage. The local service
executes model calls only. Model computation can be local without making the
server-orchestrated conversation private from the instance operator.

Personal brokers may combine local and instance model profiles from the first
release. The local management UI is part of the design from the outset.
Git transfer, hosted project parameter-editing forms, a browser secret vault,
multiple simultaneous service connections in one tab, provider token streaming
and a general runtime Package/plugin loader are outside this release.
Installed Brokers and Virtual Models retain their current behavior. Personal
targets require a client with the browser relay.

## Component Ownership And Future Scope

**LODEON Customizer** is the fixed component name. This user-created repository
owns the component, the current package-authoring plan and the personal model delegation release record.
Generic Core interface decisions stay in the independent lodeon-roadmap
repository; that repository does not duplicate Customizer delivery progress.

The Customizer is a small user-controlled local service for sensitive data and
explicitly authorized connections. Personal models are its first capability,
not its permanent product boundary. Future capability types may include Git
access and other sensitive user data. Each needs a typed operation and a
separate disclosure/permission contract; a model grant never implicitly grants
Git writes or access to unrelated data. No generic secret-read API is planned.

Future Git integration may use the user's local Customizer for credentials
and provider operations. The LODEON instance backend remains excluded from Git
credentials and transfer. This refines the earlier browser-only wording: the
user-controlled side may include both browser and Customizer. The exact Git
transport remains a future decision and is not implemented in this release.

The Customizer reuses one pinned Core-owned model execution artifact for
profile validation, provider adapters and completion normalization. Step 1
fixes the delivery boundary; Step 2 provides it without copying provider code.
Core does not depend on this optional repository. A complete local LODEON
instance is not required. Desktop delivery, model setup and operational evidence belong
here, not in a second model-only repository.

## Binding Contracts

### Local Setup And Configuration Editing

- Ship a self-contained native application. The user extracts the matching
  archive and opens the app. It starts a loopback listener, opens the local
  settings page and remembers the full instance URL. HTTPS is required except
  for HTTP on `localhost`, `127.0.0.1` or `[::1]`. Connection grants match the
  saved browser origin, including any non-default port.
- The desktop settings use the Core wordmark and Editor palette in light and
  dark appearances. The native filename is `LODEON Customizer` with the platform
  extension. A local development build replaces its app in the output folder
  after checking the archive. The default data directory ends in `LODEON-Customizer/data`.
- Retain a regular Package manifest and root `config.yml`. On first launch
  create the per-user `data/config.yml` and stable service identity in the
  OS user-data directory. The owner can select a different folder or reopen an existing configuration. Zero models is valid. Restarts and replacement of
  the app preserve personal files.
- Resolve `apiKeyEnv` from `data/.env` at invocation. The packaged
  defaults contain only public configuration. Build, sign and test each
  platform archive in a pipeline from one resolved Core commit. Public
  `latest` requires Customizer `main` and Core `main`. Developers test locally
  against their chosen Core checkout. The release matrix,
  user-data locations and browser review are specified in the [README](README.md).

- The text editor and the small local Customizer UI share one editable file,
  `data/config.yml`, and the Core Package resolver and schema. The local forms save the instance URL and create or edit personal model
  profiles, including the default selection, provider, generation, caching,
  limits and costs. A separate write-only form saves provider keys to
  `data/.env`. Forms also edit canonical broker policies and routed Markdown prompts. A save must retain
  unrelated YAML settings and detect intervening file edits before replacing
  them. Invalid edits leave the last valid configuration available. Rotating
  a key under the same name updates only the model credentials file. The UI
  can show whether a key is configured without returning its stored value.
- The local UI owns configuration edits. Hosted **Settings → Connect personal
  models** owns connection and selection. A model invocation grant conveys no
  administrative rights. Keep the shared connection service separate from the
  models capability so future capabilities can own their credentials and grants.

### Configuration And Target Identity

- Local YAML uses the existing model-profile contract, including provider,
  model, endpoint, generation, caching and optional description/cost settings.
  Personal model credentials resolve in the local model capability.
  No remote instance secret names, paths or configuration are resolved locally.
- The local service advertises a strict public catalog, never its raw YAML,
  credentials, environment-variable names or administrative configuration.
- Personal target references have an explicit origin and stable identity;
  installed and personal targets cannot collide or replace each other by id
  or label. Catalog composition is not Package/YAML composition.
- The backend explicitly permits delegation through an owned configuration
  contract and the existing authorization policy. Delegation cannot enable a
  disabled Assistant, bypass KG restrictions or enlarge operator resource
  limits. Core rechecks direct access to each instance model before a personal
  broker invokes it as router, worker or fallback. Local grants control
  personal targets. As in Core with authentication disabled, a local profile's
  `access.allowedGroups` is valid YAML and supplies no local authorization.
- A personal target works with zero installed models, without fabricating an
  installed default model. The Connect action remains reachable in that state.
- On connection, sort personal and instance targets alphabetically by display
  label. Select an available Customizer `assistant.defaultModel` immediately
  for the connected user. Project references do not contain the local service
  address, connection grant, provider endpoint or credentials.

### Two Independent Trust Boundaries

- The local user enters the instance URL. Only that origin may request an
  expiring model grant. A saved change invalidates prior connections. No
  operator-maintained user list, manual ticket or discovery step is required.

- Provider keys stay in the user-controlled service and go only to the locally
  configured provider. Neither the hosted frontend nor its backend receives
  them. Local connection grants remain between browser and local service.
- Backend invocation exchange is separately bound to the initiating browser
  operation and its existing authentication context. Correlation ids are not
  authorization. Isolation is required even when instance login is disabled;
  opaque short-lived operation capabilities must not enter traces or projects.
  They protect this transient exchange; they do not authenticate users or grant
  access beyond the existing central model/KG authorization policy.
- The service checks model identity, allowed origin, execution limits and
  permitted request fields. A browser invocation cannot override the configured
  endpoint, read secrets, administer profiles or issue arbitrary HTTP requests.
- The threat guarantee concerns the remote instance operator, not an attacker
  controlling the user's OS or desktop app. A permitted origin may
  attempt to abuse invocation authority; local revocation and call/token bounds
  remain necessary. Key confidentiality is not conversation confidentiality.

### Invocation And Lifecycle

- One provider-neutral invocation carries the selected target, existing task,
  complete prepared messages, offered Tools, effective supported generation
  settings and the request's execution bounds. It contains no provider secret.
- Preserve the existing task vocabulary and phase owners. Probe and Suggestions
  use the same execution transport without being relabelled as chat turns.
- The backend receives a validated normalized completion: text, structured Tool
  calls, finish reason, safe errors and available usage. It applies the same
  Tool validation and authorization as for hosted execution.
- Extend the existing HTTP/request lifecycle and gateway boundary. Prefer a
  bounded pending-call exchange compatible with the current HTTP stack; freeze
  the exact transport in Step 1. No ASGI rewrite, durable job database, generic
  event bus, second orchestration state machine or alternate Tool Loop.
- Bind each invocation/result to its operation, connection and call. Duplicate,
  stale, wrong-owner and post-cancellation submissions cannot resume execution
  or cause the same local invocation to be executed again.
- Timeout, cancellation, disconnect, tab close, logout and process restart
  terminate or expire outstanding work. Provider cancellation is best effort
  where supported; a late response never revives the operation. An already
  submitted provider request may still incur charges. No automatic replay of
  an ambiguously completed provider request is allowed.
- Connection loss is an explicit error, never a silent switch to an installed
  model or operator key. Catalog changes cannot retarget an in-flight call.

## Personal model delegation — seven release steps

### Step 1 — Freeze The Protocol And Verify Browser Feasibility

**Deliverables:** a small versioned contract for catalog, pairing/grant,
invocation, completion, error and cancellation; a field-level data-flow table;
canonical target identity, operator permission and anonymous-operation isolation
rules; the exact shared-runtime delivery boundary and HTTP relay design.

Use a minimal loopback counterpart to check real HTTPS-origin-to-local-service
communication before building the runtime. Cover CORS, Host/Origin checks,
local-network permission and mixed-content behavior. Record actual browser
versions and results against the supported-browser baseline. Any proposed
browser limitation is explicit, not an undisclosed reduction of acceptance.
Do not disable browser security or use an instance proxy as a workaround.

**Review:** inspect every transmitted field and the recorded successful browser
connection. Demonstrate that an unapproved origin cannot pair or invoke. The
prototype is intermediate evidence, not the completed feature.

**Prototype results, 2026-11-23.** Initial measurements used a disposable HTTP
counterpart. They establish browser behavior at that time. The current
[desktop browser check](tests/browser-connection.cjs) exercises the real
extracted app's local form and hosted connect, catalog and disconnect routes.

| Browser tested | Local transport | Observed result |
| --- | --- | --- |
| Chrome for Testing 158.0.8127.36, headless macOS | HTTP | Initial loopback permission was `prompt`. With permission denied no request reached the listener. After the per-origin grant, pairing and catalog returned 200. |
| Brave 1.100.58, Chromium 158.0.8127.42, headless macOS | HTTP | Same denial and success, with the engine reporting the permission state. |
| Playwright Firefox 142.0.1, Linux | HTTP | Pairing and catalog returned 200 in the default context. |
| Playwright WebKit 26.0, Linux | HTTP | Fetch failed with “Not allowed to request resource”. The listener saw no request. |
| Same WebKit build | HTTPS | Pairing and catalog returned 200 using a certificate for `127.0.0.1` signed by a CA trusted only inside the disposable container. |

The earlier prototype checked foreign, opaque and absent origins and an
unexpected Host. Browser permission and local origin approval are independent.
Linux WebKit does not establish Safari compatibility. The desktop app uses
plain loopback HTTP. A successful TLS experiment in the prototype does not
establish support in the shipped app. Release requires a normal hosted
connection in the actual browsers listed in the README.
For the focused check, use the [Customizer test setup](README.md#run-the-customizer-checks),
then run `python tests/run.py browser --case connection --app "/path/to/executable"`.
The default test browser is Chromium. Use `--engine firefox` or `--engine webkit`
with that Playwright browser installed in `build/qa/browser/browsers/`.

### Step 2 — Provide The Shared Runtime And Customizer Foundation

Separate only what is needed at the existing model gateway to reuse profile
validation, native provider preparation and completion normalization. Publish
one pinned, consumable Core runtime boundary for the independent companion;
keep orchestration and trace ownership in Core and preserve ordinary execution.

Freeze the public catalog projection, supported profile-field treatment and
strict result schemas. Secrets and raw provider exceptions are excluded before
they reach a browser/remote exchange. Resolve how local and operator execution
bounds combine, display restrictions and reject incompatible settings without
silent parameter rewriting. Do not change installed-model semantics.

Deliver the native archives, public Package defaults and per-user files
described above. Each native runner must start the extracted application,
check its local settings, preserve configuration, identity and keys across a
restart, and complete a real model HTTP exchange with the fixture. Tagged
Windows and macOS builds require native signing; macOS also requires
notarization. The five required targets are listed in the README. A tag
additionally requires normal desktop/browser review on each supported OS.

**Earlier evidence.** The shared Core runtime, strict catalog/result schemas,
ordinary Ollama execution and credential filtering were exercised in Step 2.
The former container distribution is retired. Its checks do not count towards
desktop acceptance. Desktop and browser verification are recorded separately.

**Desktop verification, 2026-11-23 (development archives, 0.2.0).**

| Archive or client | Observed result |
| --- | --- |
| macOS 27.2.1, Apple Silicon | Extracted app started, a second launch reused the service, local instance save and restart preserved personal files, and a real HTTP call to the keyed local provider fixture returned the expected completion. |
| Linux arm64, glibc 2.41, isolated Linux VM on Apple Silicon | The extracted Linux executable passed the same checks. |
| Brave, Chromium 158.0.8127.42, macOS arm64 | The browser saved the instance via the actual local form. A test HTTPS page on the approved origin connected, read the catalog and disconnected; a foreign origin was denied. |
| Firefox 142.0.1, Linux arm64 | The same browser check passed against the extracted Linux executable. |
| Playwright WebKit, Linux arm64 | The HTTPS page's loopback fetch failed with `TypeError: Load failed`. |
| Safari 27.2, macOS | WebDriver declined to open a test session because remote automation was disabled. Its connection to the app remains unverified. |
| Windows x64, macOS Intel, Linux x64 | Native CI jobs defined; those platforms have not been exercised in this checkout. |

The five package checks passed on both build hosts; 29 Core configuration
schema tests passed. The browser checks used a controlled hosted test page.
Release signing, the full native matrix and browser acceptance through the
production Settings client are pending. The Linux VM was a test environment;
users start the desktop executable directly.

### Step 3 — Implement The Backend Delegation Transport

The broker policy disclosure and personal default are approved. At connection time resolve mixed broker members against
local grants and directly authorized instance model profiles. An unresolved
or ambiguous member makes the affected broker unavailable. Implement the
request-local exchange at the existing gateway with bounded transient state,
owner validation, single-use result correlation and cleanup. Reuse current
phase/cancellation services; retain no completed-call database or server-side
personal profile registry.

Resolve public personal targets only for the authorized requesting operation.
The backend never connects to the user's localhost or accepts personal provider
keys. Add coded localized errors and enforce operator/KG policy independently
of anything reported by the browser.

Implement the corresponding restricted Customizer execution boundary with
locally approved exact origins, scoped connection grants, revocation and local
call/token bounds. Validate Host/Origin and reject endpoint injection,
secret/configuration reads and administrative operations from the hosted app.
Filter credential-bearing provider diagnostics before any response or log.

**Working-tree verification, 2026-11-23.** The real Core HTTP probe completes with zero
installed models using a neutral HTTP client. Headless Firefox 142.0.1 also completed
the exchange through ordinary same-origin browser requests. It received the prepared
`lodeon_probe_tool` schema with a 24-token output ceiling and returned a controlled
native Tool call. The Assistant reported the probe as available. This browser check
used a neutral counterpart and performed no provider inference. Core rejects a foreign origin, a missing
graph, the wrong token, a different session of the same user, mismatched calls and
duplicate results. Revoking graph access, logging out and expiry invalidate pending
authority. The local HTTP test covers connection from the configured origin, Host/Origin
checks, catalog and selected-broker disclosure, a provider fixture, replay,
early cancellation, budgets and disconnect.

**Decisions.** Local approval is the instance URL entered in the desktop app.
A personal routed broker supplies its own routing prompt using the canonical
local registry and Markdown file. The Customizer discloses the template only
on broker selection. Core validates and renders it for that router call.
Missing prompts block the affected selection; fixed-only brokers use no
template. Core requires no per-user routing prompt registration.

**Step 3 verification, 2026-11-23.** The package check loads a real personal
registry, exercises selected-broker disclosure over HTTP, and checks
missing-file behavior on reload. A Core HTTP probe exercises reservation,
the rendered request to a personal router, the returned selection, dispatch
to an authorized instance worker, and the final probe result. Provider
responses in this check are controlled. All five package checks and 77
focused Core checks passed, including an ID collision with a hosted prompt
and the expanded input limit. The extracted macOS arm64 development archive
also served the configured mixed broker and disclosed its owner-supplied
prompt only on selection. Step 3 is complete at the transport boundary.
Step 4 delivers the hosted connection, catalog composition and selection UI.

**Review:** a neutral browser counterpart completes a request. A second user,
anonymous tab or wrong operation cannot read its model input or submit its
result. Duplicate, expired and cancelled replies are rejected. Ordinary
installed-model requests and protected graph access retain their behavior.

### Step 4 — Add Connect Personal Models And Catalog Composition

Use the existing hosted Settings/menu/modal patterns for connecting to the desktop app,
connection status and disconnect. Local editing belongs to the
Customizer. Store active grants in tab memory, separate from project data.
Reconnection uses the currently saved instance origin. A compatible service/protocol is checked
before its public catalog is accepted. Connecting/catalog discovery performs
no model inference.

Compose installed and personal targets in the existing selector and Model
information view, with unambiguous source, combined alphabetical ordering
and immediate application of an available personal default.
Retain a stable personal selection in the project contract without a grant or
service address. Only one personal service is connected per tab initially;
separate tabs/origins have independently scoped connections. The action must
work when the instance has no installed models and remain unavailable when the
operator disables this capability.

Document native startup, local Ollama, browser permissions, reloading and
revocation. Use the saved instance and fixed loopback address.

To review the proposed local UI, change a model's temperature, save, and
inspect its existing profile in `data/config.yml`. Then edit that value by
hand and reopen the form. It must show the value from the file.

**Review:** pair, inspect/select an actual local offer, disconnect and reconnect.
Verify same-label collision handling, zero-installed-model operation, keyboard
and narrow-layout usability, policy rejection and absence of secrets in
browser-visible catalogs and saved projects. Customizer startup and pairing
are reviewed from this repository.

**Step 4 implementation and review, 2026-11-23.** Settings connects explicitly
to the v1 service and accepts a validated public catalog. The Editor preserves
a disconnected selection, applies an available personal default and disallows
unresolved broker members. Project and kept-chat model IDs use the existing
Core representation of the public target. The local management form reads and
updates an existing YAML profile's temperature with conflict detection.

Brave (Chromium 158.0.8127.42, macOS arm64) exercised the actual Editor panel
with a controlled HTTPS page, zero installed models and the extracted macOS
arm64 development archive.
Keyboard pairing at 390 px, model information, default selection, disconnect
and reconnect passed. The only loopback requests were connect, targets and
disconnect. A local form save changed the temperature in YAML and a manual
file edit appeared on reopening the form. Editor tests cover same-label
targets, ambiguous workers, denied access, invalid catalogs, late grants
and restoring a disconnected project selection. All 771 frontend tests, six
Customizer tests and the Editor lint, format and type checks passed. The
archive also passed the existing startup, restart and provider fixture checks.
The cross-platform release
matrix and the invocation workflow are separate acceptance items.

### Step 5 — Complete The Existing Assistant Workflow Through Delegation

Wire chat, mandatory Query handoff, retries, proposals and the tool-free final
Answer call through the same delegated model boundary. Native structured Tool
requests return to Core; Core executes the authorized SPARQL/MCP request and
supplies canonical evidence to the next delegated call. Complete Probe and
Suggestions through their existing owners. No domain-specific repair prompts,
limit increases or changes to existing follow-up decisions.

Connection/catalog identity must participate in probe-cache applicability;
one user's or an earlier connection's successful probe cannot certify another.
Use the existing Core broker dispatcher for personal mixed brokers. Verify a
personal broker using a local worker and an authorized instance worker, and
the denial of an instance member the user cannot select directly.

**Review:** a real local Ollama model completes a question, structured query
handoff, real Core-executed SPARQL result and final answer. A controlled native
keyed-provider fixture verifies the same transport and secret boundary without
paid inference. Check explicit Probe, Suggestions and a normal Node proposal
using the same established workflows. Model quality failures are recorded as
such, not repaired with new Core heuristics.

**Step 5 implementation and review, 2026-11-23.** The Editor drives the existing
Core exchange for personal chat, probe and suggestions. It binds status and stop
requests to the chat operation, cancels pending calls on disconnect, validates
returned envelopes and keeps local grants separate from Core operation tokens.
Personal probes bypass the shared cache. Connecting and opening an imported
personal selection start no inference.

Brave (Chromium 158, macOS arm64) ran the Editor panel and session controller
on a controlled HTTPS origin with the extracted native app and an isolated
Core configuration. With zero installed models, local Ollama `gemma4:12b`
completed plan → query → plan → answer. Core executed `run_sparql_count` on
the running KVKG QLever. The final answer and an independent SPARQL count
both gave 32,897 triples. A follow-up produced a `propose_sparql_node`
proposal for the same query. A local keyed provider fixture passed the native
Tool probe and returned a suggestion. A second Core configuration exercised a
personal broker whose local router chose a directly authorized instance probe
worker. Core tests also reject unauthorized members. The HTTPS test origin and
keyed providers were controlled. Ollama and QLever were real.

### Step 6 — Verify Provenance, Persistence And Failure Boundaries

Reuse existing model-call provenance, usage, readable trace/report preparation
and kept-chat structures. Record personal execution origin without connection
secrets, count each model invocation once and keep relay traffic out of Tool
counts. Metrics reported by the companion are not independently verified
provider billing; missing values stay unknown. Preserve per-task attribution.

Exercise project reload and ZIP import/export: selected personal references and
historical evidence survive, live grants and service addresses do not travel.
Unavailable references remain visible and require explicit reconnection or
model selection. Import never pairs, invokes or silently substitutes a model.

**Review:** inspect a representative readable report and actual ZIP roundtrip.
Check disconnect during a call, local service stop, timeout, duplicate/late
reply and logout/revocation. Inspect both sides' errors/logs and Core artifacts
for a controlled sentinel secret. No new secret is supplied for these checks.

**Step 6 implementation and review, 2026-11-23.** Core records the actual
execution source for the worker and router. The activity card, readable chat
export and Analyzer show the origin of personal usage. A call with missing
token figures still counts once. An incomplete token sum remains unknown.

On macOS arm64, Brave and the native app completed a real KVKG count using
Ollama. The readable Analyzer report contains four personal model calls
(plan, query, plan, answer), 13,198 reported tokens, one executed
`run_sparql_count` and a result of 32,897 triples. The retained conversation
was exported with its readable Markdown in a named project, imported into a
fresh browser session and reloaded from IndexedDB. Model choice, model calls
and Tool evidence survived. Import and reload issued zero pairing or inference
requests. Stopping the native app during a controlled keyed provider request
produced `assistant.delegation.connection_failed` after one invocation.
Focused checks cover disconnect, logout with an outstanding call, deadlines
and rejection of duplicate and late replies. The controlled credential was
absent from the reviewed logs, Core traces and decompressed project/report
archives. The native release matrix belongs to the final acceptance.

The broader Python architecture check also identified two findings already
present in committed Core. The shared wire validator has an inline typing
suppression for the jsonschema import, and the MCP SPARQL module inventory
omits the tracked diagnostics module. Resolve these before freezing the
inputs for consolidated acceptance.

### Step 7 — Consolidated Acceptance, Documentation And Closure

This section records the earlier personal-model release plan. Step 13 above records the final acceptance of the public `latest` builds. Tagged releases remain optional.

The Assistant's connection dialog links to this package's GitLab Pages download
site and the Customizer chapter in the LODEON User Guide. The download page
offers all five rolling archives, SHA-256 checksums, the bundled Core revision
and the download assets of published GitLab releases. The Pages job runs
after archive acceptance on the default branch.
The GitLab RLP push mirror supplies the Customizer commit to GitHub Actions.
GitHub resolves GitLab Core `main` once and builds and smoke-tests all five
native archives. A successful run triggers ordinary untagged GitLab import
jobs. Each import checks the workflow, ref and commit. Publication requires
five archives from the same Core revision. Routine `main` builds refresh the
existing GitLab download links automatically. The README owns release setup and retries.

**Verification, 2026-11-24.** Both Actions workflows passed actionlint and the
GitLab configuration passed schema validation. Local CI fixtures exercised
the five imports, checksums, tag selection and rejection of a superseded ref,
failed build, wrong commit and mixed Core revisions. A Linux ARM64 rolling
archive built against public Core `f7a3d052` passed all ten Package tests,
extracted first launch, setup, restart and a provider request.

The [first hosted run](https://github.com/digicademy/lodeon-customizer/actions/runs/45467624073)
passed on Windows x64, both Linux targets and macOS ARM64. The Intel Mac
packaged the app and passed first launch. Its restart probe stopped on a TCP
connect timeout. The smoke test now retries short readiness requests within
the existing 60-second startup window. An extracted Linux ARM64 archive
passed with a timeout injected on restart, and a persistently unreachable
service failed at the deadline. A successful hosted Intel restart and
signed-out downloads from GitLab remain to be verified.

The Linux launcher restores the caller's library search path for desktop
programs. A KDE report traced the failed browser launch to `kde-open` loading
the app's bundled `libstdc++.so.6`. The Linux archive check now exercises
automatic browser opening on first and repeat launch and inspects the URL and
library path received by a stand-in browser executable. The earlier ARM64 archive
failed this check. The corrected ARM64 archive passed it, the provider smoke
test and a separate settings-folder check using a stand-in `kdialog`. A
graphical run on the affected x64 KDE system is still pending.

The tagged pipeline publishes the five reviewed
archives and verification files in the Generic Package Registry. Release
acceptance still requires a successful tagged run, recorded native browser
reviews and anonymous access to the published downloads.

Run one bounded final acceptance from committed, unchanged Core, Documentation,
Roadmap and Customizer inputs; record revisions and statuses before/after using
strictly read-only Git commands with optional index refresh disabled.
Complete the applicable central suite and relevant dependency/image security
checks once, with required rebuilds for changed dependencies or images.
Customizer checks remain repository-owned. Do not repeat full acceptance at
every step or introduce a new test platform.

Use a real browser connection, the extracted desktop app and Ollama for the
complete backend–browser–local-model–SPARQL–final-answer workflow, including an
instance with zero installed models. Verify a controlled keyed-provider path,
connection lifecycle and project ZIP roundtrip. Check that Core starts and
works without the optional service and that existing installed models and
headless Virtual Models retain their contracts. No paid provider campaign or
automatic model downloads are included.

Synchronize Core operational instructions, actual human-facing Documentation
and this roadmap; reference the Customizer's own delivery evidence. Mark each
repository's actual outcome, including unresolved browser/model limitations.
Closure requires the complete workflow, not only protocol/unit tests or a
manually assembled intermediate path. Only humans create repositories, write
Git state, commit, merge and deploy.

## Efficiency And Scope Control

Reuse focused tests while developing; add cases only for new invariants or
observed defects. Retain one neutral protocol counterpart and a small
deterministic provider fixture. No broad model matrix, benchmark campaign,
semantic judge, new Broker policies or unrelated refactoring. After each step,
report the changed behavior, relevant check results, remaining limitations and
the next step. Do not claim unexecuted acceptance or silently broaden scope.

The broader concept baseline in the independent lodeon-roadmap repository,
assistant-project-settings-personal-models-and-git.md, continues to record the
settings and Git boundaries. This plan supersedes its original personal-key
handling for the selected release scope only. The corresponding generic Core
interface is recorded there in assistant-personal-model-delegation.md.

Preserve the existing Core Model Task, Query Handoff, mandatory Answer Stage,
Configuration and Access Control contracts except for the explicitly agreed
generic extensions. Their canonical records remain in lodeon-roadmap; this
repository does not duplicate them or introduce a second implementation plan.


### Desktop review additions

Open a new folder, save a model and a mixed broker, switch back to an existing folder, then restart and verify the selected path. In a connected tab, load the available instance models into the desktop list. Save a personal temperature or top P, reconnect and inspect **Model information**. Verify direct hosted execution and a personal broker with a hosted worker. Clear the fields to inherit instance defaults again. Source-level acceptance on macOS covered selecting a hosted model, saving a personal sampling value, composing a broker, saving its prompt and restoring a settings folder in Brave at desktop and mobile widths. The loopback tests also cover restarting with a saved folder and with that folder unavailable. Core verified a direct installed provider call and a hosted worker in a mixed broker with per-operation sampling. Native archive and platform file-picker review remain part of final desktop acceptance.

Personal and instance models now have separate panels. Local removal clears a
matching personal default and checks broker references before saving. Instance
rows offer sampling settings. Each broker task has draggable worker or candidate
and fallback areas, plus keyboard controls. A Brave desktop check exercised
dragging, removal, ordering, saving and reopening a mixed broker, and the layout
at 320 pixels. The existing broker policy and delegation wire format are unchanged.

The native build compiles the selected Core Editor's Tailwind stylesheet with its
locked PostCSS tools and bundles the Editor's day/night toggle. The header uses
the Editor action buttons and puts the instance label before the URL input at
every width. Models and Local package share one heading baseline on desktop.
Browser review compared the live Editor's New and Import controls with Save
and Quit. All four measured 38 px high with 12 px horizontal padding and an
8 px icon gap. Checks covered 320–1440 px, switching themes, reloading,
opening model and broker forms, and saving the instance from the header.

Field labels have expandable help and descriptive
text areas span both form columns. Broker hints appear beneath selected
members. New task assignments require an explicit choice in the form and on
submission. The package checks cover rejected empty fixed and routed tasks.

### Portable local packages

The selected directory is an installable LODEON package. Local package edits the manifest ID and version. Canonical model YAML and routing prompts are shareable. Root `.env` and `.data/customizer.yml` stay local under the existing Core assembly exclusions. Reload reads the disk configuration and revokes the previous grants. The desktop header shows whether any grant is active for the saved instance.

Verification against the regular Core assembler covered a generated single-model package and the same package with a routed broker and its Markdown prompt. Both resolved with the configured default and excluded the private state and credentials. A local Brave session exercised manifest editing, disk reload and both connection transitions at widths from 320 to 1440 pixels.

### Desktop help and saved sampling settings

Help beside the day/night switch contains an offline setup guide and the build identity baked into the native archive. Published builds identify the workflow run and attempt, app version, channel, platform, UTC build time and the two source revisions. The archive smoke check compares the displayed values with that build’s inputs. The header uses the Editor’s Ready badge for a connection. Instance rows mark saved sampling overrides with **Customized**, including an explicit zero. A Linux ARM64 rolling-channel test archive with fixture CI metadata passed the extracted-app build identification, restart and provider checks.

Reset settings clears only the selected instance model’s local sampling values. The existing grant immediately returns the remaining overrides.

## Knowledge graph design and earlier work

### Knowledge Graphs

Graph authoring uses the open package. Existing discovery supplies the session-authorized instance list. ZIP/folder import supplies published sources. The [current implementation sequence](#implementation-and-review) covers both the accepted desktop design and using saved personal graphs in the connected Editor.

| Form section | Contents and ownership |
| --- | --- |
| Profile | Stable ID, label and optional full-width description. Write the existing `knowledgeGraph.profiles.<id>` structure in the selected settings folder. A story selects a graph by reference. Instance-wide defaults, visibility and access stay with the operator. |
| SPARQL and context | Endpoint, GET or POST, Assistant schema JSON and an explicit ordered ontology file list. Select files relative to the settings folder, validate their contents and report missing references before enabling the profile. Personal endpoint credentials, if needed, require a separately defined local credential reference. |
| Assistant and search | Optional prompt registry, follow-up registry and competency questions. Expose the existing full-text settings for QLever and Virtuoso when enabled, including tools, limits, language, score, query guidance and reidentification patterns. |
| Editor tools | Optional visual query builder Turtle configuration under `nodes.sparql.profiles.<id>` and Graph Explorer settings under `nodes.graphExplorer.profiles.<id>`. Use the current Node schemas for labels, traversal, display and popups. |
| Instance-owned features | Existing graph access groups and external MCP allowlists belong to the instance. A personal definition cannot grant either. Report any unsupported or unresolved dependency when opening an existing profile. Only bind optional external tools where the instance already authorizes the same tool and its parameters. |

#### Existing local graph editor

The desktop already creates, edits and removes graphs in the local package, selects a package default and accepts a schema and ordered ontologies or existing resource paths. The initial review covered an explicit endpoint check, save and reopen, and assembly with optional ontologies. The following notes record that earlier implementation and its checks.

#### Curated profile authoring

The existing local designer edits the curated profile source and generates its derived files. The graph connection can be saved alone. A separately saved curated profile supports hand entry, ontology declarations, path previews and read-only queries. Its class and field controls cover translated labels, multiple source classes, recursive paths, search datasources and widget/constraint settings. Saving a new curated graph registers both outputs. A stale tab must reopen before saving.

The inventory covered 11 profile sources with 183 class entries and 466 property entries, 11 Assistant schemas and 10 existing Sparnatural files. It included AGATE, Culture Portal, DBM, GeMeA, KVKG, Mendelssohn, MIMO, N4O, R2DDR2, RISM and NFDI4Culture Data Stories. The MIMO graph ID differs from its folder name. Culture Portal originally supplied only an Assistant schema. Its new Turtle stays available in the package without enabling the visual builder. FactGrid uses its own `model.json` generator for additional artifacts and remains independently maintained.

Comparing generated artifacts with the shipped files reproduces the Assistant data across all 11 sources. The new Culture Portal provenance additionally names the Turtle file. Relevant differences in Turtle include the missing MIMO namespace declaration, the DBM search query's literal escaping, KVKG list widgets and R2DDR2's explicit ordering, optional matches and number widgets. Explicit source settings govern regeneration. On the first edit of an existing all-class layout, the designer carries that convention into the optional source setting `defaults.shapeScope: all`. Both outputs can then be rebuilt from the YAML alone.

Verification on disposable package copies covered opening, editing, saving and reopening all 11 YAML sources. Compiling each saved YAML on its own reproduced its Assistant JSON and an isomorphic RDF graph. The ordinary Core registry assembler accepted both an endpoint-only package and its curated counterpart. The 14 desktop checks passed. Chromium exercised ontology drag-and-drop, an explicit target-class connection, a live preview against a local test endpoint, save and reload, and a narrow viewport. The macOS arm64 test build also passed the designer workflow from the extracted app.

#### Earlier automatic graph canvas (superseded by Step 4)

The earlier canvas generated cards from a bounded endpoint sample. Step 4 replaces that entry point with offline graph creation and author-selected questions and connections. Explicit endpoint tests still use the HTTPS client’s default trust roots and packaged CA bundle.

The GND endpoint reproduced a certificate-chain failure with the previous desktop Python transport. Chromium on the updated local service verified creating and saving this graph from its URL, moving cards, connecting a field by dragging, saving and reopening, tray drag and a narrow viewport. The regular Core assembler accepted the resulting package.

#### Graph-independent, question-guided profile authoring

**Earlier design record.** The following layout and labels belonged to the earlier question-guided editor. The [accepted interactive reference](#binding-design-reference) defines the final views, navigation and wording. The graph-independence and resource-ownership requirements continue to apply.

**How the interface gets its text**

| What the author sees | Source and behavior |
| --- | --- |
| Heading of an open item | Use the selected question wording, the authored scenario name or the prompt's own Markdown heading (fall back to its ID). For a directly opened connection show **{starting term} → {named connection}**, using the actual destination or predicate if the connection is unnamed. Keep the selected question visible while working on its connections. Opening any view requires no model call. |
| Navigation, help and empty states | Use English interface labels such as **Questions people ask**, **Follow-up behavior** and **Instructions**. An empty graph opens with its label and **What should someone be able to ask?** |
| Graph title, connection and terms | Display the current draft's profile title or configured graph label. For a term, prefer its profile label, then an available ontology label, then a declared prefixed name or full IRI. Preserve the language and exact identity of the source. |
| The research question | Display the author's input or the question they selected from the active package. When model assistance is requested, show generated wording as **Model suggestion** with its source context. Only an explicit acceptance makes it the current question. An empty question field invites the author to write one. A path label alone does not determine a research question. |
| Suggested steps, reasons, conditions and model-check findings | Derive displayed values from the active draft, identified source evidence or recorded comparison. Label model interpretations as suggestions. If the evidence does not establish an interpretation, let the author clarify it. |
| Package review | Derive resource names, file paths and effects from the active package registrations and the actual compiler output. |

Production UI, translations, help examples, prompt templates, defaults, branching logic and evaluation rules must contain no use-case-specific names, questions, IRIs, predicates, model IDs or expected answers. Standard RDF vocabulary and LODEON's public configuration grammar remain legitimate implementation inputs. Illustrative content belongs in external use cases, design mockups and acceptance evidence. The implementation must run with neither reference package installed.

**Design validation with external use cases.** Culture KG and RISM are exclusively examples for reviewing the generic design. Their identifiers, routes, questions, model choices and expected results below belong to those checks.

The November 2026 design check compiled a new Culture path in memory and verified its full sequence in both outputs. The checked-in RISM profile reproduced its published JSON and RDF. Changing Assistant guidance alone produced identical Turtle before and after compilation. The shipped RISM reference query on constructed records returned the two dedicatees and excluded the performer. Separating the role from the person introduced the performer as a false match. These checks use local package sources and constructed examples. Live endpoint results and desktop usability remain separate acceptance evidence.

The English model-check mockups use observed local Ollama results. Each graph had one question and three independent runs of `qwen3.8:27b-mxfp8` with fixed settings (temperature 0, seed 42), a structured SPARQL output field and the same compact vocabulary. Only the added guidance varied. Evaluation ran the returned queries on local constructed RDF. For Culture KG, the baseline and the first hint each returned two correct portal/item pairs plus two from another container. The revised hint about typing the portal returned exactly the two expected pairs. For RISM, the baseline and the first hint each returned zero of the two expected people. Guidance spelling out the section paths and person type recovered the direct dedication and its two institutions. The generated query still omitted the material-group branch. A partial result must show which case was missed and let the author revise the guidance.

## Story Git sync

**Status.** Complete. The author accepted Step 7 and closed the work package on 5 December 2026.

**Stories** sits between **Knowledge Graphs** and **Files**. Its landing page is a collection of story tools. **Git sync** is the first tile and opens its own view with the connected Editor’s stories, repository setup and manual push and pull. The Editor supplies the same working copies as its story picker, including closed stories, and applies reviewed updates to browser storage.

A story can have one Git destination. **Sync settings** manages its provider connection, repository, branch and folder. Several stories can share a repository and branch in separate folders. The destination stores the chat choice and optional outputs. The Customizer tracks the last common revision separately for each browser’s copy of that story. Opening a story from Git requires a separate choice to bind it for subsequent sync. The local app communicates directly with the Git provider. Credentials live outside story files, package configuration and logs. The instance backend receives no Git credentials, repository metadata or sync payloads.

### Chat settings for each destination

**Include saved chats** starts **off** for each new destination. Changing its provider connection, repository, branch or folder requires a fresh opt-in. The setting governs both push and pull. A preview identifies the destination and whether saved chats and their tool evidence are included. Only chats retained by the Editor are eligible.

| Choice | Push to Git | Pull into the Editor |
| --- | --- | --- |
| Off | Use the existing chat-free project projection before serializing. Omit saved chats and their tool traces from the project JSON and omit generated chat files. | Apply the story and its assets. Preserve the Editor’s local chats, their evidence and retention setting. |
| On | Include retained chats and their persisted evidence in the canonical project and generate the corresponding chat files using the existing export logic. | Review and apply the included chat state with the story. Show any replacement or removal of existing saved chats before confirmation. |

Switching the setting off performs no write. If an earlier sync included chats, the next push preview shows their removal from the new revision, including previously generated chat files. Earlier commits retain their contents. Project Knowledge and material deliberately inserted into the story follow the existing project export rules.

### Optional files on push

The editable project, Markdown and owned assets are the base transfer. **Sync settings** offers two independent additions, both off for a new story:

| Selection | Files in the story folder | Use |
| --- | --- | --- |
| HTML website | `site/index.html` and the page’s local assets under `site/` | Copy the contents of `site/` to a static web host. The site contains the authored story. Saved chat history and tool traces stay outside the site. |
| Downloadable story ZIP | `story.lodeon.zip` beside the site directory | Reopen the editable project with the Editor’s standard ZIP importer. The archive follows the same chat choice as the repository’s project file. |

Selecting both keeps the site independently deployable and the editable archive separately shareable. Pull uses the canonical project and assets. Turning an output off shows which previously generated files the next push will remove. A Git push writes repository files. The author or their hosting setup decides when to publish them. Static hosting requires access to the chosen host and works without instance publishing permission. The [design proposal](design/story-sync/connection.md#portable-outputs) records the current renderer boundary and the acceptance criteria for a portable website.

### Implementation and acceptance

| Step | Deliverable | Review before proceeding |
| --- | --- | --- |
| **1. Agree the screens** | Mock up **Stories → Git sync**, repository management, one settings form per story and sync review. | Navigate from the Stories hub. Review two stories sharing one repository in separate folders. Try the chat, HTML and ZIP choices and the simulated connection states. |
| **2. Show the connected Editor’s stories** | The normal Editor–Customizer connection automatically shares the stable ID and title of every saved story in the Editor’s picker. The Editor opens a grant through `/v1/connect` and exchanges authorized lists through `/v1/update`. | Connect with model and graph customization disabled. Two saved stories, including a closed one, appear automatically. A rename keeps its ID. Disconnect or end the authorized session and verify its titles disappear. |
| **3. Configure repositories and destinations** | Add, test and remove local Git connections. Use one **Sync settings** action to set, change or remove a story’s repository binding and configure its outputs. Reject overlapping folders on the same repository and branch. | Reopen two stories bound to sibling folders after restart. Each retains its own settings. Changing the binding resets chat consent. Unlinking preserves the story and Git files. |
| **4. Preview and push one story** | Build one consistent snapshot, reuse the Editor’s standard ZIP serialization and generate the optional single-story site locally. Preview file and chat changes before writing story-owned files against the reviewed branch head. Compare content independently of export timestamps. | Inspect raw files, the reopened ZIP and the website at a subpath on a separate static host. Test all four HTML/ZIP combinations, chat inclusion and removal, unchanged repeats and preservation of unrelated files in the repository. |
| **5. Pull and open from Git** | Validate the chosen revision with the existing project reader. Apply story and assets together to the bound ID. Refresh an open story, preserve the current selection when updating a closed one, and protect edits made since preview, including in another tab. **Open story from Git…** supports a fresh browser. The canonical project JSON supplies the editable story. | Restore text, an interactive node and an image. Repeat a pull with chats on and off, including private chats that exist only in the browser. Invalid or incomplete input leaves the working copy intact. |
| **6. Complete Sync and Sync all stories** | Use each story’s last common content to propose push, pull or up to date. On first sync, preview a push into an empty folder or ask which existing version of the same story to use. An occupied folder with a different story requires another folder. Review divergent edits, recheck both ends and record the outcome per story. | Mix a push, a pull and a conflict. Complete only the approved transfers. Verify sibling folders on the same branch keep independent content, and retries preserve completed transfers. |
| **7. Accept and document the release** | Verify a roundtrip with the agreed provider on a user-supplied test repository, update the User Guide and protocol, and run the existing native release checks. Keep implementation and delivery evidence in this work package. | A second browser opens the synced story, changes it and returns it to the first browser. Verify both chat policies, a revoked credential, independent ZIP roundtrip and absence of Git data in instance requests and traces from the sync. Confirm the native builds can use the chosen credential storage. |

### Step 1 design accepted · 4 December 2026

The [mockup sources](design/story-sync/) extend the approved desktop design. From the Customizer checkout, run `python3 design/story-sync/build_preview.py` and open `build/story-sync/index.html` in a browser. The preview starts in **Stories**, uses sample data in the tab and resets on reload.

1. Select the **Git sync** tile. **Harbour collections** and **Music manuscripts** use different folders on the same branch of **Public stories**. The gear opens **Sync settings** for any story. The **i** beside **Editor stories** explains both row actions.
2. Select the two arrows beside **Harbour collections** to review its sync. Its sample push includes a website and a ZIP with chats off. Change either output under **Sync settings** and review the new file list. Enable chat sharing and check which output will contain the saved conversations.
3. Use **Sync all stories** to review a push, a pull that preserves local chats, and a conflict. **Repositories** manages reusable connections. For design review only, the footer link **Simulate connection** switches between authorized, disconnected and unavailable examples.

The [connection design](design/story-sync/connection.md) specifies story discovery and the later read and apply operations. GitLab over HTTPS and optional native credential storage were approved for Step 3.

**Mockup verification.** Interaction checks on the assembled preview covered the Stories landing page and the Git sync view, one settings action per row, shared repositories with sibling folders, rejection of nested folders, chat consent reset, website removal, ZIP chat inclusion and batch review. All transfers and credentials in this review are simulated.

### Step 2 verification · 4 December 2026

An authenticated Chromium session connected to a local test instance with both model and graph customization switched off. The first update contained only the IDs and titles of the two saved stories, including the closed one. Renaming the open story updated its existing row under the same grant. Disconnecting cleared the desktop list. A second authenticated run with both permissions enabled supplied the installed model, graph and both stories in one update. The desktop displayed all three lists. All 61 desktop tests passed, including authorization, partial roster replacement, empty and unavailable story lists, and grant expiry. Editor tests verified that a failed story update leaves an in-flight model call available to complete. Git destinations and transfers belong to the following steps.

### Step 3 verification · 4 December 2026

Open **Stories → Git sync → Repositories**, add a GitLab HTTPS URL and use **Test access** to list its branches. Save it, then use a story’s gear to select its branch and folder. Saved chats, HTML and ZIP are independent choices. Destinations survive restart. Changing the destination or reconnecting with a token whose previous identity cannot be verified clears chat permission for the affected stories.

All 81 desktop tests passed. A browser check configured two stories in sibling folders, rejected a nested folder, restored the settings after restart and exercised unlink and removal. The public GitLab RLP project advertised `main` over HTTPS. The macOS arm64 test archive passed launch and restart. Its packaged app also read two branches from an authenticated local Git HTTPS server. Automated checks used isolated credential stores. Step 7 records the native credential storage results for the released apps.

### Step 4 implementation and verification · 4 December 2026

The Editor can capture a selected story as an ordinary LODEON archive. Chromium reopened four archives using the standard project importer: one open and one closed story, each with chats included and excluded. The open story included its pending edit. Capturing the closed story kept the open story and its pending edits in place. The archives contained the selected story’s media bytes, and the chat setting governed both the project JSON and the separate chat files.

The [three approved decisions](design/story-sync/connection.md#approved-single-story-push) are implemented. The arrows beside a configured story open its actual Git change list and chat choice. The desktop captures that story again before confirming, compares the reviewed branch head and sends only the agreed file changes. The first push records the name and email for its local credential. A confirmed commit can be recovered after an interrupted response or local save by checking its exact commit ID on GitLab.

Checks covered all eight combinations of saved chats, website and ZIP, repeat previews with new export timestamps, and protection of unrelated or externally changed files. Chromium loaded the standalone page at another host path, decoded its local image and displayed a saved SPARQL row using only the page’s own resources. Git protocol checks exercised accepted and rejected updates with recorded-format responses. A live read of GitLab RLP verified branch access. Step 7 records the end-to-end check using the author’s GitLab repository.

The macOS arm64 test build passed all 96 desktop checks. Its extracted app passed first launch, setup, restart and provider invocation. The 22 focused Editor checks covered the connection and the standard story capture. In Chromium, the actual sync dialog rejected a closed story edited after preview. A fresh confirmation produced nine files including one opted-in chat, a website and the Editor ZIP. The repeat preview showed **Up to date**. Both tabs used the actual roster and binary archive exchange, with a simulated account check and Git destination.

The current in-memory desktop reader accepts up to 64 MiB of expanded story files. Larger media stories remain an open scope decision for Git sync. The Editor’s ordinary ZIP export uses its own implementation.

### Step 5 · Pull and open from Git

The source is one reviewed commit, the canonical `project.lodeon.json` in the selected folder and the media it lists. Edited Markdown, chat transcripts, HTML and downloadable ZIPs are exports. The Editor validates the project and media before applying them together.

- **Pull a linked story.** Review the changes in the existing **Review sync** dialog. Keep the story ID and any other active story. With chats off, preserve the Editor's saved conversations, tool evidence and retention setting. With chats on, disclose the effect of replacing the local conversations.
- **Open in a fresh Editor.** Use **Repositories → Open story from Git…**. Opening requires an absent story ID. Importing chats is a choice for this copy and starts off. A new story starts unbound. If the Customizer remembers a destination for this ID and deployment, the preview shows it separately from the import source. Opening preserves that destination, its chat permission and its sync history.
- **Connected workflow.** The existing change poll wakes the tab that supplied the displayed list. That tab downloads one archive from the local service, prepares the preview and applies it only after confirmation. A second tab holding the same story pauses both stages. Switching that tab to another story or closing it releases the working copy. See the [three decisions](design/story-sync/connection.md#approved-single-story-pull).

The local reader retrieves the selected project JSON and the media it declares at the reviewed revision. It uses Git's filtered reads and reports when a server cannot retrieve a single story this way. The Editor can prepare the resulting archive, show how many local and incoming chats are involved, and apply the story and its media together. It checks the stored story and the actual media bytes again at confirmation.

Seven Chromium checks exercised archives produced by the reader from Git protocol fixtures. They restored an image and a saved interactive SPARQL result, preserved or replaced chats as requested, kept a different open story selected and rejected incomplete or stale imports. A separate read against GitLab RLP verified retrieval of a single file by object ID.

The connected desktop and Editor click-through used a real loopback grant, browser storage and Web Locks with a local account-check fixture and recorded-format Git responses. It covered a confirmed pull into a closed story, a fresh open with chats included, refusal of a duplicate ID and a restore from a different folder with chats off and its original binding retained. A second tab opening the story after preview stopped confirmation. In a separate two-tab check its unflushed edit survived; closing it or switching stories allowed a fresh preview. Step 7 records the live GitLab roundtrip and cross-platform release acceptance.

The macOS arm64 test build ran all 107 desktop tests. The extracted app passed first launch, local setup, restart and provider invocation. In Core, 56 focused Editor tests and the production build passed. A repeat of the push click-through covered stale preview rejection, nine reviewed files and an unchanged second preview.

### Step 6 · Review one story or sync several stories

The two arrows beside a story and **Sync all stories** use the same review. Each linked story is compared with its last common content. The review shows the direction, destination, file changes and effect on saved chats. A conflict starts on **Skip for now**. Choosing the Editor version previews a push. Choosing the Git version previews a pull. A first sync with an existing copy of the same story also requires a choice.

Selected pushes share a commit message and use the author saved for their Git credential. The desktop rechecks each selected story separately. A confirmed push advances the expected branch revision for sibling folders. An external change requires another review. The result lists completed, skipped and failed transfers. Reopening the review compares against the last successful transfer for each story.

The connected Chromium check used three story folders on one simulated GitLab branch. One confirmation pushed the Editor change, pulled the Git change and skipped the conflict. After a second review, only the conflict needed a transfer. Its HTML and ZIP contained the chosen version. A separate branch change after review stopped the affected push. Retrying preserved the unrelated file and all three stories then showed **Up to date**. The browser reported no JavaScript errors or external requests. The single-story check also confirmed that reopening from a different source shows and preserves the earlier destination.

All 117 desktop tests passed against the packaged Python modules on macOS arm64. The extracted app passed first launch, setup, restart and provider invocation. Step 7 records the two-browser roundtrip against the author's GitLab test repository and the release builds' credential storage checks.

### Step 7 · Release acceptance

The author supplied a GitLab test repository. Use a short-lived credential with `write_repository` access to an existing test branch. Enter it in the local Customizer. The author confirms each live push in **Review sync**.

The author confirmed a successful live push of **An Italian Data Journey** to the private GitLab repository after reviewing its media, website and ZIP with chat sharing off. An earlier push was declined. The review dialog now shows the transfer in progress as soon as the author confirms. A rejection appears directly below the heading, with the option to review the current branch before retrying.

A browser check with 26 reviewed file changes and simulated GitLab replies verified single success and rejection, partial and complete batch success, visible progress and one transfer per confirmation. The macOS arm64 build passed all 120 desktop tests and its extracted-app smoke check.

**Author's live GitLab acceptance, 5 December 2026.** The author confirmed the return trip through the private repository. A second browser profile opened the story from Git, edited it and pushed the change. The first profile pulled it and recovered the edit and image. With sharing off, local chats stayed private and survived the pull. With sharing on, the opted-in chat reached the other profile. After revoking a separate test token, **Test access** failed as expected.

**Two-browser sync corrected and verified, 5 December 2026.** The previous preview could offer a push of A’s older story after B had pushed an edit. The connected Editor now identifies its local story database in its loopback roster update. The Customizer remembers the common story revision for that browser at the shared destination. Opening the story from the bound Git folder establishes the new browser’s starting revision. A fresh browser with unverified local edits receives an explicit conflict choice.

Two independent Chromium profiles used the same Customizer package and a simulated Git transport. B opened A’s story, edited it and pushed it. A reconnected, received **Pull into Editor** and recovered B’s edit with its local chat, tool evidence and image intact. Concurrent edits produced a conflict with **Skip for now** selected. A second tab in A’s profile used the same comparison state.

The corrected macOS arm64 build passed all 120 desktop tests. The extracted app passed first launch, setup, restart and provider invocation.

**Story list acceptance.** A fresh production Editor could not load its public configuration because five Story Git error messages lacked required hints. The English and German Core resources now supply them. A separate regression check confirmed that one unreadable saved document could hide every story. With an intact story and a second one containing an invalid media node, the corrected production Editor showed both titles in the picker and the connected Customizer listed both. The Git sync page labels this section **Story list**.

**Independent ZIP check passed.** Fresh browser contexts imported the desktop's downloadable ZIP through the regular Editor import, exported it again and reopened the result. Both copies retained their story content and exact image bytes. With chat sharing enabled, the conversation, linked tool evidence and chat Markdown survived. With sharing off, all three were absent. This check used local fixtures and required no Git credentials.

**Instance requests and traces.** The local deployment's gateway and API access logs from 10:44 to 11:37 UTC on 5 December contained no matches for the tested repository, destination folder, GitLab token prefix or local story-transfer routes. With full Assistant tracing enabled, no trace file was created or modified during that window. Access logs show request routes rather than request bodies.

A separate two-browser roundtrip with synthetic story data and an in-memory Git destination inspected the browser requests. All 37 instance API requests were bodyless `GET /api/assistant/status` calls to the local deployment. Their URLs and headers contained none of the test markers. The Editor exchanged the story archives with the Customizer over loopback. The full trace directory still had no new or changed trace files when the check ended at 11:42 UTC.

**Linux credential storage.** A source-level check on Debian 13 ARM64 exercised saving, reading and removing a synthetic token in GNOME Keyring via Secret Service. Both published Linux apps subsequently passed the restart check in isolated Debian 12 sessions (ARM64 native, x64 under emulation). The app reported the test token as remembered. After quitting and starting a new process, **Test access** authenticated to a local HTTPS Git fixture with the same token, without re-entry. Removing the repository completed without a credential warning.

**Public release accepted, 5 December 2026.** All five links on the public download page delivered the archives without authentication. Every SHA-256 matched the published manifest and the copy from the specific publication job. The archive contents passed integrity checks. Each executable matched its advertised architecture, and each archive included the Story Git sync review interface. All five identify version `0.2.0`, channel `latest`, build `47516148523` (attempt 1), Customizer `a77d64cb` and Core `025e73ae`. Both macOS apps passed strict ad-hoc signature verification after extraction. [Downloads](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-customizer/) · [Build-specific checksums](https://gitlab.rlp.net/api/v4/projects/62371/jobs/2550665/artifacts/dist/SHA256SUMS)

The native runners tested the extracted app on Windows x64, macOS Intel and Apple Silicon, and Linux x64 and ARM64. All five build jobs passed, followed by all five GitLab imports, checksum publication and Pages deployment. The published User Guide at Documentation `62aa12b4` covers repository setup, review, push, pull, chat choices and switching browser profiles. [Native build](https://github.com/digicademy/lodeon-customizer/actions/runs/47516148523) · [GitLab publication](https://gitlab.rlp.net/adwmainz/digicademy/lodeon/lodeon-customizer/-/pipelines/868023) · [User Guide](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-documentation/user-guide/customizer/)

The downloaded Apple Silicon app also passed a local first launch, setup, restart and provider invocation with isolated settings. Both macOS binaries contain the Keychain backend, and the Windows binary contains the Windows Credential Manager backend.

**Final acceptance, 5 December 2026.** The author confirmed that the released macOS and Windows apps could use a remembered Git token after quitting and restarting. Together with the two Linux release checks, this satisfies the final acceptance criterion. The author closed Step 7 and the Story Git sync work package.
