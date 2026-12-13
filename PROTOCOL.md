# LODEON Customizer connection protocol v1

The Editor reads the catalogs of the connected desktop app. A graph-scoped
grant can use one saved personal graph or an authorized instance graph with
local changes. A model-scoped grant can invoke a personal model or broker.
The Assistant keeps its existing turn, Tool checks and final HTTP response.
Each reserved exchange binds the selected targets, their revisions and the tab’s
connection. Personal probes run fresh on the active connection.

The v1 envelopes below describe individual model offers. The
[approved broker contract](#selected-broker-policy-and-personal-default) describes the additional
disclosure needed for mixed brokers and a connected-user default. Local
administration uses the Customizer's own UI and files.
A model connection grant cannot authorize configuration or key edits.

## Local connection

The desktop app listens on `http://127.0.0.1:8765`. The user saves one
LODEON instance URL on the app's local settings page. HTTPS is required except
for HTTP on the exact hosts `localhost`, `127.0.0.1` and `[::1]`. A deployment path is
part of the handshake. The Editor supplies its deployment URL, and the desktop compares its normalized origin and deployment path with the saved address. A trailing slash is optional. The browser enforces the origin (scheme, hostname and port). Deployments sharing an origin share that browser trust boundary.
The desktop reads the service identity, saved URL and per-instance sampling settings from the package’s private `.data/customizer.yml`. Core assembly excludes that directory and the root `.env`. Its local-only `GET /connection-status` reports the saved URL and whether a grant is active. It returns no tokens or model data.

The app starts with no authorized origin. The package, folder, instance, model, key and
broker management forms belong to the desktop origin. `POST /models/remove`
and `POST /brokers/remove` delete one local definition at the form's recorded
configuration revision. A broker reference blocks removal of its member.
Only the key reference appears in YAML and the password field opens empty.
Management writes require the local Host and its own Origin. Changing the open package folder or its configured instance revokes active grants. Saving models, brokers and graph edits wakes the relevant catalog subscriptions. The hosted page cannot
administer the app, read a key or change the permitted instance.

The hosted client contacts the loopback service with credentials omitted,
redirects rejected and no referrer. It must run in a secure context whose
browser and deployment policy permit the local request. Every Editor-facing route,
including preflight, checks Host and the exact configured Origin. A missing,
opaque or foreign Origin is denied. Responses use `Cache-Control: no-store`
and `Vary: Origin`. Only the configured origin receives a matching
`Access-Control-Allow-Origin`. Browser permission is independent of the saved
instance. The existing browser evidence and its limits are in the roadmap.

| Method and path | Request | Result |
| --- | --- | --- |
| POST `/v1/connect` | `{instance: deploymentURL, models: boolean, knowledgeGraphs: boolean}`. The two flags describe the current session’s model and graph permissions. | `200 {connectionId, grant, expiresInSeconds}` |
| POST `/v1/update` | Local bearer grant and one or more of `models`, `knowledgeGraphs`, `stories`. Send `storyWorkspaceId` with each non-null story list. Each supplied list replaces its previous contents for this grant. | `200 {modelSettings}` when the request includes models, otherwise `200 {}`. |
| GET `/v1/catalog` | Model-scoped bearer grant | `200 {revision, models}` |
| GET `/v1/targets` | Model-scoped bearer grant | Models, broker summaries and optional default |
| GET `/v1/graphs` | Graph-scoped bearer grant | `{graphs: [{target, revision, label, description?, instanceProfileId?}], defaultTarget?}`. A graph target contains `{source: "personal", serviceId, profileId}`. |
| POST `/v1/graph` | Graph-scoped grant with `{target, revision, action, input, baseMethod?}` from the saved instance origin. | The selected graph operation's result. |
| POST `/v1/changes` | Bearer grant and `{revision: string}` | `200 {revision: string, storySnapshot?: {requestId, storyId, includeChats}, storyPull?: notice}`. One poll may wait per grant. A desktop sync preview can wake that poll with a single-use request for a selected story. |
| POST `/v1/stories/snapshot` | Same grant and origin, `X-LODEON-Request-ID`, binary `application/zip` or `application/json` with `{error: "asset_missing" \| "unavailable"}` | `204` accepts this request’s one reply. A closed or already answered request returns `410`. |
| GET `/v1/stories/pull` | Origin and bearer grant of the tab that received the prepare notice, with its `X-LODEON-Request-ID`. | `200 application/zip` supplies the selected project and its media once. |
| POST `/v1/stories/pull` | Same origin, bearer and request ID, with the phase reply described below. | `204` accepts this reply. A closed request returns `410`. |
| POST `/v1/graph-authoring/next` | Local bearer grant and `{}` from the connected Editor. Requires both model and graph permissions. | One reviewed `{callId, modelProfileId, messages}` request, or 204 after an idle poll. |
| POST `/v1/graph-authoring/result` | Same local grant and `{callId, content}` or `{callId, error}`. | 204 on completion. Only the grant which received the call may complete it, once. |
| POST `/v1/broker` | Grant and `{target, revision}` | Selected broker policy and member offers |
| POST `/v1/invoke` | Grant and invocation | One terminal result envelope |
| POST `/v1/cancel` | Grant and `{operationId, callId, connectionId}` | `204` after recording cancellation |
| POST `/v1/disconnect` | Grant | `204` after revocation |

The local bearer grant and the independent Core operation token stay in tab
memory. Send the former only to loopback and the latter only to Core. Keep
both out of URLs, logs, traces and projects. Connection, operation and call
IDs serve only for correlation.

After connecting, the Editor sends its authorized lists to `/v1/update`. Subsequent updates can send one list by itself. Omitting a list preserves its current value. An empty array records a successful lookup with no entries.

- `models` requires model permission. Each entry supplies `id`, `label`, `provider` and `sampling`. The response maps authorized model IDs to saved overrides for `temperature` and `topP`. Sending the model list again retrieves the current overrides.
- `stories` is available on every authorized connection. Each entry contains only the saved story’s `id` and `title` from the browser’s story picker. Sending `null` marks the list unavailable, clears its titles and leaves the other lists and active calls intact. The desktop displays the list from the most recently connected eligible tab. Disconnect and expiry release the grant’s lists.
- `storyWorkspaceId` is a canonical, lowercase UUIDv4. The Editor reads or creates it in the story store’s metadata for this deployment. Send it when `stories` is an array, even if the array is empty. Omit it when the story list is unavailable or omitted. Within a grant, the ID stays fixed. The desktop resolves it from the grant when comparing a story with that browser's last common revision. Repository bindings and chat consent remain shared by story and destination.

`knowledgeGraphs` requires graph permission. For each authorized graph, the
Editor sends `externalTools` as a list of assigned `{server, tool}` ID pairs
alongside the public `id`, `label`, `description`, `active` and
`externalToolCount`. A graph with no assignments has an empty list. A new
graph list replaces the previous assignments for that grant. The pairs
identify which tool workspaces the desktop can offer. Reachability and access
to a provider's records must be checked with that provider. Fixed arguments,
dataset names, hosted endpoints and service credentials stay on the instance.
The tab omits the roster without graph
permission and sends an empty list if it can share graphs but has none. The
desktop keeps this metadata in the active grant. The Editor disconnects when
the session or its permissions change and obtains a new authorized grant when appropriate. Disconnecting or expiry
removes the roster from the desktop view. A local contribution can override the shared label and description alone.
Testing the endpoint requires a locally supplied address. Editing a published
graph’s source files requires importing its package.

### Example: sharing a saved story list

An Editor at `https://stories.example.org/editor/` can share its story list
with a Customizer configured for that deployment. Both requests go to loopback
with the browser origin `https://stories.example.org` and JSON content.

`POST /v1/connect`

```json
{"instance":"https://stories.example.org/editor/","models":false,"knowledgeGraphs":false}
```

The response supplies the grant. For the next request, set
`Authorization: Bearer <grant>` and use the ID of this Editor’s story store.

`POST /v1/update`

```json
{
  "storyWorkspaceId": "c241a602-13ae-4a1f-945a-b88fedda9e81",
  "stories": [{"id": "example-story", "title": "A story from the Editor"}]
}
```

The update returns `200 {}`. The saved story appears in the desktop story
list. Model and graph catalogs require their own permissions.

### Capturing a story for Git sync

Opening a story’s sync preview binds it to the grant behind that list. The Editor rechecks hosted access and the story ID, captures the project and its owned files, and rechecks access before posting the ZIP to loopback. Only an explicit true chat choice includes retained chats. The desktop accepts bytes only for a request it delivered on that same live grant. Switching Editor, removing the story, disconnecting or expiring the grant invalidates the outstanding request. Repository coordinates and credentials stay in the local app. The hosted backend handles the regular status check.

**Sync all stories** uses these same single-story exchanges on the connected tab. The desktop prepares one row at a time and releases its prepared transfer before reading the next. At confirmation it prepares each selected transfer again and compares it with the reviewed content and branch revision. The desktop tracks its own confirmed commits when several selected stories share a branch.

The local ZIP reader accepts up to 64 MiB of expanded file data. The binary upload allows 66 MiB in total for compressed data and the ZIP headers and filenames. Larger uploads close this request with HTTP 413 and show the size error in the desktop app. Ordinary JSON requests retain their 2 MiB limit.

### Receiving a reviewed story

1. The desktop wakes the selected tab’s change poll with `storyPull: {action: "prepare", requestId, storyId, includeChats, create}`. The tab rechecks instance access, downloads the selected ZIP and prepares it without writing to browser storage. It returns `{localChatCount, incomingChatCount}` on the same local route. For a new story the tab can have an empty roster. The story ID must be absent.
2. After confirmation and verification of the Git revision, the desktop wakes the same tab with `{action: "apply", requestId}`. The tab rechecks instance access and posts `{action: "claim"}` immediately before applying. This claim binds the write to the current grant and reviewed archive. After the storage transaction it posts `{action: "applied"}`. The updated story list goes through the usual `/v1/update`.
3. Cancellation uses `{action: "discard", requestId}`. The tab releases its prepared copy on discard, replacement or disconnect. A failed operation returns only `{error}` with one of `unavailable`, `invalid_archive`, `review_changed`, `open_elsewhere` or `lock_unavailable`. The desktop displays the corresponding next action.

Only one pull can be prepared per receiving tab. The Editor checks for other tabs editing this story at preview and confirmation. A changed working copy requires a new review. The hosted backend handles the session check. Story bytes, Git credentials and repository coordinates stay on the user’s computer during the handoff.

### Remembering the connection and updating catalogs

The Editor remembers the user's Connect choice for one deployment and account in the browser. Each tab pairs separately and keeps its grant, catalogs and change cursor in memory. An explicit Disconnect clears the shared choice, cancels requests and releases the active tab grants. When the app becomes available after a restart, a remembered connection performs the handshake again.

At connection, send `{"revision": ""}` to `/changes` before reading the authorized catalogs. Poll again with the returned cursor. A catalog change or a pending story transfer wakes the poll. Otherwise it returns the same cursor after at most 15 seconds. Expiry and revocation interrupt the poll. A waiting request holds no package lock and reads no files. The cursor reflects the grant's model and graph scopes. A connection-only grant sees a constant cursor. A story request is independent of that cursor and of model and graph permissions. On a changed cursor, fetch the authorized catalogs again, including saved sampling overrides. A resource-only save can change the cursor while keeping every displayed label identical. Model operations continue to validate the separate `/targets` revision.

Graph offers contain public labels, descriptions and identities. When the user saves a shared graph's connection settings to the package, the desktop records the source deployment in the excluded `.data/instance-graph-sources.yml`. It only offers that override if the same deployment grants access to the original graph. An imported partial definition needs a matching entry in the grant's graph roster. A complete independently authored graph keeps its own personal identity even when a hosted graph has the same ID. Each offer includes an opaque revision of its effective registered inputs. Selecting a graph binds both target and revision. A stale selection or missing source cannot fall back to another graph with the same ID.

### Using a saved graph

The desktop validates the grant, target, saved revision and any required instance
graph membership before execution and again before returning the result. A new
save can invalidate an operation even when only a registered file changed.
The change cursor wakes tabs to refresh their catalogs. The selected graph's
revision independently binds each request.

| Action | Selected input and result |
| --- | --- |
| `settings` | Editor-facing Explorer settings, endpoint ownership, an explicit inherited-endpoint method override if present, and availability of local builder configuration. |
| `query` | Run a read-only SELECT or ASK on the package endpoint and return the full SPARQL result to the Editor. The separate desktop query preview has a 1 MiB response limit. |
| `turtle` | Return the selected graph's registered Sparnatural Turtle to render the Visual Query Builder in the Editor. |
| `expand` | Expand the requested IRIs against the package endpoint using the effective Explorer settings. |
| `assistant` | Report the graph capabilities necessary to reserve one Assistant operation. May also identify a method override and a narrower set of installed external Tool assignments. |
| `tool`, `tool-inputs` | Run the selected graph Tool locally or supply the schema and search inputs required by that particular Tool when some configuration is inherited. When schema and ontologies have different owners, only the schema prefix map crosses the boundary for ontology inspection or prefix lookup. |
| `prompt-step` | Apply package changes to the current step, its conditions and triggering rule. Return the active local instruction text and registered variable names needed by the hosted composer. |
| `question-list`, `question-reference` | A starter record contains only `id` and `label`: the reader sees and sends that label. Follow-up examples contain `label`, `category` and an optional `id`. Resolve only the selected question's reference query for the Query worker. |
| `scenarios`, `scenario-query` | Supply applicable local Gherkin contributions for this phase and model task and any explicit chain or limit changes. Resolve a query template only for a scenario which references it. |

For `prompt-step`, a hosted prompt ID alone cannot authorize local wording.
The desktop checks the selected graph's effective system prompt, the exact
step assignment (including role and condition), or the scenario's own model
action. Core supplies the current turn facts. A wording edit to a
prompt used only by an installed assignment unknown to the desktop requires
adding that assignment in the local package before the wording can be shared.

An overlay can inherit the SPARQL method without revealing the hosted endpoint:
`baseMethod` accepts only `GET` or `POST` on a bound instance graph. If the
endpoint itself is inherited, the instance executes the read-only request.
Explorer expansion there respects the installed traversal ceilings. An overlay
can narrow authorized installed external Tools and cannot replace their fixed
arguments. An independently authored graph has no installed external assignments.

Assistant coordination and ordinary trace settings remain on the instance.
Depending on the request, instructions, query text and evidence can therefore
reach the instance, its configured trace storage and the model selected for the
turn. Credentials, local filesystem paths, full prompt registries and ontology files
stay with their owner. The typed operations accept no general file path.

### Graph authoring with an instance model

The Editor starts receiving requests when its connection allows both model and graph customization and it can offer a concrete instance model. Each tab has its own grant. A 15-second long poll renews its availability, including while a provider call is in progress. Disconnect revokes the grant immediately. If polling stops, its authoring availability expires within 45 seconds. The desktop lists the receiving tab’s models and binds a reviewed request to that tab and model. A new connection requires a fresh choice for that instance model.

**Send to model** makes one pair of reviewed text messages available for delivery. The Editor posts `{modelId, messages}` to its own `/api/assistant/graph-authoring` using its existing authentication. Core checks its effective permissions and model access again, runs the selected concrete model with the hosted limits and returns its text. The Editor returns only the text or one of `denied`, `timeout`, `model_failed` and `connection_failed` to loopback. The two-call SPARQL comparison uses the same reviewed recipient for each call. Cancelling discards pending or late replies. A call already dispatched to the provider can still finish.

The hosted input consists of one system instruction and one user message. There is no hosted KG selection, graph file access, tool invocation or model-supplied endpoint. The reference query and test records for local evaluation stay in the desktop process. The instance's ordinary trace settings apply to the forwarded messages and model reply.

## Fields crossing each boundary

Objects below have closed envelopes. `?` denotes optional. Nested Tool schemas,
Tool arguments and message content follow their existing Core contracts.

| Fields | From → to | Meaning and disclosure |
| --- | --- | --- |
| `target = {source: "personal", serviceId, profileId}` | Local → tab → selected Core operation | Stable public service UUID generated once locally, plus the local profile's public ID. Compare the tuple, never a label. Project and chat `modelId` use Core’s existing `personal:<serviceId>:<profileId>` representation of this tuple. Reconnection verifies it. Sharing a project can disclose these public IDs. Installed target IDs retain their existing meaning. |
| `offer = {target, label, description?, provider, generation, promptCaching, limits, cost?}` | Local → tab. The selected model's offer or the selected broker's local member offers → Core | Allowlist public configuration intentionally supplied for display or budgeting. Use the existing four provider IDs and canonical nested profile fields/types. Omitted local generation/limit settings project as empty objects. Render strings as text. Native model name, endpoint, paths, env names, credentials, local access lists and raw YAML stay local. |
| `revision, connectionId` | Local → tab → Core | Opaque catalog snapshot and per-grant connection ID. Bind both to the operation and reject changes before dispatch. A changed catalog or grant requires a new operation. |
| `kind, knowledgeGraphProfileId, revision, connectionId` plus the selected model fields and optional `graph` binding | Tab → Core | Authorize and reserve the exchange for exactly one `chat`, `probe`, `suggestions` or graph-only `tools` request. Core applies its own policy and budget to all browser-supplied metadata. |
| `operationId, operationToken, expiresInSeconds` | Core → tab | Short-lived authority for this operation only. Local receives the correlation ID on calls. Core and tab alone hold the token. |
| `operationId, callId, connectionId, revision, target, task` | Core → tab → local | Identify one call. Use the existing Core task enum. Local checks the grant, target and revision before dispatch. |
| `messages, tools, generation, bounds` | Core → tab → local | Exact prepared provider-neutral messages and offered function schemas (`[]` for a tool-free call). Generation allows only `temperature`, `topP`, `reasoningEffort` from the approved profile. Bounds contain positive `maxInputCharacters`, `maxOutputTokens` and `modelRequestTimeoutSeconds`. Both sides enforce their own limits. |
| Provider-native model ID, translated request and provider authentication | Local → configured provider or Ollama | The local profile fixes the destination. The shared adapter applies caching/runtime settings and prepares messages, Tools and authorized Story/KG evidence. Any configured provider credential stays on this connection. |
| `operationId, callId, connectionId, completion` **or** `operationId, callId, connectionId, error` | Local → tab → Core | Echo the bound IDs. Exactly one outcome. The tab may report a closed transport error if local execution becomes unreachable. Core validates the envelope before resuming. |
| `completion = {content, toolCalls, finishReason?, usage?}` | Inside success | Text and ordered native calls `{id, name, arguments}` with object arguments. Finish reasons use Core's enum. Optional usage contains available nonnegative integer token counts only (`inputTokens`, `outputTokens`, `totalTokens`, `cachedInputTokens`, `cacheWriteInputTokens`). Core owns call counts, timing, pricing estimates and provenance. |
| `error = {code}` | Inside failure | Existing allowlisted Core model error codes or the protocol codes below. Localize at the receiver. Exclude raw provider bodies, exception strings, headers and stack traces. |

The invocation is the single object formed by the two Core-to-local call rows.
For delegated calls, measure input characters in the compact UTF-8 JSON text
of `{"messages":…,"tools":…}` before provider translation. Count Unicode
code points, preserve non-ASCII characters, and use no separator whitespace.
Core prepares the context and validates returned Tool calls through its normal
Tool Loop. Local limits or an advertised price cannot grant access to Core
resources. Core takes the lower of its delegated budget and each advertised
maximum. Local rejects requests exceeding its independently configured limits
or changing its configured generation values. Local call and output-token
budgets apply across all connections to the active configuration. An ambiguously
completed call consumes its reservation. Installed-model limits keep their
existing semantics.

## Core HTTP exchange

Use the existing threaded HTTP server and synchronous operation handlers. The
browser starts the ordinary operation and relays calls concurrently. The new
base path is `/api/assistant/delegation/v1`. Requests to Core use the existing
instance authentication. The exchange additionally requires an exact same-origin
Editor request. A disabled Assistant always takes precedence.
Status exposes the effective session permissions in `customizer: {allowed, models, knowledgeGraphs}` independently of the installed-model count. The Editor requests the model scope only when `models` is true. A connection-only grant is denied on every local model route. The KG permission enables the authorized graph roster, catalog and selected graph operations. Service
addresses, other users' offers and local pairing state stay out of status.

1. **Reserve.** `POST /operations` returns `201 {operationId, operationToken, expiresInSeconds}`.
   A personal graph adds `graph: {target, revision, assistant, instanceProfileId?}`.
   Core checks the session, `customizer.enabled`, its allowed groups and the applicable
   permissions. A personal graph needs `knowledgeGraph.customizeKGs`; an overlay also
   needs access to its installed graph. With that grant an authorized configured
   model or broker can run unchanged (`hostedModel`). The graph Tool catalog
   (`kind: "tools"`) needs no model. Personal model offers, personal brokers and
   installed sampling overrides additionally require `assistant.customizeModels`.
   Without a personal graph the ordinary installed graph permission still applies.
   An installed worker selected via `instance` requires a nonempty temperature/topP
   patch. A personal broker may patch only its directly authorized installed members.
2. **Start once.** The ordinary chat, probe, suggestions or tools POST carries
   `X-Lodeon-Operation-Id` and `X-Lodeon-Operation-Token`. Core binds the
   authorized selection before tracing and rejects conflicting identifiers.
   The original request stays open for its normal response.
3. **Deliver once.** `POST /next` with both headers and an empty body waits up
   to 15 seconds or the earlier remaining deadline. A 204 means poll again.
   A 200 delivers one model invocation, graph Tool or graph resource request.
   Only one poll may wait per operation. The tab verifies the target and
   revision before forwarding the call to loopback.
4. **Resume once.** `POST /result` with both headers returns 204 after accepting
   one result for the outstanding operation, connection and call. A model
   returns `completion`, a graph Tool returns `toolResult` and a graph resource
   returns `resourceResult`. An error can complete any of the three. A late or
   duplicate reply cannot advance the turn.
5. **Finish.** The ordinary final response ends polling. `POST /cancel` on
   the exchange with both headers and empty body closes it and wakes waiters.
   For a delegated chat the existing turn status and cancel routes also verify
   the exchange owner. Probe and Suggestions keep their existing lifecycle.
   The tab cancels any local in-flight call. Deadlines release state even
   after a lost final response, tab close or process loss.

Every exchange action validates the token and the original live session if
login is enabled, and rechecks applicable permissions. With login disabled,
the server-issued token held by the initiating tab distinguishes anonymous
operations. Same-origin scripts that possess the token share its authority.
A turn ID, trace ID, cookie alone, or a new login by the same user grants no
access to a pending exchange.

Use bounded in-memory state. Atomically reserve local call IDs within a grant
before invoking the provider and remember consumed or cancelled IDs until grant
expiry, including cancellation arriving before an invocation. Release pending
payloads promptly. Revocation, logout, timeout or restart invalidates affected
state. A lost delivery or ambiguous provider outcome terminates explicitly.
The relay does not replay it or substitute an installed target.

For transport failures use `{error: {code}}`. Use `400 invalid_request`,
`403 denied`, `404 unsupported_version` for other protocol versions,
`409 conflict` for incompatible revisions or consumed calls, `410 closed`
for a closed exchange whose ownership can still be verified, `429 busy` for
capacity, and `504 timeout` for timeout. Unknown or unauthorized operations
share the same denial. A browser network failure maps to `connection_failed`,
explicit cancellation to `cancelled`. The wire codes are fixed identifiers.
Core maps them to its registered errors. Never forward free-form diagnostics.

### Current transport bounds

Core holds up to 32 live operations per process. Each expires after the earlier
of one hour or the configured model request timeout multiplied by
`2 + maxToolCallsPerTurn`. Each individual call also observes its effective
model request timeout. The Core exchange and the local model routes accept up
to 2 MiB per JSON request body. Graph Tool and resource results also have
per-call and cumulative bounds derived from the existing Assistant input
limit and permitted number of Tool calls. Each uses the existing operation
deadline. The instance decides which Tools and resources the turn needs.

The local service allows up to 32 concurrent grants lasting up to one day.
The active configuration has a shared budget of 1,024 calls and 2³¹ output
tokens. Reconnecting and editing models or graphs retain the current budget.
Opening another package, changing the configured instance or restarting the
app starts a fresh grant store and budget. An invocation reserves
its full output ceiling. Early cancellation consumes one call slot and
prevents later execution of the same ID within that grant.

### Call history in Core

Core adds `executionSource` to the provenance of each delegated operation's
worker. Its values are `personal` for a local Customizer invocation and
`instance` for a hosted member. Core retains router provenance separately
under `routerMetrics` in kept chats. These fields belong to Core's records.
The terminal envelope continues to carry only available token measurements.
Core counts the invocation and measures elapsed time. A missing measurement
leaves its total unknown.

## Shared runtime delivery

Each desktop build installs `lodeon-model-runtime` from the same Core revision
as the bundled resolver and configuration defaults. Core's API installs its
own copy from the same source. The desktop archive includes Python and these
dependencies. Public wire compatibility follows the protocol version.

## Selected broker policy and personal default

The approved extension uses two additional local routes under the existing v1
prefix. The individual-model catalog and terminal result retain their wire formats.
`GET /v1/targets` returns `revision`, granted `models` and `brokers`, and
optionally `defaultTarget`. A broker summary contains its target, label,
optional description and typed member references. The browser checks those
references against both authorized catalogs. When an operation selects a
broker, `POST /v1/broker` takes `{target, revision}` with the local grant.
Its response contains `{target, members, models, policy}` and, for a policy
with a routed task, the string `routingPrompt`. Members identify
their source and profile; personal members also identify their local service.
A broker reservation carries this object in `broker` in place of `offer`.
Core validates its closed native policy and membership before reserving.

- **On connection**, the tab receives granted model and broker summaries.
  For a broker it also needs the member IDs to check availability. Each member
  must resolve uniquely to a locally granted ordinary model or a directly
  authorized instance model. A missing, inaccessible or ambiguous member
  makes that broker unavailable. Selecting an available personal default uses
  its stable target reference from the catalog and takes effect immediately.
- **When starting an operation with a personal broker**, provide Core with the
  selected broker's execution policy: bound member references, routing hints,
  task strategies and ordered fallbacks. For routed tasks include the
  router model and prompt ID. The routing objective is optional. A policy
  containing only fixed tasks may omit the entire router. Include the public model offers needed for its local calls.
  The local owner can see what a broker grant discloses. Endpoints, provider
  credentials, environment names and the rest of the local configuration stay
  on the user's machine.
- **For routed tasks**, the Customizer snapshots the registered UTF-8 Markdown
  template for `policy.router.prompt` when loading local configuration. The
  selected-broker response carries its text. Paths, the registry and unrelated
  templates stay local. A fixed-only policy omits `routingPrompt`. Missing
  or unusable local templates return `409 routing_prompt_unavailable` on
  selection. Core validates the submitted template at reservation and renders
  it only for that operation's router. The router's input limit also applies
  to the expanded text. A hosted or KG prompt with the same ID has no effect.
  Full tracing can record the rendered model input and the template's logical
  ID and content hash. Only put text in the routing file that may be shared
  with the connected instance and the router's provider.

For example, a personal broker can assign planning to local Ollama and query
writing to an instance model. Core delegates the planning call, checks the
user's direct access before calling the hosted query worker, and executes any
accepted SPARQL tool call itself. The local service checks its own grant for
each personal model call.
