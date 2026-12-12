"""Preview and confirm one story transfer between the connected Editor and Git."""

from dataclasses import dataclass
from uuid import UUID

from .configuration import ConfigError
from .errors import FormError
from .story_destinations import (
    StoryDestinations,
    _folder,
    commit_author,
    editable_files,
    last_sync,
    workspace_base,
)
from .story_git_access import repository_url
from .story_git_push import (
    GitPushPlan,
    RemoteStoryChanged,
    prepare_push,
    push_outcome,
    push_reviewed,
)
from .story_git_pull import read_story, verify_story_head
from .story_outputs import ARCHIVE, MARKDOWN, PROJECT, _combined, story_outputs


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
    push: PushReview | None = None
    withheld_zip: str | None = None
    bound: bool = True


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
    return story_outputs(
        archive, story, chats=target["chats"], html=target["html"], zip=target["zip"]
    )


def _changes(before, after):
    return {
        "add": sorted(after.keys() - before.keys()),
        "remove": sorted(before.keys() - after.keys()),
        "update": sorted(p for p in after.keys() & before.keys() if after[p] != before[p]),
    }


def _remote_manifest(incoming, last, *, accept_exports=False):
    known = {
        p: hashes
        for p, hashes in last.get("manifest", {}).items()
        if p != PROJECT and not p.startswith("assets/")
    }
    for path, hashes in incoming.exports.items():
        verified_output = path == ARCHIVE or path.startswith("site/")
        if hashes["digest"] is None and known.get(path, {}).get("oid") == hashes["oid"]:
            continue
        if path not in known or verified_output or accept_exports:
            known[path] = hashes
    return {**known, **incoming.manifest}


def _same_location(target, source):
    return target and all(target[k] == source[k] for k in ("repo", "branch", "folder"))


def _recover_push(server, settings, revision, story, target, repo, revision_changed=None):
    pending = target.get("pendingPush")
    if not pending:
        return revision
    outcome = push_outcome(
        repo["url"],
        _token(server, repo),
        target["branch"],
        base=pending["base"],
        commit=pending["commit"],
    )
    if outcome not in {"accepted", "not_applied"}:
        raise FormError("GitLab could not verify the last push. Try the preview again.")
    revision = settings.finish_push(
        revision, story, pending["commit"], accepted=outcome == "accepted"
    )
    if revision_changed:
        revision_changed(revision)
    return revision


def _pull_preview(
    server,
    key,
    revision,
    owner,
    repo,
    target,
    incoming,
    *,
    expected=None,
    local_files=None,
    choice=False,
    push=None,
):
    create = expected is None
    story = incoming.story_id
    settings, snapshot, _, _, _ = _context(
        server, story, revision, owner, target if create else None
    )
    binding = snapshot["destinations"].get(story)
    if create and not _same_location(binding, target):
        binding = None
    if create and binding and binding.get("pendingPush"):
        revision = _recover_push(server, settings, revision, story, binding, repo)
        _, snapshot, _, _, _ = _context(server, story, revision, owner, target)
        binding = snapshot["destinations"][story]
    existing = {}
    if create and story in snapshot["destinations"]:
        linked = snapshot["destinations"][story]
        repository = next(r for r in snapshot["repositories"] if r["id"] == linked["repo"])
        existing["existingDestination"] = {
            "repository": repository["name"],
            "branch": linked["branch"],
            "folder": linked["folder"],
            "chats": linked["chats"],
        }
    before = local_files or {}
    after = {p: row["digest"] for p, row in incoming.manifest.items()}
    after[PROJECT] = incoming.projected_project_digest
    changes = _changes(before, after)
    local_digest = incoming.projected_project_digest
    if (
        create
        and binding
        and target["chats"]
        and not binding["chats"]
        and incoming.repository_chats
    ):
        local_digest = incoming.without_chats_digest()
    review = PullReview(
        story,
        owner,
        revision,
        create,
        target,
        incoming.head,
        _remote_manifest(incoming, last_sync(binding or {}), accept_exports=True),
        incoming.repository_chats,
        local_digest,
        choice,
        before,
        push,
        incoming.withheld_zip if binding and binding["zip"] else None,
        bool(binding),
    )
    try:
        counts = server.grants.prepare_story_pull(
            key,
            story,
            incoming.archive,
            include_chats=target["chats"],
            create=create,
            connection=owner,
        )
        _context(server, story, revision, owner, target if create else None)
        server.grants.retain_story_review(key, story, owner, review)
    except Exception:
        server.grants.cancel_story_pull(key)
        raise
    return {
        "reviewId": key,
        "direction": "pull",
        "changed": True,
        "changes": changes,
        "head": incoming.head,
        "repository": repo["name"],
        "url": repo["url"],
        "branch": target["branch"],
        "folder": target["folder"],
        "create": create,
        "storyId": story,
        "title": incoming.title,
        "chats": target["chats"],
        "requiresChoice": choice,
        **existing,
        **counts,
    }


