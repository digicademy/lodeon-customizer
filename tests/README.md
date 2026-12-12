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

The Python module names below refer to files in this directory. They exercise package code, and some start the local HTTP service. Only a browser test operates the rendered controls. The final column identifies the next observable result to verify.

| User area | Existing checks | Browser or integration result to add |
| --- | --- | --- |
| Home, Files, folder selection and import | `test_foundation`, `test_transport`, `test_package_files`, `test_package_import`, `test_knowledge_graphs`. Manifest and folder state, public file edits, stale saves, folder/ZIP conflicts and rollback. | Save via the header, switch packages and reopen. Cancel an import and verify the destination. |
| Instance connection, Help and theme | `test_transport`, `test_catalog_changes` and `browser-connection.cjs`. Origin checks, scoped updates and grant expiry. The browser reopens a saved model, checks the connected catalog and exercises origin restrictions using a controlled HTTPS page. It also checks Help, theme persistence and header alignment. | Verify live updates, disconnect and revoked access in a real Editor. |
| Models and Brokers | `test_foundation` saves and rotates a key, checks request preparation and public output. `test_transport` covers sampling overrides and reset, broker validation, reload, selection and removal. `browser-models.cjs` enters a key on first save, verifies it stays hidden on reopen and uses it for one authenticated provider call. It saves and reopens a fixed broker, retrieves its saved policy and rejects an incomplete routed edit. | Use the saved fixed broker for a complete Assistant turn in the connected Editor. |
| Knowledge Graphs, Connection, Ontologies | `test_knowledge_graphs`, `test_ontology_files`, `test_connected_graph`. Scope, endpoint inheritance, ontology selection, ordering and public results. `browser-connection.cjs` checks the native leave warning after a rejected endpoint save and reopens the corrected value. | Test a draft connection, save, reopen and observe the revised graph or ontology in its consumer. |
| Query Builder and Sparnatural | `test_profile_designer` covers generated files, protection of independent edits, lookup SPARQL and comparison results. `test_connected_graph` covers executing scoped graph requests. `browser-path.cjs` draws a path, reopens it, selects an **or Find** result named through a label subproperty and runs the query against the local RDF endpoint. | Verify the complete result in the connected Editor node, including a last row beyond 1 MiB. |
| Authoring with a model | `test_foundation`, `test_profile_designer`, `test_scenario_assistance` and `test_transport`. Registered instructions, selected request data, valid suggestions, cancellation and scoped replies. | Review the input, select several suggestions, save them and reopen only the accepted changes. Exercise local and authorized instance model selection at their respective boundaries. |
| Prompts, Questions, Scenarios | `test_graph_resources`, `test_prompt_workbench`, `test_profile_designer`, `test_scenario_workspace`, `test_scenario_assistance`. Inheritance, step order and roles, scoped overrides, portfolio saves, Gherkin validation and inline instructions. | Reopen edited prompt assignments, filter questions and run the reference query. Reorder a scenario action with the keyboard and reopen the saved instruction from Files. |
| Search and Graph Explorer | `test_search_settings`, `test_explorer_workspace`. Scoped settings, read-only probes and saved options for expansions. | Run a records and a text-values search, expand a visible neighbour and verify the effect of a saved setting. |
| External Tools and document sync | `test_knowledge_graphs` checks assignment discovery. `test_document_connections`, `test_document_rest`, `test_document_comparison`, `test_document_entry_sync`, `test_document_apply` and both `test_document_write_*` modules exercise source selection, scoped credentials, conflicts, interruption and recovery. | With two local REST fixtures, select among multiple datasets, preview, cancel, then confirm a change. Reopen and verify a settled comparison and no repeated upload. |
| Stories and Git sync | `test_story_*` covers settings, credential scope, snapshots, push, pull, optional outputs, conflict, interrupted acknowledgements and batching. | Use the actual review dialog with an isolated destination, cancel or confirm, then verify visible progress and recovery. Check chat opt-in against the resulting archive and the story restored in the Editor. |
| Native application | [Archive smoke test](archive_smoke.py) exercises the extracted executable, package creation, restart, scoped HTTP exchange and one provider call. The [desktop workflow](../.github/workflows/desktop.yml) runs it on all five target platforms. | Retain native checks for release candidates. Add the separate real Editor check once per candidate and record the actual pair of revisions. |

## Evidence from earlier releases

- The package roadmap records the actual graph editing workflow, package reopening, imports, authoring, search, Explorer and visual comparison under **Step 13 — Local acceptance and release**. **User testing corrections · 12 December 2026** records keyed model creation, fixed broker selection and a full connected query result. [Desktop walkthroughs](../ROADMAP.md)
- The Story Git sync release review records a two-browser roundtrip, chat projection and native credential storage. The document sync review records independent browsing, two-way REST transfers and checks on the released app. [Story Git sync](../ROADMAP.md#story-git-sync) · [RAGFlow and Zotero document sync](../ROADMAP.md#ragflow-and-zotero-document-sync)

These are observations on the revisions named in the roadmap. The checked-in browser workflows cover the cases identified in the table. Reuse the domain tests for the detailed cases and add browser checks where a visible outcome depends on the page, its scripts or the connected Editor.
