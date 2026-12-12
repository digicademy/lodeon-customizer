"""Apply one desktop-reviewed change to its RAGFlow dataset over HTTPS."""

from hashlib import sha256
import json
from pathlib import PurePosixPath
import time
from urllib.parse import quote
from uuid import uuid4

from urllib3 import PoolManager
from urllib3.exceptions import HTTPError

from .document_rest import (
    PAGE_SIZE,
    _add_page,
    _done,
    _segment,
    rag_file_marker,
    rag_ingestion_state,
)
from .document_review_sources import (
    BIBLIOGRAPHIC_FIELDS,
    bibliography,
    original as read_original,
    rag_parser_settings,
    rag_settings_signature,
)
from .graph_request import certificate_context
from .errors import FormError


def _fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _settings(doc):
    run_key = "ingestion_status" if "ingestion_status" in doc else "run"
    return {
        **rag_parser_settings(doc),
        **{k: doc.get(k) for k in ("name", "status", "meta_fields", run_key, "update_time")},
    }


def _replacement_settings(doc):
    return _fingerprint(
        {
            **rag_parser_settings(doc),
            "status": doc.get("status"),
            "meta_fields": doc.get("meta_fields"),
        }
    )


def _multipart(stream, before, after):
    yield before
    while block := stream.read(256 * 1024):
        yield block
    yield after


