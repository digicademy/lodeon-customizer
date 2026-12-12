"""Apply one confirmed RAGFlow change to the selected Zotero library over Web API v3."""

import json
import mimetypes
import re
import secrets
import time
from pathlib import PurePosixPath
from urllib.parse import urlencode

from urllib3 import PoolManager
from urllib3.exceptions import HTTPError

from . import document_rest
from .document_review_sources import BIBLIOGRAPHIC_FIELDS, _storage_url
from .graph_request import certificate_context
from .errors import FormError


def _changed():
    raise FormError("The Zotero record changed. Preview the changes again.")


def _require_fields(data, values):
    if data is None or any(data.get(field) != value for field, value in values.items()):
        _changed()


def _leaf(filename):
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    if name in {"", ".", ".."} or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise FormError("The source document needs a valid attachment filename.")
    return name


def _new_key():
    return "".join(secrets.choice("23456789ABCDEFGHIJKLMNPQRSTUVWXYZ") for _ in range(8))


def _send(pool, method, url, headers, body, expected):
    response = pool.request(
        method, url, headers=headers, body=body, timeout=60, retries=False, redirect=False
    )
    if response.status not in expected:
        _failed(response.status)
    return response


class _Refused(FormError):
    """The provider explicitly rejected the request before changing its target."""


def _failed(status):
    if status in {401, 403}:
        raise _Refused("Zotero denied this operation. Check library, file and API key permissions.")
    if status == 412:
        raise _Refused("The Zotero record changed. Preview the changes again.")
    if status in {400, 409, 413, 428, 429}:
        raise _Refused(
            f"Zotero declined the change (HTTP {status}). Check the selected library before retrying."
        )
    raise FormError(
        f"Zotero returned HTTP {status}. Check the selected library and retry the change."
    )


class _Library:
    def __init__(self, pool, address, key, checkpoint):
        self.pool = pool
        self.base = f"{document_rest.ZOTERO_API}/{address}/items"
        self.headers = {"Zotero-API-Key": key, "Zotero-API-Version": "3"}
        self.checkpoint = checkpoint
        self.has_written = False

    def write(self, method, url, headers, body, expected):
        self.checkpoint()
        result = _send(self.pool, method, url, headers, body, expected)
        self.has_written = True
        return result

    def url(self, uid):
        return self.base + "/" + document_rest._segment(uid)

    def item(self, uid):
        result = _send(self.pool, "GET", self.url(uid), self.headers, None, {200, 404})
        if result.status == 404:
            return None
        entry = json.loads(result.data)
        if (
            entry["key"] != uid
            or entry["data"].get("key", uid) != uid
            or type(entry["version"]) is not int
            or entry["version"] <= 0
            or entry["data"].get("version", entry["version"]) != entry["version"]
        ):
            _changed()
        return {**entry["data"], "version": entry["version"]}

    def create_pair(self, rag, collection, receipt):
        name = _leaf(rag["filename"])
        kind = rag["itemType"]
        if not kind or kind in {"attachment", "annotation", "note"}:
            raise FormError("This RAGFlow record needs a bibliographic Zotero item type.")
        if "item" in receipt:
            parent, child = receipt["item"], receipt["attachment"]
        else:
            parent, child = _new_key(), _new_key()
            while parent == child:
                child = _new_key()
        fields = {**rag["fields"], "itemType": kind}
        if collection:
            fields["collections"] = [collection]
        objects = {
            parent: fields,
            child: {
                "parentItem": parent,
                "linkMode": "imported_file",
                "itemType": "attachment",
                "title": name,
                "filename": name,
                "contentType": mimetypes.guess_type(name)[0] or "application/octet-stream",
            },
        }
        missing = []
        for uid, values in objects.items():
            remote = self.item(uid)
            if remote is None:
                if receipt.get("created"):
                    _changed()
                missing.append({**values, "key": uid, "version": 0})
            else:
                if not receipt.get("creating") or remote.get("deleted"):
                    _changed()
                _require_fields(remote, values)
        if missing:
            if receipt.get("creating"):
                # After a lost reply, absence can also mean someone removed the new item.
                log = _send(
                    self.pool,
                    "GET",
                    self.base.removesuffix("/items") + "/deleted?since=0",
                    self.headers,
                    None,
                    {200},
                )
                deleted = json.loads(log.data)["items"]
                if not isinstance(deleted, list) or any(
                    entry["key"] in deleted for entry in missing
                ):
                    _changed()
            receipt.update(item=parent, attachment=child, creating=True)
            result = self.write(
                "POST",
                self.base,
                {**self.headers, "Content-Type": "application/json"},
                json.dumps(missing).encode(),
                {200},
            )
            response = json.loads(result.data)
            if response["failed"]:
                self.has_written = len(response["failed"]) != len(missing)
                _failed(next(iter(response["failed"].values()))["code"])
            for index, obj in enumerate(missing):
                if response["successful"][str(index)]["key"] != obj["key"]:
                    _changed()
            for uid, values in objects.items():
                remote = self.item(uid)
                _require_fields(remote, values)
                if remote.get("deleted"):
                    _changed()
        receipt["created"] = True
        self.checkpoint()
        return parent, child

    def patch(self, uid, version, values):
        self.write(
            "PATCH",
            self.url(uid),
            {
                **self.headers,
                "Content-Type": "application/json",
                "If-Unmodified-Since-Version": str(version),
            },
            json.dumps(values).encode(),
            {204},
        )
        _require_fields(self.item(uid), values)

    def upload(self, uid, stream, name, md5, old_md5):
        url = self.url(uid) + "/file"
        condition = {"If-Match": old_md5} if old_md5 else {"If-None-Match": "*"}
        headers = {**self.headers, **condition, "Content-Type": "application/x-www-form-urlencoded"}
        size = stream.seek(0, 2)
        stream.seek(0)
        form = {
            "filename": name,
            "md5": md5,
            "filesize": size,
            "mtime": time.time_ns() // 1_000_000,
        }
        response = self.write("POST", url, headers, urlencode(form).encode(), {200})
        auth = json.loads(response.data)
        if auth.get("exists") == 1:
            return
        storage = _storage_url(auth["url"])
        prefix, suffix = auth["prefix"].encode(), auth["suffix"].encode()
        key = auth["uploadKey"]
        if not isinstance(key, str) or not key:
            raise ValueError()

        def multipart():
            yield prefix
            yield from iter(lambda: stream.read(256 * 1024), b"")
            yield suffix

        # Signed storage accepts only the upload envelope, never the library API key.
        self.write(
            "POST",
            storage,
            {
                "Content-Type": auth["contentType"],
                "Content-Length": str(len(prefix) + size + len(suffix)),
            },
            multipart(),
            {201},
        )
        self.write("POST", url, headers, urlencode({"upload": key}).encode(), {204})


