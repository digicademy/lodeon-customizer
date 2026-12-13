# LODEON Customizer

Edit a LODEON package on your computer. A package can hold models, brokers, knowledge graphs and their resource files. You can edit it offline. Connect a LODEON workbench to use your saved models and knowledge graphs in the Editor.

**[Download the app](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-customizer/)** · **[Customizer User Guide](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-documentation/user-guide/customizer/)**

This README covers the package format, local development, verification and publication. The User Guide walks through connecting a workbench, configuring models and brokers, and using a saved graph in the Editor and Assistant.

## Choose, reload or install a local package

On **Home**, choose **Choose folder…** under **Package folder**. Use **Browse…** to select a directory on your computer, or enter its path and choose **Open folder**. An empty directory starts a package. A package with a manifest but no configuration gets an empty `config.yml`. The app remembers the folder for the next launch. **Reload configuration** reads edits made on disk. Editor tabs that remember this workbench connection can reconnect automatically when the open package permits their deployment URL.

The three tiles on Home count the models, brokers and knowledge graphs defined in this package. Open a tile or use the sidebar to reach its editor. A partial model or broker stays available for authoring while its incomplete definition is excluded from local execution.

**Files** groups the open package's public files by purpose. Choose a category or search by name, folder or use. Open a file to see its path, its contents where available and the editor responsible for it. For example, a Markdown instruction bound to a follow-up rule links to its scenario. Use **Edit file** to change an independent Markdown document or SPARQL query, then **Save file**. Credentials and private Customizer settings stay outside the inventory.

Set **Package ID** and **Package version** on Home, then choose **Save package details**. A new manifest starts with `local/<folder-name>` and version `0.1.0`. Each package in an instance registry needs a distinct ID. The sidebar identifies the Customizer build.

**Models.** Under **Personal models**, choose **Add model** or open a model’s card. Enter the provider address in **Endpoint URL** if needed. If the provider needs a key, enter it under **Authentication** and choose **Save model**. The app writes the key to the package-root `.env`. Leaving the password blank when editing keeps the saved key. Under **Instance models**, open a model shared by the connected workbench to change Temperature or Top P for your own use. **Reset settings** returns to the list with the published values restored and the **Customized** marker cleared.

**Brokers.** Choose **Add broker** or open a broker’s card. Select member models and enter their routing hints. If any task uses **Routed**, drag a selected model to **Router model** and enter the routing instructions. The objective is optional. A broker with only fixed tasks can leave the router empty. For each of the seven tasks, choose **Fixed** and assign a worker, or **Routed** and assign the candidates. Add optional fallbacks in the order they should be tried. You can also select a model with the keyboard and activate a slot. On a placed model, Left and Right change its position and Delete removes that assignment. **Save broker** writes the policy and its routing Markdown and registration together.

**Import configurations into the open package.** Choose **Models → Import model configuration…**, **Brokers → Import broker…** or **Knowledge Graphs → Import graph…**. Select a ZIP archive or source folder, choose the definitions to copy, then review the destination, associated files and dependencies before confirming. Select a broker and its personal workers together to copy both. Review and confirm shared registrations when offered. A ZIP can contain the package at its root or in one enclosing directory. The reader has a 64 MiB budget for source data read per import. The destination keeps its manifest and defaults.

Graph imports include the registered graph and Node settings, profile authoring files when present, ontologies, independent generated artifacts, competency questions, prompt and rule registrations and their referenced files. The review offers source package-wide registries separately. Routed brokers bring their routing Markdown and its registration into the destination prompt registry. Select source member models to copy them too. The preview identifies dependencies available from the destination or an authorized instance. Enter provider keys in the destination's model form. Identical resource files are reused. Conflicting IDs, different file contents and missing required source files block the import.

**Edit graph prompts.** Open **Knowledge Graphs → your graph → Prompts**. The offline view resolves this build’s Core resources, the package-wide registry and the graph’s own registry. Edit the base wording directly under **System prompt**. Each step shows its ordered instructions, message roles and conditions. Choose **Customize for this graph** to edit an inherited step instruction. **All prompts** shows sources and editable usage chips. **Save prompts** writes the graph’s Markdown, registry and any required registration in `config.yml` together. Wording used only when a scenario matches is edited inline in **Scenarios**.

