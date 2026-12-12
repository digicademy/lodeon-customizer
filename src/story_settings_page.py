"""Local management of repository connections and the connected Editor's story destinations."""

from uuid import uuid4

from .configuration import ConfigError
from .desktop_submission import submission
from .errors import FormError
from .story_destinations import StoryDestinations, workspace_base
from .story_git_access import discover_branches, repository_origin, repository_url
from . import story_batch, story_sync


STORY_ACTIONS = {
    "/stories/test-repository",
    "/stories/save-repository",
    "/stories/remove-repository",
    "/stories/save-destination",
    "/stories/unlink",
    "/stories/review-sync",
    "/stories/review-open",
    "/stories/confirm-push",
    "/stories/confirm-pull",
    "/stories/cancel-review",
    "/stories/review-all",
    "/stories/confirm-all",
}


def _settings(server):
    if server.folder_warning or not server.data:
        raise FormError("Choose a local package first.")
    return StoryDestinations(server.data, server.models.instance)


def _visible_ids(server):
    return {row["id"] for row in server.grants.visible_stories()["stories"]}


def _view(server, snapshot):
    server.grants.prune_story_reviews(revision=snapshot["revision"])
    with server.grants.lock:
        visible = _visible_ids(server)
        workspace = (
            server.grants.story_workspace(server.grants.story_connection()) if visible else None
        )
    destinations = {}
    for key, target in snapshot["destinations"].items():
        if key in visible:
            row = {
                name: target[name] for name in ("repo", "branch", "folder", "chats", "html", "zip")
            }
            if receipt := workspace_base(target, workspace):
                row["lastCommit"] = receipt["commit"]
            if "pendingPush" in target:
                row["pending"] = True
            destinations[key] = row
    return {
        "revision": snapshot["revision"],
        "repositories": snapshot["repositories"],
        "instance": server.models.instance,
        "destinations": destinations,
    }


def _check_revision(snapshot, fields):
    if snapshot["revision"] != fields.get("revision"):
        raise ConfigError("config_changed")


def _repository(rows, key):
    for row in rows:
        if row["id"] == key:
            return row
    raise FormError("This repository is no longer configured. Reopen Repositories.")


def _connection(fields, rows):
    url = repository_url(fields.get("url"))
    credential = fields.get("credentialId")
    token = fields.get("token", "")
    remember = fields.get("remember", False)
    if not isinstance(token, str) or type(remember) is not bool:
        raise FormError("Check the local Git credential.")
    if credential:
        for row in rows:
            if row["credentialId"] == credential and repository_origin(
                row["url"]
            ) == repository_origin(url):
                return url, credential, row["credentialName"], token, remember
        raise FormError("Choose a credential for this GitLab host.")
    name = fields.get("credentialName")
    if not token or not isinstance(name, str) or not name.strip():
        raise FormError("Enter a name and a token for the local credential.")
    return url, uuid4().hex, name, token, remember


def _discard_unused(credentials, old, rows):
    if old and all(row["credentialId"] != old["credentialId"] for row in rows):
        if not credentials.forget(old["url"], old["credentialId"]):
            return "The system credential store could not be checked. If it contains a saved token for the removed connection, remove it there."
    return ""


def _edit_repository(server, action, fields):
    with server.settings_lock:
        settings = _settings(server)
        snapshot = settings.snapshot()
        _check_revision(snapshot, fields)
        rows = snapshot["repositories"]
        old = _repository(rows, fields["id"]) if fields.get("id") else None
        url, credential, label, supplied, remember = _connection(fields, rows)
        credentials = server.git_credentials

    # Leave the Editor connection and model calls available while GitLab or the
    # operating system's credential dialog is responding.
    rename_only = (
        action == "save-repository"
        and old
        and old["url"] == url
        and old["credentialId"] == credential
        and old["name"] != fields.get("name")
        and not supplied
    )
    branches = None
    if not rename_only:
        if supplied and fields.get("credentialId"):
            previous = credentials.resolve(url, credential)
            if previous and previous != supplied:
                raise FormError(
                    "Choose Add a local credential to use a different token or account."
                )
            if not previous:
                # The previous identity cannot be verified after a session-only
                # token expires. Reconnect just this repository on save.
                credential = uuid4().hex
        token = supplied or credentials.resolve(url, credential)
        if not token:
            raise FormError("Enter the token for this local credential, then try again.")
        branches = discover_branches(url, token)
    with server.settings_lock:
        current = _settings(server)
        _check_revision(current.snapshot(), fields)
        if credentials is not server.git_credentials:
            raise ConfigError("config_changed")
        if action == "test-repository":
            return {"branches": branches}
        current.save_repository(
            fields["revision"],
            repository_id=old["id"] if old else None,
            name=fields.get("name"),
            url=url,
            credential_id=credential,
            credential_name=label,
            branches=branches,
        )
        saved = current.snapshot()
        result = _view(server, saved)
    if supplied:
        try:
            result["credentialStorage"] = credentials.store(url, credential, supplied, remember)
        except FormError as error:
            result["credentialWarning"] = str(error)
    warning = _discard_unused(credentials, old, saved["repositories"])
    if warning:
        result["credentialWarning"] = warning
    if old and old["credentialId"] != credential and old["linkedStories"]:
        result["chatConsentReset"] = True
    return result


