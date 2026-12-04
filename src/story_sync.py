"""Preview and confirm one story transfer between the connected Editor and Git."""

from dataclasses import dataclass
from uuid import UUID

from .configuration import ConfigError
from .model_form import FormError
from .story_destinations import StoryDestinations, _folder, commit_author, last_sync
from .story_git_push import GitPushPlan, RemoteStoryChanged, prepare_push, push_outcome, push_reviewed
from .story_git_pull import read_story, verify_story_head
from .story_outputs import PROJECT, story_outputs


@dataclass
class PushReview:
    story: str
    connection: str
    revision: str
    fingerprint: str
    plan: GitPushPlan


@dataclass
class PullReview:
    story: str
    connection: str
    revision: str
    create: bool
    target: dict
    head: str
    manifest: dict
    repository_chats: bool
    projected_digest: str
    requires_choice: bool
    local_files: dict


def _key(fields):
    value = fields.get("reviewId")
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise FormError("Reopen the sync preview.")
    return value


def _context(server, story, revision, connection=None, opening=None):
    with server.settings_lock:
        if not server.data or server.folder_warning:
            raise FormError("Choose a local package first.")
        settings = StoryDestinations(server.data, server.models.instance)
        snapshot = settings.snapshot()
        if snapshot["revision"] != revision:
            raise ConfigError("config_changed")
        owner = server.grants.story_connection(None if opening is not None else story)
        if connection is not None and owner != connection:
            raise FormError("The connected Editor changed. Open the sync preview again.")
        target = opening if opening is not None else snapshot["destinations"].get(story)
        if not target:
            raise FormError("Choose a destination in this story’s sync settings.")
        repo = next((row for row in snapshot["repositories"] if row["id"] == target["repo"]), None)
        if not repo:
            raise FormError("Choose a configured repository.")
        if opening is not None and target["branch"] not in repo["branches"]:
            raise FormError("Choose a branch listed by Test access.")
        return settings, snapshot, target, repo, owner


def _token(server, repo):
    token = server.git_credentials.resolve(repo["url"], repo["credentialId"])
    if not token:
        raise FormError("Enter the GitLab token under Repositories, then reopen the sync preview.")
    return token


def _capture(server, story, target, owner):
    archive = server.grants.capture_story(story, target["chats"], connection=owner)
    return story_outputs(archive, story, chats=target["chats"], html=target["html"], zip=target["zip"])


def _editable(files):
    return {path: value for path, value in files.items() if path == PROJECT or path.startswith("assets/")}


def _pull_preview(server, key, revision, owner, repo, target, *, expected=None, local_files=None):
    create = expected is None
    incoming = read_story(repo["url"], _token(server, repo), target["branch"], target["folder"],
                          chats=target["chats"], expected_story=expected)
    story = incoming.story_id
    _, snapshot, _, _, _ = _context(server, story, revision, owner, target if create else None)
    existing = {}
    if create and story in snapshot["destinations"]:
        linked = snapshot["destinations"][story]
        repository = next(r for r in snapshot["repositories"] if r["id"] == linked["repo"])
        existing["existingDestination"] = {"repository": repository["name"], "branch": linked["branch"],
                                           "folder": linked["folder"], "chats": linked["chats"]}
    before = local_files or {}
    after = {p: row["digest"] for p, row in incoming.manifest.items()}
    after[PROJECT] = incoming.projected_project_digest
    changes = {"add": sorted(after.keys() - before.keys()), "remove": sorted(before.keys() - after.keys()),
               "update": sorted(p for p in after.keys() & before.keys() if after[p] != before[p])}
    previous = last_sync(target)
    common = {p: row["digest"] for p, row in _editable(previous.get("manifest", {})).items()}
    if "localProjectDigest" in previous:
        common[PROJECT] = previous["localProjectDigest"]
    choice = not create and before != common and before != after
    review = PullReview(story, owner, revision, create, target, incoming.head, incoming.manifest,
                        incoming.repository_chats, incoming.projected_project_digest, choice, before)
    try:
        counts = server.grants.prepare_story_pull(key, story, incoming.archive, include_chats=target["chats"],
                                                  create=create, connection=owner)
        _context(server, story, revision, owner, target if create else None)
        server.grants.retain_story_review(key, story, owner, review)
    except Exception:
        server.grants.cancel_story_pull(key)
        raise
    return {"reviewId": key, "direction": "pull", "changed": True, "changes": changes, "head": incoming.head,
            "repository": repo["name"], "url": repo["url"], "branch": target["branch"], "folder": target["folder"],
            "create": create, "storyId": story, "title": incoming.title, "chats": target["chats"],
            "requiresChoice": choice, **existing, **counts}


