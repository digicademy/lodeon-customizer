"""Read desktop document catalogues through the RAGFlow and Zotero HTTP APIs."""

import json
import re
from collections import defaultdict
from urllib.parse import quote

from urllib3 import PoolManager
from urllib3.exceptions import HTTPError

from .document_review_sources import (
    bibliography,
    original,
    reviewed_zotero_rows,
    rag_settings_signature,
)
from .graph_request import certificate_context
from .errors import FormError


ZOTERO_API = "https://api.zotero.org"
PAGE_SIZE = 100


def _get(pool, url, fields, headers, service, *, optional=False):
    reply = pool.request(
        "GET", url, fields=fields, headers=headers, redirect=False, retries=False, timeout=30
    )
    if reply.status in (401, 403):
        raise FormError(f"{service} denied access. Check the API key and its read permissions.")
    if optional and reply.status in (404, 405, 501):
        return None, reply.headers
    if reply.status != 200:
        raise FormError(
            f"{service} returned HTTP {reply.status}. Check the selected source and try again."
        )
    return json.loads(reply.data), reply.headers


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _segment(value):
    if not _text(value) or value in {".", ".."} or any(char in value for char in "/\\"):
        raise ValueError()
    return quote(value, safe="")


def _add_page(rows, page, key):
    """Reject duplicate or missing identities before reporting a catalogue as complete."""
    if not isinstance(page, list):
        raise ValueError()
    for entry in page:
        identifier = entry[key]
        if not _text(identifier) or identifier in rows:
            raise ValueError()
        rows[identifier] = entry


def _done(count, previous_total, total, batch):
    if (
        type(total) is not int
        or count > total
        or not batch
        and count < total
        or previous_total is not None
        and total != previous_total
    ):
        raise ValueError()
    return count == total


def rag_ingestion_state(doc):
    """Return the document's ingestion lifecycle, independently of its enabled flag."""
    state = str(doc.get("ingestion_status", doc.get("run", ""))).upper()
    return {
        "0": "UNSTART",
        "1": "RUNNING",
        "2": "STOPPED",
        "CANCEL": "STOPPED",
        "3": "COMPLETED",
        "DONE": "COMPLETED",
        "4": "FAILED",
        "FAIL": "FAILED",
        "5": "SCHEDULED",
        "SCHEDULE": "SCHEDULED",
        "QUEUED": "SCHEDULED",
    }.get(state, state)


def _ragflow_status(doc):
    if str(doc.get("status", "1")) == "0":
        return "Disabled"
    state = rag_ingestion_state(doc)
    if state == "COMPLETED":
        chunks = doc.get("chunk_count")
        if type(chunks) is int and chunks >= 0:
            return "Indexed" if chunks else "Completed without chunks"
        return "Completed"
    return {
        "UNSTART": "Not indexed",
        "CREATED": "Queued",
        "SCHEDULED": "Queued",
        "RUNNING": "Indexing",
        "STOPPING": "Stopping",
        "STOPPED": "Cancelled",
        "FAILED": "Failed",
    }.get(state, "Unknown")


def _rag_marker(doc):
    # Connector fingerprints can describe an upstream revision rather than file bytes.
    digest = doc.get("content_hash")
    if (
        doc.get("source_type") == "local"
        and isinstance(digest, str)
        and re.fullmatch(r"[a-fA-F0-9]{32}", digest)
    ):
        return digest.lower()
    return ""


def _rag_document_scope(doc, target):
    if any(
        doc.get(field, target) != target for field in ("dataset_id", "knowledgebase_id", "kb_id")
    ):
        raise ValueError()


def _rag_data(pool, url, fields, headers, *, optional=False):
    result, _ = _get(pool, url, fields, headers, "RAGFlow", optional=optional)
    if optional and (result is None or result.get("code") in (404, 405, 501)):
        return None
    if type(result.get("code")) is not int or result["code"] != 0:
        raise FormError(
            "RAGFlow declined the catalogue request. Check the API key and dataset access."
        )
    return result.get("data") if optional else result["data"]


def rag_file_marker(pool, url, headers, dataset, uid, doc):
    """Read the selected local document's file fingerprint, when exposed by RAGFlow."""
    if doc.get("id") != uid:
        raise ValueError()
    _rag_document_scope(doc, dataset)
    marker = _rag_marker(doc)
    if marker or doc.get("source_type") not in (None, "local"):
        return marker
    sample = _rag_data(pool, url + "/chunks", {"page": 1, "page_size": 1}, headers, optional=True)
    # Older releases can return only the chunks, or no document until it is indexed.
    if not isinstance(sample, dict) or sample.get("doc") in (None, {}):
        return ""
    detail = sample["doc"]
    if detail.get("id") != uid:
        raise ValueError()
    _rag_document_scope(detail, dataset)
    return _rag_marker(detail)


