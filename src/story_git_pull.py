"""Read the editable files of one story from an immutable Git tree."""

from dataclasses import dataclass, field
from io import BytesIO
import json
import unicodedata
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from zlib import error as ZlibError

from dulwich.object_format import DEFAULT_OBJECT_FORMAT
from dulwich.objects import Blob
from dulwich.pack import DELTA_TYPES, _decode_object_header, take_msb_bytes_at, unpack_object_at

from .import_source import ZIP_READ_LIMIT, relative_name
from .errors import FormError
from .story_destinations import _folder
from .story_git_access import git_client
from .story_git_push import (
    _branch_ref,
    _entry,
    _parts,
    _read_branch,
    _received_pack,
    _remote_errors,
)
from .portable_story import portable_site
from .story_outputs import (
    ARCHIVE,
    MARKDOWN,
    PROJECT,
    _MEDIA,
    _combined,
    _envelope,
    _read_archive,
    chat_paths,
    output_digest,
)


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
    exports: dict = field(default_factory=dict)
    withheld_zip: str | None = None

    @property
    def paths(self):
        return list(self.manifest)

    def without_chats_digest(self):
        """Comparison for a chat-free destination after a one-time import with chats."""
        with ZipFile(BytesIO(self.archive)) as archive:
            _, projected, _, _, _ = _project(archive.read(PROJECT), self.story_id, False)
        return output_digest(PROJECT, projected)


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
    with (
        _remote_errors("Could not verify the selected GitLab branch."),
        git_client(url, token) as client,
    ):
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
        if (
            not path.startswith("assets/")
            or folded in names
            or not isinstance(identity, str)
            or not identity
            or identity in ids
            or mime not in _MEDIA
            or mime.split("/")[0] != asset["kind"]
            or path.rpartition(".")[2].lower() not in _MEDIA[mime]
            or type(size) is not int
            or size < 0
        ):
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
    if (
        not project["id"]
        or not isinstance(project.get("title"), str)
        or not project["title"].strip()
    ):
        raise FormError(_INVALID)
    if expected_story is not None and project["id"] != expected_story:
        raise FormError("The Git folder belongs to a different story. Check the destination.")
    if "assistant" not in project:
        return project, raw, 0, False, []
    assistant = project["assistant"]
    if (
        not isinstance(assistant, dict)
        or type(assistant.get("keepChatsEnabled", False)) is not bool
        or not isinstance(assistant.get("chats", []), list)
        or not isinstance(assistant.get("toolTrace", []), list)
    ):
        raise FormError(_INVALID)
    count = len(assistant.get("chats", []))
    retained = assistant.get("keepChatsEnabled", False)
    transcripts = list(chat_paths(assistant.get("chats", [])))
    if not retained and (count or assistant.get("activeChatId") or assistant.get("toolTrace")):
        raise FormError(_INVALID)
    if not include_chats:
        assistant.update(keepChatsEnabled=False, chats=[], toolTrace=[])
        assistant.pop("activeChatId", None)
        raw = json.dumps(
            envelope, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
    return project, raw, count, retained, transcripts


def _verified_outputs(
    client,
    ref,
    head,
    trees,
    prefix,
    project,
    raw,
    media,
    exports,
    transcripts,
    *,
    html,
    zip,
    withheld_chats,
    known,
):
    """Prove an optional output belongs to the reviewed Git story before claiming its path."""
    root = trees[head].tree

    def file_oid(path):
        try:
            entry = _entry(trees, root, prefix + _parts(path))
        except FormError:
            return None
        return entry[1] if entry and entry[0] in {0o100644, 0o100755} else None

    verified = {}
    remaining = ZIP_READ_LIMIT
    if MARKDOWN in exports:
        markdown = exports[MARKDOWN]["oid"].encode()
        try:
            data = _blobs(client, ref, head, {markdown}, ZIP_READ_LIMIT)[markdown]
            remaining -= len(data)
            verified[MARKDOWN] = {"oid": markdown.decode(), "digest": output_digest(MARKDOWN, data)}
            if html and file_oid("site/index.html"):
                site = portable_site(project, {**media, MARKDOWN: data})
                if Blob.from_string(site["site/index.html"]).id == file_oid("site/index.html"):
                    for path, content in site.items():
                        oid = Blob.from_string(content).id
                        if oid == file_oid(path):
                            verified[path] = {
                                "oid": oid.decode(),
                                "digest": output_digest(path, content),
                            }
        except (FormError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            pass
    archive_oid = file_oid(ARCHIVE) if zip else None
    withheld_zip = archive_oid.decode() if withheld_chats and archive_oid else None
    if withheld_zip or archive_oid and known.get(ARCHIVE, {}).get("oid") == archive_oid.decode():
        return verified, withheld_zip
    if archive_oid:
        try:
            data = _blobs(client, ref, head, {archive_oid}, remaining)[archive_oid]
            members = _read_archive(data)
            expected = {PROJECT, MARKDOWN, *transcripts, *media}
            if (
                members.keys() == expected
                and output_digest(PROJECT, members[PROJECT]) == output_digest(PROJECT, raw)
                and MARKDOWN in verified
                and output_digest(MARKDOWN, members[MARKDOWN]) == verified[MARKDOWN]["digest"]
                and all(
                    Blob.from_string(members[path]).id == file_oid(path)
                    for path in expected - {PROJECT, MARKDOWN}
                )
            ):
                verified[ARCHIVE] = {
                    "oid": archive_oid.decode(),
                    "digest": _combined(
                        {path: output_digest(path, content) for path, content in members.items()}
                    ),
                }
        except (
            FormError,
            ValueError,
            TypeError,
            KeyError,
            BadZipFile,
            RuntimeError,
            EOFError,
            ZlibError,
            RecursionError,
        ):
            pass
    return verified, None


def read_story(
    url,
    token,
    branch,
    folder,
    *,
    chats=False,
    expected_story=None,
    html=False,
    zip=False,
    known=None,
    inspect_story=None,
    withhold_output_chats=False,
):
    """Read project JSON and declared media, projecting chats before creating the Editor archive."""
    ref = _branch_ref(branch)
    folder = _folder(folder)
    prefix = [] if folder == "." else _parts(folder)
    with _remote_errors(
        "Could not read the selected story from GitLab. Check its folder and read access."
    ):
        with git_client(url, token, scoped_read=True) as client:
            head, trees = _read_branch(client, ref)
            root = trees[head].tree
            oid = _file_id(trees, root, prefix + [PROJECT.encode()])
            raw = _blobs(client, ref, head, {oid}, ZIP_READ_LIMIT)[oid]
            project, projected, count, retained, transcripts = _project(
                raw, expected_story, chats is True
            )
            # Only the standard Markdown and transcripts named by this project
            # belong to its regular export. An optional website or ZIP at the
            # same location can have a different owner. Do not fetch chat text.
            exports = {}
            chat_folder = _entry(trees, root, prefix + [b"chats"])
            for name in [
                MARKDOWN,
                *(transcripts if chat_folder and chat_folder[0] == 0o40000 else []),
            ]:
                entry = _entry(trees, root, prefix + _parts(name))
                if entry and entry[0] in {0o100644, 0o100755}:
                    exports[name] = {"oid": entry[1].decode(), "digest": None}
            sizes = _assets(project)
            remaining = ZIP_READ_LIMIT - max(len(raw), len(projected))
            if sum(sizes.values()) > remaining:
                raise FormError(_LIMIT)
            ids = {path: _file_id(trees, root, prefix + _parts(path)) for path in sizes}
            files = _blobs(client, ref, head, set(ids.values()), sum(sizes.values()))
            withheld_zip = None
            if expected_story is not None or project["id"] == inspect_story:
                verified, withheld_zip = _verified_outputs(
                    client,
                    ref,
                    head,
                    trees,
                    prefix,
                    project,
                    raw,
                    {path: files[oid] for path, oid in ids.items()},
                    exports,
                    transcripts,
                    html=html,
                    zip=zip,
                    withheld_chats=retained and (not chats or withhold_output_chats),
                    known=known or {},
                )
                exports.update(verified)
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
        digest = (
            manifest[PROJECT]["digest"] if raw is projected else output_digest(PROJECT, projected)
        )
        return PulledStory(
            head.decode(),
            project["id"],
            project["title"],
            packed.getvalue(),
            manifest,
            count if chats is True else 0,
            count,
            digest,
            retained,
            exports,
            withheld_zip,
        )