**Edit follow-up scenarios.** Open **Knowledge Graphs → your graph → Scenarios**. Select a row to see its conditions, ordered actions and Gherkin source. **Customize for this graph** creates an editable draft of an inherited scenario. **Edit feature** opens the feature heading, description, complete Gherkin source and evaluation settings. Those settings cover activation, file order and the graph’s match limits. Tool scopes, query template selections and variable bindings are editable on their action cards. When an action calls a model, its optional instruction and message role appear directly below the designer. **Save scenario** writes the feature and any changed instruction, registry and graph registration together. **Files** links the Markdown back to its scenario.

The prompt registry uses `systemPrompt` to select the base instruction. Each of the seven model steps can have an ordered list in `steps`, with a message role and an optional condition per entry. A graph can change the wording of an inherited instruction while keeping its uses. Replacing one step list changes that step. Explicitly selecting a graph system prompt starts a fresh set of additions and scenario bindings. The independent tool-calling probe keeps its own list. `rulePrompts` binds a scenario to the instruction and role used when it fires. The separate follow-up registry uses `chain` for the order of Gherkin feature files.

**Search.** Each graph’s **Search** page edits `knowledgeGraph.profiles.<id>.search.fullText`. The index test runs the bundled Core record or literal query for QLever or Virtuoso against the saved endpoint using its configured GET or POST method. Tests return up to five rows. The current Assistant adapters use the tool call’s limit (25 by default). The package also stores the preferred limit, language and minimum score for consumers of that configuration.

**Graph Explorer.** The desktop app bundles the same traversal code and interactive viewer as the Editor. It reads `nodes.graphExplorer.profiles.<id>` from the open package. Start with IRIs or a SELECT, expand a neighbor and inspect its popup. Saving settings refreshes the current start and leaves other graphs’ settings intact. The UI identifies options with limited runtime effects, including description properties, which the current Explorer stores without fetching description values.

| File | Purpose |
| --- | --- |
| `lodeon.package.yml` | Core package manifest with the ID and version. |
| `config.yml` | Portable Core configuration, including model, broker and knowledge graph definitions. Routed broker prompts belong under the configured prompt registry. |
| `.env` | Created when you save a provider key. You can also add endpoint variables here. |
| `.data/customizer.yml` | Private service identity, approved instance URL and per-instance sampling preferences. |
| `.data/instance-graph-sources.yml` | Records the source workbench for explicitly customized instance graphs so their availability follows that workbench’s authorized graph list. |
| `.gitignore` | Excludes local credentials, private settings, runtime data and caches. |

To install the package on an instance, add the directory that contains the manifest to the ordered `packages` list in that instance’s package registry. Include the manifest, configuration and any routing prompts when sharing it. Core excludes `.data` and `.env` from assembly. Supply provider variables through the target instance’s environment and use endpoints reachable from that instance. A mixed broker needs its referenced instance models. If this is the only model package, select a default model or broker. Clearing the default allows another package to supply it.

On first launch the app uses the following default folder.

