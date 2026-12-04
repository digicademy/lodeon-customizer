"""Read the editable files of one story from an immutable Git tree."""

from dataclasses import dataclass
from io import BytesIO
import json
import unicodedata
from zipfile import ZIP_DEFLATED, ZipFile

from dulwich.object_format import DEFAULT_OBJECT_FORMAT
from dulwich.objects import Blob
from dulwich.pack import DELTA_TYPES, _decode_object_header, take_msb_bytes_at, unpack_object_at

from .import_source import ZIP_READ_LIMIT, relative_name
from .model_form import FormError
from .story_destinations import _folder
from .story_git_access import git_client
from .story_git_push import _branch_ref, _entry, _parts, _read_branch, _received_pack, _remote_errors
from .story_outputs import PROJECT, _MEDIA, _envelope, output_digest


_INVALID = "The selected Git folder contains an invalid or incomplete LODEON project."
_STALE = "The Git branch changed. Open the preview again to see the new revision."
_LIMIT = "The story exceeds the local reader’s 64 MiB uncompressed limit."


@dataclass(frozen=True)
class PulledStory:
    head: str
    story_id: str
    title: str
    archive: bytes
    manifest: dict
    chat_count: int
    repository_chat_count: int
    projected_project_digest: str
    repository_chats: bool

    @property
    def paths(self):
        return list(self.manifest)


def _blobs(client, ref, head, oids, budget):
    """Fetch only the named blobs. Check each declared size before inflation."""
    if not oids:
        return {}

    def want(refs, depth=None):
        if client.dumb or refs.get(ref) != head:
            raise FormError(_STALE)
        return list(oids)

    # Compressed bytes, Git entry headers and the pack trailer also occupy space.
    wire_budget = budget + budget // 100 + 64 * len(oids) + 32
    blobs = {}
    with _received_pack(client, ref, want, max_bytes=wire_budget) as (_, pack):
        if len(pack) != len(oids):
            raise FormError(_INVALID)
        offset, remaining = 12, budget
        buffer = pack._buffer()
        for _ in range(len(pack)):
            header, _, _ = take_msb_bytes_at(buffer, offset)
            kind, size = _decode_object_header(header)
            if kind in DELTA_TYPES and len(oids) > 1:
                # Single explicit wants need no delta base. This keeps declared
                # output bounds enforceable even when Git optimizes a batch.
                break
            if kind != Blob.type_num:
                raise FormError(_INVALID)
            if size > remaining:
                raise FormError(_LIMIT)
            obj, offset = unpack_object_at(buffer, offset, DEFAULT_OBJECT_FORMAT.hash_func)
            oid = obj.sha().hex().encode("ascii")
            if oid not in oids or oid in blobs:
                raise FormError(_INVALID)
            blobs[oid] = b"".join(obj.decomp_chunks)
            remaining -= size
    for oid in oids - blobs.keys():
        part = _blobs(client, ref, head, {oid}, remaining)[oid]
        blobs[oid] = part
        remaining -= len(part)
    return blobs


def _file_id(trees, root, parts):
    entry = _entry(trees, root, parts)
    if entry is None or entry[0] not in {0o100644, 0o100755}:
        raise FormError(_INVALID)
    return entry[1]


def verify_story_head(url, token, branch, head):
    ref = _branch_ref(branch)
    with _remote_errors("Could not verify the selected GitLab branch."), git_client(url, token) as client:
        if client.get_refs("", ref_prefix=[ref]).refs.get(ref) != head.encode("ascii"):
            raise FormError(_STALE)


def _assets(project):
    assets = project.get("assets", [])
    if not isinstance(assets, list):
        raise FormError(_INVALID)
    names, ids, sizes = set(), set(), {}
    for asset in assets:
        path = relative_name(asset["path"])
        folded = unicodedata.normalize("NFC", path).casefold()
        identity, mime, size = asset["assetId"], asset["mimeType"], asset["size"]
        if (not path.startswith("assets/") or folded in names or not isinstance(identity, str)
                or not identity or identity in ids or mime not in _MEDIA or mime.split("/")[0] != asset["kind"]
                or path.rpartition(".")[2].lower() not in _MEDIA[mime] or type(size) is not int or size < 0):
            raise FormError(_INVALID)
        names.add(folded)
        ids.add(identity)
        sizes[path] = size
    return sizes


def _project(raw, expected_story, include_chats):
    try:
        envelope = _envelope(raw)
    except (ValueError, KeyError, TypeError, RecursionError):
        raise FormError(_INVALID) from None
    project = envelope["project"]
    if not project["id"] or not isinstance(project.get("title"), str) or not project["title"].strip():
        raise FormError(_INVALID)
    if expected_story is not None and project["id"] != expected_story:
        raise FormError("The Git folder belongs to a different story. Check the destination.")
    if "assistant" not in project:
        return project, raw, 0, False
    assistant = project["assistant"]
    if (not isinstance(assistant, dict) or type(assistant.get("keepChatsEnabled", False)) is not bool
            or not isinstance(assistant.get("chats", []), list) or not isinstance(assistant.get("toolTrace", []), list)):
        raise FormError(_INVALID)
    count = len(assistant.get("chats", []))
    retained = assistant.get("keepChatsEnabled", False)
    if not retained and (count or assistant.get("activeChatId") or assistant.get("toolTrace")):
        raise FormError(_INVALID)
    if not include_chats:
        assistant.update(keepChatsEnabled=False, chats=[], toolTrace=[])
        assistant.pop("activeChatId", None)
        raw = json.dumps(envelope, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    return project, raw, count, retained


def read_story(url, token, branch, folder, *, chats=False, expected_story=None):
    """Read project JSON and declared media, projecting chats before creating the Editor archive."""
    ref = _branch_ref(branch)
    folder = _folder(folder)
    prefix = [] if folder == "." else _parts(folder)
    with _remote_errors("Could not read the selected story from GitLab. Check its folder and read access."):
        with git_client(url, token, scoped_read=True) as client:
            head, trees = _read_branch(client, ref)
            root = trees[head].tree
            oid = _file_id(trees, root, prefix + [PROJECT.encode()])
            raw = _blobs(client, ref, head, {oid}, ZIP_READ_LIMIT)[oid]
            project, projected, count, retained = _project(raw, expected_story, chats is True)
            sizes = _assets(project)
            remaining = ZIP_READ_LIMIT - max(len(raw), len(projected))
            if sum(sizes.values()) > remaining:
                raise FormError(_LIMIT)
            ids = {path: _file_id(trees, root, prefix + _parts(path)) for path in sizes}
            files = _blobs(client, ref, head, set(ids.values()), sum(sizes.values()))
        manifest = {PROJECT: {"oid": oid.decode(), "digest": output_digest(PROJECT, raw)}}
        packed = BytesIO()
        with ZipFile(packed, "w", ZIP_DEFLATED) as archive:
            archive.writestr(PROJECT, projected)
            for path, oid in ids.items():
                data = files[oid]
                if len(data) != sizes[path]:
                    raise FormError(_INVALID)
                manifest[path] = {"oid": oid.decode(), "digest": output_digest(path, data)}
                archive.writestr(path, data)
        digest = manifest[PROJECT]["digest"] if raw is projected else output_digest(PROJECT, projected)
        return PulledStory(head.decode(), project["id"], project["title"], packed.getvalue(),
                           manifest, count if chats is True else 0, count, digest, retained)
