"""Review the linked stories from one Editor and confirm the selected transfers."""

from dataclasses import dataclass, field
from uuid import uuid4

from . import story_sync
from .configuration import ConfigError
from .errors import FormError
from .story_destinations import commit_author


@dataclass
class ReviewedRow:
    title: str
    direction: str
    head: str = ""
    content: str = ""
    branch: tuple = ()
    credential: str = ""
    author: dict | None = None
    push_allowed: bool = True
    commit_needed: bool = True
    error: str = ""


@dataclass
class Batch:
    key: str
    connection: str
    revision: str
    rows: dict[str, ReviewedRow] = field(default_factory=dict)
    ready: bool = False
    reading: str = ""

    def advanced(self, revision):
        # Only a receipt written by this request may advance the reviewed settings.
        self.revision = revision

    def request(self, story):
        return {
            "storyId": story,
            "connection": self.connection,
            "reviewId": str(uuid4()),
            "revision": self.revision,
        }


def _failure(error):
    if isinstance(error, ConfigError):
        return "Story sync settings changed. Open a new review."
    if isinstance(error, FormError):
        return str(error)
    return "The story could not be read or saved. Open a new review."


def open_review(server, fields, settings):
    key = story_sync._key(fields)
    snapshot = settings.snapshot()
    if snapshot["revision"] != fields.get("revision"):
        raise ConfigError("config_changed")
    grants = server.grants
    with grants.lock:
        batch = Batch(key, grants.story_connection(), snapshot["revision"])
        stories = grants.visible_stories()["stories"]
        grants.story_batch = batch
    try:
        return _read_rows(server, settings, snapshot, batch, grants, stories)
    except Exception:
        cancel(server, fields)
        raise


def _read_rows(server, settings, snapshot, batch, grants, stories):
    repositories = {repo["id"]: repo for repo in snapshot["repositories"]}
    rows = []
    for story in stories:
        story_id, title = story["id"], story["title"]
        target = snapshot["destinations"].get(story_id)
        if target is None:
            continue
        repo = repositories[target["repo"]]
        request = batch.request(story_id)
        with grants.lock:
            if grants.story_batch is not batch:
                raise FormError("This sync review is closed.")
            batch.reading = request["reviewId"]
        try:
            row, content, branch, credential = story_sync.batch_row_review(
                server, request, revision_changed=batch.advanced
            )
            push = row.get("push", row)
            saved = ReviewedRow(
                title,
                row["direction"],
                head=row["head"],
                content=content,
                branch=branch,
                credential=credential,
                author=snapshot["authors"].get(credential),
                push_allowed=not push.get("error"),
                commit_needed=push.get("changed") is not False,
            )
            row = {
                **row,
                "credentialId": credential,
                "credentialName": repo["credentialName"],
                "author": saved.author,
            }
            row.pop("reviewId", None)
        except (FormError, OSError) as error:
            saved = ReviewedRow(title, "error", error=_failure(error))
            row = {
                "direction": "error",
                "error": saved.error,
                "repository": repo["name"],
                "branch": target["branch"],
                "folder": target["folder"],
            }
        finally:
            story_sync.cancel_review(server, request)
            with grants.lock:
                batch.reading = ""
        batch.rows[story_id] = saved
        rows.append({**row, "title": title, "storyId": story_id})

    with server.settings_lock, grants.lock:
        if grants is not server.grants or grants.story_connection() != batch.connection:
            raise FormError("The connected Editor changed. Open a new sync review.")
        if settings.snapshot()["revision"] != batch.revision:
            raise ConfigError("config_changed")
        if grants.story_batch is not batch:
            raise FormError("This sync review is closed.")
        visible = {story["id"] for story in grants.visible_stories()["stories"]}
        rows = [row for row in rows if row["storyId"] in visible]
        batch.rows = {story: row for story, row in batch.rows.items() if story in visible}
        batch.ready = True
    return {"reviewId": batch.key, "rows": rows}


