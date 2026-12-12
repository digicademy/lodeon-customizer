"""Private Git connections and story bindings for the currently open package."""

from copy import deepcopy
from pathlib import Path, PureWindowsPath
import re
from threading import RLock
from uuid import UUID, uuid4

import yaml

from .configuration import ConfigError, config_revision, create_if_absent
from .graph_offers import deployment
from .errors import FormError
from .package_write import replace_bytes
from .story_git_access import repository_origin, repository_url


_WRITE_LOCK = RLock()
_REPO_KEYS = {"name", "url", "credentialId", "credentialName", "branches"}
_TARGET_KEYS = {"repo", "branch", "folder"}
_OUTPUT_KEYS = {"chats", "html", "zip"}


def _text(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and not any(ord(c) < 32 or ord(c) == 127 for c in value)
    )


def _folder(value):
    message = "Enter a relative Git folder, or . for the whole branch."
    if not _text(value):
        raise FormError(message)
    path = value.strip().rstrip("/")
    if path == ".":
        return path
    if (
        PureWindowsPath(path).drive
        or "\\" in path
        or any(part.lower() in {"", ".", "..", ".git"} for part in path.split("/"))
    ):
        raise FormError(message)
    return path


def _branches(value):
    if not isinstance(value, list) or not all(_text(branch) for branch in value):
        raise FormError("Test access again to read the repository’s branches.")
    return sorted(set(value))


def _read_document(raw):
    if raw is None:
        return {"repositories": {}, "destinations": {}}
    try:
        state = yaml.safe_load(raw)
        if set(state) - {"authors"} != {"repositories", "destinations"}:
            raise ValueError
        for author in state.get("authors", {}).values():
            if set(author) != {"name", "email"}:
                raise ValueError
            commit_author(author["name"], author["email"])
        repositories = state["repositories"]
        for key, repo in repositories.items():
            if (
                not _text(key)
                or set(repo) != _REPO_KEYS
                or not all(_text(repo[field]) for field in _REPO_KEYS - {"branches"})
            ):
                raise ValueError
            repository_url(repo["url"])
            _branches(repo["branches"])
        for instance, stories in state["destinations"].items():
            if not _text(instance):
                raise ValueError
            for key, target in stories.items():
                if (
                    not isinstance(key, str)
                    or not key
                    or set(target) - {"lastPush", "lastPull", "pendingPush", "workspaces"}
                    != _TARGET_KEYS | _OUTPUT_KEYS
                    or "lastPush" in target
                    and "lastPull" in target
                    or target["repo"] not in repositories
                    or not _text(target["branch"])
                    or target["folder"] != _folder(target["folder"])
                    or any(type(target[field]) is not bool for field in _OUTPUT_KEYS)
                ):
                    raise ValueError
                for field in ("lastPush", "lastPull", "pendingPush"):
                    if field in target:
                        _check_sync_record(
                            target[field],
                            pending=field == "pendingPush",
                            pulled=field == "lastPull",
                        )
                for workspace, receipt in target.get("workspaces", {}).items():
                    _check_workspace(workspace)
                    _check_sync_record(receipt, pulled="localProjectDigest" in receipt)
                    if receipt["manifest"] != editable_files(receipt["manifest"]):
                        raise ValueError
        return state
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, yaml.YAMLError):
        raise FormError("Check the open package’s private story sync settings.") from None


def commit_author(name, email):
    if (
        not _text(name)
        or not _text(email)
        or any(c in name for c in "<>")
        or not re.fullmatch(r"[^\s<>@]+@[^\s<>@]+", email.strip())
    ):
        raise FormError("Enter the name and email address to record in Git.")
    return {"name": name.strip(), "email": email.strip()}


def _check_sync_record(record, *, pending=False, pulled=False):
    keys = {"commit", "manifest", "chats"} | ({"base"} if pending else set())
    if pending and "workspaceId" in record:
        _check_workspace(record["workspaceId"])
        keys.add("workspaceId")
    if pulled:
        keys.add("localProjectDigest")
        if "withheldZip" in record:
            keys.add("withheldZip")
            if not isinstance(record["withheldZip"], str) or not re.fullmatch(
                "[a-f0-9]{40}", record["withheldZip"]
            ):
                raise ValueError
    if (
        not isinstance(record, dict)
        or set(record) != keys
        or type(record["chats"]) is not bool
        or not re.fullmatch("[a-f0-9]{40}", record["commit"])
        or pulled
        and not re.fullmatch("[a-f0-9]{64}", record["localProjectDigest"])
        or pending
        and not re.fullmatch("[a-f0-9]{40}", record["base"])
    ):
        raise ValueError
    for path, hashes in record["manifest"].items():
        if (
            _folder(path) != path
            or path == "."
            or set(hashes) != {"oid", "digest"}
            or not re.fullmatch("[a-f0-9]{40}", hashes["oid"])
            or not (
                pulled
                and hashes["digest"] is None
                and (path == "story.md" or path.startswith("chats/"))
                or isinstance(hashes["digest"], str)
                and re.fullmatch("[a-f0-9]{64}", hashes["digest"])
            )
        ):
            raise ValueError


