"""Confirm a desktop document review, then apply one journalled entry per request."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
import json
import sqlite3
from tempfile import TemporaryFile

import yaml

from .document_originals import marker
from .document_write_rag import apply_to_ragflow
from .document_write_zotero import apply_to_zotero
from .import_source import local_path
from .errors import FormError
from .package_write import replace_bytes


def _journal(history):
    return local_path(history.parent, history.stem + ".pending.json")


def _load(path):
    if not path.exists():
        return None
    try:
        job = json.loads(path.read_bytes())
        if (
            not isinstance(job["operations"], list)
            or type(job["done"]) is not int
            or not 0 <= job["done"] <= len(job["operations"])
            or not job["reviewId"]
        ):
            raise ValueError()
        return job
    except (ValueError, KeyError, TypeError):
        raise FormError(
            "The local sync record could not be read. Check the open package."
        ) from None


def _save(path, job):
    replace_bytes(path, json.dumps(job, ensure_ascii=False).encode())


def _progress(job):
    done, ops = job["done"], job["operations"]
    complete = done == len(ops)
    current = {} if complete else ops[done]
    old_field = bool(current and "fields" not in current)
    started = bool(any(current.get("receipt", {}).values()) or current.get("result"))
    error = job.get("error", "")
    if old_field and not error:
        error = (
            "Resume to verify the change that the previous app started."
            if started
            else "Select Review again to compare the remaining entries. Completed changes are kept."
        )
    return {
        "reviewId": job["reviewId"],
        "done": done,
        "total": len(ops),
        "state": "complete" if complete else "paused" if error else "pending",
        "title": current.get("label", ""),
        "error": error,
        "oldReview": job.get("oldReview", False) or old_field,
        "canResume": not old_field or started,
        "canDiscard": not complete and not started,
        "completed": [op["label"] for op in ops[:done]],
    }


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
            raise FormError(
                "Another sync is running in this package. Try again when it finishes."
            ) from None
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
    if (
        not ticket
        or ticket["id"] != request.get("reviewId")
        or ticket["revisions"] != review.revisions
    ):
        raise FormError("Reopen the latest preview before selecting changes.")
    rows, sources = ticket["rows"], ticket["sources"]
    if review.confirmed() != ticket["confirmed"]:
        raise FormError("The last confirmed sync changed. Open a new preview.")
    choices = request.get("selections")
    if not isinstance(choices, list) or not choices or len(choices) > len(rows):
        raise FormError("Select the changes you want to apply.")
    catalogues = {kind: {r["id"]: r for r in records} for kind, records in sources.items()}
    entries, indices, shared = {}, set(), {}
    for selected in choices:
        if not isinstance(selected, dict):
            raise FormError("Choose a change from the current review.")
        index, source = selected.get("row"), selected.get("source")
        if type(index) is not int or index in indices or not 0 <= index < len(rows):
            raise FormError("Choose each reviewed change only once.")
        indices.add(index)
        row = rows[index]
        choice = next(
            (c for c in row["choices"] if c["source"] == source and not c.get("disabledReason")),
            None,
        )
        if not choice:
            raise FormError("This direction is unavailable for the selected change.")
        if row["kind"] in {"remove", "file"} and selected.get("confirmed") is not True:
            raise FormError("Confirm each removal or file replacement separately.")
        ids = {k: row[k] for k in ("document", "item", "attachment")}
        entry = entries.setdefault(
            tuple(ids.values()),
            {
                "row": ids,
                "label": row.get("recordTitle") or row["title"],
                "ragflow": _snapshot(catalogues["ragflow"].get(ids["document"])),
                "zotero": catalogues["zotero"].get(ids["attachment"] or ids["item"]),
                "fields": {"ragflow": {}, "zotero": {}},
                "receipt": {},
            },
        )
        if row.get("previousDocument"):
            entry["previousDocument"] = row["previousDocument"]
        if row["kind"] == "field":
            field = row["field"]
            value = entry[source]["fields"][field]
            entry["fields"][source][field] = value
            if source == "ragflow":
                owner = ids["item"], field
                if owner in shared and shared[owner] != value:
                    raise FormError("Choose one value for the shared Zotero field.")
                shared[owner] = value
        elif row["kind"] == "pair" and source == "both":
            entry["pair"] = True
        elif row["kind"] in {"add", "remove", "file"}:
            entry["file"] = {"kind": row["kind"], "source": source}
        else:
            raise FormError("Select an available entry from the current review.")

    # Bibliographic fields from several attachments belong to one Zotero parent.
    # Combine their selected values once, retaining every contributing document for validation.
    parents = {}
    for entry in entries.values():
        ids = entry["row"]
        rag, zotero = catalogues["ragflow"].get(ids["document"]), entry["zotero"]
        previous = entry.pop("previousDocument", None)
        # A parent link alone does not identify a particular attachment.
        if (
            ids["document"] not in ticket["confirmed"]
            and rag
            and zotero
            and (previous or zotero.get("ref") not in rag["refs"])
            and rag.get("sha256")
            and rag["sha256"] == zotero.get("sha256")
        ):
            entry["fileMatch"] = {
                "sha256": rag["sha256"],
                "ragflow": marker("ragflow", rag),
                "zotero": marker("zotero", zotero),
                "snapshot": bool(zotero.get("snapshot")),
                "previousDocument": previous,
            }
        for field, selected in entry["fields"]["zotero"].items():
            if shared.get((entry["row"]["item"], field), selected) != selected:
                raise FormError(
                    "The chosen edits would replace the Zotero value used by another attachment."
                )
        values = entry["fields"]["ragflow"]
        if values:
            owner = parents.setdefault(entry["row"]["item"], entry)
            owner.setdefault("parentPatch", []).append(
                {
                    "ids": entry["row"],
                    "values": values,
                    "refs": entry["ragflow"].get("refs", []),
                    "fileMatch": entry.get("fileMatch"),
                }
            )
    return {"reviewId": ticket["id"], "operations": list(entries.values()), "done": 0}


def _key(row, kind):
    return row["document"] if kind == "ragflow" else row["attachment"] or row["item"]


def _one(review, kind, ids, **options):
    uid = _key(ids, kind)
    if not uid:
        return None
    if kind == "zotero":
        options["known_ids"] = {uid}
    record = next((r for r in review.read(kind, only_ids={uid}, **options) if r["id"] == uid), None)
    if record and record.get("parentTrashed"):
        raise FormError("The Zotero parent item is in the trash. Review the entry again.")
    return record


def _bound(rag, zotero, ids):
    if (
        not rag
        or not zotero
        or not zotero.get("inScope")
        or zotero.get("deleted")
        or (zotero.get("parent") or zotero["id"]) != ids["item"]
        or (zotero["itemType"] == "attachment") != bool(ids["attachment"])
    ):
        raise FormError(
            "The reviewed document or its Zotero attachment changed. Review the current records again."
        )


def _bound_pair(review, ids, *, file_match=None, markers=False):
    if file_match and (previous := file_match.get("previousDocument")):
        history = review.confirmed()
        # A retry may follow the atomic history write but precede its journal acknowledgement.
        pair = history.get(previous, history.get(ids["document"], {}))
        if (
            pair.get("attachment") != ids["attachment"]
            or pair.get("item") != ids["item"]
            or pair.get("sha256") != file_match["sha256"]
            or _one(review, "ragflow", {"document": previous})
        ):
            raise FormError(
                "The previous RAGFlow document or its saved match changed. Open a new preview."
            )
    rag = _one(review, "ragflow", ids, markers=bool(file_match or markers))
    zotero = _one(review, "zotero", ids)
    _bound(rag, zotero, ids)
    if file_match:
        records = {"ragflow": rag, "zotero": zotero}
        for side, record in records.items():
            saved, current = file_match[side], marker(side, record)
            if saved and current:
                matches = current == saved
            else:
                if not record.get("sha256"):
                    record = _one(review, side, ids, originals=True, markers=side == "ragflow")
                    records[side] = record
                matches = record and record.get("sha256") == file_match["sha256"]
            if not matches:
                raise FormError(
                    "The originals used to match these entries changed. Open a new preview."
                )
        rag, zotero = records["ragflow"], records["zotero"]
        _bound(rag, zotero, ids)
        if not zotero.get("stored") or bool(zotero.get("snapshot")) != file_match["snapshot"]:
            raise FormError(
                "The attachment used to match these entries changed. Open a new preview."
            )
    return rag, zotero


def _write(review, dest, row, rag, zotero, stream, receipt, checkpoint):
    address, key, target = review.connection(dest)
    writer = apply_to_zotero if dest == "zotero" else apply_to_ragflow
    return writer(address, key, target, row, rag, zotero, stream, receipt, checkpoint)


def _metadata(review, entry, checkpoint):
    ids, fields = entry["row"], entry["fields"]
    rag, zotero = _bound_pair(review, ids, file_match=entry.get("fileMatch"))
    if _snapshot(rag).get("refs") != entry["ragflow"].get("refs"):
        raise FormError("The RAGFlow document link changed after review.")
    actual = {"ragflow": rag, "zotero": zotero}
    for side, other in (("ragflow", "zotero"), ("zotero", "ragflow")):
        for field, value in fields[side].items():
            if actual[side]["fields"].get(field) != value:
                raise FormError("The source changed after review. Check the selected values.")
            if actual[other]["fields"].get(field) not in (entry[other]["fields"].get(field), value):
                raise FormError("The destination changed after review. Check the selected values.")

    to_zotero = {}
    for source in entry.get("parentPatch", ()):
        values, sibling = source["values"], source["ids"]
        if sibling != ids:
            remote, _ = _bound_pair(review, sibling, file_match=source.get("fileMatch"))
            if source["refs"] != _snapshot(remote).get("refs", []) or any(
                remote["fields"].get(f) != v for f, v in values.items()
            ):
                raise FormError("A document sharing the Zotero parent changed after review.")
        to_zotero.update(values)

    for dest, desired in (("zotero", to_zotero), ("ragflow", fields["zotero"])):
        if not desired:
            continue
        before = entry[dest]["fields"]
        current = actual[dest]["fields"]
        if any(current.get(f) not in (before.get(f), v) for f, v in desired.items()):
            raise FormError(
                "The selected metadata changed at the destination. Review the entry again."
            )
        if any(current.get(f) != v for f, v in desired.items()):
            if dest in entry.get("written", ()):
                raise FormError("A confirmed metadata update changed. Review the entry again.")
            receipt = entry["receipt"].setdefault(dest, {})
            source_rag = {**rag, "fields": desired} if dest == "zotero" else rag
            _write(
                review,
                dest,
                {**ids, "kind": "field", "fields": list(desired)},
                source_rag,
                zotero,
                None,
                receipt,
                checkpoint,
            )
        if dest not in entry.get("written", ()):
            entry.setdefault("written", []).append(dest)
            entry["receipt"].pop(dest, None)
            checkpoint()
    entry["metadataDone"] = True
    checkpoint()


def _same_file(before, after, side):
    if not before or not after:
        return before == after
    previous, current = marker(side, before), marker(side, after)
    if previous and current:
        return previous == current
    return bool(before.get("sha256") and before["sha256"] == after.get("sha256"))


def _same_record(before, after, side):
    if not before or not after or before.get("deleted") or after.get("deleted"):
        return before == after
    keys = ("id", "itemType", "filename", "fields")
    if side == "zotero":
        if bool(before.get("snapshot")) != bool(after.get("snapshot")):
            return False
        keys += ("parent", "parentType", "inScope", "stored", "linkMode")
    else:
        keys += ("refs", "settingsSignature")
        after = _snapshot(after)
    return all(before.get(k) == after.get(k) for k in keys)


def _offered(review, row, source, entry):
    rows, _ = review.inventory(sync=True, observed=entry)
    return any(
        all(candidate[k] == row[k] for k in ("kind", "document", "item", "attachment"))
        and any(c["source"] == source and not c.get("disabledReason") for c in candidate["choices"])
        for candidate in rows
    )


def _transfer(review, entry, checkpoint):
    ids, action = entry["row"], entry["file"]
    kind, source = action["kind"], action["source"]
    dest = "zotero" if source == "ragflow" else "ragflow"
    row = {**ids, "kind": kind}
    receipt = entry["receipt"].setdefault("file", {})
    if kind in {"add", "remove"} and not receipt and not _offered(review, row, source, entry):
        raise FormError(
            "The selected change no longer matches the current sources. Review the entry again."
        )
    remote = {side: _one(review, side, ids, markers=side == "ragflow") for side in (source, dest)}
    expected = {side: entry[side] for side in remote}
    old_snapshot = entry.get("checkOldSnapshot") and (remote["zotero"] or {}).get("snapshot")
    if old_snapshot:
        expected["zotero"] = {**expected["zotero"], "snapshot": True}
        if dest == "zotero":
            current = _one(review, dest, ids, originals=True)
            valid = {expected[dest].get("sha256")}
            if receipt.get("uploading"):
                valid.add(entry["proof"]["sha256"])
            if (
                not current
                or not current.get("stored")
                or not current.get("sha256")
                or current["sha256"] not in valid
            ):
                raise FormError("The Zotero snapshot changed. Check its original before resuming.")
    # This entry may already have written its selected metadata before replacing the file.
    for side, other in ((source, dest), (dest, source)):
        if expected[side] and entry.get("metadataDone"):
            expected[side] = {
                **expected[side],
                "fields": {**expected[side]["fields"], **entry["fields"][other]},
            }
    if not _same_record(expected[source], remote[source], source):
        raise FormError("The source changed after review. Review the original again.")
    if not receipt and not _same_record(expected[dest], remote[dest], dest):
        raise FormError("The destination changed after review. Review the original again.")
    with ExitStack() as stack:
        stream = None

        def load():
            nonlocal stream
            if stream is None:
                stream = stack.enter_context(TemporaryFile())
                material = _one(
                    review, source, ids, originals=True, markers=source == "ragflow", sink=stream
                )
                if (
                    not material
                    or not material.get("sha256")
                    or not _same_record(expected[source], material, source)
                    or not _same_file(expected[source], material, source)
                    or expected[source].get("sha256")
                    and expected[source]["sha256"] != material["sha256"]
                    or entry.get("proof")
                    and material["sha256"] != entry["proof"]["sha256"]
                ):
                    raise FormError("The reviewed source file changed. Review the original again.")
                entry["proof"] = {k: material[k] for k in ("md5", "sha256")}
                if source == "ragflow":
                    entry["proof"]["ragMarker"] = material.get("ragMarker", "")
            stream.seek(0)
            return stream

        if kind == "file" and not receipt:
            agreed = expected[source].get("sha256")
            same_target = (
                agreed
                and agreed == expected[dest].get("sha256")
                and _same_file(expected[dest], remote[dest], dest)
            )
            if same_target and _same_file(expected[source], remote[source], source):
                md5 = expected[source].get("md5") or expected[dest].get("md5")
                if md5:
                    entry["proof"] = {
                        "sha256": agreed,
                        "md5": md5,
                        "ragMarker": remote["ragflow"].get("ragMarker", ""),
                    }
                    entry["stagedMarker"] = remote["ragflow"].get("ragMarker", "")
                    entry["result"] = ids
                    checkpoint()
                    return
        if kind != "remove":
            if (
                (old_snapshot and source == "zotero")
                or not entry.get("proof")
                or not _same_file(expected[source], remote[source], source)
            ):
                load()
            remote[source] = {**remote[source], **entry["proof"]}
        # Keep the reviewed predecessor's content evidence through retries after cutover.
        if expected[dest] and not expected[dest].get("deleted"):
            observed = remote[dest] or {}
            reviewed_marker, current_marker = marker(dest, expected[dest]), marker(dest, observed)
            if current_marker and reviewed_marker and reviewed_marker != current_marker:
                own_upload = (
                    kind == "file"
                    and dest == "zotero"
                    and receipt.get("uploading")
                    and current_marker == entry["proof"]["md5"]
                )
                if not own_upload:
                    raise FormError("The destination file changed after review.")
            if kind == "file" and not receipt:
                proof = entry["proof"]
                if observed.get("sha256") == proof["sha256"] or observed.get("md5") == proof["md5"]:
                    entry["stagedMarker"] = remote["ragflow"].get("ragMarker", "")
                    entry["result"] = ids
                    checkpoint()
                    return
            # The writer checks the reviewed predecessor, including on resume after
            # a lost reply. A third party's subsequent edit must never become its precondition.
            if (
                dest == "zotero"
                and entry.get("ownParentWrite")
                and "fileVersions" not in entry
                and not receipt
            ):
                entry["fileVersions"] = {"parentVersion": observed["parentVersion"]}
                if observed["id"] == ids["item"]:
                    entry["fileVersions"]["version"] = observed["version"]
                checkpoint()
            remote[dest] = {**expected[dest], **entry.get("fileVersions", {})}

        checked_delete = False

        def save_receipt():
            nonlocal checked_delete
            review.check()
            if receipt.get("deleting") and not checked_delete:
                current = _one(review, source, ids, markers=source == "ragflow")
                if not _same_record(expected[source], current, source) or (
                    kind != "remove"
                    and not _same_file(expected[source], current, source)
                    and not _same_file(
                        expected[source], _one(review, source, ids, originals=True), source
                    )
                ):
                    raise FormError("The source changed before removal. Review the entry again.")
                checked_delete = True
            checkpoint()

        result = _write(
            review,
            dest,
            row,
            remote["ragflow"],
            None if remote["zotero"] and remote["zotero"].get("deleted") else remote["zotero"],
            (stream if stream is not None else load) if kind != "remove" else None,
            receipt,
            save_receipt,
        )
        if dest == "ragflow":
            entry["stagedMarker"] = receipt.get("verifiedStage", "")
        entry["result"] = result
        checkpoint()


def _agreement(review, entry):
    ids = entry.get("result", entry["row"])
    kind = (entry.get("file") or {}).get("kind")
    history = review.confirmed()
    old_id = entry["row"]["document"]
    if kind == "remove":
        history.pop(old_id, None)
        return history
    check_pair = entry.get("pair") or (
        entry.get("ragflow")
        and entry.get("zotero")
        and entry["ragflow"].get("sha256")
        and entry["ragflow"]["sha256"] == entry["zotero"].get("sha256")
    )
    rag, zotero = _bound_pair(
        review, ids, file_match=entry.get("fileMatch"), markers=bool(kind or check_pair)
    )
    prior = history.pop(old_id, None) or history.get(ids["document"], {})
    common = dict(prior.get("fields", {}))
    for values in entry["fields"].values():
        if any(
            rag["fields"].get(f) != v or zotero["fields"].get(f) != v for f, v in values.items()
        ):
            raise FormError("The selected metadata did not converge. Check this entry.")
    for field in rag["fields"].keys() & zotero["fields"].keys():
        if rag["fields"][field] == zotero["fields"][field]:
            common[field] = rag["fields"][field]
    pair = {
        **prior,
        "item": ids["item"],
        "attachment": ids["attachment"],
        "fields": common,
        "sha256": prior.get("sha256", ""),
    }
    if entry.get("pair") and _snapshot(rag).get("refs") != entry["ragflow"].get("refs"):
        raise FormError("The selected document link changed after review.")
    if kind:
        proof = entry["proof"]
        zotero_marker = marker("zotero", zotero)
        if (zotero_marker or entry["file"]["source"] != "zotero") and proof["md5"] != zotero_marker:
            raise FormError("Zotero did not retain the verified file.")
        rag_marker = (
            proof.get("ragMarker", "")
            if entry["file"]["source"] == "ragflow"
            else entry.get("stagedMarker", "")
        )
        if rag_marker and rag.get("ragMarker") != rag_marker:
            raise FormError("The RAGFlow original changed during transfer. Check this entry.")
        pair.update(
            sha256=proof["sha256"],
            ragMarker=rag_marker,
            zoteroMd5=zotero_marker or "",
            zoteroSnapshot=bool(zotero.get("snapshot")),
            ragSize=rag.get("size"),
        )
    elif check_pair:
        # Remember a reviewed file agreement only while its independently checked
        # provider markers still match. Metadata-only updates never read an original.
        expected_rag, expected_zot = entry["ragflow"], entry["zotero"]
        if (
            entry.get("pair")
            and expected_rag.get("sha256")
            and not _same_file(expected_rag, rag, "ragflow")
        ):
            if expected_rag.get("ragMarker") and rag.get("ragMarker"):
                raise FormError("The selected RAGFlow original changed. Preview the entry again.")
            rag = _one(review, "ragflow", ids, originals=True, markers=True)
        if (
            entry.get("pair")
            and expected_zot.get("sha256")
            and not _same_file(expected_zot, zotero, "zotero")
        ):
            if marker("zotero", expected_zot) and marker("zotero", zotero):
                raise FormError("The selected Zotero original changed. Preview the entry again.")
            zotero = _one(review, "zotero", ids, originals=True)
        if (
            expected_rag.get("sha256")
            and expected_rag["sha256"] == expected_zot.get("sha256")
            and _same_file(expected_rag, rag, "ragflow")
            and _same_file(expected_zot, zotero, "zotero")
        ):
            pair.update(
                sha256=expected_rag["sha256"],
                ragMarker=rag.get("ragMarker", ""),
                zoteroMd5=marker("zotero", zotero) or "",
                zoteroSnapshot=bool(zotero.get("snapshot")),
                ragSize=rag.get("size"),
            )
        elif entry.get("pair") and expected_rag.get("sha256"):
            raise FormError("The selected file agreement changed. Check the original again.")
    previous = (entry.get("fileMatch") or {}).get("previousDocument")
    if previous:
        history.pop(previous, None)
    history[ids["document"]] = pair
    return history


def _unfinished_field(old):
    # Reconcile the one already-issued write of a previous field-based review.
    # All its unstarted decisions return to a fresh, entry-based review.
    row, source = old["row"], old["source"]
    dest = "zotero" if source == "ragflow" else "ragflow"
    entry = {
        "row": {k: row[k] for k in ("document", "item", "attachment")},
        "label": old["label"],
        "fields": {"ragflow": {}, "zotero": {}},
        "ragflow": old["ragflow"],
        "zotero": old["zotero"],
        "receipt": {},
    }
    if row["kind"] == "field":
        field = row["field"]
        values = {field: old[source]["fields"][field]}
        entry["fields"][source] = values
        if source == "ragflow":
            entry["parentPatch"] = [
                {"ids": entry["row"], "values": values, "refs": old[source].get("refs", [])}
            ]
        entry["receipt"][dest] = old.get("receipt", {})
        entry["metadataDone"] = bool(old.get("result"))
    else:
        entry["file"] = {"kind": row["kind"], "source": source}
        entry["receipt"]["file"] = old.get("receipt", {})
        zotero = old["zotero"] or {}
        if zotero.get("linkMode") == "imported_url" and "snapshot" not in zotero:
            entry["checkOldSnapshot"] = True
        if row["kind"] != "remove":
            entry["proof"] = {k: old[source][k] for k in ("sha256", "md5")}
        if old.get("result"):
            entry["result"] = old["result"]
    return entry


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
                raise FormError(
                    "Resume the current write to verify it before reviewing other changes."
                )
            path.unlink()
            return {}
        position = request.get("position")
        if operation != "continue" or type(position) is not int or not 0 <= position <= job["done"]:
            raise FormError("Reopen the current sync to see its progress.")
        if position != job["done"] or progress["state"] == "complete":
            return {"progress": progress}
        op = job["operations"][position]
        try:

            def checkpoint():
                review.check()
                _save(path, job)

            if "fields" not in op:
                if not progress["canResume"]:
                    return {"progress": progress}
                job["oldReview"] = True
                op = job["operations"][position] = _unfinished_field(op)
            if any(op["fields"].values()) and not op.get("metadataDone"):
                _metadata(review, op, checkpoint)
            if op.get("parentPatch") and op.get("metadataDone"):
                applied = {
                    field: value
                    for doc in op["parentPatch"]
                    for field, value in doc["values"].items()
                }
                for related in job["operations"][position:]:
                    if related.get("row", {}).get("item") == op["row"]["item"] and related.get(
                        "zotero"
                    ):
                        related["zotero"]["fields"].update(applied)
                        related["ownParentWrite"] = True
            if op.get("file") and "result" not in op:
                _transfer(review, op, checkpoint)
            history = _agreement(review, op)
            review.check()
            replace_bytes(review.path, yaml.safe_dump(history, allow_unicode=True).encode())
            job["operations"][position] = {"label": op["label"]}
            job["done"] += 1
            job.pop("error", None)
        except FormError as exc:
            job["error"] = str(exc)
        _save(path, job)
        return {"progress": _progress(job)}
