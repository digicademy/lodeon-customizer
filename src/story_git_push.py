"""Prepare Git tree changes for one story and apply a confirmed review over HTTPS."""

from contextlib import contextmanager
from dataclasses import dataclass, field
import stat
from tempfile import SpooledTemporaryFile
from time import time

from dulwich.object_format import DEFAULT_OBJECT_FORMAT
from dulwich.object_store import (
    MemoryObjectStore,
    ObjectStoreGraphWalker,
    OverlayObjectStore,
    commit_tree_changes,
)
from dulwich.objects import Blob, Commit, Tree
from dulwich.pack import PACK_SPOOL_FILE_MAX_SIZE, PackData, PackInflater, full_unpacked_object
from dulwich.refs import check_ref_format

from .configuration import ConfigError
from .errors import FormError
from .story_destinations import commit_author
from .story_git_access import git_client, repository_url


_STALE = "The branch changed after this review. Open Sync again to review the current changes."
_COLLISION = "The destination overlaps an existing file or link in Git. Choose a separate folder."
_UNCERTAIN = "GitLab could not confirm the previous push. Check the branch history before retrying."


class RemoteStoryChanged(FormError):
    """The selected folder has editable Git content that needs a pull preview."""


@contextmanager
def _remote_errors(message):
    try:
        yield
    except (FormError, ConfigError):
        raise
    except Exception:
        # Git protocol errors can contain arbitrary remote output.
        raise FormError(message) from None


def _branch_ref(branch):
    ref = ("refs/heads/" + branch).encode("utf-8")
    if not check_ref_format(ref):
        raise FormError("Choose a valid Git branch.")
    return ref


@contextmanager
def _received_pack(client, ref, want, *, depth=None, filter_spec=None, max_bytes=None):
    """Verify one smart HTTPS response without creating a checkout or object database."""
    walker = ObjectStoreGraphWalker([], lambda _: [])
    with SpooledTemporaryFile(max_size=PACK_SPOOL_FILE_MAX_SIZE) as incoming:

        def receive(chunk):
            if max_bytes is not None and incoming.tell() + len(chunk) > max_bytes:
                raise FormError("The Git response exceeds the local story reader’s size budget.")
            incoming.write(chunk)

        result = client.fetch_pack(
            "",
            want,
            walker,
            receive,
            depth=depth,
            filter_spec=filter_spec,
            protocol_version=2,
            ref_prefix=[ref],
        )
        size = incoming.tell()
        incoming.seek(0)
        with PackData.from_file(incoming, DEFAULT_OBJECT_FORMAT, size) as pack:
            pack.check()
            yield result, pack


def _read_branch(client, ref, *, history=False):
    # No working tree, index or persistent object database. Ask only for
    # the selected tip and its trees; recovery only needs commit parents.
    def want(refs, depth=None):
        if client.dumb or ref not in refs:
            raise FormError("The selected branch is unavailable. Test repository access again.")
        if len(refs[ref]) != 40:
            raise FormError("Story sync requires a Git repository using SHA-1 object IDs.")
        return [refs[ref]]

    store = MemoryObjectStore()
    with _received_pack(
        client,
        ref,
        want,
        depth=None if history else 1,
        filter_spec=b"tree:0" if history else b"blob:none",
    ) as (result, pack):
        for obj in PackInflater.for_pack_data(pack):
            if isinstance(obj, (Tree, Commit)):
                store.add_object(obj)
    return result.refs[ref], store


def _parts(path):
    parts = path.split("/")
    if (
        any(part.casefold() in {"", ".", "..", ".git"} for part in parts)
        or "\\" in path
        or any(ord(char) < 32 or ord(char) == 127 for char in path)
    ):
        raise FormError("The story contains an invalid repository path.")
    return [part.encode("utf-8") for part in parts]


