"""Prepare one authorized Editor snapshot for a reviewed story push."""

import hashlib
import io
import json
import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as ZlibError

from .import_source import ZIP_READ_LIMIT, relative_name
from .errors import FormError
from .portable_story import portable_site


PROJECT = "project.lodeon.json"
MARKDOWN = "story.md"
ARCHIVE = "story.lodeon.zip"
_INVALID = (
    "The Editor returned an incomplete or invalid story archive. Refresh the story and try again."
)
_MEDIA = {
    "image/jpeg": {"jpg", "jpeg"},
    "image/png": {"png"},
    "image/gif": {"gif"},
    "image/webp": {"webp"},
    "audio/mpeg": {"mp3"},
    "audio/mp4": {"m4a", "mp4"},
    "audio/ogg": {"ogg"},
    "audio/wav": {"wav"},
    "audio/webm": {"webm"},
    "video/mp4": {"mp4"},
    "video/webm": {"webm"},
}


@dataclass(frozen=True)
class StoryOutputs:
    files: dict[str, bytes]
    digests: dict[str, str]
    fingerprint: str
    chat_count: int


def _read_archive(data):
    with ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        if sum(entry.file_size for entry in members) > ZIP_READ_LIMIT:
            raise FormError("The story exceeds the local ZIP reader’s 64 MiB uncompressed limit.")
        files = {}
        names = set()
        file_names = set()
        parents = set()
        for entry in members:
            directory = entry.is_dir()
            name = relative_name(entry.filename.removesuffix("/"))
            key = unicodedata.normalize("NFC", name).casefold()
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if (
                entry.orig_filename != entry.filename
                or key in names
                or entry.flag_bits & 1
                or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                or mode not in (0, stat.S_IFDIR if directory else stat.S_IFREG)
            ):
                raise FormError(_INVALID)
            names.add(key)
            parents.update(str(parent) for parent in PurePosixPath(key).parents)
            if directory:
                if entry.file_size or name.split("/")[0] not in ("assets", "chats"):
                    raise FormError(_INVALID)
            else:
                files[name] = entry
                file_names.add(key)
        if file_names & parents:
            raise FormError(_INVALID)
        return {name: archive.read(entry) for name, entry in files.items()}


def _envelope(data):
    envelope = json.loads(data.decode("utf-8"))
    if (
        not isinstance(envelope, dict)
        or envelope.get("format") != "lodeon-project-package"
        or envelope.get("version") != 1
    ):
        raise FormError(_INVALID)
    project = envelope["project"]
    if (
        project["format"] != "lodeon-datastory"
        or project["version"] != 1
        or project["canonical"] != "prosemirror"
        or project["document"]["type"] != "doc"
        or not isinstance(project["id"], str)
    ):
        raise FormError(_INVALID)
    return envelope


def chat_paths(chats):
    for index, chat in enumerate(chats, 1):
        slug = re.sub(r"[^a-z0-9]+", "-", chat["title"].strip().lower()).strip("-") or "chat"
        yield f"chats/{index:03d}-{slug}.md"


def _file_manifest(project, files, allow_chats):
    assistant = project["assistant"]
    chats = assistant["chats"]
    if not isinstance(chats, list) or type(assistant["keepChatsEnabled"]) is not bool:
        raise FormError(_INVALID)
    if (not allow_chats and assistant["keepChatsEnabled"]) or (
        not (allow_chats and assistant["keepChatsEnabled"])
        and (chats or assistant.get("toolTrace") or assistant.get("activeChatId"))
    ):
        raise FormError(
            "This snapshot contains chat data outside the destination’s saved chat choice."
        )
    expected = {PROJECT, MARKDOWN, *chat_paths(chats)}
    asset_ids = set()
    for asset in project["assets"]:
        name, asset_id, mime = asset["path"], asset["assetId"], asset["mimeType"]
        if (
            not name.startswith("assets/")
            or name in expected
            or not asset_id
            or asset_id in asset_ids
            or mime.split("/")[0] != asset["kind"]
            or name.rpartition(".")[2].lower() not in _MEDIA.get(mime, ())
            or name not in files
            or type(asset["size"]) is not int
            or len(files[name]) != asset["size"]
        ):
            raise FormError(_INVALID)
        asset_ids.add(asset_id)
        expected.add(name)
    if set(files) != expected:
        raise FormError(_INVALID)
    for name in expected:
        if name == MARKDOWN or name.startswith("chats/"):
            files[name].decode("utf-8")
    return len(chats)


def _combined(digests):
    ordered = json.dumps(digests, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(ordered).hexdigest()


def _stable_markdown(data):
    if not data.startswith(b"---\n"):
        return data
    header, end, body = data[4:].partition(b"\n---\n")
    if not end:
        return data
    lines = header.split(b"\n")
    stamp = next((line[11:] for line in lines if line.startswith(b"updatedAt: ")), b"")
    if not re.fullmatch(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z", stamp):
        return data
    in_lodeon = in_jsonld = False
    for index, line in enumerate(lines):
        if not line.startswith(b" "):
            in_lodeon, in_jsonld = line == b"lodeon:", False
        elif in_lodeon and not line.startswith(b"    "):
            in_jsonld = line == b"  jsonLd:"
        if line == b"updatedAt: " + stamp or in_jsonld and line == b"    dateModified: " + stamp:
            lines[index] = line[: -len(stamp)]
    return b"---\n" + b"\n".join(lines) + end + body


def output_digest(path: str, data: bytes) -> str:
    """Compare story content independently of ZIP clocks and bookkeeping timestamps."""
    try:
        if path == PROJECT:
            value = _envelope(data)
            value.pop("exportedAt", None)
            value["project"].pop("updatedAt", None)
            return _combined(value)
        if path == ARCHIVE:
            files = _read_archive(data)
            _file_manifest(_envelope(files[PROJECT])["project"], files, True)
            return _combined(
                {name: output_digest(name, content) for name, content in files.items()}
            )
        if path == MARKDOWN:
            data = _stable_markdown(data)
        return hashlib.sha256(data).hexdigest()
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        BadZipFile,
        ZlibError,
        RuntimeError,
        EOFError,
        RecursionError,
    ):
        raise FormError(_INVALID) from None


def story_outputs(
    archive: bytes, story_id: str, *, chats: bool, html: bool, zip: bool
) -> StoryOutputs:
    """Return exact editable files, selected outputs, and their content identities."""
    try:
        files = _read_archive(archive)
        project = _envelope(files[PROJECT])["project"]
        if project["id"] != story_id:
            raise FormError("The archive belongs to a different story. Refresh the story list.")
        count = _file_manifest(project, files, chats)
        digests = {name: output_digest(name, content) for name, content in files.items()}
        if zip:
            files[ARCHIVE] = archive
            digests[ARCHIVE] = _combined(digests)
        if html:
            site = portable_site(project, files)
            files.update(site)
            digests.update({name: output_digest(name, content) for name, content in site.items()})
        return StoryOutputs(files, digests, _combined(digests), count)
    except FormError:
        raise
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        BadZipFile,
        ZlibError,
        RuntimeError,
        EOFError,
        RecursionError,
    ):
        raise FormError(_INVALID) from None
