# LODEON Customizer connection protocol v1

This contract covers Editor connections, graph and model discovery, and personal model invocation. The desktop
app bundles the Core runtime and its public payload schemas. Local model routes, the Core exchange and the hosted Settings catalog client
are implemented. The Editor also runs the v1 invocation exchange for chat,
probe and suggestions. Each reservation binds its own grant connection,
catalog revision, graph and selected target. Personal probes run fresh on the
active connection. The standard Assistant HTTP response completes the operation.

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
browser and deployment policy permit the local request. Every model route,
including preflight, checks Host and the exact configured Origin. A missing,
opaque or foreign Origin is denied. Responses use `Cache-Control: no-store`
and `Vary: Origin`. Only the configured origin receives a matching
`Access-Control-Allow-Origin`. Browser permission is independent of the saved
instance. The existing browser evidence and its limits are in the roadmap.

| Method and path | Request | Result |
| --- | --- | --- |
| POST `/v1/connect` | JSON `{instance: deploymentURL, models: boolean, knowledgeGraphs?: GraphSummary[]}` from the saved instance’s origin. The models flag grants model routes. When graph customization is permitted, the tab supplies its authorized graph summaries. | `200 {connectionId, grant, expiresInSeconds}` |
| GET `/v1/catalog` | Local bearer grant | `200 {revision, models}` |
| GET `/v1/targets` | Model-scoped bearer grant | Models, broker summaries and optional default |
| GET `/v1/graphs` | Graph-scoped bearer grant | `{graphs: [{target, label, description?, instanceProfileId?}], defaultTarget?}`. A graph target contains `{source: "personal", serviceId, profileId}`. |
| POST `/v1/changes` | Bearer grant and `{revision: string}` | `200 {revision: string}` containing the current opaque change cursor. Only one request may wait per grant. |
| POST `/v1/instance-models` | Grant and `{models: [{id, label, provider, sampling}]}` from the current authorized instance status | Per-model sampling overrides for those IDs. Sampling accepts only optional temperature and topP. The connected tab can repeat this exchange with its authorized instance roster to refresh saved overrides. An empty result clears its previous overrides. The roster expires with its grant. |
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

Each graph summary has an `id` and `label` and may include `description`, `active`
and `externalToolCount`. The last field counts configured assignments. Individual
tool availability remains unknown. The tab omits the roster without graph
permission and sends an empty list if it can share graphs but has none. The
desktop keeps this metadata in the active grant. The Editor disconnects when
the session or its permissions change and obtains a new authorized grant when appropriate. Disconnecting or expiry
removes the roster from the desktop view. A local contribution can override the shared label and description alone.
Testing the endpoint requires a locally supplied address. Editing a published
graph’s source files requires importing its package.

### Remembering the connection and updating catalogs

The Editor remembers the user's Connect choice for one deployment and account in the browser. Each tab pairs separately and keeps its grant, catalogs and change cursor in memory. An explicit Disconnect clears the shared choice, cancels requests and releases the active tab grants. When the app becomes available after a restart, a remembered connection performs the handshake again.

At connection, send `{"revision": ""}` to `/changes` before reading the authorized catalogs. Poll again with the returned cursor. The service wakes the request after a successful change or returns the same cursor after at most 15 seconds. Expiry and revocation interrupt the poll. A waiting request holds no package lock and reads no files. The cursor reflects the grant's model and graph scopes. A connection-only grant sees a constant cursor. On a changed cursor, fetch the authorized catalogs again, including saved sampling overrides. A resource-only save can change the cursor while keeping every displayed label identical. Model operations continue to validate the separate `/targets` revision.

Graph offers contain public labels, descriptions and identities. On **Customize for this package**, the desktop records the source deployment for the graph in the excluded `.data/instance-graph-sources.yml`. It only offers that override if the same deployment grants access to the original graph. An imported partial definition needs a matching entry in the grant's graph roster. A complete independently authored graph keeps its own personal identity even when a hosted graph has the same ID. Graph discovery grants no right to execute the graph or retrieve package files.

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
| `kind, knowledgeGraphProfileId, revision, connectionId` plus one of `offer`, `broker`, `instance` and optional `instanceSettings` | Tab → Core | Authorize and reserve the exchange for exactly one `chat`, `probe` or `suggestions` request. Core applies its own policy and budget to all browser-supplied metadata. |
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
Status exposes the effective session permissions in `customizer: {allowed, models, knowledgeGraphs}` independently of the installed-model count. The Editor requests the model scope only when `models` is true. A connection-only grant is denied on every local model route. The KG permission enables the authorized roster exchange and graph catalog. Service
addresses, other users' offers and local pairing state stay out of status.

1. **Reserve.** `POST /operations` accepts exactly one selection (personal offer, personal broker or installed model ID in `instance`) and
   returns `201 {operationId, operationToken, expiresInSeconds}`. Check the
   operator's opt-ins `customizer.enabled` and `assistant.customizeModels` (both default false) and
   the optional `customizer.access.allowedGroups` using the existing central model
   access policy, plus the ordinary KG and operation permissions. An installed
   model is unnecessary. Bound the number, size and lifetime of reservations,
   including anonymous requests. Optional `instanceSettings` maps directly
   accessible installed member IDs to temperature/topP patches. Direct installed
   selection requires a nonempty patch for that model. A personal broker may
   supply patches solely for its installed members. Each provider call rechecks
   access and merges the patch into a request-local profile. Direct installed
   selection completes through the ordinary HTTP response without polling loopback.
2. **Start once.** The existing chat, probe or suggestions POST carries its
   ordinary payload and the headers `X-Lodeon-Operation-Id` and
   `X-Lodeon-Operation-Token`. Omit the installed `modelId`. Bind before
   tracing, reject a conflicting model, kind or graph, and attach the reserved
   selection and authorized sampling values to that request. Keep the existing operation open for its ordinary
   final HTTP response. The gateway exposes at most one pending invocation
   per operation and waits on a condition until reply, cancellation or timeout.
3. **Deliver once.** `POST /next` with both headers and empty body waits up
   to 15 seconds or the earlier remaining deadline. `204` means poll again.
   `200` delivers the invocation and atomically marks it delivered. Only one
   poll may wait per operation. A delivered invocation is never redelivered.
   The tab submits it once to the local service.
4. **Resume once.** `POST /result` with both headers and the terminal envelope
   returns `204` after atomic acceptance. Match the session, operation,
   connection and outstanding delivered call. A missing, expired, cancelled,
   duplicate or mismatched result cannot advance the gateway. Core executes
   authorized Tools and may publish another call through the same exchange.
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
to 2 MiB per JSON request body.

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
  router selection, objective, routing prompt ID, task strategies and ordered
  fallbacks. Include the public model offers needed for its local calls.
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
