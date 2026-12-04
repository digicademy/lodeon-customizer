# Story sync connection · Step 1 proposal

**Git sync** is one tool in the Customizer’s **Stories** area. Each story can bind to one repository, branch and folder. Several stories can share a repository and branch in separate folders. The Editor owns the working copies in its browser profile. The Customizer owns repository bindings, previews and transfers.

## Permission

Proposed instance settings:

```yaml
customizer:
  enabled: true
projectTransfer:
  storySync: true
```

The proposed `projectTransfer.storySync` defaults to false. Core combines it with the existing Customizer connection policy, including login and allowed groups where authentication is enabled. With login disabled, enabling both switches permits the public Editor context. Story transfer works independently of models and knowledge graphs.

The proposed **Customize Workbench** connection offers a separate story permission when the instance enables it. A user who previously connected models or graphs must actively grant story access before the desktop receives even story titles. Remember that choice for the deployment and account using the Editor’s existing connection settings.

The Editor requests story scope on its expiring local grant after checking the current instance permission and the user’s choice. The grant belongs to the live tab and configured deployment. The desktop checks its origin and grant on every exchange. The Editor keeps browser credentials on the instance side. Its story picker reflects browser storage, which can span accounts on the same origin. On disconnect, account change or loss of permission, discard pending requests and late replies. Resume only after fresh authorization. See the [existing connection contract](../../PROTOCOL.md#local-connection).

## Three operations between the desktop and Editor

| Desktop request | Editor response or effect |
| --- | --- |
| List stories | Return story IDs and titles in the connected browser. The desktop joins these with its locally configured destinations. |
| Read a selected story | Capture current edits and return one revision with `project.lodeon.json`, derived `story.md` and owned assets. Apply the destination’s saved chat choice before transferring data. Compare actual content independently of export timestamps. |
| Apply a reviewed snapshot | Validate the project and assets with the existing package reader. Check for pending edits in other tabs. In one transaction check the reviewed ID and local revision and write the project and assets. Opening from Git can create a missing ID. A changed working copy requires a new preview. Updating a closed story preserves the active selection. |

With chats off, push omits saved chats, their tool evidence and chat files. Pull preserves private chats and their retention setting. With chats on, preview any chat replacement or removal. Changing repository, provider connection, branch or folder resets the choice. Git credentials, repository settings and Git traffic stay between the desktop and the chosen provider. The instance backend handles permission checks. The desktop rechecks the reviewed Git head before writing. When a batch updates sibling folders on one branch, it must account for its own writes and request a new review if someone else changes that branch.

## Portable outputs

The existing Editor ZIP serializer can build `story.lodeon.zip` from the same authorized snapshot, assets and projected chat files used for the raw export. Keep the ZIP beside the website so the author can share the editable project separately. Anyone with read access to a chat-enabled project file or ZIP can read the included conversations.

The current Publish workflow builds the instance site. Portable HTML needs a local single-story export. Write `site/index.html` and its styles, scripts and owned media using relative paths within `site/`. Render from the authored story and keep saved chat history out of the website. Content already inserted by the author into the story remains visible. Features that require an instance API, such as expanding a Graph Explorer node, should show available saved content or identify the unavailable interaction. Externally hosted media and embeds still depend on their sources.

Accept the export by serving just `site/` under a subpath on another host, with the original instance unavailable. Check text, local media, links and the representation of instance-backed nodes. Git sync must work without calling the instance’s Preview or Publish service. The author can deploy the generated folder using their own hosting permissions. On pull, editable content comes from `project.lodeon.json` and its assets.

## Decisions for review

1. **Instance permission.** Adopt the two settings above and the existing Customizer group policy.
2. **First provider.** Offer GitLab over HTTPS. Paste an existing repository URL and enter a token permitted to read or push there. The GitLab host enforces repository and branch access. [GitLab token authentication](https://docs.gitlab.com/user/profile/personal_access_tokens/)
3. **Remember the credential.** Offer to remember the token in the operating system’s credential store. If unavailable, offer session-only use and ask again after quitting. Keep destination settings locally with a credential reference. Review this behavior on Windows, macOS and Linux before release.