def _ragflow(
    pool, address, key, target, review, only_ids=None, sink=None, originals=False, markers=False
):
    base = address.rstrip("/")
    if not base.endswith("/api/v1"):
        base += "/api/v1"
    headers = {"Accept": "application/json", "Authorization": "Bearer " + key}

    def get(path, **fields):
        return _rag_data(pool, base + path, fields, headers)

    if target is None:
        datasets = {}
        page = 1
        while True:
            batch = get(
                "/datasets", page=page, page_size=PAGE_SIZE, orderby="create_time", desc="false"
            )
            _add_page(datasets, batch, "id")
            if len(batch) < PAGE_SIZE:
                break
            page += 1
        return [
            {"id": uid, "label": _text(row.get("name")) or uid} for uid, row in datasets.items()
        ]

    path = "/datasets/" + _segment(target) + "/documents"

    def by_id(uid):
        page = get(path, ids=uid, page_size=2)
        batch = page["docs"]
        if (
            not _done(len(batch), None, page.get("total", page.get("total_datasets")), batch)
            or len(batch) > 1
            or any(doc["id"] != uid for doc in batch)
        ):
            raise ValueError()
        if batch:
            _rag_document_scope(batch[0], target)
        return batch

    rows = {}
    if only_ids is not None:
        for uid in sorted(only_ids):
            _add_page(rows, by_id(uid), "id")
    else:
        selected = get("/datasets", id=target)
        if not isinstance(selected, list) or len(selected) != 1 or selected[0].get("id") != target:
            raise FormError(
                "The selected RAGFlow dataset is unavailable. Test the connection and select a dataset again."
            )
        page = 1
        # Browsing uses the list visible to this key. Sync also compares missing
        # records, so keep its existing check against the dataset-wide count.
        dataset_count = selected[0].get("document_count")
        total = None
        while True:
            result = get(path, page=page, page_size=PAGE_SIZE, orderby="create_time", desc="false")
            batch = result["docs"]
            _add_page(rows, batch, "id")
            reported_total = result.get("total", result.get("total_datasets"))
            complete = _done(len(rows), total, reported_total, batch)
            if review and dataset_count is not None and dataset_count != reported_total:
                raise FormError(
                    f"RAGFlow reports {dataset_count} documents in this dataset and lists {reported_total} "
                    "for this key. Sync requires a complete inventory to compare missing records."
                )
            if complete:
                break
            total = reported_total
            page += 1
    records = []
    for uid, doc in rows.items():
        _rag_document_scope(doc, target)
        name = _text(doc.get("name"))
        metadata = doc.get("meta_fields") or {}
        title = _text(metadata.get("title")) if isinstance(metadata, dict) else ""
        filename = name.replace("\\", "/").rsplit("/", 1)[-1]
        row = {
            "id": uid,
            "title": title or filename or uid,
            "filename": filename,
            "status": _ragflow_status(doc),
        }
        if review:
            if not isinstance(metadata, dict) or not name:
                raise ValueError()
            refs = [
                _text(value)
                for value in (doc.get("location"), metadata.get("source_url"))
                if _text(value)
            ]
            row.update(
                filename=name,
                fields=bibliography(metadata, "RAGFlow"),
                refs=refs,
                itemType=_text(metadata.get("itemType")) or "document",
                size=doc.get("size"),
                updated=doc.get("update_time"),
                sourceType=_text(doc.get("source_type")),
                ragMarker=_rag_marker(doc),
                md5="",
                sha256="",
            )
            row["settingsSignature"] = rag_settings_signature(doc)
            if row["size"] is not None and (type(row["size"]) is not int or row["size"] < 0):
                raise ValueError()
            url = base + path + "/" + _segment(uid)
            if markers:
                row["ragMarker"] = rag_file_marker(pool, url, headers, target, uid, doc)
            if originals:
                row.update(original(pool, url, headers, "RAGFlow", name, sink=sink))
                if row["ragMarker"]:
                    if _rag_marker(doc):
                        fresh = by_id(uid)
                        marker = _rag_marker(fresh[0]) if fresh else ""
                    else:
                        marker = rag_file_marker(pool, url, headers, target, uid, doc)
                    if marker != row["ragMarker"]:
                        raise FormError(
                            f"The RAGFlow original for “{name}” changed during verification. Preview again."
                        )
        records.append(row)
    return records