def review_open(server, fields):
    key = _key(fields)
    chats = fields.get("chats", False)
    if type(chats) is not bool:
        raise FormError("Choose whether to import the saved chats.")
    target = {
        "repo": fields.get("repo"),
        "branch": fields.get("branch"),
        "folder": _folder(fields.get("folder")),
        "chats": chats,
    }
    _, snapshot, _, repo, owner = _context(server, None, fields.get("revision"), opening=target)
    options = {}
    for story, binding in snapshot["destinations"].items():
        if _same_location(binding, target):
            options = {
                "inspect_story": story,
                "html": binding["html"],
                "zip": binding["zip"],
                "withhold_output_chats": not binding["chats"],
                "known": last_sync(binding).get("manifest", {}),
            }
            break
    incoming = read_story(
        repo["url"],
        _token(server, repo),
        target["branch"],
        target["folder"],
        chats=chats,
        expected_story=None,
        **options,
    )
    return _pull_preview(server, key, snapshot["revision"], owner, repo, target, incoming)


def _push_fields(plan, snapshot, repo, target, outputs, last):
    return {
        "changes": plan.changes,
        "changed": any(plan.changes.values()),
        "author": snapshot["authors"].get(repo["credentialId"]),
        "chatCount": outputs.chat_count,
        "previousChats": last.get("chats", False),
        "html": target["html"],
        "zip": target["zip"],
    }


def _matches_private_projection(local, receipt):
    raw = {p: hashes["digest"] for p, hashes in editable_files(receipt.get("manifest", {})).items()}
    projected = receipt.get("localProjectDigest")
    return (
        projected is not None
        and projected != raw.get(PROJECT)
        and local == {**raw, PROJECT: projected}
    )