class _Dataset:
    def __init__(self, pool, address, key, dataset, receipt, checkpoint):
        api = address.rstrip("/")
        if not api.endswith("/api/v1"):
            api += "/api/v1"
        self.root = api + "/datasets/" + _segment(dataset)
        self.pool, self.dataset = pool, dataset
        self.headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
        self.receipt, self.checkpoint = receipt, checkpoint

    def request(self, method, path, action, *, query=None, data=None, upload=None, mark=None):
        headers = self.headers.copy()
        body = None
        if data is not None:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        if upload:
            name, stream = upload
            boundary = uuid4().hex
            # The document keeps its Zotero filename. Only the storage location
            # carries our per-upload identifier, for recovery after a lost reply.
            folder = (mark or {}).get("uploadFolder")
            form = (
                f'--{boundary}\r\nContent-Disposition: form-data; name="parent_path"\r\n\r\n{folder}\r\n'
                if folder
                else ""
            )
            parameter = (
                f"filename*=UTF-8''{quote(name, safe='')}"
                if '"' in name or "%" in name
                else f'filename="{name}"'
            )
            before = (
                form + f'--{boundary}\r\nContent-Disposition: form-data; name="file"; {parameter}'
                "\r\nContent-Type: application/octet-stream\r\n\r\n"
            ).encode("utf-8")
            after = f"\r\n--{boundary}--\r\n".encode()
            stream.seek(0, 2)
            headers.update(
                {
                    "Content-Length": str(len(before) + stream.tell() + len(after)),
                    "Content-Type": "multipart/form-data; boundary=" + boundary,
                }
            )
            stream.seek(0)
            body = _multipart(stream, before, after)
        first = not self.receipt
        if method != "GET":
            self.receipt.update(mark or {})
            self.checkpoint()
        try:
            reply = self.pool.request(
                method,
                self.root + path,
                headers=headers,
                fields=query,
                body=body,
                redirect=False,
                retries=False,
                timeout=30,
            )
        except (HTTPError, OSError):
            raise FormError(
                f"RAGFlow did not acknowledge the {action}. Resume to check the remote state."
            ) from None
        try:
            envelope = json.loads(reply.data) if reply.status == 200 else {}
        except ValueError:
            envelope = {}
        if not isinstance(envelope, dict):
            envelope = {}
        code = envelope.get("code")
        # RAGFlow also reports some ownership refusals as HTTP 200 / DATA_ERROR.
        owner_required = (
            str(envelope.get("message", "")).lower().startswith("you don't own the dataset")
        )
        if reply.status in (401, 403) or code in (108, 109, 401, 403) or owner_required:
            if first and method != "GET":
                self.receipt.clear()
                self.checkpoint()
            if owner_required:
                raise FormError(
                    f"RAGFlow denied the {action}. This operation requires the dataset owner."
                )
            raise FormError(
                f"RAGFlow denied the {action}. Check the API key and its dataset permissions."
            )
        if reply.status != 200:
            raise FormError(f"RAGFlow returned HTTP {reply.status} during the {action}.")
        if type(code) is not int:
            raise FormError(f"RAGFlow returned no confirmation code for the {action}.")
        if code != 0:
            raise FormError(f"RAGFlow declined the {action} (API code {code}).")
        return envelope.get("data")

    def find(self, **filters):
        records, total, page = {}, None, 1
        while True:
            result = self.request(
                "GET",
                "/documents",
                "document lookup",
                query={
                    **filters,
                    "page_size": 2 if "ids" in filters else PAGE_SIZE,
                    "page": page,
                    "orderby": "create_time",
                    "desc": "false",
                },
            )
            batch = result["docs"]
            _add_page(records, batch, "id")
            if any(
                doc.get(field, self.dataset) != self.dataset
                for doc in batch
                for field in ("dataset_id", "knowledgebase_id", "kb_id")
            ):
                raise FormError("RAGFlow returned a document outside the selected dataset.")
            if _done(len(records), total, result["total"], batch):
                return list(records.values())
            total, page = result["total"], page + 1

    def document(self, key):
        docs = self.find(ids=key)
        if not docs:
            return None
        if len(docs) != 1 or docs[0]["id"] != key:
            raise FormError("RAGFlow returned a different document. Check the selected dataset.")
        return docs[0]

    def verify_file(self, key, digest):
        proof = read_original(
            self.pool, self.root + "/documents/" + _segment(key), self.headers, "RAGFlow", key
        )
        if proof["sha256"] != digest:
            raise FormError("The RAGFlow original changed. Preview the changes again.")

    def file_marker(self, key):
        doc = self.document(key)
        if not doc:
            raise FormError("The reviewed RAGFlow document disappeared. Preview the changes again.")
        return rag_file_marker(
            self.pool,
            self.root + "/documents/" + _segment(key),
            self.headers,
            self.dataset,
            key,
            doc,
        )

    def verify_staged(self, key, digest):
        marker = self.file_marker(key)
        if marker and self.receipt.get("verifiedStage") == marker:
            return
        self.verify_file(key, digest)
        if marker and self.file_marker(key) != marker:
            raise FormError("The staged RAGFlow original changed during verification.")
        self.receipt["verifiedStage"] = marker
        self.checkpoint()

    def verify_predecessor(self, key, reviewed):
        marker = self.file_marker(key) if reviewed.get("ragMarker") else ""
        if marker:
            if marker != reviewed["ragMarker"]:
                raise FormError("The RAGFlow original changed. Preview the changes again.")
        elif reviewed.get("sha256"):
            self.verify_file(key, reviewed["sha256"])
        else:
            raise FormError("Check the original file before replacing or removing this document.")

    def fields(self, key, values, current, *, checked_fields=False):
        updates = []
        for field, value in values.items():
            if current.get(field) == value:
                continue
            update = {"key": field, "value": value}
            if isinstance(current.get(field), str) and current[field]:
                update["match"] = current[field]
            updates.append(update)
        if not updates:
            return
        before = _fingerprint({key: current.get(key) for key in values})
        if not checked_fields and self.receipt.get("metadata") not in (None, before):
            raise FormError(
                "The RAGFlow metadata changed after the previous attempt. Inspect the document."
            )
        result = self.request(
            "POST",
            "/metadata/update",
            "metadata update",
            mark={"metadata": before},
            data={"selector": {"document_ids": [key]}, "updates": updates},
        )
        if result.get("matched_docs") != 1:
            raise FormError("RAGFlow did not confirm the selected document’s metadata change.")
        current = self.document(key)["meta_fields"]
        if any(current.get(k) != v for k, v in values.items()):
            raise FormError("RAGFlow did not retain the selected metadata. Check the document.")

    def edit(self, key, changes):
        action = "document rename" if "name" in changes else "document settings update"
        result = self.request("PATCH", "/documents/" + _segment(key), action, data=changes)
        if result.get("id") != key:
            raise FormError("RAGFlow did not acknowledge the selected document update.")

    def remove(self, key):
        result = self.request(
            "DELETE", "/documents", "document removal", data={"ids": [key]}, mark={"deleting": key}
        )
        if result != {"deleted": 1} or self.document(key) is not None:
            raise FormError("RAGFlow did not confirm removal of the selected document.")

    def staged(self, name, source, predecessor):
        receipt = self.receipt
        if receipt.get("staged"):
            doc = self.document(receipt["staged"])
        elif receipt.get("uploadFolder"):
            # The upload may have succeeded. Neither a filename nor identical
            # bytes identify our own request when other users upload concurrently.
            prefix = receipt["uploadFolder"] + "/"
            docs = [
                doc
                for doc in self.find(keywords="")
                if (doc.get("location") or "").startswith(prefix)
            ]
            if len(docs) != 1:
                raise FormError(
                    f"RAGFlow has not identified the previous upload of “{name}”. "
                    "Check the dataset and retry once the upload is visible."
                )
            doc = docs[0]
        elif receipt.get("marker"):
            docs = self.find(keywords=receipt["marker"])
            if len(docs) != 1 or docs[0]["name"] != receipt["marker"]:
                raise FormError(
                    f"The previous upload is unconfirmed. Look for “{receipt['marker']}” in this "
                    "RAGFlow dataset. Once that file is visible, retry to verify its contents."
                )
            doc = docs[0]
        else:
            marker = "lodeon-" + uuid4().hex
            if predecessor:
                suffix = PurePosixPath(name).suffix
                if suffix and not (suffix[1:].isascii() and suffix[1:].isalnum()):
                    raise FormError("The original filename has an unsupported extension.")
                upload_name = marker + suffix
                mark = {"marker": upload_name}
            else:
                if (
                    not isinstance(name, str)
                    or not name.strip()
                    or name in {".", ".."}
                    or any(c in "/\\" or ord(c) < 32 or ord(c) == 127 for c in name)
                    or len(name.encode("utf-8")) > 255
                ):
                    raise FormError(
                        "RAGFlow needs a single filename of at most 255 UTF-8 bytes for the upload."
                    )
                if any(
                    doc["name"].casefold() == name.casefold() for doc in self.find(keywords=name)
                ):
                    raise FormError(
                        f"RAGFlow already contains a document named “{name}”. Review the matching entries."
                    )
                upload_name, mark = name, {"uploadFolder": marker}
            docs = self.request(
                "POST",
                "/documents",
                "file upload",
                upload=(upload_name, source() if callable(source) else source),
                mark=mark,
            )
            if not isinstance(docs, list) or len(docs) != 1:
                raise FormError(
                    "RAGFlow did not confirm the uploaded document. Inspect the dataset."
                )
            doc = docs[0]
        if not doc or not doc.get("id") or doc["id"] == predecessor:
            raise FormError("The staged RAGFlow document is missing or has an unexpected ID.")
        key = doc["id"]
        if not receipt.get("staged"):
            receipt["staged"] = key
            self.checkpoint()
        expected = receipt.get("marker", name)
        if doc.get("name") != expected:
            renamed_addition = not predecessor and doc.get("name") == name
            finishing_replacement = predecessor and receipt.get("deleting") == predecessor
            if not (renamed_addition or finishing_replacement):
                raise FormError(
                    f"RAGFlow reports a different filename than “{expected}” for the saved upload. "
                    "Check its name in the dataset before resuming."
                )
        return key

    def index(self, key):
        def progress():
            doc = self.document(key)
            if not doc:
                raise FormError("The uploaded RAGFlow document disappeared during indexing.")
            return rag_ingestion_state(doc), doc.get("chunk_count")

        state, chunks = progress()
        if state in {"UNSTART", "FAILED", "STOPPED"}:
            result = self.request(
                "POST", "/documents/parse", "indexing request", data={"document_ids": [key]}
            )
            if (
                isinstance(result, dict)
                and "success_count" in result
                and result["success_count"] != 1
            ):
                raise FormError(
                    "RAGFlow did not accept the uploaded document for indexing. Check its parsing settings."
                )
            state, chunks = progress()
        deadline = time.monotonic() + 6
        while True:
            if state == "COMPLETED" and type(chunks) is int and chunks > 0:
                return
            if state in {"FAILED", "STOPPED", "COMPLETED"}:
                raise FormError(
                    "RAGFlow indexing ended without searchable chunks. Check the staged document."
                )
            if state not in {"UNSTART", "CREATED", "SCHEDULED", "RUNNING", "STOPPING"}:
                raise FormError(
                    "RAGFlow returned an unknown indexing status. Check the staged document."
                )
            if time.monotonic() >= deadline:
                raise FormError(
                    "RAGFlow is still indexing the uploaded document. Resume this review when indexing finishes."
                )
            time.sleep(2)
            state, chunks = progress()


