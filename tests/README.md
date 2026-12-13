# Customizer test inventory

This inventory records what the existing checks exercise and which user outcomes still need a repeatable test. For setup, use the [package README](../README.md). The [QA roadmap](../ROADMAP.md#independent-customizer-quality-assurance) records the revisions tested, measurements and acceptance decisions.

## What is being tested

| Area | Source and delivery |
| --- | --- |
| Desktop service and UI | `src/` contains the Python service and page renderers, HTML templates, classic JavaScript, the TypeScript theme entry and CSS. The wheel ships the rendered UI's scripts and assets. |
| Graph authoring | `src/authoring-prompts/` contains the Markdown and registry supplied to authoring models. The desktop validates scenario suggestions against the bundled grammar. |
| Native application | `release/build_ui.py` and `compile-ui.mjs` compile the UI with the selected Core inputs. `release/build.py` stages the runtime and public resources, installs the wheel and builds the application. `release/launch.py`, the platform signing scripts and `release/publish.py` cover startup and distribution. |
| Package and release references | The root manifest and config are the public package. `PROTOCOL.md` describes its Editor interface. `design/` holds design references and `pages/` is the download site. Build output, upstream libraries and mockup scripts are separate from the desktop's authored sources when measuring application coverage. |

## Source checks

`python tests/run.py static` runs the following checks after setup. `all`
runs the same checks before the installed-package and browser tests.

| Scope | Enforced check |
| --- | --- |
| All application and release Python | Ruff lint and format with the package's `pyproject.toml`. |
| All authored desktop JavaScript and TypeScript | ESLint. Prettier also checks the HTML templates and CSS. The compiled Core assets and third-party widgets come from the selected build inputs. |
| Reviewed Python interfaces | Strict mypy checks the grants and rosters, model configuration and catalog, broker policy, graph endpoint results, story pull exchange, document original-file cache and the shared validation error. The source list is in [pyproject.toml](../pyproject.toml). The staged Core inputs supply the resolver and runtime signatures. Nested model configuration received from the resolver still has dynamic values. |
| Reviewed frontend interfaces | Strict TypeScript checks the theme and connected status, instance form, broker placement, graph connection, query results and story sync confirmation. Classic scripts use JSDoc. The [type-check configuration](tsconfig.json) lists the files. A local declaration describes the draft-conflict callback used by the graph connection page. |
| Rendered pages | A temporary package exercises the installed page renderers and the Sparnatural frame. The check verifies the inline scripts against each response's content policy and resolves shared script names in the order that page delivers them. It also checks that the rendered pages account for every authored classic script. |

The [architecture check](qa_architecture.py) inspects imports throughout the
Python package, including imports inside functions. The CLI starts the HTTP
service. The service dispatches to desktop views and application operations.
Those operations can use other domain modules and shared foundations such as
configuration, graph transport and local credentials. A dependency back up
these layers or a cycle fails the check. Individual complexity bounds cover
the reviewed dispatch, broker, grants, graph and sync functions.

For example, a document sync module can raise `FormError` from `errors.py`
without importing a model screen. Both the desktop Explorer and connected
graph execution use `explorer_runtime.py`. Model and broker forms share their
save and removal controls. In the frontend, extend the strict source list
when another group of scripts has been reviewed. The lint, formatting and
page checks already cover scripts outside that list.

## Features and reproducible evidence

Run `python tests/run.py browser --case NAME` to repeat one workflow in its own empty desktop package. The unit suite supplies the detailed parser, validation, conflict and transfer cases. Each browser case operates the shipped controls and verifies the state after the interaction.

| Browser case | Observable result |
| --- | --- |
| `workspace` | Save the package ID and version, edit a SPARQL file, recover a draft, resolve a conflicting disk edit, cancel an import, import a model from a folder and a KG with its ontology from a ZIP. Open a second package and return to check the original contents. |
| `connection` | Help closes from the keyboard, the theme survives reload, an authorized browser peer receives the saved catalog, and a rejected endpoint save keeps the leave warning and the draft. |
| `models` | Enter a personal key on first save, reopen the model with the key hidden, save a fixed broker and use its worker with the authenticated provider. Check the instance sampling override through the connected peer before and after Reset. Reopen a routed broker with local and instance candidates in the saved order. |
| `path` | Draw, edit, save and reopen a path. Select a place through the live Sparnatural autocomplete and see its records. Set a class icon, translation and Assistant guidance. Cancel and confirm deletion, save and verify that the last path stays deleted. |
| `path-options` | Connect three nodes, configure an alternative relationship, constraints and a reusable lookup. Reopen the saved path and discard an incomplete edit without losing it. |
| `designer` | Exercise the installed Path designer component with a pre-existing compound path. A class or lookup rename updates its references. A late model reply leaves the author’s edit intact. A restored proposal enters the profile only after acceptance. |
| `prompt-drafts` | Restore an unsaved Markdown edit after reload, reject a stale save from a second tab, reject an unavailable variable, reorder step instructions by dragging and reuse the saved prompt in a second step. |
| `graph-sources` | Save graph terms in the detail editor and consume the connection in Query Builder. Follow a saved path from a question, preview Markdown, save a question and a prompt, then reopen them in their own workbenches. Compare guided and unguided answers against a reference query. Independently edited outputs require review before replacement. |
| `authoring` | Test and save a KG connection, import and reorder ontologies, review model suggestions and reopen the selected items in the path, prompt, question and scenario editors. Run reference SPARQL and Gherkin trials. Recover a missing staged ontology and handle model refusal or disconnection. The prompt view is compared with the package’s approved mockup in day and night themes. |
| `search-explorer` | Run Records and Text values probes, save search guidance and identifier matching. Open the graph from a SELECT query and an IRI, inspect a saved popup field and expand a neighbour. Changing label priority or the colour scheme updates the visible node. A stale search-settings save preserves the other tab’s changes. The local RDF endpoint evaluates the actual queries against explicit QLever index triples. |
| `stories` | Configure a Git destination, review competing versions and explicitly opt the destination into chats. The test checks the reviewed contents across the Editor and Git transfer boundaries using synthetic identities and in-memory protocol fixtures. |
| `documents` | Configure the two providers independently, select a specific dataset and compare entries. Cancel, resume an interrupted write and inspect both destinations. A fresh comparison and transfer counters catch a duplicate upload. |

The twelve desktop browser cases use a controlled Editor peer. The separate `editor` command exercises the full Assistant turn and a SPARQL node in a production build of the selected Core. The extracted native app’s startup and restart remain part of the archive smoke test on each platform.

## Connected Editor

`tests/run.py editor` builds an isolated reference instance from the selected Core revision and the small package in `tests/editor-reference/`. The authorized account saves a model and a fixed broker in the desktop. Its already-connected Editor receives the new choices. The browser saves a path in the desktop, selects a value through Sparnatural in the Editor and runs the generated query. The test checks the entire response, the last page and the final fixture record in the node.

The broker gets a unique reader question and answers through a local OpenAI-compatible provider. The test matches the visible answer to the real API trace, including the actual Answer worker and its model-call ID. It also checks explicit disconnect, reconnection, loss of access after logout, a signed-in account outside the permitted group and restoration for the authorized account. Each run uses local model and RDF fixtures.

## Credentials and distribution checks

The model, Git, RAGFlow and Zotero fixtures use distinguishable synthetic keys. The receiving fixtures check the credential, and the tests inspect the Editor catalog and model reply, the imported package files, the files transferred to Git and the contents of the story ZIP. The QA runner checks unit and browser output before displaying it. A known fixture key in that output fails the command. A report containing such a key is removed and fails the run. The temporary packages require no personal key or native credential store.

The [documented Editor requests](../PROTOCOL.md#example-sharing-a-saved-story-list) run against the installed loopback HTTP service. Together with the grant and transfer tests, they exercise the exact origin, permitted capabilities, grant expiry, disconnect and delivery of a late reply.

`artifacts` compares the installed package with its sources, compiled assets and wheel file records. The staged Core resolver reads the public manifest and configuration. During a native build, the archive smoke test also checks the extracted executable’s application modules, desktop assets and bundled Core resources. It launches and restarts that executable with isolated user data.

`audit` records the installed Python runtime and build dependencies for the current platform, and the npm packages installed for desktop compilation. Its two consistency checks use `pip check` and `npm ls`. The separate advisory lookup sends third-party ecosystem, package name and version to OSV. The JSON report lists the advisory IDs and affected packages. Missing or unclassified results prevent a passing audit. [OSV API](https://google.github.io/osv.dev/api/)

## Coverage gates

`all` compares the installed package against every Python application module under `src/`. Coverage.py counts statements and branches together. The aggregate floor is 75%. The focused floors are 85% for graph requests, 90% for grants and 83% for credential handling.

For the desktop frontend the runner instruments a temporary copy of the wheel's own scripts. The TypeScript theme is instrumented before bundling and measured against its authored source. Every first-party JavaScript and TypeScript file under `src/` enters the denominator, even when no test opens its page. Reports include secondary desktop tabs and the sandboxed Sparnatural frame. Third-party widgets, imported Core assets, generated bundles, templates and CSS contribute no executable application statements to this measure.

The frontend gate requires 84% statements, 71% branches, 83% functions and 85% lines. A failing threshold makes `all` exit with an error. Read `build/qa/reports/frontend-coverage.json` for the measured files and uncovered lines. Individual `browser --case` runs diagnose one workflow. The aggregate acceptance run starts with an empty capture directory.

## Evidence from earlier releases

- The package roadmap records the actual graph editing workflow, package reopening, imports, authoring, search, Explorer and visual comparison under **Step 13 — Local acceptance and release**. **User testing corrections · 12 December 2026** records keyed model creation, fixed broker selection and a full connected query result. [Desktop walkthroughs](../ROADMAP.md)
- The Story Git sync release review records a two-browser roundtrip, chat projection and native credential storage. The document sync review records independent browsing, two-way REST transfers and checks on the released app. [Story Git sync](../ROADMAP.md#story-git-sync) · [RAGFlow and Zotero document sync](../ROADMAP.md#ragflow-and-zotero-document-sync)

These are observations on the revisions named in the roadmap. The checked-in browser workflows cover the cases identified in the table. Reuse the domain tests for the detailed cases and add browser checks where a visible outcome depends on the page, its scripts or the connected Editor.
