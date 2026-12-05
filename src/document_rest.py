"""Read desktop document catalogues through the RAGFlow and Zotero HTTP APIs."""

import json
import re
from collections import defaultdict
from urllib.parse import quote

from urllib3 import PoolManager
from urllib3.exceptions import HTTPError

from .document_review_sources import bibliography, checked_original, original, reviewed_zotero_rows, rag_settings_signature
from .graph_request import certificate_context
from .model_form import FormError


ZOTERO_API = "https://api.zotero.org"
PAGE_SIZE = 100


def _get(pool, url, fields, headers, service):
    reply = pool.request("GET", url, fields=fields, headers=headers,
                         redirect=False, retries=False, timeout=30)
    if reply.status in (401, 403):
        raise FormError(f"{service} denied access. Check the API key and its read permissions.")
    if reply.status != 200:
        raise FormError(f"{service} returned HTTP {reply.status}. Check the selected source and try again.")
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
    if (type(total) is not int or count > total or not batch and count < total
            or previous_total is not None and total != previous_total):
        raise ValueError()
    return count == total


def _ragflow_status(doc):
    if str(doc.get("status", "1")) == "0":
        return "Disabled"
    run = str(doc.get("run", "")).upper()
    if run in ("DONE", "3"):
        chunks = doc.get("chunk_count")
        if type(chunks) is int and chunks >= 0:
            return "Indexed" if chunks else "Completed without chunks"
        return "Completed"
    return {"UNSTART": "Not indexed", "0": "Not indexed", "RUNNING": "Indexing", "1": "Indexing",
            "CANCEL": "Cancelled", "2": "Cancelled", "FAIL": "Failed", "4": "Failed",
            "SCHEDULE": "Queued", "5": "Queued", "QUEUED": "Queued"}.get(run, "Unknown")


def _ragflow(pool, address, key, target, review, only_ids=None, sink=None, proofs=None):
    base = address.rstrip("/")
    if not base.endswith("/api/v1"):
        base += "/api/v1"
    headers = {"Accept": "application/json", "Authorization": "Bearer " + key}

    def get(path, **fields):
        result, _ = _get(pool, base + path, fields, headers, "RAGFlow")
        if result.get("code") != 0:
            raise FormError("RAGFlow declined the catalogue request. Check the API key and dataset access.")
        return result["data"]

    if target is None:
        datasets = {}
        page = 1
        while True:
            batch = get("/datasets", page=page, page_size=PAGE_SIZE, orderby="create_time", desc="false")
            _add_page(datasets, batch, "id")
            if len(batch) < PAGE_SIZE:
                break
            page += 1
        return [{"id": uid, "label": _text(row.get("name")) or uid} for uid, row in datasets.items()]

    path = "/datasets/" + _segment(target) + "/documents"
    selected = get("/datasets", id=target)
    if not isinstance(selected, list) or len(selected) != 1 or selected[0].get("id") != target:
        raise FormError("The selected RAGFlow dataset is unavailable. Test the connection and select a dataset again.")
    rows = {}
    page = 1
    total = selected[0].get("document_count")
    while True:
        result = get(path, page=page, page_size=PAGE_SIZE, orderby="create_time", desc="false")
        batch = result["docs"]
        _add_page(rows, batch, "id")
        reported_total = result.get("total", result.get("total_datasets"))
        if _done(len(rows), total, reported_total, batch):
            break
        total = reported_total
        page += 1
    records = []
    for uid, doc in rows.items():
        if only_ids is not None and uid not in only_ids:
            continue
        if any(doc.get(field, target) != target for field in ("dataset_id", "knowledgebase_id")):
            raise ValueError()
        name = _text(doc.get("name"))
        metadata = doc.get("meta_fields") or {}
        title = _text(metadata.get("title")) if isinstance(metadata, dict) else ""
        filename = name.replace("\\", "/").rsplit("/", 1)[-1]
        row = {"id": uid, "title": title or filename or uid, "filename": filename,
               "status": _ragflow_status(doc)}
        if review:
            if not isinstance(metadata, dict) or not name:
                raise ValueError()
            refs = [_text(value) for value in (doc.get("location"), metadata.get("source_url")) if _text(value)]
            row.update(filename=name, fields=bibliography(metadata, "RAGFlow"), refs=refs,
                       itemType=_text(metadata.get("itemType")) or "document")
            row["settingsSignature"] = rag_settings_signature(doc)
            revision = (doc["update_time"], doc["size"]) if doc.get("update_time") and "size" in doc else None
            row.update(checked_original(uid, revision,
                lambda: original(pool, base + path + "/" + _segment(uid), headers, "RAGFlow", name, sink=sink), proofs))
        records.append(row)
    return records