| System | Personal files |
| --- | --- |
| Windows | `%LOCALAPPDATA%\LODEON-Customizer\data\` |
| macOS | `~/Library/Application Support/LODEON-Customizer/data/` |
| Linux | `$XDG_DATA_HOME/LODEON-Customizer/data/`, defaulting to `~/.local/share/LODEON-Customizer/data/` |

## Author a knowledge graph package

Open a card under **Knowledge Graphs** or choose **Add graph** and enter a name and SPARQL endpoint. **Connection** edits the package definition. **Test connection** runs an ASK with the displayed address and GET/POST method. Saving is a separate action and works offline.

If saving fails, the form keeps your edits. Trying to leave opens the browser's unsaved-changes warning. Choose to stay, correct the settings and save again.

The connection test, Query Builder and Assistant tools use the same trusted certificates for HTTPS endpoints. The desktop app loads Python’s default trust roots and the CA bundle shipped with the app.

**Ontologies** lists the files linked to this graph in package order. Choose a package file or drop a Turtle or RDF/XML file, inspect its classes and properties, and use a term to start a path. Reorder or unlink the files and save.

**External Tools** opens a tile overview. The Customizer shows one RAGFlow tile when it recognizes a RAGFlow assignment for the selected graph. For a graph shared by the connected instance, you can open External Tools without importing or saving that graph in your package. The instance shares the assigned server and tool IDs under the existing graph permission.

Open the tile to connect a RAGFlow dataset or a Zotero library. The desktop reads each provider's REST API directly with that source's credentials. Any compatible RAGFlow server reachable from the user's computer can supply the dataset. **Test connection** lists available datasets or collections. **Use dataset** and **Use library** read the chosen catalogue before saving the selection. The private file `.data/document-connections.yml` holds the target choices. Keys stay in the app session or, on request, in the native credential store. Bibliographic records and indexing results are read on demand.

**Preview sync** groups differences by entry. It reads catalogue metadata and compares available file fingerprints against the last confirmed sync. Each entry shows which fields differ and lets you choose which values to copy. If file identity or content needs verification, **Check original** reads the selected file for comparison. Removing a document or replacing an original requires separate confirmation.

If you reupload a previously synced file to RAGFlow, choose **Check original** beside that file. When the former document is gone and the file matches the same Zotero attachment, the review shows the metadata you can restore. **Apply selected changes** saves the new document link and copies the selected fields. If the metadata already agrees, choose **Remember match** and apply.

The document list shows indexing progress on RAGFlow 0.27.2 and 1.1.0. If sync pauses while a file is indexing, resume when RAGFlow finishes. The Customizer reuses the uploaded document and checks that it has searchable chunks before finishing the entry.

**Apply selected changes** works through the selected entries. It groups bibliographic changes for each destination record. Updating a title or URL takes no original-file transfer. The Customizer uploads a new Zotero attachment to RAGFlow under its final filename, verifies the stored file, and requests indexing. Team members with upload access can add documents this way. A file replacement keeps the predecessor until the replacement has been verified and indexed. A confirmed Zotero removal moves the selected attachment to trash. The private directory `.data/document-sync/` holds progress and the last confirmed values for this graph, dataset and Zotero selection. Reopen the workspace to resume interrupted work. The app checks the destination before retrying an unacknowledged write.

When connected, a workbench that allows graph customization shares its authorized graph summaries. Open a shared card to prepare settings in the same package. Supply an endpoint for local tests. Import a published package to edit its ontology, prompts and other source files. Saving updates the graph choices in connected Editor tabs. Each personal choice retains its service and graph identity, even when an installed graph uses the same ID. Select the saved graph in the Editor to run SPARQL, use its Sparnatural paths, expand resources in Graph Explorer or ask the Assistant a question. Save a change and the next operation uses the new revision. For edits made in another application, choose **Reload configuration**. The workbench keeps running throughout.

1. Open **Query Builder**. Under **Design Paths with AI**, ask your selected model for paths. Tick the suggestions you want and choose **Add selected paths**. They appear together in the **Path designer**, where **Edit path** opens any one of them. The other suggestions remain available on this page after you save. To inspect one before adding it, choose **Open on canvas**. For manual editing, choose **New path**. Drag classes, properties and values onto the canvas, or use their keyboard controls. Open a class, path or value to edit its settings. **Designer settings** includes prefixes, reusable lookups and Assistant guidance.
2. **Save** writes the optional `profile.yml` and generates `assistant-schema.json` and `sparnatural.ttl` together. The **Package files** buttons show their saved contents. A conflicting independent edit opens a comparison before replacement. The separate **Try the Visual Query Builder** uses the last saved Turtle. Select a path, inspect its SPARQL and choose **Run query** to display the endpoint response.
3. **Questions** opens the graph’s competency questions. Combine the filter chips to find, for example, questions that readers can select at the start of a chat and that also run as benchmarks. Open a card to edit the question, describe a good answer and choose its uses. **Run reference query** tests the SPARQL currently in the editor against the graph’s configured endpoint. Saving writes the question portfolio. The Query Builder can open a draft question from a path, and a question can supply the wording for designing a path.

In **Questions**, choose **Suggest questions**, review the model input and select the proposals you want to save together. The other proposals stay available. For individual answer expectations, choose **Append selected** to keep your existing wording or **Replace existing wording** to use the selected criteria in its place. When several graphs share a portfolio, saving the first actual edit creates the selected graph's own copy.

You can follow a question or an ontology term into the Query Builder and return to your draft in the same tab. Prompts, Home package details and the Files editor also keep your work when you change views. If the saved file changes during editing, **Keep editing** leaves the draft available for review or copying. **Reload saved settings** discards the draft and reads the file again.

For paths with autocomplete, **or Find** searches the names and IRIs of resources reachable through the chosen path. An assigned lookup takes priority. The generated lookup uses the target's configured name or label property, with `rdfs:label`, `skos:prefLabel` and their declared subproperties as the standard fallback. To update an existing generated configuration, save in **Query Builder**, compare the saved and generated files, then choose **Replace reviewed files and save**. The connected Editor's Query node can retrieve the full endpoint result. The desktop preview remains limited to 1 MiB.

If Sparnatural reports an invalid column name for an existing shape namespace, open **Designer settings → Prefixes**. Set the `lodeon` namespace to end with `#` or `/` and save. Newly created profiles already use this form.

