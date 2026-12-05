"""Confirm a desktop document review, then apply one journalled change per request."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
import sqlite3
from tempfile import TemporaryFile

import yaml

from .document_write_rag import apply_to_ragflow
from .document_write_zotero import apply_to_zotero
from .import_source import local_path
from .model_form import FormError
from .package_write import replace_bytes


def _journal(history):
    return local_path(history.parent, history.stem + ".pending.json")


def _load(path):
    if not path.exists():
        return None
    try:
        job = json.loads(path.read_bytes())
        if (not isinstance(job["operations"], list) or type(job["done"]) is not int
                or not 0 <= job["done"] <= len(job["operations"]) or not job["reviewId"]):
            raise ValueError()
        return job
    except (ValueError, KeyError, TypeError):
        raise FormError("The local sync record could not be read. Check the open package.") from None


def _save(path, job):
    replace_bytes(path, json.dumps(job, ensure_ascii=False).encode())


def _progress(job):
    done, ops = job["done"], job["operations"]
    complete = done == len(ops)
    return {"reviewId": job["reviewId"], "done": done, "total": len(ops),
            "state": "complete" if complete else "paused" if job.get("error") else "pending",
            "title": "" if complete else ops[done]["label"], "error": job.get("error", ""),
            "canDiscard": not complete and not (ops[done].get("receipt") or ops[done].get("result")),
            "completed": [op["label"] for op in ops[:done]]}


def pending(history):
    job = _load(_journal(history))
    if job and job["done"] < len(job["operations"]):
        return _progress(job)
    return None


@contextmanager
def _exclusive(history):
    # A second tab or app must not send the same write while its reply is outstanding.
    history.parent.mkdir(parents=True, exist_ok=True)
    lock = sqlite3.connect(local_path(history.parent, "apply.lock"), timeout=0)
    try:
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            raise FormError("Another sync is running in this package. Try again when it finishes.") from None
        yield
    finally:
        lock.close()


def _snapshot(record):
    if record and record.get("refs"):
        # A provider location can contain a signed URL. Equality is sufficient for replay.
        return {**record, "refs": [sha256(ref.encode()).hexdigest() for ref in record["refs"]]}
    return record


def _prepare(review, request):
    ticket = review.credentials.previews.get(review.path)
    if not ticket or ticket[0] != request.get("reviewId"):
        raise FormError("Reopen the latest preview before selecting changes.")
    review.credentials.sync_originals.clear()
    digest, rows, sources = review.inventory(sync=True)
    if digest != ticket[1]:
        raise FormError("The sources changed since this preview. Review the current changes again.")
    choices = request.get("selections")
    if not isinstance(choices, list) or not choices or len(choices) > len(rows):
        raise FormError("Select the changes you want to apply.")
    catalogues = {kind: {r["id"]: r for r in records} for kind, records in sources.items()}
    ops, indices, shared = [], set(), set()
    for selected in choices:
        if not isinstance(selected, dict):
            raise FormError("Choose a change from the current review.")
        index, source = selected.get("row"), selected.get("source")
        if type(index) is not int or index in indices or not 0 <= index < len(rows):
            raise FormError("Choose each reviewed change only once.")
        indices.add(index)
        row = rows[index]
        choice = next((c for c in row["choices"] if c["source"] == source and not c.get("disabledReason")), None)
        if not choice:
            raise FormError("This direction is unavailable for the selected change.")
        if row["kind"] in {"remove", "file"} and selected.get("confirmed") is not True:
            raise FormError("Confirm each removal or file replacement separately.")
        if source == "ragflow" and row.get("sharedField"):
            if row["sharedField"] in shared:
                raise FormError("Choose one value for the shared Zotero field.")
            shared.add(row["sharedField"])
        ops.append({"row": {k: row[k] for k in ("kind", "document", "item", "attachment", "title", "field")},
                    "source": source, "label": choice["label"] + " · " + row["title"], "receipt": {},
                    "ragflow": _snapshot(catalogues["ragflow"].get(row["document"])),
                    "zotero": catalogues["zotero"].get(row["attachment"] or row["item"])})
    # A file replacement can retire an old document ID. Apply its metadata edits first.
    ops.sort(key=lambda op: op["row"]["kind"] in {"file", "remove"})
    return {"reviewId": ticket[0], "operations": ops, "done": 0}


def _one(review, kind, uid, sink=None):
    if not uid:
        return None
    options = {"only_ids": {uid}}
    if kind == "zotero":
        options["known_ids"] = {uid}
    if sink is not None:
        options["sink"] = sink
    return next((r for r in review.read(kind, **options) if r["id"] == uid), None)


def _key(row, kind):
    return row["document"] if kind == "ragflow" else row["attachment"] or row["item"]


def _verify_source(review, op, sink=None):
    source, row = op["source"], op["row"]
    current = _one(review, source, _key(row, source), sink)
    if (_snapshot(current) if source == "ragflow" else current) != op[source]:
        raise FormError("The source changed after review. Check this change before continuing.")
    if sink is not None:
        sink.seek(0)
    return current


def _offered(review, op):
    # A new record (even under another ID) may have become the counterpart of an
    # addition or removal since confirmation. Recheck matching before the first write.
    _, rows, _ = review.inventory(sync=True)
    wanted = op["row"]
    return any(all(row[k] == wanted[k] for k in ("kind", "document", "item", "attachment", "field"))
               and any(c["source"] == op["source"] and not c.get("disabledReason") for c in row["choices"])
               for row in rows)


def _transfer(review, path, job, op):
    row, receipt = op["row"], op["receipt"]
    source = op["source"]
    dest = "zotero" if source == "ragflow" else "ragflow"
    if not receipt and row["kind"] in {"add", "remove"} and not _offered(review, op):
        raise FormError("This change no longer matches the current sources. Review the changes again.")
    with ExitStack() as stack:
        stream = stack.enter_context(TemporaryFile()) if row["kind"] in {"add", "file"} else None
        _verify_source(review, op, stream)
        if not receipt:
            current = _one(review, dest, _key(row, dest))
            if (_snapshot(current) if dest == "ragflow" else current) != op[dest]:
                raise FormError("The destination changed after review. Review the changes again.")
        address, key, target = review.connection(dest)
        if dest == "zotero" and not key:
            raise FormError("Write access to the selected Zotero library is required.")

        def checkpoint():
            review.check()
            if receipt.get("deleting"):
                _verify_source(review, op)
            _save(path, job)

        writer = apply_to_zotero if dest == "zotero" else apply_to_ragflow
        zotero = op["zotero"]
        result = writer(address, key, target, row, op["ragflow"], None if zotero and zotero.get("deleted") else zotero,
                        stream, receipt, checkpoint)
        op["result"] = result
        _save(path, job)


def _agreement(review, op):
    row, ids = op["row"], op["result"]
    history = review.confirmed()
    old = history.get(row["document"]) or history.get(ids["document"], {})
    if row["kind"] == "remove":
        history.pop(row["document"], None)
        return history, {}
    snapshots = {kind: _one(review, kind, _key(ids, kind)) for kind in ("ragflow", "zotero")}
    rag, zot = snapshots["ragflow"], snapshots["zotero"]
    if (not rag or not zot or not zot.get("inScope") or (zot["parent"] or zot["id"]) != ids["item"]):
        raise FormError("The transferred record could not be verified in the selected destination.")
    common = dict(old.get("fields", {}))
    for k in rag["fields"].keys() & zot["fields"].keys():
        if rag["fields"][k] == zot["fields"][k]:
            common[k] = rag["fields"][k]
    digest = old.get("sha256", "")
    if rag.get("sha256") and rag["sha256"] == zot.get("sha256"):
        digest = rag["sha256"]
    source = op[op["source"]]
    if row["kind"] == "field":
        field = row["field"]
        if not all(r["fields"].get(field) == source["fields"][field] for r in snapshots.values()):
            raise FormError("The destination did not retain the reviewed field value. Check the record.")
    elif not all(r.get("sha256") == source["sha256"] for r in snapshots.values()):
        raise FormError("The original file has not been verified on both sides. Retry this change.")
    if ids["document"] != row["document"]:
        history.pop(row["document"], None)
    history[ids["document"]] = {"item": ids["item"], "attachment": ids["attachment"],
                                "fields": common, "sha256": digest}
    return history, snapshots


def _advance_related(remaining, op, snapshots):
    # Later rows may share this Zotero parent, or target another field on this document.
    if op["row"]["kind"] != "field":
        return
    dest = "zotero" if op["source"] == "ragflow" else "ragflow"
    actual = snapshots[dest]
    field = op["row"]["field"]
    for later in remaining:
        record = later[dest]
        if not record or record.get("deleted"):
            continue
        same = record["id"] == actual["id"]
        if not same and not (dest == "zotero" and later["row"]["item"] == op["row"]["item"]):
            continue
        record["fields"][field] = actual["fields"][field]
        if field == "title":
            if same:
                record["title"] = actual["title"]
                if "attachmentTitle" in actual:
                    record["attachmentTitle"] = actual["attachmentTitle"]
            else:
                record["title"] = (actual["fields"][field] or record.get("attachmentTitle")
                                   or record.get("filename") or record.get("parent") or record["id"])
        if dest == "zotero":
            record["parentVersion"] = actual["parentVersion"]
            if same:
                record["version"] = actual["version"]


def sync(review, operation, request):
    path = _journal(review.path)
    with _exclusive(review.path):
        job = _load(path)
        matches = job and job["reviewId"] == request.get("reviewId")
        if operation == "apply":
            if job and job["done"] < len(job["operations"]):
                raise FormError("Resume the outstanding sync before starting another review.")
            review.check(require_browse=True)
            job = _prepare(review, request)
            review.check()
            _save(path, job)
            review.credentials.previews.pop(review.path, None)
            return {"progress": _progress(job)}
        if not matches:
            raise FormError("This review is no longer active. Reopen the document workspace.")
        progress = _progress(job)
        if operation == "discard":
            if not progress["canDiscard"]:
                raise FormError("Resume the current write to verify it before reviewing other changes.")
            path.unlink()
            return {}
        position = request.get("position")
        if operation != "continue" or type(position) is not int or not 0 <= position <= job["done"]:
            raise FormError("Reopen the current sync to see its progress.")
        if position != job["done"] or progress["state"] == "complete":
            return {"progress": progress}
        op = job["operations"][position]
        try:
            if "result" not in op:
                _transfer(review, path, job, op)
            history, snapshots = _agreement(review, op)
            review.check()
            replace_bytes(review.path, yaml.safe_dump(history, allow_unicode=True).encode())
            _advance_related(job["operations"][position + 1:], op, snapshots)
            job["operations"][position] = {"label": op["label"]}
            job["done"] += 1
            job.pop("error", None)
        except FormError as exc:
            job["error"] = str(exc)
        _save(path, job)
        return {"progress": _progress(job)}