def _values(record):
    fields = dict(record["fields"])
    if "creators" in fields:
        fields["creators"] = json.dumps(
            fields["creators"], ensure_ascii=False, separators=(",", ":")
        )
    return fields


def _check_old(dataset, doc, expected):
    if (
        not doc
        or doc["name"] != expected["filename"]
        or bibliography(doc.get("meta_fields") or {}, "RAGFlow") != expected["fields"]
        or ((doc.get("meta_fields") or {}).get("itemType") or "document") != expected["itemType"]
        or rag_settings_signature(doc) != expected["settingsSignature"]
    ):
        raise FormError("The RAGFlow document changed. Preview the changes again.")


def _configure_staged(dataset, key, config):
    doc = dataset.document(key)
    if str(doc.get("status")) != "0":
        dataset.edit(key, {"enabled": 0})
        if str(dataset.document(key).get("status")) != "0":
            raise FormError("RAGFlow did not disable the staged document.")
    if config is None:
        return
    current_parser = rag_parser_settings(doc)
    if current_parser != config and (
        doc.get("chunk_count") or rag_ingestion_state(doc) != "UNSTART"
    ):
        raise FormError(
            "The replacement has already started indexing with different parsing settings. "
            "The predecessor has been preserved."
        )
    if any(
        current_parser.get(k) != config.get(k)
        for k in ("pipeline_id", "chunk_method", "pipeline_version_id")
    ):
        setting = "pipeline_id" if config["pipeline_id"] else "chunk_method"
        selection = {setting: config[setting]}
        if setting == "pipeline_id" and "ingestion_status" in doc:
            selection["parse_type"] = 2
        if config.get("pipeline_version_id"):
            selection["pipeline_version_id"] = config["pipeline_version_id"]
        dataset.edit(key, selection)
    if dataset.document(key).get("parser_config") != config["parser_config"]:
        dataset.edit(key, {"parser_config": config["parser_config"]})
    current = dataset.document(key)
    if str(current.get("status")) != "0" or rag_parser_settings(current) != config:
        raise FormError("RAGFlow did not preserve the predecessor’s parsing settings.")