def _zotero(pool, address, key, target, review, known_ids, only_ids=None, sink=None, proofs=None):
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

    if target is None:
        return [{"id": uid, "label": _text(row["data"].get("name")) or uid}
                for uid, row in pages("/collections").items()]

    path = "/collections/" + _segment(target) + "/items/top" if target else "/items"
    # A trashed attachment still exists. Exclude its key from permanent-deletion evidence.
    library_filters = {"includeTrashed": 1} if review and known_ids else {}
    entries = pages(path, **({} if target else library_filters))
    if review:
        selected = set(entries) if target else None
        library = pages("/items", **library_filters) if target else entries
        if selected and selected - library.keys():
            raise ValueError()

        def file(uid, label, *, html_snapshot):
            return original(pool, base + "/items/" + _segment(uid) + "/file", headers, "Zotero", label,
                            html_snapshot=html_snapshot, sink=sink)

        records = reviewed_zotero_rows(library, selected, file, only_ids, proofs)
        missing = set(known_ids) - library.keys()
        if missing:
            deletion_log, _ = get("/deleted", {"since": 0})
            deleted = deletion_log["items"]
            if not isinstance(deleted, list) or not all(isinstance(item, str) for item in deleted):
                raise ValueError()
            records.extend({"id": uid, "deleted": True} for uid in sorted(missing.intersection(deleted)))
        return records
    attachments = defaultdict(list)
    records = []
    parents = set()

    def attachment(uid, data):
        return {"id": uid, "title": _text(data.get("title")), "filename": _text(data.get("filename"))}

    for uid, entry in entries.items():
        data = entry["data"]
        kind = data["itemType"]
        if kind in {"annotation", "note"}:
            continue
        if not _text(kind):
            raise ValueError()
        if kind == "attachment":
            parent = _text(data.get("parentItem"))
            if parent:
                if target:
                    raise ValueError()
                attachments[parent].append(attachment(uid, data))
                continue
            attachments[uid].append(attachment(uid, data))
        elif target and entry.get("meta", {}).get("numChildren") != 0:
            for child_id, child in pages(f"/items/{_segment(uid)}/children", itemType="attachment").items():
                detail = child["data"]
                if detail.get("itemType") != "attachment" or detail.get("parentItem") != uid:
                    raise ValueError()
                attachments[uid].append(attachment(child_id, detail))
        parents.add(uid)
        title = next((_text(data.get(field)) for field in ("title", "caseName", "nameOfAct", "subject", "filename")
                      if _text(data.get(field))), uid)
        records.append({"id": uid, "title": title, "type": kind, "attachments": attachments[uid]})
    if attachments.keys() - parents:
        raise ValueError()
    return records


def read_catalogue(kind, address, key, *, target=None):
    """List source choices, or browse the selected scope (empty target = whole Zotero library)."""
    return _read(kind, address, key, target, review=False)


def read_review_source(kind, address, key, *, target, known_ids=(), only_ids=None, sink=None, proofs=None):
    """Read the selected records and original hashes for a single source, without persisting them."""
    if target is None or kind == "ragflow" and not target:
        raise FormError("Choose a dataset or library before previewing.")
    if sink is not None and (only_ids is None or len(only_ids) != 1 or proofs is not None):
        raise ValueError("Select exactly one original to transfer.")
    return _read(kind, address, key, target, review=True, known_ids=known_ids, only_ids=only_ids, sink=sink, proofs=proofs)


def _read(kind, address, key, target, *, review, known_ids=(), only_ids=None, sink=None, proofs=None):
    service = "RAGFlow" if kind == "ragflow" else "Zotero"
    try:
        with PoolManager(ssl_context=certificate_context()) as pool:
            if kind == "ragflow":
                return _ragflow(pool, address, key, target, review, only_ids, sink, proofs)
            if kind == "zotero":
                return _zotero(pool, address, key, target, review, known_ids, only_ids, sink, proofs)
            raise ValueError()
    except FormError:
        raise
    except (HTTPError, OSError):
        raise FormError(f"Could not reach {service}. Check the address, HTTPS certificate and network connection.") from None
    except (TypeError, ValueError, AttributeError, KeyError):
        raise FormError(f"{service} returned an incomplete or inconsistent catalogue. Try again.") from None