def _choices(batch, fields):
    choices, authors = {}, {}
    requested = fields.get("choices")
    supplied = fields.get("authors", {})
    if not isinstance(requested, list) or not requested or not isinstance(supplied, dict):
        raise FormError("Select the stories to sync.")
    for choice in requested:
        if not isinstance(choice, dict):
            raise FormError("Select a reviewed transfer.")
        story, action = choice.get("storyId"), choice.get("action")
        row = batch.rows.get(story) if isinstance(story, str) else None
        if (
            row is None
            or story in choices
            or action not in ("push", "pull")
            or row.direction not in (action, "conflict")
            or action == "push"
            and not row.push_allowed
        ):
            raise FormError("Select a direction offered in this review for each story.")
        choices[story] = action
        if action == "push" and row.commit_needed:
            identity = supplied.get(row.credential, row.author)
            if not isinstance(identity, dict):
                raise FormError("Enter the name and email address to record in Git.")
            authors[row.credential] = commit_author(identity.get("name"), identity.get("email"))
    if authors:
        message = fields.get("message")
        if not isinstance(message, str) or not message.strip() or "\0" in message:
            raise FormError("Enter a commit message.")
    return choices, authors


def confirm(server, fields, settings):
    key = story_sync._key(fields)
    grants = server.grants
    with grants.lock:
        batch = grants.story_batch
        if (
            not batch
            or not batch.ready
            or batch.key != key
            or grants.story_connection() != batch.connection
        ):
            raise FormError("This sync review is closed. Review the stories again.")
        if settings.snapshot()["revision"] != batch.revision:
            grants.story_batch = None
            raise ConfigError("config_changed")
        choices, authors = _choices(batch, fields)
        grants.story_batch = None

    results = []
    branch_commits = {}
    unconfirmed = set()
    for story, saved in batch.rows.items():
        result = {"storyId": story, "title": saved.title}
        results.append(result)
        action = choices.get(story)
        if not action:
            result["status"] = "current" if saved.direction == "current" else "skipped"
            if saved.error:
                result.update(status="failed", error=saved.error)
            continue
        request = batch.request(story)
        push_revision = None
        try:
            if saved.branch in unconfirmed:
                raise FormError(
                    "An earlier push on this branch could not be confirmed. Reopen Sync to check its outcome."
                )
            fresh, content, branch, credential = story_sync.batch_row_review(
                server, request, revision_changed=batch.advanced
            )
            # A sibling push advances the *branch*, while this story's files
            # and the starting revision originally reviewed must still match.
            base, expected = branch_commits.get(saved.branch, (saved.head, saved.head))
            if (
                saved.head != base
                or fresh["head"] != expected
                or content != saved.content
                or fresh["direction"] != saved.direction
                or branch != saved.branch
                or credential != saved.credential
            ):
                raise FormError(
                    "The story or Git branch changed after review. Review this story again."
                )
            if action == "push":
                push_revision = batch.revision
                commit = story_sync.confirm_push(
                    server,
                    {
                        **request,
                        "message": fields.get("message", ""),
                        **authors.get(credential, {}),
                    },
                    revision_changed=batch.advanced,
                )
                if saved.commit_needed:
                    branch_commits[branch] = (base, commit)
                result.update(status="pushed" if saved.commit_needed else "current", commit=commit)
            else:
                outcome = story_sync.confirm_pull(
                    server,
                    {**request, "useGitVersion": saved.direction == "conflict"},
                    revision_changed=batch.advanced,
                )
                result.update(status="pulled", commit=outcome["pulledCommit"])
        except (ConfigError, FormError, OSError) as error:
            result.update(status="failed", error=_failure(error))
            if push_revision is not None and batch.revision != push_revision:
                unconfirmed.add(saved.branch)
        finally:
            story_sync.cancel_review(server, request)
    return results


def cancel(server, fields):
    key = story_sync._key(fields)
    grants = server.grants
    with grants.lock:
        batch = grants.story_batch
        if batch and batch.key == key:
            grants.story_batch = None
            if batch.reading:
                grants.cancel_story_pull(batch.reading)
            return True
        return False