### Where authoring suggestions get their instructions

The Customizer ships its own [authoring prompt registry](src/authoring-prompts/registry.yml). Its entries point to English Markdown files beside the registry. `design-paths.md` asks for new paths or matches against existing ones. `suggest-path-setting.md` covers individual designer settings and intermediate steps. `suggest-path.md` asks for a path using the submitted graph terms. `model-check.md` asks for a SPARQL draft and is used for both runs of the comparison. `suggest-prompt-wording.md` requests independent additions to the prompt being edited. `suggest-competency-questions.md` proposes questions about the open graph. `suggest-answer-expectations.md` proposes criteria for answering the question being edited. `suggest-scenarios.md` proposes complete Gherkin scenarios using the available conditions, actions and registered template paths. Model proposals are checked with the bundled Core grammar before they appear for selection.

Choose **Authoring model** to select a personal model, an instance model from a connected Editor, or **Manual editing**. The running Customizer remembers that choice across the graph’s editing views. Keep the Editor tab open to use an instance model. That workbench must permit both model and graph customization and give the user direct access to the model. The graph can exist entirely in the local package.

**Review model input** shows the recipient and the exact system and user messages before **Send to model**. An instance model receives those messages through its workbench, where the operator’s trace settings apply. A personal model receives them through its configured provider. For the SPARQL comparison the review shows two calls, one for the question alone and one with the proposed graph guidance. The reference query and test records stay on your computer for evaluation. Cancel closes the review. If you cancel after sending, a provider call already in progress can still finish, but its reply is discarded. In the Query Builder, accepting a suggestion updates the draft. **Save** writes it to the package.

The open package’s own prompt registry controls the Assistant when somebody later uses that graph in LODEON.

## Instance settings and connections

Open **Stories → Git sync** to see the connected browser’s saved stories, including closed ones. Under **Repositories**, add an existing GitLab project by HTTPS URL, enter its token and choose **Test access**. Use the gear beside a story to choose its repository, branch, folder and optional chats, website and ZIP. Several stories can occupy separate folders on one branch.

Choose the **two arrows** beside a configured story to review its changes. On the first push, choose an empty folder on an existing branch. The preview lists additions, updates and removals. **Confirm sync** sends the reviewed files with your commit message and the name and email for this credential. An unchanged story produces no commit. The website in `site/` can be hosted independently. The optional `story.lodeon.zip` is the Editor’s own archive. The desktop communicates with GitLab directly over smart HTTPS and uses filtered reads on existing branches in SHA-1 repositories.

When Git contains a changed story, the same arrows preview a **Pull into Editor**. Check the revision, files and chat counts before confirming. With chat sharing off, the Editor keeps its local conversations and tool evidence. The preview pauses if the same story is open in another tab. To restore a missing story, choose **Repositories → Open story from Git…**, select its branch and folder, then **Review story → Open in Editor**. One-time imports start with chats off. A previously saved sync destination is shown and retained. A new story can be linked later in **Sync settings**.

**Sync all stories** reviews all linked stories in the connected Editor together. Exclude individual transfers or choose which copy to keep when both versions changed. Conflicts start on **Skip for now**. Selected pushes share a commit message and each story gets its own commit and sync record. The results show which stories finished and which need another review.

