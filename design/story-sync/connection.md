# Story sync connection

**Git sync** is one tool in the Customizer’s **Stories** area. Each story can bind to one repository, branch and folder. Several stories can share a repository and branch in separate folders. The Editor owns the working copies in its browser profile. The Customizer owns repository bindings, previews and transfers.

## Connected story list

The Editor opens the connection with `POST /v1/connect`, then supplies its lists through `POST /v1/update`. Each authorized connection shares the stable ID and title of every saved story in the browser’s picker, including closed stories. This also applies when model and graph customization are switched off. Sharing saved chats in a future Git transfer requires an explicit choice for each destination.

Creating, importing, renaming or deleting a saved story refreshes the list. Updates use the same grant. The desktop holds the titles in memory and shows the most recently connected eligible tab’s list. Disconnecting or expiry releases its data. A failed story lookup is shown as unavailable. Model and graph operations can continue. The [wire protocol](../../PROTOCOL.md) specifies how the three lists are updated independently.

## Three operations between the desktop and Editor

| Planned operation | Editor behavior |
| --- | --- |
| List stories on connection | Supply all story IDs and titles from the Editor’s picker. The desktop joins these with its locally configured destinations. |
| Read a selected story | Capture current edits and return one revision with `project.lodeon.json`, derived `story.md` and owned assets. Apply the destination’s saved chat choice before transferring data. Compare actual content independently of export timestamps. |
| Apply a reviewed snapshot | Validate the project and assets with the existing package reader. Check for pending edits in other tabs. In one transaction check the reviewed ID and local revision and write the project and assets. Opening from Git can create a missing ID. A changed working copy requires a new preview. Updating a closed story preserves the active selection. |

With chats off, push omits saved chats, their tool evidence and chat files. Pull preserves private chats and their retention setting. With chats on, preview any chat replacement or removal. Changing repository, provider connection, branch or folder resets the choice. Git credentials, repository settings and Git traffic stay between the desktop and the chosen provider. The desktop rechecks the reviewed Git head before writing. When a batch updates sibling folders on one branch, it must account for its own writes and request a new review if someone else changes that branch.

## Portable outputs

The existing Editor ZIP serializer can build `story.lodeon.zip` from the same authorized snapshot, assets and projected chat files used for the raw export. Keep the ZIP beside the website so the author can share the editable project separately. Anyone with read access to a chat-enabled project file or ZIP can read the included conversations.

The current Publish workflow builds the instance site. Portable HTML needs a local single-story export. Write `site/index.html` and its styles, scripts and owned media using relative paths within `site/`. Render from the authored story and keep saved chat history out of the website. Content already inserted by the author into the story remains visible. Features that require an instance API, such as expanding a Graph Explorer node, should show available saved content or identify the unavailable interaction. Externally hosted media and embeds still depend on their sources.

Accept the export by serving just `site/` under a subpath on another host, with the original instance unavailable. Check text, local media, links and the representation of instance-backed nodes. Git sync must work without calling the instance’s Preview or Publish service. The author can deploy the generated folder using their own hosting permissions. On pull, editable content comes from `project.lodeon.json` and its assets.

## Approved GitLab connection and credential storage

1. **First provider and connection.** Support existing repositories on GitLab.com and self-managed GitLab via Git over HTTPS. Bundle Dulwich in the desktop app so users only need the repository URL and their token. **Test access** lists the branches the server exposes for reading. GitLab enforces write permission when a user confirms a push in a later step. Git over HTTPS supports tokens scoped to `read_repository` for reading or `write_repository` for reading and pushing. [GitLab token authentication](https://docs.gitlab.com/user/profile/personal_access_tokens/#use-git-over-https) · [Dulwich](https://www.dulwich.io/)
2. **Remember the credential.** Keep a token in the running Customizer by default. **Remember token on this computer** uses the operating system’s credential store via the Python keyring library. If secure storage is unavailable or locked, show that the token is usable for this session only. Restrict reuse of a saved credential to the same GitLab origin. Keep repository and destination settings in the open package’s private `.data/` area with a credential reference. Associate a story binding with its Editor deployment and stable story ID so that renaming a story preserves the target. [Supported credential stores](https://keyring.readthedocs.io/en/latest/)

## Step 4 decisions for review

- **Commit identity.** Git over HTTPS authenticates the push. A Git commit also records an author and committer name and email address, visible to readers of the repository. The proposal is to enter these once for each local Git credential when preparing its first push. A GitLab private commit email address can be used. Reading branches needs no commit identity. The commit message remains editable in **Review sync**.
- **Portable website.** The proposal is to render the authored document and its saved results locally. For example, a SPARQL node with a saved result table can show that table even though the Markdown export contains the query. A graph expansion that requires the instance is identified on the page. Only media used on the page go under `site/`. The editable project still includes its owned assets.
- **Delivery of the selected story.** Opening its sync preview would wake the existing `/v1/changes` request for the Editor tab that supplied the list. That tab would receive the story ID, chat choice and a one-time request ID. The proposed `POST /v1/stories/snapshot` would accept the binary LODEON ZIP for that request under the same live grant. This keeps photos and other binary files out of the roster JSON. The desktop would read the editable files from the ZIP and could include the same bytes as `story.lodeon.zip`. Git credentials and repository coordinates stay in the local app. The approved `/v1/connect` and `/v1/update` calls continue to handle connection and list updates.
