"""Originals explicitly checked in the current review, scoped to its two credentials."""

from pathlib import Path
from shutil import copyfileobj
from threading import RLock
from typing import BinaryIO, Literal, NamedTuple, Required, TypedDict

Source = Literal["ragflow", "zotero"]
ProofScope = tuple[Path, *tuple[tuple[str, str], ...]]
ProofField = Literal["md5", "sha256", "reason"]
PROOF_FIELDS: tuple[ProofField, ...] = ("md5", "sha256", "reason")


class Document(TypedDict, total=False):
    md5: str
    sha256: str
    reason: str
    id: Required[str]
    ragMarker: str
    reportedMd5: str
    snapshot: bool
    deleted: bool
    parentTrashed: bool
    inScope: bool
    stored: bool


class CheckedFile(NamedTuple):
    version: tuple[str | None, bool]
    proof: dict[ProofField, str]
    stream: BinaryIO | None


def marker(kind: Source, row: Document) -> str | None:
    return row.get("ragMarker") if kind == "ragflow" else row.get("reportedMd5", row.get("md5"))


def version(kind: Source, row: Document) -> tuple[str | None, bool]:
    return marker(kind, row), bool(row.get("snapshot")) if kind == "zotero" else False


class CheckedOriginals:
    def __init__(self) -> None:
        self.lock = RLock()
        self.files: dict[tuple[ProofScope, Source, str], CheckedFile] = {}

    def keep(self, scope: ProofScope, kind: Source, row: Document, stream: BinaryIO) -> None:
        key = (scope, kind, row["id"])
        proof = {field: row[field] for field in PROOF_FIELDS if field in row}
        with self.lock:
            old = self.files.pop(key, None)
            if old and old.stream is not None:
                old.stream.close()
            self.files[key] = CheckedFile(version(kind, row), proof, stream)

    def ids(self, scope: ProofScope, kind: Source) -> set[str]:
        with self.lock:
            return {
                uid for owner, provider, uid in self.files if owner == scope and provider == kind
            }

    def restore(
        self, scope: ProofScope, kind: Source, row: Document, sink: BinaryIO | None = None
    ) -> bool:
        if (
            not marker(kind, row)
            or row.get("deleted")
            or row.get("parentTrashed")
            or kind == "zotero"
            and not row.get("inScope")
        ):
            return False
        with self.lock:
            saved = self.files.get((scope, kind, row["id"]))
            if not saved or saved.version != version(kind, row):
                return False
            if sink is not None:
                if saved.stream is None:
                    return False
                saved.stream.seek(0)
                copyfileobj(saved.stream, sink)
            for field, value in saved.proof.items():
                row[field] = value
            if row.get("reason"):
                row["stored"] = False
            return True

    def release_bytes(self, scope: ProofScope, kind: Source, uid: str) -> None:
        key = scope, kind, uid
        with self.lock:
            saved = self.files.get(key)
            if saved and saved.stream is not None:
                saved.stream.close()
                self.files[key] = saved._replace(stream=None)

    def clear(self, scope: ProofScope | None = None, *, revision: str | None = None) -> None:
        with self.lock:
            keys = [
                key
                for key in self.files
                if key[0] == scope
                or revision is not None
                and any(revision == value for _, value in key[0][1:])
            ]
            for key in keys:
                stream = self.files.pop(key).stream
                if stream is not None:
                    stream.close()