def _entry(store, root, parts):
    mode, oid = stat.S_IFDIR, root
    for part in parts:
        if not stat.S_ISDIR(mode):
            raise FormError(_COLLISION)
        tree = store[oid]
        if not isinstance(tree, Tree):
            raise FormError(_COLLISION)
        try:
            mode, oid = tree[part]
        except KeyError:
            return None
    return mode, oid


@dataclass
class GitPushPlan:
    url: str
    ref: bytes
    folder: str
    head: str
    manifest: dict
    changes: dict
    root_tree: bytes = field(repr=False)
    outgoing: tuple = field(repr=False)


def _plan(
    url, ref, folder, head, store, files, digests, previous, *, projected=False, withheld_zip=None
):
    root = store[head].tree
    prefix = [] if folder == "." else _parts(folder)
    location = _entry(store, root, prefix)
    if location:
        mode, oid = location
        if not stat.S_ISDIR(mode):
            raise FormError(_COLLISION)
        if not previous and len(store[oid]):
            if b"project.lodeon.json" in store[oid]:
                raise RemoteStoryChanged("This folder already contains a story.")
            raise FormError("Choose an empty folder for this story’s first push.")
    for path, hashes in previous.items():
        if path == "project.lodeon.json" or path.startswith("assets/"):
            entry = _entry(store, root, prefix + _parts(path))
            if (
                entry is None
                or entry[0] not in {0o100644, 0o100755}
                or entry[1] != hashes["oid"].encode("ascii")
            ):
                raise RemoteStoryChanged("The editable story files changed in Git.")
    changes = {"add": [], "update": [], "remove": []}
    manifest, edits = {}, []
    added = MemoryObjectStore()
    objects = OverlayObjectStore([added, store], add_store=added)
    for path in sorted(previous.keys() | files.keys()):
        if path not in {
            "project.lodeon.json",
            "story.md",
            "story.lodeon.zip",
        } and not path.startswith(("assets/", "chats/", "site/")):
            raise FormError("The destination contains an invalid story file reference.")
        parts = prefix + _parts(path)
        existing = _entry(store, root, parts)
        old = previous.get(path)
        if projected and (
            path == "project.lodeon.json"
            or path.startswith("chats/")
            or path == "story.lodeon.zip"
            and path in files
            and existing
            and existing[0] in {0o100644, 0o100755}
            and existing[1].decode() == withheld_zip
        ):
            continue
        if old is not None and existing is None and path not in files:
            continue
        regular = existing is not None and existing[0] in {0o100644, 0o100755}
        verified = old is not None and regular and existing[1] == old["oid"].encode("ascii")
        if not verified and (old is not None or existing is not None):
            # A pulled story can already have an independently generated
            # export with the exact bytes that the Editor would send.
            if (
                "project.lodeon.json" in previous
                and path in files
                and regular
                and Blob.from_string(files[path]).id == existing[1]
            ):
                manifest[path] = {"oid": existing[1].decode("ascii"), "digest": digests[path]}
                continue
            if old is not None:
                raise FormError(
                    "A story file changed in Git. Review the remote changes before pushing."
                )
            raise FormError(_COLLISION)
        key = b"/".join(parts)
        if path not in files:
            edits.append((key, None, None))
            changes["remove"].append(path)
        elif old and old["digest"] == digests[path]:
            # Keep the previously accepted bytes, including ZIP dates and
            # exportedAt, when the actual story content did not change.
            manifest[path] = old.copy()
        else:
            blob = Blob.from_string(files[path])
            manifest[path] = {"oid": blob.id.decode("ascii"), "digest": digests[path]}
            if existing != (0o100644, blob.id):
                added.add_object(blob)
                edits.append((key, 0o100644, blob.id))
                changes["update" if old else "add"].append(path)
    if projected and edits:
        # A real outgoing edit includes the entire chosen projection and must
        # pass every ownership check, including the ZIP that would be replaced.
        return _plan(url, ref, folder, head, store, files, digests, previous)
    tree = commit_tree_changes(objects, root, edits) if edits else root
    return GitPushPlan(
        url,
        ref,
        folder,
        head.decode("ascii"),
        manifest,
        changes,
        tree,
        tuple(added[oid] for oid in added),
    )