To continue in another browser profile, connect it to the same Customizer and open the story from its configured Git folder. Both browser profiles use the same destination. The Customizer remembers the revision each browser has seen, so after a push from one browser the other can pull that edit.

Git tokens stay in the local app for the session by default. Choose **Remember token on this computer** to use the operating system's credential store. If secure storage is unavailable, the app reports session-only use. A credential is reusable for repositories on the same GitLab origin. Repository settings, credential references and story bindings are private to the open package under `.data/`. Destinations survive a restart. If a replacement token cannot be compared with the previous one, the repository keeps its linked stories and requires a fresh choice to share their chats.

The Customizer stores temperature and Top P overrides in `instanceModelSettings` in `.data/customizer.yml`, keyed by the saved instance URL and model ID. **Reset settings** removes that model’s overrides. Saving or importing updates the permitted offerings in connected Editor tabs. This includes changes to a referenced file when its registered path stays the same.

**Connect** remembers the choice for the exact deployment and account in that browser. Each tab checks its current permissions and obtains a fresh grant from the desktop app. Restarting the app or browser resumes the connection. **Disconnect** in one tab clears the choice across tabs for that deployment and account.

Core runs the Assistant turn and selects its tools. For a personal graph, the tab relays each graph request to the side that owns its inputs. A local endpoint receives its queries through the Customizer. An inherited instance endpoint remains behind the workbench’s authorized SPARQL service. The instance can receive selected prompt text, scenario steps, question guidance and graph results for the current turn. Its usual model and trace settings apply. The connected tab relays personal model calls separately. A mixed broker uses the same connection for its local workers. Core calls its authorized instance workers directly. Provider keys remain local. [Protocol](PROTOCOL.md) · [Roadmap and browser evidence](ROADMAP.md)

## Configure a personal routing prompt

A broker that chooses among candidate models uses the prompt ID in its
`router.prompt` field. For example, for `router.prompt: choose-worker`,
add this entry to `runtime/prompts/registry.yml` in the open package.
If you set `assistant.promptRegistryFile`, use that package-relative path.

```yaml
schemaVersion: 1
prompts:
  choose-worker:
    file: broker/choose-worker.md
    variables: [task, question, candidates, objective]
```

Create `broker/choose-worker.md` beside that registry, for example:

```markdown
Select one model for {{task}}. The user's question is {{question}}.
Choose from {{candidates}} according to {{objective}}. Return only its ID.
```

Declare exactly the placeholders used in the Markdown. The broker form does this when you save.
Save the local settings or restart to load the files. Selecting that broker
for an operation shares this template with the instance. The model list shows
only public summaries. The router sees the rendered prompt and Core checks
its choice against the task's candidates. A broker using only fixed tasks
needs no local prompt file.

## Run the Customizer checks

