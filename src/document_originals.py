"""Originals explicitly checked in the current review, scoped to its two credentials."""

from shutil import copyfileobj
from threading import RLock


def marker(kind, row):
    return row.get("ragMarker") if kind == "ragflow" else row.get("reportedMd5", row.get("md5"))


def version(kind, row):
    return marker(kind, row), bool(row.get("snapshot")) if kind == "zotero" else False


class CheckedOriginals:
    def __init__(self):
        self.lock = RLock()
        self.files = {}

    def keep(self, scope, kind, row, stream):
        key = (scope, kind, row["id"])
        proof = {f: row[f] for f in ("md5", "sha256", "reason") if f in row}
        with self.lock:
            old = self.files.pop(key, None)
            if old and old[2] is not None:
                old[2].close()
            self.files[key] = (version(kind, row), proof, stream)

    def ids(self, scope, kind):
        with self.lock:
            return {uid for owner, provider, uid in self.files if owner == scope and provider == kind}

    def restore(self, scope, kind, row, sink=None):
        if not marker(kind, row) or row.get("deleted") or kind == "zotero" and not row.get("inScope"):
            return False
        with self.lock:
            saved = self.files.get((scope, kind, row["id"]))
            if not saved or saved[0] != version(kind, row) or sink is not None and saved[2] is None:
                return False
            row.update(saved[1])
            if row.get("reason"):
                row["stored"] = False
            if sink is not None:
                saved[2].seek(0)
                copyfileobj(saved[2], sink)
            return True

    def release_bytes(self, scope, kind, uid):
        key = scope, kind, uid
        with self.lock:
            saved = self.files.get(key)
            if saved and saved[2] is not None:
                saved[2].close()
                self.files[key] = (*saved[:2], None)

    def clear(self, scope=None, *, revision=None):
        with self.lock:
            keys = [key for key in self.files if key[0] == scope or
                    revision is not None and any(revision == value for _, value in key[0][1:])]
            for key in keys:
                stream = self.files.pop(key)[2]
                if stream is not None:
                    stream.close()