def _apply(library, target, row, rag, zotero, stream, receipt):
    action = row["kind"]
    parent, child = row["item"], row["attachment"]
    if action == "add":
        parent, child = library.create_pair(rag, target, receipt)
    owner = library.item(parent)
    document = library.item(child) if child and child != parent else owner
    if (
        owner is None
        or document is None
        or target
        and target not in owner.get("collections", ())
        or child
        and (
            document.get("itemType") != "attachment"
            or (document.get("parentItem") or child) != parent
        )
        or owner.get("parentItem")
        or owner.get("deleted")
        and parent != child
    ):
        _changed()
    result = {"document": row["document"], "item": parent, "attachment": child}
    if action == "remove" and receipt.get("deleting") and document.get("deleted"):
        return result
    if owner.get("deleted") or document.get("deleted"):
        _changed()
    if action != "add":
        if (
            zotero["id"] != (child or parent)
            or (zotero["parent"] or zotero["id"]) != parent
            or not zotero["inScope"]
            or owner["itemType"] != zotero["parentType"]
        ):
            _changed()
        if (
            child != parent
            and child
            and (
                action != "field"
                and owner["version"] != zotero["parentVersion"]
                or action == "field"
                and document["version"] != zotero["version"]
            )
        ):
            _changed()
    if action == "field":
        fields = row["fields"]
        if not fields or any(
            f not in BIBLIOGRAPHIC_FIELDS or f not in zotero["fields"] for f in fields
        ):
            _changed()
        values = {f: rag["fields"][f] for f in fields}
        if all(owner.get(f) == v for f, v in values.items()):
            return result
        if owner["version"] != zotero["parentVersion"] or any(
            owner.get(f) != zotero["fields"][f] for f in fields
        ):
            _changed()
        receipt["patching"] = True
        library.patch(parent, owner["version"], values)
        return result
    if not child or document["linkMode"] not in {"imported_file", "imported_url"}:
        _changed()
    if action == "remove":
        if (
            document["version"] != zotero["version"]
            or not zotero.get("md5")
            or document.get("md5") != zotero["md5"]
        ):
            _changed()
        receipt["deleting"] = True
        library.patch(child, document["version"], {"deleted": 1})
        return result
    if action not in {"add", "file"}:
        raise FormError("Choose a reviewed Zotero change.")
    source_name = _leaf(rag["filename"])
    old_name = _leaf(zotero["filename"]) if action == "file" else source_name
    format_changed = (
        PurePosixPath(old_name).suffix.lower() != PurePosixPath(source_name).suffix.lower()
    )
    name = source_name if format_changed else old_name
    new_md5 = rag["md5"]
    old_md5 = zotero["md5"] if action == "file" else None
    if receipt.get("uploading") and document.get("md5") == new_md5:
        _require_fields(document, {"filename": name})
    else:
        if action == "file":
            if (
                document["version"] != zotero["version"]
                or not old_md5
                or document.get("md5") != old_md5
            ):
                _changed()
        elif document.get("md5"):
            _changed()
        receipt["uploading"] = True
        library.upload(child, stream() if callable(stream) else stream, name, new_md5, old_md5)
    document = library.item(child)
    _require_fields(document, {"filename": name, "md5": new_md5})
    if document.get("deleted") or (document.get("parentItem") or child) != parent:
        _changed()
    if format_changed:
        content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if document.get("contentType") != content_type:
            library.patch(child, document["version"], {"contentType": content_type})
    return result


def apply_to_zotero(address, key, target, row, rag, zotero, original, receipt, checkpoint):
    if not key or not re.fullmatch(r"(groups|users)/[1-9][0-9]*", address):
        raise FormError("Connect a writable Zotero library to apply this change.")
    try:
        with PoolManager(ssl_context=certificate_context()) as pool:
            library = _Library(pool, address, key, checkpoint)
            resuming = bool(receipt)
            try:
                return _apply(library, target, row, rag, zotero, original, receipt)
            except _Refused:
                if receipt and not resuming and not library.has_written:
                    receipt.clear()
                    checkpoint()
                raise
    except FormError:
        raise
    except (HTTPError, OSError):
        raise FormError(
            "The Zotero connection was interrupted. Retry to check what arrived."
        ) from None
    except (AttributeError, KeyError, TypeError, ValueError):
        raise FormError(
            "Zotero did not confirm the expected record or file. Check the library before retrying."
        ) from None