Start in the root of the **Customizer** checkout. Use native CPython 3.12 and
choose the Core sources to test against. Any local Core checkout works. To
reproduce the inputs of a particular desktop build, download its **core-inputs**
artifact, extract the ZIP and then `core-inputs.tar.gz`, and use the folder
containing `CORE-REVISION`. [Desktop build artifacts](https://github.com/digicademy/lodeon-customizer/actions/workflows/desktop.yml)

On macOS or Linux, replace the example path with the folder you chose.

```sh
python3.12 tests/run.py setup --core "/path/to/core-inputs"
python3.12 tests/run.py all
```

On Windows, run the same commands with the Python launcher.

```powershell
py -3.12 tests/run.py setup --core "C:\work\core-inputs"
py -3.12 tests/run.py all
```

With the project's usual `uv` installation, the equivalent Python command on
all three platforms is `uv run --no-project --python 3.12 python`.

Setup installs the locked QA tools, Playwright and its matching Chromium under
`build/qa/`, compiles the desktop assets and installs the staged package.
Rerun setup after changing installed sources or switching Core inputs.
The standard suite can then run offline. The separate dependency audit uses the public OSV service. Each browser workflow opens its own temporary
package on a free loopback port. Local fixtures supply the model and RDF data.
You can keep your own Customizer open. If Playwright reports missing system
libraries on Linux, its installer lists the requirements. On supported Linux
distributions you can install them with
`build/qa/venv/bin/node build/qa/browser/node_modules/playwright-core/cli.js install-deps chromium`.
You can also set `CHROMIUM_PATH` to an installed Chromium
executable before setup and keep it set when running the tests.

| Command after setup | What it checks |
| --- | --- |
| `all` | Runs the source quality and installed-wheel checks, the installed-package tests with Python branch coverage, then the desktop browser workflows with frontend coverage. |
| `static` | Checks Python and frontend lint, formatting and the typed modules. Verifies Python dependencies and complexity and checks which scripts the installed app delivers together on each page. This last check opens a temporary loopback server. |
| `artifacts` | Checks the installed wheels, compiled UI files and the public package defaults against the selected build inputs. The native build repeats the checks on the extracted desktop archive. |
| `editor` | Starts a separate Editor, API, gateway and desktop. Checks live catalog updates, a fixed-broker Assistant turn with its trace, a full SPARQL node result and the connection across account changes. See the prerequisites below. |
| `audit` | Checks dependency consistency and looks up the resolved desktop Python and npm versions in OSV. High or critical findings, incomplete results or inconsistent dependencies return a nonzero exit. |
| `unit --pattern test_transport.py` | Runs one test file. Omit the pattern to run all package tests without coverage. |
| `browser` | Exercises the desktop controls with local fixtures. Use `browser --help` for the case names or, for example, `browser --case documents` for the interrupted document sync. An extracted app can run the workflows that do not require in-process provider fixtures with `browser --app PATH`. |

Use the same `tests/run.py` command for each. A failed check exits with a
nonzero status and names the tool, file or page involved. The static report
in `build/qa/reports/static.json` records the two source revisions and the
exit code of each group. Python branch coverage is in `build/qa/reports/coverage.json`. Frontend results, thresholds and uncovered lines per authored source are in `build/qa/reports/frontend-coverage.json`.
The installed-wheel result is in `artifacts.json`. The online check writes `audit.json` in the same report directory with the package versions, advisory IDs and severity. A native build writes `native-installed-wheel.json` and `native-artifacts.json` under `qa/reports/` in its work directory.
The [test inventory](tests/README.md) lists the current typing scope,
dependency rules and tested user workflows.

### Test with the connected Editor

Run `python3.12 tests/run.py editor` after setup (on Windows, `py -3.12 tests/run.py editor`). Use a full Core checkout or a full public source snapshot with its `CORE-REVISION` file for this check. For a checkout the runner builds the committed revision and checks that its source inputs are clean. The installed desktop must use that same Core revision. The smaller desktop build-input archive is sufficient for `all`. The connected test builds the production Editor and API and requires a running Docker engine with Compose and BuildKit. The first build can need network access for base images and dependencies.

The runner uses a temporary Compose project, browser profile, desktop package and two test accounts. The reference instance exposes one loopback port. The test browser sends the Editor’s Customizer requests to the isolated desktop’s assigned port. Your running Editor and desktop can stay open. The browser uses real HTTP for the grant, Assistant turn and graph result.

Read `build/qa/reports/editor.json` for the tested revisions, browser observations and correlated trace evidence. A failed run identifies the step it reached. The runner removes its test services and temporary package when it finishes.

### Checks on merge requests

The GitLab job **merge-request-qa** runs `all` against the revision of public Core `main` it records at startup. Open the job on the merge request to see a failing check or download its coverage and QA reports. An ordinary Linux instance runner can run this job. To require a successful pipeline before merging, enable **Settings → Merge requests → Merge checks → Pipelines must succeed** in the GitLab project. [GitLab merge checks](https://docs.gitlab.com/user/project/merge_requests/auto_merge/#require-a-successful-pipeline-for-merge)

## Test a development build

From the LODEON Core root, `--core .` builds against your current Core working tree, including local edits. To use a separate checkout, pass its path to `--core`. You can leave the Customizer open during the build. The archive check starts its own copy with a temporary data folder and a separate loopback port.

From the Core root on macOS, build the app with

```sh
uv run --no-project --python 3.12 python vendor/lodeon-customizer/release/build.py --core . --output vendor/lodeon-customizer/dist/local
```

Once the build reports `Verified`, choose **Quit** in the running Customizer if it is open. Then start the new copy with

```sh
open "vendor/lodeon-customizer/dist/local/LODEON Customizer.app"
```

The build compiles the desktop interface with the selected Core checkout’s Tailwind stylesheet, theme control and locked frontend tools. It installs Node and npm in the private build environment. The installed app works offline without a frontend toolchain.

Each local development build puts the tested app beside its archive and replaces the same-named copy in that output folder. Your personal settings live in the selected settings folder. Both Intel and Apple Silicon use the same command.

With native Python 3.12 you can also run the build script with `python3.12` or, on Windows, `py -3.12`. On Windows and Linux, open the executable inside the output folder’s `LODEON Customizer` directory. To test the connection, enable `customizer.enabled` on the instance. Enable `knowledgeGraph.customizeKGs` for personal graphs or `assistant.customizeModels` for personal models and brokers. The Assistant must be enabled to use its features. Save the workbench address in the app, then choose **Settings → Customize Workbench → Connect** in that LODEON tab.

## Publish latest

Merge any required Core changes into **lodeon-core/main** first. Then merge the tested Customizer changes into **lodeon-customizer/main on GitLab RLP**. The push mirror starts **Build desktop apps** on GitHub. That run records one Core commit and uses it throughout. The shared job runs `all`, `editor` and `audit` once. Open its **candidate-qa** artifact for both revisions, test-tool versions, coverage, the connected Editor results and any dependency findings. [GitHub build runs](https://github.com/digicademy/lodeon-customizer/actions/workflows/desktop.yml)

When the shared checks pass, five native jobs build and test the apps. Each audits the dependencies installed for that platform, runs the installed-package tests, and checks startup and restart from the extracted download. The platform artifact, for example `qa-windows-x86_64`, holds the available reports even when an audit blocks the build. High or critical findings, incomplete advisory results and dependency inconsistencies block publication.

After all five pass, **Send successful build to GitLab** starts the publication pipeline. GitLab checks the workflow, commit, Core revision, target and reports. It verifies the SHA-256 of each download against the archive tested on its native runner. The **accepted-archives** job retains the evidence under `qa/` alongside the checksums. On successful publication the download page offers the accepted files. [Download page](https://adwmainz.pages.gitlab.rlp.net/digicademy/lodeon/lodeon-customizer/) · [GitLab publication pipelines](https://gitlab.rlp.net/adwmainz/digicademy/lodeon/lodeon-customizer/-/pipelines)

### One-time setup for maintainers

| Where | Setting |
| --- | --- |
| GitLab → Settings → Repository → Mirroring repositories | Push from GitLab to `digicademy/lodeon-customizer` on GitHub. Include `main` and any release tags. Enable GitHub Actions on the mirror. |
| GitLab → Settings → CI/CD → Pipeline trigger tokens | Create a trigger for this project with permission to run a pipeline on `main`. Copy its token into the **GitHub mirror** under **Settings → Secrets and variables → Actions → New repository secret** as **`GITLAB_TRIGGER_TOKEN`**. |
| GitHub → Settings → Developer settings → Fine-grained personal access tokens | Select only `digicademy/lodeon-customizer` and grant **Actions → Read-only**. Store the token in the **GitLab project** under **Settings → CI/CD → Variables** as **`GITHUB_ACTIONS_READ_TOKEN`**, masked and protected. Protect `main` and any release tags that need this variable. |
| GitLab → Settings → CI/CD | Enable instance runners for untagged jobs and **Artifacts → Keep artifacts from most recent successful jobs**. Allow public access to pipeline artifacts. Each platform uses a separate GitLab job archive. |

The trigger starts a pipeline. The read token downloads Actions artifacts. Keep the GitHub credential used for GitLab push mirroring separate. The public Core checkout needs no credential. [GitLab pipeline triggers](https://docs.gitlab.com/ci/triggers/) · [GitHub artifact download permissions](https://docs.github.com/en/rest/actions/artifacts#download-an-artifact) · [GitLab artifact retention](https://docs.gitlab.com/ci/jobs/job_artifacts/#keep-artifacts-from-most-recent-successful-jobs)

**First publication.** Follow the mirrored commit on the GitHub Actions page and then the GitLab pipeline linked in the handoff job log. Open a download and **SHA256SUMS** from the download page in a signed-out browser. If the handoff fails after a successful build, fix the trigger setup and re-run **Send successful build to GitLab** on GitHub. If the import fails, check the read token and retry the failed GitLab job. For a GitLab runner error `413 Request Entity Too Large`, check the project's maximum job artifact size against the largest single platform archive. A superseded commit is skipped or fails the SHA check if the ref moves during the handoff.

### Optional versioned publication

1. Prepare signing once for reviewed releases. On the mirror create the **release-signing** GitHub Actions environment, allow only protected release tags matching `v*` to deploy, and enter the environment secrets below. Allow public downloads from the GitLab Package Registry.
2. Merge the required Core and Customizer changes. Match the version in both `pyproject.toml` and `lodeon.package.yml`. Create the corresponding GitLab tag, for example `v0.2.0`, at the tested Customizer commit. The mirrored tag starts a signed build against one revision of GitLab Core `main`. [Create a GitLab tag](https://gitlab.rlp.net/adwmainz/digicademy/lodeon/lodeon-customizer/-/tags/new)
3. In the GitLab tag pipeline, download the five **native-app** artifacts and perform the [desktop review](#desktop-review). Choose **Play** on **desktop-review** after review. **accepted-archives** verifies the public versioned files and creates the Release entry. [Reviewed releases](https://gitlab.rlp.net/adwmainz/digicademy/lodeon/lodeon-customizer/-/releases)

| Tagged build | Secrets in the GitHub `release-signing` environment |
| --- | --- |
| macOS | `MACOS_CERTIFICATE_BASE64` (Developer ID Application identity exported as a base64 PKCS#12), `MACOS_CERTIFICATE_PASSWORD`, `MACOS_SIGN_IDENTITY` (identity name), `MACOS_NOTARY_KEY_BASE64` (base64 App Store Connect team API key in P8 format), `MACOS_NOTARY_KEY_ID` and `MACOS_NOTARY_ISSUER`. |
| Windows | `WINDOWS_CERTIFICATE_BASE64` (base64 PFX with an importable code-signing key), `WINDOWS_CERTIFICATE_PASSWORD` and `WINDOWS_TIMESTAMP_URL` (RFC 3161 timestamp service). This signing step requires a certificate whose issuance policy permits import on the runner. |

## Build environment

The hosted runners use native CPython 3.12. Each build installs the model runtime from the pinned Core source, bundles its matching resolver, follow-up grammar, standard registries and resources, then packages the app with PyInstaller. The smoke test extracts the archive into a fresh directory, starts it with isolated user data, saves an instance, checks origin restrictions and restarts the app. It lists a RAGFlow dataset through **Test connection** and invokes a model through a local HTTP test provider.

| Platform | GitHub-hosted runner | Archive |
| --- | --- | --- |
| Windows x64 | `windows-2022` | ZIP |
| macOS Apple silicon | `macos-15` | ZIP |
| macOS Intel | `macos-15-intel` | ZIP |
| Linux x64 | `ubuntu-22.04` | tar.gz |
| Linux ARM64 | `ubuntu-22.04-arm` | tar.gz |

Each job checks the OS and CPU architecture before building. Local development uses the checkout passed to `--core`. Both publication channels use the same public Core repository on GitLab. If Core becomes private, the source job accepts the optional read-only GitHub Actions secret `LODEON_CORE_READ_TOKEN`. [GitHub-hosted runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)

## Desktop review

Open the extracted candidates through Finder, Explorer and the Linux desktop as an ordinary user in a clean profile. Verify that the default browser opens, entering the instance works, restarting preserves personal data, and quitting releases the port. From the compatible hosted Settings UI, verify connect, one model call and disconnect in Safari on macOS, Edge on Windows and Firefox on Linux with normal browser security. Record OS version, architecture, browser version and results on the release ticket before confirming the blocking **desktop-review** job.

After approval, **accepted-archives** uploads the files to the versioned Generic Package Registry, verifies their checksums through anonymous downloads and creates the GitLab Release. A retry reuses identical files. A different file at the same version stops publication. Keep released packages and release entries available to the public. Their lifetime is independent of CI job artifact expiry.
