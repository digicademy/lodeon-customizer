# Describing a graph for the Assistant

**Earlier authoring design and resource inventory.** This document records the graph data, workflows and Core contracts reviewed during design. Its screen names and prompt-registry examples reflect that earlier checkout. Use the [accepted interactive reference](ROADMAP.md#binding-design-reference) for the final UI and the [current implementation sequence](ROADMAP.md#implementation-and-review) for delivery against the current Core. The first-use goal is to describe one useful connection within two minutes in the open package.

## Open one package

The start page owns **Local package → Choose folder…**. Selecting a package opens its manifest, root `config.yml` and all its package files, including files without a dedicated form. **Models** displays the model profiles and brokers it defines. **Knowledge Graphs** displays its graph profiles. Both areas work against the same root. Package authors can inspect additional resources and preserve settings belonging to other package features. A partial package may reference a model, tool or resource supplied by another package during assembly. Show that dependency where it is used.

**Reload configuration** rereads the active folder. Choosing another package on the start page changes the root for the entire app. The existing first-launch empty-folder workflow creates a package there. A connected instance can supply its authorized catalog and existing model operations. Hosted graph discovery identifies usable graphs. The sources available for local KG editing come from files the user has opened or explicitly imported. A matching graph ID conveys no instance permission or deployment action.

### What appears in a connected Editor

Choose **Customize Workbench → Connect** once. This preference lasts for that instance in the user's browser until **Disconnect**. With the app available, saving or importing a usable graph adds it to the Editor's graph dropdown automatically. Renaming a selected graph updates its existing entry. Editing its prompts or other resources applies the revision to the next operation using that graph. Saved model and broker changes follow the same interaction. Draft changes stay in the Customizer until a successful save.

If the app goes offline, show **Waiting for Customizer**. After the app or browser restarts, restore the authorized connection and current entries automatically. Distinguish a temporarily unavailable selected graph from other graphs with the same ID. **Disconnect** also takes effect in the user's other Editor tabs for that instance. The [delivery plan](ROADMAP.md#remembered-connection-and-live-editor-updates) covers permissions, the refresh mechanism and the runtime dependency for using a personal graph.

## Import into the open package

In **Knowledge Graphs**, choose **Import graph…**. In **Models**, choose **Import model configuration…**. Both use ordinary LODEON package contents and the same four interactions:

1. Choose a local ZIP or source folder. Read it as an import source. The current package path stays visible as the destination.
2. Select the graph, model or broker to copy. Select the sole suitable entry automatically. Show its associated files and any dependencies on other definitions.
3. Review the entries and files that would be added to the destination. Keep its manifest, defaults and unrelated configuration. Identify ID and file collisions before writing, including existing files shared with other entries. A conflicting or incomplete import can be cancelled without changing the destination.
4. **Import into this package** writes the selected configuration in Core YAML and copies the associated files into the open package in one consistent operation. Resolve references relative to their new location. Further edits and reloads use this copy, even after the source disappears. Opening the same folder on the start page would instead select it as the working package.

| Selected configuration | What accompanies it |
| --- | --- |
| Knowledge graph | Its entry in `knowledgeGraph.profiles`, its graph-specific SPARQL and Graph Explorer entries, its editable source when supplied, schema, ontologies, visual-builder Turtle, prompt and follow-up registries, their Markdown, Gherkin and query-template files, and its competency questions, as applicable. Keep independently maintained artifacts and report shared or externally supplied dependencies. |
| Model | Its selected `assistant.modelProfiles` definition, including its portable provider, generation and limit settings and declared environment-variable references. Resolve credentials through the destination package's existing key workflow. |
| Broker | Its selected `assistant.modelBrokers` definition, prompt registration and routing Markdown when used. Show which member models already exist in the destination, can be included from the source, or require an authorized instance connection. |

Read import paths only inside the source and constrain all destinations to the open package. Import only the definitions and resources the preview identifies. Keep private state, credential values (including inline API keys), source manifests and unrelated files out of the copy. Report a missing file belonging to the selection before applying the import. Represent a declared external dependency as such. A global runtime override that would affect other destination profiles needs an explicit scope decision in the review.

## Where inherited instructions and rules come from

The desktop build already identifies a Core revision and bundles its `config.yml`. The plan adds the standard prompt and follow-up registries with their referenced files from that same revision. Label packaged definitions **From this package** and the bundled baseline **Inherited from Core**. Show which Core build the preview uses. Apply the existing Core merge and registry rules to these inputs, including package-level runtime contributions and graph-specific overrides. If a contribution from another deployment package is unavailable, show it as unresolved when referenced.

An inherited prompt or rule can be read offline. **Customize for this graph** creates the corresponding graph-scoped file and registration in the active package on save. The preview describes the local inputs. An installation can have a different Core revision or additional runtime overrides. The existing instance permission and group restrictions govern all hosted operations.

## What the author sees

| What I want to do | How it works | What it changes |
| --- | --- | --- |
| Teach the Assistant how two things are connected | Select a question or a named connection. The canvas shows the actual terms, directions and intermediate records. Click, drag or use the keyboard to connect them. Show the RDF terms on request. | A curated connection can supply query guidance to the Assistant and a selectable path in the visual query builder. Preview each output. |
| Give people a good starting question | Open **Questions people ask**. Choose **New question** or an existing question. Enter what someone would actually ask. Choose independently whether to suggest it, use it for a benchmark or supply a reference query for evaluation. | Updates one entry in the registered competency-question Markdown file. The entry can also serve as the working question while editing the graph. |
| Have the Assistant react to a particular situation | Open **Follow-up behavior**. Pick a scenario by its authored name or choose **New rule**. Answer **What must be true?** and **What should happen next?** Add conditions and order the actions. Pick an existing instruction or query template directly from an action. | Updates the Gherkin scenario. A new rule file also needs registration and a position in the effective rule chain. Preview all three before saving. |
| Change what the Assistant is told | Open **Instructions**, or follow a real instruction reference from a rule or workflow. Edit Markdown in a full-width area. **Customize for this graph** creates a local override. **New instruction** lets the author choose a use and preview where the text will be delivered. | Saves the Markdown and any required registry and workflow edits. Show every use affected by an override. |
| See whether a change helps my model | Choose a question, a target model available to this user, and the inputs to share. Compare the same question before and after the draft change. Keep the reference query available to the reviewer and outside the model input. | An explicit run produces evidence for the comparison. Only accepting a proposed edit changes the draft. A formal benchmark uses the Tracer and its actual evaluation results. |

### Where titles and links come from

1. When someone starts from a saved question, show the wording they selected as the heading. The actual user question may differ from its suggestion label. Show the full user wording below when they differ. Free text entered by the author works the same way.
2. When someone opens a connection directly, show **{starting term} → {named connection}**. Use the authored property label, or show the identified destination or actual predicate when a label is missing. Resolve names from the current draft, registered ontology, declared prefix and full IRI in that order where applicable. Keep the identifier available. For multiple source classes show the actual selected source or the authored set. For a literal, show the property or datatype.
3. When someone opens a rule, use its actual scenario name. For a prompt, use its Markdown heading if present, otherwise its logical ID. If opened from a scenario, retain the scenario in the navigation context and identify the actual prompt below. Show whether each resource is local or inherited and where it is used.
4. A graph with only an endpoint opens under its configured label with **What should someone be able to ask?** The author can type a question or enter the first term. Opening a graph needs neither example records nor a model. Offer all declared vocabulary, files and questions from the first screen. Identify the scope of any explicitly requested endpoint inventory.
5. The question the author has selected is a local editing context. Navigate automatically only along actual references, such as scenario → prompt, scenario → query template and workflow → prompt. An author may choose a connection for a question. A model may suggest one with its input sources and target model shown. Acceptance makes it a draft edit. A similar title, filename or identifier is insufficient evidence of a runtime link.

**Try question wording** can match a real question against a rule's inclusion and exclusion patterns. Present the result per condition. Mark the last tool, its success, pending calls and other missing turn facts as **Turn state needed**. A matching phrase alone cannot establish that a scenario fired. An actual trace can establish the outcome. A local rule preview must have no tool, provider or endpoint side effects.

## What must round-trip

The configuration paths below are relative to a package except where a Core owner is named. Each editor should explain the effect first, with exact keys and source available on demand.

| Surface | Configuration and resources |
| --- | --- |
| Connection and identity | The key of `knowledgeGraph.profiles.<id>`, `label`, optional `description`, `sparql.endpoint`, `sparql.method` (GET or POST). Show where a test query will run. A label and endpoint support the first save with a valid method. |
| Files and ontology | `contextFiles.assistantSchema` (JSON), ordered `contextFiles.ontologies` (TTL, RDF or OWL), `promptRegistryFile`, `followupRegistryFile`, `competencyQuestionsFile`. Show registered, inherited, available but unregistered, missing and externally managed resources. Resolve relative file paths against the correct package or registry. An ontology is optional. |
| Graph vocabulary | Optional curated `profile.yml` with `schemaVersion`, `title`, `description`, `prefixes`, `defaults.defaultLabelProperty`, `defaults.shapeScope` (start or all), `assistant.guidance`, `classes`, `properties`, `datasources`. Show what has been authored and what an ontology supplies. An imported ontology declaration does not establish real data coverage. |
| Terms | Class `id`, `iri`, `label`, `labels`, `description`, `descriptions`, `role` (start, target, facet, technical), `visible`, `deactivated`, `order`, `icon`, `defaultLabelProperty`. Preserve translations, ordering and visibility. |
| Connections | Property `id`, `label`, `labels`, `description`, `descriptions`, `source` (one, many or wildcard), `path` (IRI, single raw IRI, sequence, alternative or inverse, including nesting), `kind` (IRI, literal or blank-or-IRI), `target`, `class`, `role`, `datatype`, `widget`, `datasource`, `order`, `optional`, `negation`, `deactivated`, `minCount`, `minInclusive`, `maxInclusive`. Retain shared-node constraints in guidance or SPARQL when a simple sequence cannot express them. |
| Search inside the visual builder | Datasource `id`, `type` (sparql), `queryString`. Property widgets are search, autocomplete, nonSelectable, list, year and number. Surface their effect when the author selects the field. |
| Search inside the Assistant | `search.fullText.enabled`, `provider` (qlever or virtuoso), `enabledTools` (search_entities, search_literals), `defaultLimit`, `minScore`, `language`. Under `queryGuidance` expose `defaultNextStep`, `literalNextStep`, `allowInlineFullTextInSparql`. Under `entityReidentification` expose `enabled` and each named `patterns` entry with `type` (iri-anchor), `label`, `anchorVariable`, `nodeVariable`, `sparqlPattern`. |
| Visual query builder | `nodes.sparql.profiles.<id>.configFile` selects the Turtle actually used. A package may ship an unregistered Turtle file. Keep its activation exactly as authored. |
| Graph Explorer | `nodes.graphExplorer.profiles.<id>` owns `labelProperties`, `descriptionProperties`, `typeProperties`, `predicateLabelProperties`, `defaultDirection`, `defaultDepth`, `maxDepth`, `maxNodes`, `maxEdgesPerNode`, `includeLiterals`, `includeBlankNodes`, `showPredicateLabels`, `showTypes`, `defaultColorScheme`. Each `colorSchemes` entry has a label, node colors for iri, blank and literal, and default plus optional incoming and outgoing edge colors. `nodePopup` has `enabled`, `typeLabelProperties` and ordered `properties` with `id`, `label`, `predicate`, `link`, `maxValues`. |
| Access and external tools | `access.allowedGroups` and `externalMcpTools[].server/tool/fixedArguments` are part of the installed graph definition. Preserve package configuration. Expose only authorized binding information to a connected user. The instance owns groups, external MCP server definitions, authorization and credentials. A local edit cannot grant access. |

### Questions, suggested wording and evaluation

Use the profile's registered Markdown file. Each entry retains its section title, YAML metadata, **User question**, optional **Assistant guidance** and **Reference SPARQL**. In the UI expose:

- Identification, with `id`, `category` and `enabled`.
- Reader suggestions, with `suggestion.enabled`, `label` and `initial`. Show the distinction between eligible wording and the actual starter suggestions offered to a reader.
- Benchmark settings, with `benchmark.enabled`, `type`, `expectedToolsAny`, `expectedToolsAll`, `forbiddenTools`, `expectedMention`, `requireEvidence`, `requireProposal`, `requireExactIdentifier`, `maxWarnings`, `maxDurationMs` and `maxInputTokens`.
- Text-to-SPARQL evaluation, with `evaluation.textToSparql.enabled`, `orderMatters` and the reference query. Missing evidence or a missing reference must be visible.

The suggestion consumer uses eligible labels. **Assistant guidance** is a parsed portfolio section, useful to the author when describing an expected answer. Chat does not automatically deliver it as a prompt. The Tracer adapter reads the reference query for evaluation. An executable query template selected by a Gherkin rule has its own file and lifecycle, even when its text happens to match a portfolio reference.

### Where a prompt or rule applies in an Assistant turn

Use the Code Explorer’s *Understand one turn* walkthrough as a design reference. The author starts with the change they want to make. For example, **How should the Assistant write the final answer?** opens the instructions used to compose the answer in their configured order. **What should happen after a tool returns?** leads to the graph’s relevant scenarios by their authored names. Offer the same kind of entry for the first research call, decisions before a tool runs, a model response without tool requests, and another research call. Research can repeat, and a turn can go straight to the final answer. These are entry points into the effective configuration. The author can go straight to any of them.

For each configured use, the screen should answer **Where are we in the turn?**, **What must be true here?** and **What happens next?** Name the stage in plain English, show the applicable Core phase or evaluation point, and show the workflow position or rule order. Identify the model task separately when the use determines it. If the same resource applies at several points, show each use with its own conditions. A probe or suggestion runs as a separate operation and should be identified as such.

For example, a scenario evaluated after tool execution can check for a successful query with zero rows and select an instruction for the next model call. Show the tool’s result condition, the rule’s decision and the instruction the model would receive. Offer **Edit rule** beside the conditions and **Edit instruction** beside the selected text. Both actions remain available for graph-owned edits after saving and reopening. Show other affected uses before saving. Use the scenario’s actual conditions, including any additional requirements.

Keep that explanation and the edit action visible together. A **Technical details** disclosure can show exact phase and task IDs, registry paths and source text. A shared phase such as `synthesis_context` needs a plain-language explanation of its destination, either another research call or the final answer. Derive these explanations from the effective configuration and the consuming Core code. The offline view describes what can happen. A claim that a rule matched or a prompt was delivered in a particular turn requires trace evidence.

### Instructions and their delivery

Open the effective registry and show each Markdown file, its owner, declared variables, and all known consumers. Editing an inherited instruction locally keeps its logical ID. Show the effect on every reference on this graph. For a new instruction, the author supplies wording and chooses **Add to a workflow**, **Use in a follow-up** or **Keep as a draft**. Show the expected role, timing and scope before saving. A draft with no consumer has no effect on model calls.

- Store `schemaVersion`, each logical `prompts.<id>.file` and `variables`, and ordered `chains.<workflow>` entries with `prompt`, `role` (system or user) and optional `when`. Validate declared placeholders against the chosen consumer. Show variable values only when they are available and authorized.
- Cover all seven workflows: `chat`, `synthesisContinuation`, `finalSynthesis`, `proposalRetry`, `starterSuggestions`, `followupSuggestions` and `toolCallingProbe`. Present each with a plain-language purpose. Let the author insert or move an entry by drag, click or keyboard.
- Offer the nine existing conditions: `requiredToolUse`, `storyProposalsEnabled`, `storyContentAvailable`, `projectKnowledgeAvailable`, `resultSetSelectionAvailable`, `ontologyContextAvailable`, `toolEvidenceAvailable`, `toolTraceAvailable` and `competencyQuestionsAvailable`. Omitting the condition means always in that workflow.
- Also show direct references, including follow-up retry/continuation instructions, query handoff and formatter/probe uses. Distinguish a role-bearing chain message from a tool description, selection formatter or routed broker template. A broker's own template remains with its owner.
- A graph overlay resolves local prompt IDs over inherited ones. Replacing a workflow replaces its complete entry list. When inserting one prompt, start from the effective sequence and show the resulting order. A preview shows a configured use. Actual delivery requires recorded prompt-build or model-call evidence.

### Follow-up behavior

The editor preserves `schemaVersion`, `rules.<id>.file`, the ordered `chain`, and both `limits.maxMatchesPerTurn` and `limits.oncePerRulePerTurn`. The graph registry overlays rule-file IDs and supplies the entire effective chain and limits. Within a file preserve feature, optional Rule grouping, scenario names, tags, source order and any tool-scope tables.

Build the English controls from the Core-supported Gherkin vocabulary. Its 37 condition types cover turn phase and model task, message patterns, story proposals, tool requirements, pending calls, recent tool identity/arguments/status/rows, previous successes, evidence, proposal history, retry counts and content fallback. Its ten action types cover continuing with a prompt (including task selection), retrying with a prompt, executing a query template, binding a variable from the last tool argument, offering a tool list, filtering proposals, requesting one proposal, requesting final synthesis, stopping evaluation and raising a configured Assistant error.

Every scenario has conditions, the existing evaluation trigger, and ordered actions. Retain exact regular expressions and template paths. Offer the effective prompt IDs, supported tasks, valid tool names and supported query-variable binding with the existing `sparql_string` filter. For a new scenario the author chooses its file and position. For a new file they choose a position in the registry chain. Use the Core parser and validator on the generated Gherkin. Show the exact source on demand.

### Outputs, external resources and ownership

For a curated source, preview the effect separately on its YAML, the registered Assistant JSON (information used by graph tools), and Sparnatural Turtle (visual query builder). Guidance-only edits can leave Turtle unchanged. Editing a question, prompt or rule changes its own file and any necessary registrations. Preserve unrelated YAML keys, Markdown sections, comments, language variants and byte-identical untouched files. Check references before a rename or removal. Save one consistent local change with stale-edit detection.

A graph can register independent JSON and Turtle, including output of a package-specific generator. Inspect and preserve those inputs. Offer explicit import or replacement in their native format, with validation and a preview. Never infer an editable curated YAML from lossy output. Preserve JSON extensions, datasource metadata, services, value lists and external vocabulary a generator may supply. Give the author the source path and diagnostic when a file fails to parse. Editing an unrelated question must remain possible.

The manifest identifies the package with `schemaVersion`, `id` and `version`. Optional `editorExtensions` and `remove` apply to the whole package. Keep `knowledgeGraph.defaultProfile`, `knowledgeGraph.ui.showProfileSelect`, `knowledgeGraph.customizeKGs`, the master `customizer.enabled`, Node-wide defaults (including visual builder limit and distinct), model and broker definitions, endpoint infrastructure and provider credentials at their existing owners. A package author may set a package default through the existing package workflow. Saving local edits prepares package files for ordinary instance assembly.

## Audit basis and design acceptance

The November 2026 read covered the Core source tree, the vendor package registry and 25 local vendor packages. The file-level record contains 4,108 files and 442,164,705 bytes, including data, generator scripts, tests and binary assets. Source and resource counts below use actual package registrations and parsers. Local credentials, Git internals, dependencies and build caches are outside this inventory.

| What was checked | Result |
| --- | --- |
| Graph registration and sources | 13 registered graph IDs in 14 physical profile directories. One directory had no registration. All 13 curated YAML sources compiled in memory, with 195 class declarations, 554 property declarations and 68 datasources in total. A separately generated registered graph uses a package-owned JSON source. |
| Runtime resources | 13 registered Assistant JSON files parsed, 11 ontology-file registrations, 12 registered visual-builder Turtle files. Independent Turtle parsing found an undeclared `volipi:` prefix in the existing MIMO artifact. A shipped Turtle file can also be deliberately unregistered. |
| Questions and prompts | The Core competency parser read 181 entries across 12 registered portfolios. The 12 graph prompt registries and Core registry contained 83 file registrations. Two additional packages contribute partial runtime prompt overlays. |
| Follow-ups | The Core Gherkin parser and validator accepted 140 scenarios in 20 registered rule files, 19 Core and 121 package scenarios. The files reference 23 distinct package query-template files. This checks authoring syntax and references. Live tool execution is a separate check. |

**Opening and resaving an existing profile needs a baseline comparison.** For the 13 curated sources the audit compared the current Customizer compiler's in-memory output with each accompanying artifact, using the normal workspace loader for registered graphs. Twelve Assistant JSON documents matched as data. In the remaining document (Culture Portal), the compiler added a Sparnatural provenance entry although the package only supplies the Assistant artifact. Of the twelve accompanying Turtle files, eight described identical RDF graphs, three differed and one could not be parsed. The differences were a backslash in a DBM datasource query, two added KVKG search-widget triples, and R2DDR2 order, optionality and widget triples. The MIMO file contained the undeclared prefix. This comparison includes the unregistered curated folder and excludes the separately generated graph.

For implementation, compare checked-in output with compilation of the **unedited** source first. Show existing differences separately from changes caused by the author's edit. Preserve a divergent or invalid output on an unrelated save. When a vocabulary edit would change that file, show the difference and require an explicit choice before replacing it. Test this with an unknown vocabulary and a deliberately different widget definition. A save to the question portfolio should touch only that portfolio and any necessary registration.

Core contract readers for implementation are `config/resolver/configuration_schema.py`, `config/resolver/resource_schemas.py`, `config/resolver/product_validation.py`, `config/competency_questions.py`, `api/assistant/prompt_repository.py`, `api/assistant/suggestions.py`, `api/assistant/followups/` and `tracer/evaluation_adapters/t2s_metrics.py`. Within this package the existing curated vocabulary compiler and save path are `src/profile_compiler.py` and `src/profile_workspace.py`.

Review the wording against an unfamiliar graph with no ontology, a graph with inherited instructions/rules, and a graph with extensive local overrides. In each, open a question, inspect or author a connection, add a conditional rule and edit or attach a prompt. Reopen the result through the ordinary Core package resolver. Production strings, templates, branches and tests of generic behavior must work without either demonstration package. The two-minute target and interactive behavior still require a usability check on an implementation.