def batch_row_review(server, fields, *, revision_changed=None):
    key, story = _key(fields), fields.get("storyId")
    settings, snapshot, target, repo, owner = _context(
        server, story, fields.get("revision"), fields.get("connection")
    )
    workspace = server.grants.story_workspace(owner)
    token = _token(server, repo)
    revision = snapshot["revision"]
    if target.get("pendingPush"):
        revision = _recover_push(server, settings, revision, story, target, repo, revision_changed)
        _, snapshot, target, repo, _ = _context(server, story, revision, owner)

    outputs = _capture(server, story, target, owner)
    local = editable_files(outputs.digests)
    last = workspace_base(target, workspace)
    shared = last_sync(target)
    owned = shared.get("manifest", {})
    # The browser supplies the common editable version. Export ownership is
    # shared at this destination, including when another browser last wrote it.
    observed = (
        {
            **{p: v for p, v in owned.items() if p != PROJECT and not p.startswith("assets/")},
            **last["manifest"],
        }
        if last
        else {}
    )
    incoming = None
    conflict = False
    plan = None
    push_fields = {}
    try:
        plan = prepare_push(
            repo["url"],
            token,
            target["branch"],
            target["folder"],
            outputs.files,
            outputs.digests,
            observed,
            projected=_matches_private_projection(local, last),
            withheld_zip=last.get("withheldZip"),
        )
    except RemoteStoryChanged:
        incoming = read_story(
            repo["url"],
            token,
            target["branch"],
            target["folder"],
            chats=target["chats"],
            expected_story=story,
            html=target["html"] or any(p.startswith("site/") for p in owned),
            zip=target["zip"] or ARCHIVE in owned,
            known=owned,
        )
        raw = {p: hashes["digest"] for p, hashes in incoming.manifest.items()}
        after = {**raw, PROJECT: incoming.projected_project_digest}
        baseline = {p: hashes["digest"] for p, hashes in last.get("manifest", {}).items()}
        local_base = {**baseline, PROJECT: last.get("localProjectDigest", baseline.get(PROJECT))}
        conflict = not last or (raw != baseline and local != local_base and local != after)
        observed = _remote_manifest(incoming, shared, accept_exports=conflict)
        if (
            MARKDOWN in incoming.exports
            and outputs.digests.get(MARKDOWN) == incoming.exports[MARKDOWN]["digest"]
        ):
            observed[MARKDOWN] = incoming.exports[MARKDOWN]
        if conflict or raw == baseline or local == after:
            try:
                # Preserve a Git-only private conversation when both editable
                # versions agree, unless the owner is revoking previous consent.
                prior_included = last.get("chats", False) and local_base.get(
                    PROJECT
                ) == baseline.get(PROJECT)
                projected = (
                    bool(last)
                    and local == after
                    and raw != after
                    and not target["chats"]
                    and not prior_included
                )
                plan = prepare_push(
                    repo["url"],
                    token,
                    target["branch"],
                    target["folder"],
                    outputs.files,
                    outputs.digests,
                    observed,
                    expected_head=incoming.head,
                    projected=projected,
                    withheld_zip=incoming.withheld_zip if target["zip"] else None,
                )
            except FormError as error:
                if not conflict:
                    raise
                push_fields = {"error": str(error)}
        if last and local == after and not any(plan.changes.values()):
            # Both sides reached the same content independently. Remember that
            # common content so the next one-sided edit has the correct base.
            _context(server, story, revision, owner)
            if _capture(server, story, target, owner).fingerprint != outputs.fingerprint:
                raise FormError("This story changed during the preview. Open Sync again.")
            verify_story_head(repo["url"], token, target["branch"], incoming.head)
            pending_paths = {path for paths in plan.changes.values() for path in paths}
            for path, hashes in plan.manifest.items():
                if path not in pending_paths and path not in raw:
                    observed[path] = hashes
            revision = settings.finish_pull(
                revision,
                story,
                incoming.head,
                observed,
                workspace=workspace,
                chats=incoming.repository_chats,
                local_digest=after[PROJECT],
                withheld_zip=incoming.withheld_zip if target["zip"] else None,
            )
            if revision_changed:
                revision_changed(revision)
            last = {**last, "manifest": observed, "localProjectDigest": after[PROJECT]}

    _context(server, story, revision, owner)
    head = incoming.head if incoming else plan.head
    row = {
        "reviewId": key,
        "storyId": story,
        "head": head,
        "repository": repo["name"],
        "url": repo["url"],
        "branch": target["branch"],
        "folder": target["folder"],
        "chats": target["chats"],
    }
    push = None
    if plan:
        push_fields = _push_fields(plan, snapshot, repo, target, outputs, shared)
        if incoming:
            push_fields["previousChats"] = incoming.repository_chats
        if push_fields["changed"] or conflict:
            push = PushReview(story, owner, revision, outputs.fingerprint, plan)
    if incoming and (conflict or plan is None):
        pull = _pull_preview(
            server,
            key,
            revision,
            owner,
            repo,
            target,
            incoming,
            expected=story,
            local_files=local,
            choice=conflict,
            push=push,
        )
        if conflict:
            row.update(
                direction="conflict",
                changed=True,
                requiresChoice=True,
                firstSync=not last,
                push=push_fields,
                pull=pull,
            )
        else:
            row = pull
    else:
        row.update(**push_fields, direction="push" if push_fields["changed"] else "current")
        server.grants.retain_story_review(key, story, owner, push)

    pull_view = row.get("pull", row)
    stamp = _combined(
        {
            "story": story,
            "connection": owner,
            "editor": outputs.fingerprint,
            "git": observed,
            "direction": row["direction"],
            "push": push_fields.get("error", push_fields.get("changes")),
            "localChats": pull_view.get("localChatCount"),
            "incomingChats": pull_view.get("incomingChatCount"),
            "options": {k: target[k] for k in ("repo", "folder", "branch", "html", "zip", "chats")},
        }
    )
    return (
        row,
        stamp,
        (repository_url(repo["url"]).casefold(), target["branch"]),
        repo["credentialId"],
    )


def open_review(server, fields):
    row, _, _, _ = batch_row_review(server, fields)
    return row