def _write(dataset, row, rag, zotero, source):
    receipt = dataset.receipt
    kind, old_id = row["kind"], row["document"]
    old = dataset.document(old_id) if old_id else None
    if kind == "field":
        fields = row["fields"]
        if (
            not old
            or not fields
            or any(f not in BIBLIOGRAPHIC_FIELDS or f not in zotero["fields"] for f in fields)
        ):
            raise FormError("The selected metadata fields are unavailable.")
        current = old.get("meta_fields") or {}
        values = bibliography(current, "RAGFlow")
        for field in fields:
            if (
                values.get(field) != rag["fields"].get(field)
                and values.get(field) != zotero["fields"][field]
            ):
                raise FormError("The RAGFlow metadata changed. Preview the changes again.")
        encoded = _values(zotero)
        dataset.fields(old_id, {f: encoded[f] for f in fields}, current, checked_fields=True)
        return old_id
    if kind == "remove":
        if old is not None:
            _check_old(dataset, old, rag)
            dataset.verify_predecessor(old_id, rag)
            dataset.remove(old_id)
        elif receipt.get("deleting") != old_id:
            raise FormError(
                "The RAGFlow document has already disappeared. Preview the changes again."
            )
        return old_id
    if kind not in {"add", "file"} or not source or not zotero.get("stored"):
        raise FormError("Choose a reviewed original file to transfer to RAGFlow.")
    filename, digest = zotero["filename"], zotero["sha256"]
    same_type = (
        kind == "file"
        and PurePosixPath(rag["filename"]).suffix.lower() == PurePosixPath(filename).suffix.lower()
    )
    parser = (
        rag_parser_settings(old) if old and (same_type or old.get("pipeline_version_id")) else None
    )
    if kind == "file":
        if old:
            _check_old(dataset, old, rag)
            if str(old.get("status")) not in {"0", "1"} or rag_ingestion_state(old) not in {
                "UNSTART",
                "FAILED",
                "STOPPED",
                "COMPLETED",
            }:
                raise FormError("The RAGFlow predecessor is busy or its availability is unknown.")
            if receipt.get("predecessor") and receipt["predecessor"] != _fingerprint(
                _settings(old)
            ):
                raise FormError(
                    "The RAGFlow predecessor changed during indexing. It has been preserved."
                )
        elif receipt.get("deleting") != old_id:
            raise FormError("The reviewed RAGFlow predecessor is missing.")
    key = dataset.staged(filename, source, old_id)
    if kind == "add":
        dataset.verify_staged(key, digest)
    if old and not receipt.get("predecessor"):
        receipt["predecessor"] = _fingerprint(_settings(old))
        dataset.checkpoint()
    if old and not receipt.get("deleting"):
        _configure_staged(dataset, key, parser)
    dataset.index(key)
    if old:
        desired = old.get("meta_fields") or {}
    else:
        desired = {k: v for k, v in _values(zotero).items() if v not in ("", "[]")}
        if zotero["parentType"] not in {"attachment", "annotation", "note"}:
            desired["itemType"] = zotero["parentType"]
    if not receipt.get("deleting"):
        dataset.fields(key, desired, dataset.document(key).get("meta_fields") or {})
    if kind == "file":
        dataset.verify_staged(key, digest)
    if old:
        staged = dataset.document(key)
        if (
            any((staged.get("meta_fields") or {}).get(k) != v for k, v in desired.items())
            or _fingerprint(_settings(dataset.document(old_id))) != receipt["predecessor"]
        ):
            raise FormError(
                "The documents changed during indexing. The predecessor has been preserved."
            )
        dataset.verify_predecessor(old_id, rag)
        if str(staged.get("status")) != str(old["status"]):
            dataset.edit(key, {"enabled": int(old["status"])})
            staged = dataset.document(key)
        if str(staged.get("status")) != str(old["status"]):
            raise FormError(
                "RAGFlow did not confirm the replacement’s availability. The predecessor has been preserved."
            )
        if parser is not None and rag_parser_settings(staged) != parser:
            raise FormError(
                "The replacement’s parsing settings changed. The predecessor has been preserved."
            )
        receipt["replacement"] = _replacement_settings(staged)
        dataset.remove(old_id)
    if same_type:
        filename = rag["filename"]
    current = dataset.document(key)
    if kind == "file" and _replacement_settings(current) != receipt.get("replacement"):
        raise FormError("The replacement document changed. Inspect it in RAGFlow before resuming.")
    if current["name"] == filename:
        return key
    if current["name"] != receipt.get("marker"):
        raise FormError(
            "The uploaded RAGFlow filename changed. Inspect the document before resuming."
        )
    dataset.edit(key, {"name": filename})
    if dataset.document(key)["name"] != filename:
        raise FormError("RAGFlow did not retain the requested filename.")
    return key


def apply_to_ragflow(address, key, target, row, rag, zotero, original, receipt, checkpoint):
    """The coordinator supplies the confirmed row, its reviewed source and a private receipt."""
    if not key:
        raise FormError("Connect a writable RAGFlow dataset to apply this change.")
    try:
        with PoolManager(ssl_context=certificate_context()) as pool:
            dataset = _Dataset(pool, address, key, target, receipt, checkpoint)
            document = _write(dataset, row, rag, zotero, original)
        return {"document": document, "item": row["item"], "attachment": row["attachment"]}
    except FormError:
        raise
    except (HTTPError, OSError):
        raise FormError(
            "RAGFlow did not acknowledge the request. Resume to check the remote state."
        ) from None
    except (KeyError, ValueError, TypeError, AttributeError):
        raise FormError(
            "RAGFlow returned incomplete confirmation. Check the dataset before resuming."
        ) from None