def _zotero(
    pool, address, key, target, review, known_ids, only_ids=None, sink=None, originals=False
):
    if not re.fullmatch(r"(users|groups)/[1-9][0-9]*", address):
        raise ValueError()
    base = f"{ZOTERO_API}/{address}"
    headers = {"Accept": "application/json", "Zotero-API-Version": "3"}
    if key:
        headers["Zotero-API-Key"] = key
    library_version = None

    def get(path, fields):
        nonlocal library_version
        body, info = _get(pool, base + path, fields, headers, "Zotero")
        version = int(info["Last-Modified-Version"])
        if library_version is not None and version != library_version:
            raise FormError("The Zotero library changed during this read. Try again.")
        library_version = version
        return body, info

    def pages(path, **filters):
        rows = {}
        total = None
        while True:
            fields = dict(filters, start=len(rows), limit=PAGE_SIZE)
            batch, info = get(path, fields)
            _add_page(rows, batch, "key")
            new_total = int(info["Total-Results"])
            if _done(len(rows), total, new_total, batch):
                return rows
            total = new_total

    def items_by_key(keys):
        rows = {}
        keys = sorted(keys)
        # Zotero's itemKey filter accepts at most 50 keys. Multi-item replies
        # carry the library version, also for the follow-up read of parents.
        for offset in range(0, len(keys), 50):
            batch = keys[offset : offset + 50]
            if any(not _text(uid) or "," in uid for uid in batch):
                raise ValueError()
            items, info = get(
                "/items", {"itemKey": ",".join(batch), "includeTrashed": 1, "limit": len(batch)}
            )
            if int(info["Total-Results"]) != len(items) or any(
                row["key"] not in batch for row in items
            ):
                raise ValueError()
            _add_page(rows, items, "key")
        return rows

    if target is None:
        return [
            {"id": uid, "label": _text(row["data"].get("name")) or uid}
            for uid, row in pages("/collections").items()
        ]

    path = "/collections/" + _segment(target) + "/items/top" if target else "/items"
    # A trashed attachment still exists. Exclude its key from permanent-deletion evidence.
    library_filters = {"includeTrashed": 1} if review and known_ids else {}
    if only_ids is not None:
        entries = items_by_key(only_ids)
    else:
        entries = pages(path, **({} if target else library_filters))

    library = entries
    selected = None
    if review and target and only_ids is None:
        selected = set(entries)
        library = pages("/items", **library_filters)
        if selected - library.keys():
            raise ValueError()

    attachment_parents = {
        entry["data"]["parentItem"]
        for entry in library.values()
        if entry["data"].get("itemType") == "attachment"
        and entry["data"].get("parentItem")
        and not entry["data"].get("deleted")
    }
    if missing_parents := attachment_parents - library.keys():
        # Zotero can list a live attachment while hiding its parent in the trash.
        found = items_by_key(missing_parents)
        if found.keys() != missing_parents or (
            only_ids is None and any(not row["data"].get("deleted") for row in found.values())
        ):
            raise ValueError()
        library.update(found)
    if review:
        if only_ids is not None:
            # A bibliographic record only represents itself while it has no
            # attachments. Check a previously standalone item directly in
            # case it has acquired an attachment since the inventory.
            for uid in only_ids.intersection(library).difference(attachment_parents):
                entry = library[uid]
                data = entry["data"]
                if (
                    data.get("deleted")
                    or data["itemType"] in {"attachment", "annotation", "note"}
                    or entry.get("meta", {}).get("numChildren") == 0
                ):
                    continue
                children, info = get(
                    "/items/" + _segment(uid) + "/children", {"itemType": "attachment", "limit": 1}
                )
                total = int(info["Total-Results"])
                if (
                    total < 0
                    or len(children) != min(1, total)
                    or any(
                        c["data"]["itemType"] != "attachment"
                        or c["data"].get("parentItem") != uid
                        or c["data"].get("deleted")
                        for c in children
                    )
                ):
                    raise ValueError()
                _add_page(library, children, "key")
            selected = (
                {
                    uid
                    for uid, entry in library.items()
                    if target in entry["data"].get("collections", [])
                }
                if target
                else None
            )

        def file(uid, label, *, html_snapshot):
            return original(
                pool,
                base + "/items/" + _segment(uid) + "/file",
                headers,
                "Zotero",
                label,
                html_snapshot=html_snapshot,
                sink=sink,
            )

        records = reviewed_zotero_rows(library, selected, file if originals else None, only_ids)
        missing = set(known_ids) - library.keys()
        if only_ids is not None:
            missing.intersection_update(only_ids)
        if missing:
            deletion_log, _ = get("/deleted", {"since": 0})
            deleted = deletion_log["items"]
            if not isinstance(deleted, list) or not all(isinstance(item, str) for item in deleted):
                raise ValueError()
            records.extend(
                {"id": uid, "deleted": True} for uid in sorted(missing.intersection(deleted))
            )
        return records
    attachments = defaultdict(list)
    records = []
    parents = set()

    def attachment(uid, data):
        return {
            "id": uid,
            "title": _text(data.get("title")),
            "filename": _text(data.get("filename")),
        }

    for uid, entry in entries.items():
        data = entry["data"]
        kind = data["itemType"]
        if kind in {"annotation", "note"} or data.get("deleted"):
            continue
        if not _text(kind):
            raise ValueError()
        if kind == "attachment":
            parent = _text(data.get("parentItem"))
            if parent:
                if target:
                    raise ValueError()
                file = attachment(uid, data)
                owner = library[parent]["data"]
                if owner.get("deleted") and owner["itemType"] not in {"annotation", "note"}:
                    records.append(
                        {
                            "id": uid,
                            "title": file["title"] or file["filename"] or uid,
                            "type": kind,
                            "attachments": [file],
                            "status": "Parent item in trash",
                        }
                    )
                else:
                    attachments[parent].append(file)
                continue
            attachments[uid].append(attachment(uid, data))
        elif target and entry.get("meta", {}).get("numChildren") != 0:
            for child_id, child in pages(
                f"/items/{_segment(uid)}/children", itemType="attachment"
            ).items():
                detail = child["data"]
                if detail.get("itemType") != "attachment" or detail.get("parentItem") != uid:
                    raise ValueError()
                attachments[uid].append(attachment(child_id, detail))
        parents.add(uid)
        title = next(
            (
                _text(data.get(field))
                for field in ("title", "caseName", "nameOfAct", "subject", "filename")
                if _text(data.get(field))
            ),
            uid,
        )
        records.append({"id": uid, "title": title, "type": kind, "attachments": attachments[uid]})
    if attachments.keys() - parents:
        raise ValueError()
    return records


