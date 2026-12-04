# Story sync connection

**Git sync** is one tool in the Customizer’s **Stories** area. Each story can bind to one repository, branch and folder. Several stories can share a repository and branch in separate folders. The Editor owns the working copies in its browser profile. The Customizer owns repository bindings, previews and transfers.

## Connected story list

The Editor opens the connection with `POST /v1/connect`, then supplies its lists through `POST /v1/update`. Each authorized connection shares the stable ID and title of every saved story in the browser’s picker, including closed stories. This also applies when model and graph customization are switched off. Sharing saved chats in a Git transfer requires an explicit choice for each destination.

Creating, importing, renaming or deleting a saved story refreshes the list. Updates use the same grant. The desktop holds the titles in memory and shows the most recently connected eligible tab’s list. Disconnecting or expiry releases its data. A failed story lookup is shown as unavailable. Model and graph operations can continue. The [wire protocol](../../PROTOCOL.md) specifies how the three lists are updated independently.

## Three operations between the desktop and Editor

| Operation | Editor behavior |
| --- | --- |
| List stories on connection | Supply all story IDs and titles from the Editor’s picker. The desktop joins these with its locally configured destinations. |
| Read a selected story | Capture current edits and return one revision with `project.lodeon.json`, derived `story.md` and owned assets. Apply the destination’s saved chat choice before transferring data. Compare actual content independently of export timestamps. |
| Apply a reviewed snapshot | The same connected tab downloads one archive from loopback for preview. Before applying it, check the Git revision, live grant and the Editor’s working copy. A second tab holding the story pauses preview or confirmation. Apply the story and its media in one transaction. Opening from Git can create a missing ID. Updating a closed story preserves the active selection. |

With chats off, push omits saved chats, their tool evidence and chat files. Pull preserves private chats and their retention setting. With chats on, preview any chat replacement or removal. Changing repository, provider connection, branch or folder resets the choice. Git credentials, repository settings and Git traffic stay between the desktop and the chosen provider. The desktop rechecks the reviewed Git head before writing. When a batch updates sibling folders on one branch, it must account for its own writes and request a new review if someone else changes that branch.

## Portable outputs

The existing Editor ZIP serializer can build `story.lodeon.zip` from the same authorized snapshot, assets and projected chat files used for the raw export. Keep the ZIP beside the website so the author can share the editable project separately. Anyone with read access to a chat-enabled project file or ZIP can read the included conversations.

The current Publish workflow builds the instance site. Portable HTML needs a local single-story export. Write `site/index.html` and its styles, scripts and owned media using relative paths within `site/`. Render from the authored story and keep saved chat history out of the website. Content already inserted by the author into the story remains visible. Features that require an instance API, such as expanding a Graph Explorer node, should show available saved content or identify the unavailable interaction. Externally hosted media and embeds still depend on their sources.

Accept the export by serving just `site/` under a subpath on another host, with the original instance unavailable. Check text, local media, links and the representation of instance-backed nodes. Git sync must work without calling the instance’s Preview or Publish service. The author can deploy the generated folder using their own hosting permissions. On pull, editable content comes from `project.lodeon.json` and its assets.

## Approved GitLab connection and credential storage

1. **First provider and connection.** Support existing repositories on GitLab.com and self-managed GitLab via Git over HTTPS. Bundle Dulwich in the desktop app so users only need the repository URL and their token. **Test access** lists the branches the server exposes for reading. GitLab enforces write permission when a user confirms a push. Git over HTTPS supports tokens scoped to `read_repository` for reading or `write_repository` for reading and pushing. [GitLab token authentication](https://docs.gitlab.com/user/profile/personal_access_tokens/#use-git-over-https) · [Dulwich](https://www.dulwich.io/)
2. **Remember the credential.** Keep a token in the running Customizer by default. **Remember token on this computer** uses the operating system’s credential store via the Python keyring library. If secure storage is unavailable or locked, show that the token is usable for this session only. Restrict reuse of a saved credential to the same GitLab origin. Keep repository and destination settings in the open package’s private `.data/` area with a credential reference. Associate a story binding with its Editor deployment and stable story ID so that renaming a story preserves the target. [Supported credential stores](https://keyring.readthedocs.io/en/latest/)

## Approved single-story push

- **Commit identity.** On the first push for a Git credential, the author enters a name and email address. Git records them as author and committer, visible in the repository’s history. The desktop remembers the identity for that credential and lets the author edit both it and the commit message in the preview.
- **Portable website.** The desktop renders the authored document, its saved results and referenced local media. A saved SPARQL table remains readable away from the workbench. Expanding a graph requires LODEON and is identified on the page. The editable project keeps all its owned assets. The standalone website includes only the ones it uses.
- **Delivery of the selected story.** Opening its preview wakes the existing `/v1/changes` poll of the Editor tab that supplied the list. The request names one story, its chat choice and a single-use request ID. The tab posts the binary Editor ZIP to `/v1/stories/snapshot` using the same live grant. The desktop extracts the raw story files from this archive and can offer the same bytes as `story.lodeon.zip`. Confirmation checks the current story content and reviewed Git branch before sending files. Repository coordinates and credentials stay in the desktop app.

## Approved single-story pull

- **Delivery.** The same connected tab receives preparation and confirmation through its change poll. It retrieves the reviewed archive from the local `/v1/stories/pull` route. Acknowledging a preview reports the local and incoming chat counts. Applying requires an explicit confirmation.
- **Other tabs.** Every Editor tab registers its open story with browser Web Locks. Another tab holding the same story pauses both review and confirmation. Switching stories or closing that tab releases the working copy. If the browser cannot check other tabs, it reports the limitation.
- **One-time opening.** A new ID starts without a binding. When the browser has lost a story whose destination the Customizer already knows, the preview displays that destination before the story opens. Preserve its branch, folder, saved chat choice and last sync record. The selected import source can be different. The fresh import's own chat choice starts off.
