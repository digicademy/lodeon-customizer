"""Prepare and confirm a single desktop-initiated story push."""

from dataclasses import dataclass
from uuid import UUID

from .configuration import ConfigError
from .model_form import FormError
from .story_destinations import StoryDestinations, commit_author
from .story_git_push import GitPushPlan, prepare_push, push_outcome, push_reviewed
from .story_outputs import story_outputs


@dataclass
class PushReview:
    story: str
    connection: str
    revision: str
    fingerprint: str
    plan: GitPushPlan


def _key(fields):
    value = fields.get("reviewId")
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise FormError("Reopen the sync preview.")
    return value


def _context(server, story, revision, connection=None):
    with server.settings_lock:
        if not server.data or server.folder_warning:
            raise FormError("Choose a local package first.")
        settings = StoryDestinations(server.data, server.models.instance)
        snapshot = settings.snapshot()
        if snapshot["revision"] != revision:
            raise ConfigError("config_changed")
        owner = server.grants.story_connection(story)
        if connection is not None and owner != connection:
            raise FormError("The connected Editor changed. Open the sync preview again.")
        target = snapshot["destinations"].get(story)
        if not target:
            raise FormError("Choose a destination in this story’s sync settings.")
        repo = next(row for row in snapshot["repositories"] if row["id"] == target["repo"])
        return settings, snapshot, target, repo, owner


def _token(server, repo):
    token = server.git_credentials.resolve(repo["url"], repo["credentialId"])
    if not token:
        raise FormError("Enter the GitLab token under Repositories, then reopen the sync preview.")
    return token


def _capture(server, story, target, owner):
    archive = server.grants.capture_story(story, target["chats"], connection=owner)
    return story_outputs(archive, story, chats=target["chats"], html=target["html"], zip=target["zip"])


def open_review(server, fields):
    key = _key(fields)
    story = fields.get("storyId")
    settings, snapshot, target, repo, owner = _context(server, story, fields.get("revision"))
    token = _token(server, repo)
    if pending := target.get("pendingPush"):
        outcome = push_outcome(repo["url"], token, target["branch"], base=pending["base"], commit=pending["commit"])
        if outcome not in {"accepted", "not_applied"}:
            raise FormError("GitLab could not verify the last push. Try the preview again.")
        settings.finish_push(snapshot["revision"], story, pending["commit"], accepted=outcome == "accepted")
        snapshot = settings.snapshot()
        target = snapshot["destinations"][story]

    outputs = _capture(server, story, target, owner)
    last = target.get("lastPush", {})
    plan = prepare_push(repo["url"], token, target["branch"], target["folder"],
                        outputs.files, outputs.digests, last.get("manifest", {}))
    _context(server, story, snapshot["revision"], owner)
    changed = any(plan.changes.values())
    review = PushReview(story, owner, snapshot["revision"], outputs.fingerprint, plan) if changed else None
    server.grants.retain_story_review(key, story, owner, review)
    return {"reviewId": key, "changed": changed, "changes": plan.changes, "head": plan.head,
            "repository": repo["name"], "url": repo["url"], "branch": target["branch"], "folder": target["folder"],
            "author": snapshot["authors"].get(repo["credentialId"]), "chats": target["chats"],
            "chatCount": outputs.chat_count, "previousChats": last.get("chats", False),
            "html": target["html"], "zip": target["zip"]}


def confirm_review(server, fields):
    key = _key(fields)
    author = commit_author(fields.get("name"), fields.get("email"))
    message = fields.get("message")
    if not isinstance(message, str) or not message.strip() or "\0" in message:
        raise FormError("Enter a commit message.")
    review = server.grants.take_story_review(key)
    if review is None:
        raise FormError("This sync preview is closed. Open it again before confirming.")
    story, owner = review.story, review.connection
    settings, _, target, repo, _ = _context(server, story, review.revision, owner)
    if _capture(server, story, target, owner).fingerprint != review.fingerprint:
        raise FormError("This story changed after the preview. Review its current files before pushing.")
    token = _token(server, repo)

    def before_send(commit):
        _context(server, story, review.revision, owner)
        record = {"base": review.plan.head, "commit": commit, "manifest": review.plan.manifest,
                  "chats": target["chats"]}
        settings.stage_push(review.revision, story, record, author)

    commit = push_reviewed(review.plan, token, message.strip(), author["name"], author["email"], before_send=before_send)
    try:
        settings.finish_push(settings.snapshot()["revision"], story, commit, accepted=True)
    except (OSError, ConfigError, FormError, KeyError) as error:
        raise FormError("GitLab accepted the push. Reopen Sync to verify the commit and restore its local record.") from error
    return commit


def cancel_review(server, fields):
    server.grants.take_story_review(_key(fields))