def read_catalogue(kind, address, key, *, target=None):
    """List source choices, or browse the selected scope (empty target = whole Zotero library)."""
    return _read(kind, address, key, target, review=False)


def read_review_source(
    kind,
    address,
    key,
    *,
    target,
    known_ids=(),
    only_ids=None,
    originals=False,
    markers=False,
    sink=None,
):
    """Read catalogue metadata. Original bytes are requested only for explicitly selected IDs."""
    if target is None or kind == "ragflow" and not target:
        raise FormError("Choose a dataset or library before previewing.")
    if only_ids is not None:
        only_ids = set(only_ids)
    if originals and only_ids is None:
        raise ValueError("Select the records whose original files should be read.")
    if sink is not None and (not originals or only_ids is None or len(only_ids) != 1):
        raise ValueError("Select exactly one original to transfer.")
    return _read(
        kind,
        address,
        key,
        target,
        review=True,
        known_ids=known_ids,
        only_ids=only_ids,
        originals=originals,
        markers=markers,
        sink=sink,
    )


def _read(
    kind,
    address,
    key,
    target,
    *,
    review,
    known_ids=(),
    only_ids=None,
    originals=False,
    markers=False,
    sink=None,
):
    service = "RAGFlow" if kind == "ragflow" else "Zotero"
    try:
        with PoolManager(ssl_context=certificate_context()) as pool:
            if kind == "ragflow":
                return _ragflow(
                    pool, address, key, target, review, only_ids, sink, originals, markers
                )
            if kind == "zotero":
                return _zotero(
                    pool, address, key, target, review, known_ids, only_ids, sink, originals
                )
            raise ValueError()
    except FormError:
        raise
    except (HTTPError, OSError):
        raise FormError(
            f"Could not reach {service}. Check the address, HTTPS certificate and network connection."
        ) from None
    except (TypeError, ValueError, AttributeError, KeyError):
        raise FormError(
            f"{service} returned an incomplete or inconsistent catalogue. Try again."
        ) from None