def _forget_unused_author(state, credential):
    if "authors" in state and not any(
        repo["credentialId"] == credential for repo in state["repositories"].values()
    ):
        state["authors"].pop(credential, None)


def _check_workspace(workspace):
    value = UUID(workspace)
    if value.version != 4 or str(value) != workspace:
        raise ValueError


def editable_files(files):
    return {
        path: value
        for path, value in files.items()
        if path == "project.lodeon.json" or path.startswith("assets/")
    }


def last_sync(target):
    """The latest destination receipt proves which exported files belong to this story."""
    return target.get("lastPull") or target.get("lastPush") or {}


def workspace_base(target, workspace):
    return target.get("workspaces", {}).get(workspace, {})


def _remember_workspace(target, workspace, receipt):
    _check_workspace(workspace)
    target.setdefault("workspaces", {})[workspace] = {
        **receipt,
        "manifest": editable_files(receipt["manifest"]),
    }


class StoryDestinations:
    def __init__(self, root: Path, instance: str):
        self.path = root / ".data" / "story-sync.yml"
        self.instance = deployment(instance) if instance else ""

    def _raw(self):
        if (
            self.path.parent.is_symlink()
            or not self.path.parent.is_dir()
            or self.path.is_symlink()
            or self.path.exists()
            and not self.path.is_file()
        ):
            raise FormError("Check the open package’s private story sync settings.")
        try:
            return self.path.read_bytes()
        except FileNotFoundError:
            return None

    def _revision(self, raw):
        return config_revision(self.path, self.instance.encode() + b"\0" + (raw or b""))

    def snapshot(self):
        raw = self._raw()
        state = _read_document(raw)
        counts = dict.fromkeys(state["repositories"], 0)
        for stories in state["destinations"].values():
            for target in stories.values():
                counts[target["repo"]] += 1
        return {
            "revision": self._revision(raw),
            "repositories": [
                {"id": key, **item, "linkedStories": counts[key]}
                for key, item in state["repositories"].items()
            ],
            "destinations": state["destinations"].get(self.instance, {}),
            "authors": state.get("authors", {}),
        }

    def _update(self, revision, change, *, return_revision=False):
        # Several desktop tabs can submit forms concurrently. Always check the
        # revision inside the writer lock and publish both tables in one file.
        with _WRITE_LOCK:
            raw = self._raw()
            if self._revision(raw) != revision:
                raise ConfigError("config_changed")
            state = _read_document(raw)
            before = deepcopy(state)
            result = change(state)
            if state == before:
                return revision if return_revision else result
            new = yaml.safe_dump(state, allow_unicode=True, sort_keys=False).encode()
            if self._raw() != raw:
                raise ConfigError("config_changed")
            if raw is None:
                if not create_if_absent(self.path, new):
                    raise ConfigError("config_changed")
            else:
                replace_bytes(self.path, new)
            return self._revision(new) if return_revision else result

    def save_repository(
        self,
        revision,
        *,
        repository_id=None,
        name,
        url,
        credential_id,
        credential_name,
        branches=None,
    ):
        address = repository_url(url)
        if not _text(name):
            raise FormError("Enter a repository display name.")
        if not _text(credential_id) or not _text(credential_name):
            raise FormError("Choose a local credential or enter a new one.")

        def change(state):
            repos = state["repositories"]
            if repository_id is not None and repository_id not in repos:
                raise FormError("This repository is no longer configured.")
            key = repository_id or uuid4().hex
            original = repos.get(key, {})
            for other_key, other in repos.items():
                if (
                    other_key != key
                    and address.casefold() == repository_url(other["url"]).casefold()
                ):
                    raise FormError("This repository is already in your list.")
                if other["credentialId"] == credential_id and repository_origin(
                    address
                ) != repository_origin(other["url"]):
                    raise FormError("Choose a local credential for this GitLab origin.")
            changed_connection = (
                original.get("url") != address or original.get("credentialId") != credential_id
            )
            branch_list = (
                _branches(branches) if branches is not None else original.get("branches", [])
            )
            if changed_connection and branches is None:
                branch_list = []
            repos[key] = {
                "name": name.strip(),
                "url": address,
                "credentialId": credential_id,
                "credentialName": credential_name.strip(),
                "branches": branch_list,
            }
            if original and changed_connection:
                for stories in state["destinations"].values():
                    for target in stories.values():
                        if target["repo"] == key:
                            target["chats"] = False
                            if original["url"] != address:
                                target.pop("lastPush", None)
                                target.pop("lastPull", None)
                                target.pop("pendingPush", None)
                                target.pop("workspaces", None)
                _forget_unused_author(state, original["credentialId"])
            return key

        return self._update(revision, change)

    def remove_repository(self, revision, repository_id):
        def change(state):
            removed = state["repositories"].pop(repository_id, None)
            if removed:
                _forget_unused_author(state, removed["credentialId"])
            for instance, stories in list(state["destinations"].items()):
                remaining = {
                    key: target
                    for key, target in stories.items()
                    if target["repo"] != repository_id
                }
                if remaining:
                    state["destinations"][instance] = remaining
                else:
                    del state["destinations"][instance]

        self._update(revision, change)

    def save_destination(
        self,
        revision,
        story_id,
        *,
        repo,
        branch,
        folder,
        chats=False,
        html=False,
        zip=False,
        consent=None,
    ):
        if not self.instance or not isinstance(story_id, str) or not story_id:
            raise FormError("Choose a story from the connected Editor.")
        if (
            not _text(repo)
            or not _text(branch)
            or any(type(value) is not bool for value in (chats, html, zip))
        ):
            raise FormError("Check the selected repository, branch and output settings.")
        target = {"repo": repo, "branch": branch, "folder": _folder(folder)}

        def change(state):
            repository = state["repositories"].get(repo)
            if repository is None:
                raise FormError("Choose a configured repository.")
            stories = state["destinations"].setdefault(self.instance, {})
            original = stories.get(story_id, {})
            same_target = all(original.get(key) == value for key, value in target.items())
            if not same_target and branch not in repository["branches"]:
                raise FormError("Choose a branch listed by Test access.")
            project = repository_url(repository["url"]).casefold()
            for instance, siblings in state["destinations"].items():
                for other_id, other in siblings.items():
                    if (
                        (instance, other_id) == (self.instance, story_id)
                        or other["branch"] != branch
                        or project
                        != repository_url(state["repositories"][other["repo"]]["url"]).casefold()
                    ):
                        continue
                    a, b = target["folder"], other["folder"]
                    if (
                        a == "."
                        or b == "."
                        or a == b
                        or a.startswith(b + "/")
                        or b.startswith(a + "/")
                    ):
                        raise FormError(
                            "This folder overlaps another story on this branch. Choose a separate folder."
                        )
            # A checkbox inherited from an earlier destination cannot establish
            # consent. A fresh click in the same dialog identifies its target.
            include_chats = chats and (same_target or consent == target)
            stories[story_id] = {
                **(original if same_target else {}),
                **target,
                "chats": include_chats,
                "html": html,
                "zip": zip,
            }

        self._update(revision, change)

    def stage_push(self, revision, story_id, record, author, *, workspace):
        """Record the proposed commit before the remote can accept it."""
        record = {**record, "workspaceId": workspace}
        _check_sync_record(record, pending=True)

        def change(state):
            target = state["destinations"][self.instance][story_id]
            if "pendingPush" in target:
                raise ConfigError("config_changed")
            credential = state["repositories"][target["repo"]]["credentialId"]
            state.setdefault("authors", {})[credential] = commit_author(**author)
            target["pendingPush"] = record

        return self._update(revision, change, return_revision=True)

    def finish_push(self, revision, story_id, commit, *, accepted):
        def change(state):
            target = state["destinations"][self.instance][story_id]
            if target.get("pendingPush", {}).get("commit") != commit:
                raise ConfigError("config_changed")
            receipt = target.pop("pendingPush")
            if accepted:
                receipt.pop("base")
                workspace = receipt.pop("workspaceId", None)
                if workspace:
                    _remember_workspace(target, workspace, receipt)
                target.pop("lastPull", None)
                target["lastPush"] = receipt

        return self._update(revision, change, return_revision=True)

    def finish_pull(
        self,
        revision,
        story_id,
        commit,
        incoming,
        *,
        workspace,
        chats,
        local_digest,
        withheld_zip=None,
    ):
        def change(state):
            target = state["destinations"][self.instance][story_id]
            if "pendingPush" in target:
                raise ConfigError("config_changed")
            # A pull reads the editable project and its media. Preserve the last
            # verified identities of outputs that this destination actually owns.
            previous = last_sync(target).get("manifest", {})
            outputs = {
                p: v
                for p, v in previous.items()
                if p != "project.lodeon.json" and not p.startswith("assets/")
            }
            receipt = {
                "commit": commit,
                "manifest": {**outputs, **incoming},
                "chats": chats,
                "localProjectDigest": local_digest,
            }
            if withheld_zip:
                receipt["withheldZip"] = withheld_zip
            _check_sync_record(receipt, pulled=True)
            _remember_workspace(target, workspace, receipt)
            target.pop("lastPush", None)
            target["lastPull"] = receipt

        return self._update(revision, change, return_revision=True)

    def unlink(self, revision, story_id):
        def change(state):
            stories = state["destinations"].get(self.instance, {})
            stories.pop(story_id, None)
            if not stories:
                state["destinations"].pop(self.instance, None)

        self._update(revision, change)