def confirm_push(server, fields, *, revision_changed=None):
    key = _key(fields)
    review = server.grants.take_story_review(key)
    if isinstance(review, PullReview):
        server.grants.cancel_story_pull(key)
        review = review.push
    if not isinstance(review, PushReview):
        server.grants.cancel_story_pull(key)
        raise FormError("This sync preview is closed. Open it again before confirming.")
    story, owner = review.story, review.connection
    settings, _, target, repo, _ = _context(server, story, review.revision, owner)
    workspace = server.grants.story_workspace(owner)
    if _capture(server, story, target, owner).fingerprint != review.fingerprint:
        raise FormError(
            "This story changed after the preview. Review its current files before pushing."
        )
    token = _token(server, repo)
    if not any(review.plan.changes.values()):
        verify_story_head(repo["url"], token, target["branch"], review.plan.head)
        _context(server, story, review.revision, owner)
        revision = settings.finish_pull(
            review.revision,
            story,
            review.plan.head,
            review.plan.manifest,
            workspace=workspace,
            chats=target["chats"],
            local_digest=review.plan.manifest[PROJECT]["digest"],
        )
        if revision_changed:
            revision_changed(revision)
        return review.plan.head
    author = commit_author(fields.get("name"), fields.get("email"))
    message = fields.get("message")
    if not isinstance(message, str) or not message.strip() or "\0" in message:
        raise FormError("Enter a commit message.")
    revision = review.revision

    def before_send(commit):
        nonlocal revision
        _context(server, story, review.revision, owner)
        record = {
            "base": review.plan.head,
            "commit": commit,
            "manifest": review.plan.manifest,
            "chats": target["chats"],
        }
        revision = settings.stage_push(review.revision, story, record, author, workspace=workspace)
        if revision_changed:
            revision_changed(revision)

    commit = push_reviewed(
        review.plan,
        token,
        message.strip(),
        author["name"],
        author["email"],
        before_send=before_send,
    )
    try:
        revision = settings.finish_push(revision, story, commit, accepted=True)
        if revision_changed:
            revision_changed(revision)
    except (OSError, ConfigError, FormError, KeyError) as error:
        raise FormError(
            "GitLab accepted the push. Reopen Sync to verify the commit and restore its local record."
        ) from error
    return commit


def confirm_pull(server, fields, *, revision_changed=None):
    key = _key(fields)
    review = server.grants.take_story_review(key)
    if not isinstance(review, PullReview):
        raise FormError("This sync preview is closed. Open it again before confirming.")
    try:
        if review.requires_choice and fields.get("useGitVersion") is not True:
            raise FormError("Choose Use Git version to replace the Editor’s changes.")
        opening = review.target if review.create else None
        _, _, target, repo, _ = _context(
            server, review.story, review.revision, review.connection, opening
        )
        workspace = server.grants.story_workspace(review.connection)
        if not review.create:
            capture = _capture(
                server, review.story, {**target, "html": False, "zip": False}, review.connection
            )
            if editable_files(capture.digests) != review.local_files:
                raise FormError(
                    "This story changed after the preview. Open Sync again before applying the Git version."
                )
        verify_story_head(repo["url"], _token(server, repo), target["branch"], review.head)
        _context(server, review.story, review.revision, review.connection, opening)
        server.grants.apply_story_pull(key, connection=review.connection)
        if review.bound:
            try:
                with server.settings_lock:
                    if server.data is None or server.folder_warning:
                        raise ConfigError("config_changed")
                    current = StoryDestinations(server.data, server.models.instance)
                    revision = current.finish_pull(
                        review.revision,
                        review.story,
                        review.head,
                        review.manifest,
                        workspace=workspace,
                        chats=review.repository_chats,
                        local_digest=review.projected_digest,
                        withheld_zip=review.withheld_zip,
                    )
                    if revision_changed:
                        revision_changed(revision)
            except (OSError, ConfigError, FormError, KeyError) as error:
                raise FormError(
                    "The Editor applied the story. Open Sync again to review it and record its Git revision."
                ) from error
        return {"pulledStory": review.story, "pulledCommit": review.head, "created": review.create}
    finally:
        server.grants.cancel_story_pull(key)


def cancel_review(server, fields):
    key = _key(fields)
    server.grants.take_story_review(key)
    server.grants.cancel_story_pull(key)