def prepare_push(
    url,
    token,
    branch,
    folder,
    files,
    digests,
    previous,
    *,
    expected_head=None,
    projected=False,
    withheld_zip=None,
):
    """Compare projected story files to their last successful revision on the selected branch."""
    url = repository_url(url)
    ref = _branch_ref(branch)
    with _remote_errors(
        "Could not read the selected GitLab branch. Check the connection and token access."
    ):
        with git_client(url, token, scoped_read=True) as client:
            head, store = _read_branch(client, ref)
        if expected_head is not None and head.decode("ascii") != expected_head:
            raise FormError(_STALE)
        return _plan(
            url,
            ref,
            folder,
            head,
            store,
            files,
            digests,
            previous or {},
            projected=projected,
            withheld_zip=withheld_zip,
        )


def _commit(plan, name, email, message):
    author = commit_author(name, email)
    if not isinstance(message, str) or not message.strip() or "\0" in message:
        raise FormError("Enter a commit message.")
    commit = Commit()
    commit.tree = plan.root_tree
    commit.parents = [plan.head.encode("ascii")]
    commit.author = commit.committer = f"{author['name']} <{author['email']}>".encode("utf-8")
    commit.author_time = commit.commit_time = int(time())
    commit.author_timezone = commit.commit_timezone = 0
    commit.message = (message.strip() + "\n").encode("utf-8")
    return commit


def push_reviewed(plan, token, message, name, email, before_send=None):
    """Push exactly the reviewed commit tree after an explicit desktop confirmation."""
    if not any(plan.changes.values()):
        raise FormError("This story is already up to date.")
    commit = _commit(plan, name, email, message)
    commit_id = commit.id.decode("ascii")

    def update_refs(advertised):
        # send_pack includes this advertised old ID in the update itself.
        # GitLab compares it again when it locks the branch for writing.
        if advertised.get(plan.ref) != plan.head.encode("ascii"):
            raise FormError(_STALE)
        if before_send is not None:
            before_send(commit_id)
        return {plan.ref: commit.id}

    def pack(have, want, **options):
        outgoing = (*plan.outgoing, commit)
        return len(outgoing), (full_unpacked_object(obj) for obj in outgoing)

    with _remote_errors(
        "GitLab could not confirm the push. Check the connection and your permission to push to the branch."
    ):
        with git_client(plan.url, token) as client:
            result = client.send_pack("", update_refs, pack)
            if result.ref_status and result.ref_status.get(plan.ref):
                branch = plan.ref.removeprefix(b"refs/heads/").decode("utf-8")
                raise FormError(
                    f"GitLab declined the push to {branch!r}. Check the token’s write_repository scope. "
                    "If the branch is protected, check “Allowed to push and merge” for the token’s role."
                )
            if plan.ref not in (result.ref_status or {}):
                if client.get_refs("", ref_prefix=[plan.ref]).refs.get(plan.ref) != commit.id:
                    raise FormError(_UNCERTAIN)
    return commit_id


def push_outcome(url, token, branch, *, base, commit):
    """Resolve an interrupted push using its exact parent and prepared commit IDs."""
    ref = _branch_ref(branch)
    base, commit = base.encode("ascii"), commit.encode("ascii")
    with _remote_errors(_UNCERTAIN), git_client(url, token) as client:
        tip = client.get_refs("", ref_prefix=[ref]).refs.get(ref)
        if tip == commit:
            return "accepted"
        if tip == base:
            return "not_applied"
        if tip is None:
            raise FormError(_UNCERTAIN)
        tip, store = _read_branch(client, ref, history=True)
        pending, seen = [tip], set()
        while pending:
            oid = pending.pop()
            if oid == commit:
                return "accepted"
            if oid in seen:
                continue
            seen.add(oid)
            if oid != base:
                pending.extend(store[oid].parents)
        if base in seen:
            return "not_applied"
        raise FormError(_UNCERTAIN)