def _edit_settings(server, action, fields):
    with server.settings_lock:
        settings = _settings(server)
        snapshot = settings.snapshot()
        _check_revision(snapshot, fields)
        if action == "remove-repository":
            old = _repository(snapshot["repositories"], fields.get("id"))
            credentials = server.git_credentials
            settings.remove_repository(fields["revision"], old["id"])
        else:
            story = fields.get("storyId")
            if not isinstance(story, str) or story not in _visible_ids(server):
                raise FormError("Reconnect the Editor and select a story from its current list.")
            if action == "unlink":
                settings.unlink(fields["revision"], story)
            else:
                settings.save_destination(
                    fields["revision"],
                    story,
                    repo=fields.get("repo"),
                    branch=fields.get("branch"),
                    folder=fields.get("folder"),
                    chats=fields.get("chats", False),
                    html=fields.get("html", False),
                    zip=fields.get("zip", False),
                    consent=fields.get("consent"),
                )
        saved = settings.snapshot()
        result = _view(server, saved)
    if action == "remove-repository":
        warning = _discard_unused(credentials, old, saved["repositories"])
        if warning:
            result["credentialWarning"] = warning
    return result


def handle_story_settings(handler):
    server = handler.server
    fields = submission(handler) if handler.command == "POST" else None
    try:
        if fields is None:
            with server.settings_lock:
                result = _view(server, _settings(server).snapshot())
        else:
            action = handler.path.rsplit("/", 1)[-1]
            if action == "cancel-review" and story_batch.cancel(server, fields):
                return handler._reply(200, {})
            # Serialize desktop story edits, including credential replacement.
            with server.story_settings_lock:
                if action == "review-sync":
                    result = story_sync.open_review(server, fields)
                elif action == "review-open":
                    result = story_sync.review_open(server, fields)
                elif action == "review-all":
                    result = story_batch.open_review(server, fields, _settings(server))
                elif action == "confirm-all":
                    results = story_batch.confirm(server, fields, _settings(server))
                    with server.settings_lock:
                        try:
                            result = _view(server, _settings(server).snapshot())
                        except (ConfigError, FormError, OSError):
                            result = {"instance": server.models.instance}
                    result["results"] = results
                elif action == "confirm-push":
                    commit = story_sync.confirm_push(server, fields)
                    result = {**_view(server, _settings(server).snapshot()), "pushedCommit": commit}
                elif action == "confirm-pull":
                    outcome = story_sync.confirm_pull(server, fields)
                    result = {**_view(server, _settings(server).snapshot()), **outcome}
                elif action == "cancel-review":
                    story_batch.cancel(server, fields)
                    story_sync.cancel_review(server, fields)
                    result = {}
                elif action in {"test-repository", "save-repository"}:
                    result = _edit_repository(server, action, fields)
                else:
                    result = _edit_settings(server, action, fields)
    except ConfigError as error:
        if str(error) == "config_changed":
            return handler._reply(
                409, {"error": "Story sync settings changed. Reload the settings before saving."}
            )
        return handler._reply(
            400, {"error": "Check the open package’s private story sync settings."}
        )
    except FormError as error:
        return handler._reply(400, {"error": str(error)})
    except (ValueError, KeyError, TypeError, OSError):
        return handler._reply(400, {"error": "The Git settings could not be read or saved."})
    return handler._reply(200, result)