def review_open(server, fields):
    key = _key(fields)
    chats = fields.get("chats", False)
    if type(chats) is not bool:
        raise FormError("Choose whether to import the saved chats.")
    target = {"repo": fields.get("repo"), "branch": fields.get("branch"), "folder": _folder(fields.get("folder")),
              "chats": chats}
    _, snapshot, _, repo, owner = _context(server, None, fields.get("revision"), opening=target)
    return _pull_preview(server, key, snapshot["revision"], owner, repo, target)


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
    last = last_sync(target)
    try:
        plan = prepare_push(repo["url"], token, target["branch"], target["folder"],
                            outputs.files, outputs.digests, last.get("manifest", {}))
    except RemoteStoryChanged:
        return _pull_preview(server, key, snapshot["revision"], owner, repo, target,
                             expected=story, local_files=_editable(outputs.digests))
    _context(server, story, snapshot["revision"], owner)
    changed = any(plan.changes.values())
    review = PushReview(story, owner, snapshot["revision"], outputs.fingerprint, plan) if changed else None
    server.grants.retain_story_review(key, story, owner, review)
    return {"reviewId": key, "direction": "push", "changed": changed, "changes": plan.changes, "head": plan.head,
            "repository": repo["name"], "url": repo["url"], "branch": target["branch"], "folder": target["folder"],
            "author": snapshot["authors"].get(repo["credentialId"]), "chats": target["chats"],
            "chatCount": outputs.chat_count, "previousChats": last.get("chats", False),
            "html": target["html"], "zip": target["zip"]}


def confirm_push(server, fields):
    key = _key(fields)
    author = commit_author(fields.get("name"), fields.get("email"))
    message = fields.get("message")
    if not isinstance(message, str) or not message.strip() or "\0" in message:
        raise FormError("Enter a commit message.")
    review = server.grants.take_story_review(key)
    if not isinstance(review, PushReview):
        server.grants.cancel_story_pull(key)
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


def confirm_pull(server, fields):
    key = _key(fields)
    review = server.grants.take_story_review(key)
    if not isinstance(review, PullReview):
        raise FormError("This sync preview is closed. Open it again before confirming.")
    try:
        if review.requires_choice and fields.get("useGitVersion") is not True:
            raise FormError("Choose Use Git version to replace the Editor’s changes.")
        opening = review.target if review.create else None
        _, _, target, repo, _ = _context(server, review.story, review.revision, review.connection, opening)
        if not review.create:
            capture = _capture(server, review.story, {**target, "html": False, "zip": False}, review.connection)
            if _editable(capture.digests) != review.local_files:
                raise FormError("This story changed after the preview. Open Sync again before applying the Git version.")
        verify_story_head(repo["url"], _token(server, repo), target["branch"], review.head)
        _context(server, review.story, review.revision, review.connection, opening)
        server.grants.apply_story_pull(key, connection=review.connection)
        if not review.create:
            try:
                with server.settings_lock:
                    if server.data is None or server.folder_warning:
                        raise ConfigError("config_changed")
                    current = StoryDestinations(server.data, server.models.instance)
                    current.finish_pull(review.revision, review.story, review.head, review.manifest,
                                        chats=review.repository_chats, local_digest=review.projected_digest)
            except (OSError, ConfigError, FormError, KeyError) as error:
                raise FormError("The Editor applied the story. Open Sync again to review it and record its Git revision.") from error
        return {"pulledStory": review.story, "pulledCommit": review.head, "created": review.create}
    finally:
        server.grants.cancel_story_pull(key)


def cancel_review(server, fields):
    key = _key(fields)
    server.grants.take_story_review(key)
    server.grants.cancel_story_pull(key)
