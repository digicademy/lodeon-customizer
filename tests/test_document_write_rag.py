"""Desktop RAGFlow document writes and recovery against an isolated wire fixture."""

from contextlib import nullcontext
from copy import deepcopy
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlsplit

from lodeon_customizer import document_write_rag as writer
from lodeon_customizer.errors import FormError


class Reply:
    def __init__(self, value, status=200, code=0, message=""):
        self.status = status
        if isinstance(value, bytes):
            self.data = value
            self.headers = {"Content-Disposition": "attachment", "Content-Length": str(len(value))}
        else:
            self.data = json.dumps({"code": code, "data": value, "message": message}).encode()
            self.headers = {}

    def stream(self, *args, **kwargs):
        yield self.data

    def close(self):
        pass

    def release_conn(self):
        pass


class DatasetWire:
    def __init__(self, *, markers=False, key="fixture"):
        self.key = key
        self.markers = markers
        self.docs, self.blobs, self.writes = {}, {}, []
        self.downloads = []
        self.before = lambda *_: None
        self.after = lambda *_: None
        self.deny = None

    def seed(self, key, name, data):
        doc = {"id": key, "dataset_id": "selected", "name": name, "meta_fields": {},
               "run": "UNSTART", "chunk_count": 0, "status": "1", "chunk_method": "naive",
               "parser_config": {}}
        if self.markers:
            doc.update(source_type="local", content_hash=sha256(data).hexdigest()[:32])
        self.docs[key], self.blobs[key] = doc, data
        return doc

    def request(self, method, url, *, headers, retries, redirect, body=None, fields=None, **options):
        assert headers["Authorization"] == "Bearer " + self.key and not retries and not redirect
        path = urlsplit(url).path.removeprefix("/api/v1/datasets/selected")
        if method == "GET":
            if path == "/documents":
                if "ids" in fields:
                    docs = [self.docs[fields["ids"]]] if fields["ids"] in self.docs else []
                else:
                    docs = [d for d in self.docs.values() if fields["keywords"] in d["name"]]
                size = fields["page_size"]
                start = (fields.get("page", 1) - 1) * size
                return Reply({"docs": docs[start:start + size], "total": len(docs)})
            key = path.removeprefix("/documents/")
            if key.endswith("/chunks"):
                return Reply({"doc": self.docs[key.removesuffix("/chunks")]})
            self.downloads.append(key)
            return Reply(self.blobs[key])
        self.writes.append((method, path))
        self.before(method, path)
        if self.deny:
            return Reply(None, *self.deny)
        if path == "/documents" and method == "POST":
            wire = b"".join(body)
            assert len(wire) == int(headers["Content-Length"])
            envelope = b"Content-Type: " + headers["Content-Type"].encode() + b"\r\n\r\n"
            message = BytesParser(policy=policy.default).parsebytes(envelope + wire)
            parts = {p.get_param("name", header="content-disposition"): p for p in message.iter_parts()}
            name = parts["file"].get_filename()
            parent = parts["parent_path"].get_content() if "parent_path" in parts else ""
            key = "uploaded" + str(len(self.docs))
            doc = self.seed(key, name, parts["file"].get_payload(decode=True))
            doc["location"] = parent + "/" + name if parent else name
            result = [doc]
        elif path == "/documents/parse":
            key, = json.loads(body)["document_ids"]
            self.docs[key].update(run="DONE", chunk_count=2)
            result = True
        elif path == "/metadata/update":
            update = json.loads(body)
            key, = update["selector"]["document_ids"]
            meta = self.docs[key]["meta_fields"]
            for field in update["updates"]:
                assert "match" not in field or field["match"] == meta.get(field["key"])
                meta[field["key"]] = field["value"]
            result = {"matched_docs": 1}
        elif method == "PATCH":
            update = json.loads(body)
            key = path.removeprefix("/documents/")
            if "enabled" in update:
                self.docs[key]["status"] = str(update.pop("enabled"))
            self.docs[key].update(update)
            result = self.docs[key]
        elif method == "DELETE":
            key, = json.loads(body)["ids"]
            del self.docs[key], self.blobs[key]
            result = {"deleted": 1}
        else:
            raise AssertionError((method, path))
        self.after(method, path, key)
        return Reply(result)


class RagDestinationTest(TestCase):
    def setUp(self):
        self.api = DatasetWire(markers=True)
        self.enterContext(patch.object(writer, "PoolManager", return_value=nullcontext(self.api)))
        self.source = b"New selected original"
        self.zotero = {"filename": "edition.pdf", "fields": {"title": "Edition", "creators": [
            {"creatorType": "author", "lastName": "Smith"}]}, "sha256": sha256(self.source).hexdigest(),
                       "parentType": "book", "stored": True}
        self.receipt, self.saved = {}, []

    def apply(self, kind, rag=None, field=""):
        row = {"kind": kind, "fields": [field] if isinstance(field, str) else list(field), "document": rag["id"] if rag else "",
               "item": "ITEM1", "attachment": "FILE1"}
        return writer.apply_to_ragflow("https://rag.example", "fixture", "selected", row, rag, self.zotero,
                                       BytesIO(self.source), self.receipt,
                                       lambda: self.saved.append(deepcopy(self.receipt)))

    def existing(self):
        old = self.api.seed("old", "Archive/score.pdf", b"First original")
        old.update(meta_fields={"title": "First", "collection": "private label"}, run="DONE",
                   chunk_count=3, chunk_method="manual", parser_config={"delimiter": "\n"})
        return {"id": "old", "sha256": sha256(self.api.blobs["old"]).hexdigest(), "filename": old["name"],
                "itemType": "document", "fields": {"title": "First"}, "settingsSignature": writer.rag_settings_signature(old)}

    def lose_ack(self, request):
        def after(method, path, key):
            if (method, path) == request:
                self.api.after = lambda *_: None
                raise OSError()
        self.api.after = after

    def test_ingestion_lifecycle_keeps_active_and_unknown_predecessors_and_resumes_existing_job(self):
        rag = self.existing()
        doc = self.api.docs["old"]
        del doc["run"]
        for state in ("CREATED", "SCHEDULED", "RUNNING", "STOPPING", "UNRECOGNIZED"):
            with self.subTest(state=state):
                doc["ingestion_status"] = state
                with self.assertRaisesRegex(FormError, "busy or its availability is unknown"):
                    self.apply("file", rag)
                self.assertFalse(self.api.writes)

        dataset = writer._Dataset(self.api, "https://rag.example", "fixture", "selected", self.receipt, lambda: None)
        states = iter(("SCHEDULED", "RUNNING", "COMPLETED"))
        with patch.object(dataset, "document", side_effect=lambda _: {"ingestion_status": next(states), "chunk_count": 2}), \
                patch.object(writer.time, "sleep"):
            dataset.index("old")
        self.assertFalse(self.api.writes)
        with patch.object(dataset, "document", return_value={"ingestion_status": "COMPLETED", "chunk_count": 0}):
            with self.assertRaisesRegex(FormError, "without searchable chunks"):
                dataset.index("old")
        with patch.object(dataset, "document", return_value={"ingestion_status": "UNSTART", "chunk_count": 0}), \
                patch.object(dataset, "request", return_value={"success_count": 0}):
            with self.assertRaisesRegex(FormError, "did not accept"):
                dataset.index("old")

    def test_denial_and_lost_upload_acknowledgement(self):
        self.zotero["filename"] = "Édition – Band 1.pdf"
        for denial in ((403, 0), (200, 109)):
            self.api.deny = denial
            with self.assertRaisesRegex(FormError, "denied"):
                self.apply("add")
            self.assertFalse(self.receipt)
        self.api.deny = None
        self.api.writes.clear()
        self.lose_ack(("POST", "/documents"))
        with self.assertRaisesRegex(FormError, "acknowledge"):
            self.apply("add")
        self.assertNotIn("staged", self.saved[-1])
        doc, = self.api.docs.values()
        self.assertEqual(doc["name"], self.zotero["filename"])
        parent, stored_name = doc["location"].split("/")
        self.assertRegex(parent, r"^lodeon-[a-f0-9]{32}$")
        self.assertEqual(stored_name, doc["name"])
        key = self.apply("add")["document"]
        self.assertEqual(self.apply("add")["document"], key)
        self.assertEqual(len(self.api.docs), 1)
        self.assertEqual(self.api.writes.count(("POST", "/documents")), 1)
        self.assertEqual(self.api.writes.count(("POST", "/documents/parse")), 1)
        self.assertFalse(any(method == "PATCH" for method, _ in self.api.writes))
        self.assertEqual(self.api.downloads, [key])
        doc = self.api.docs[key]
        self.assertEqual((self.api.blobs[key], doc["name"], doc["run"]),
                         (self.source, self.zotero["filename"], "DONE"))
        self.assertEqual(doc["meta_fields"]["itemType"], "book")
        self.assertEqual(json.loads(doc["meta_fields"]["creators"]), self.zotero["fields"]["creators"])

    def test_missing_upload_and_lost_parse_request(self):
        self.lose_ack(("POST", "/documents"))
        with self.assertRaises(FormError):
            self.apply("add")
        key, = self.api.docs
        uploaded = self.api.docs.pop(key)
        with self.assertRaises(FormError) as error:
            self.apply("add")
        self.assertIn(self.zotero["filename"], str(error.exception))
        self.assertEqual(self.api.writes.count(("POST", "/documents")), 1)

        # The provider makes the previously unacknowledged original visible.
        self.api.docs[key] = uploaded

        def lose_parse(method, path):
            if (method, path) == ("POST", "/documents/parse"):
                self.api.before = lambda *_: None
                raise OSError()

        self.api.before = lose_parse
        with self.assertRaises(FormError):
            self.apply("add")
        self.assertEqual(self.apply("add")["document"], key)
        self.assertEqual(self.api.writes.count(("POST", "/documents/parse")), 2)
        self.assertEqual(self.api.writes.count(("POST", "/documents")), 1)

    def test_lost_reply_requires_the_upload_location_and_verified_original_before_writing(self):
        self.lose_ack(("POST", "/documents"))
        with self.assertRaises(FormError):
            self.apply("add")
        key, = self.api.docs
        location = self.api.docs[key]["location"]
        self.api.docs[key]["location"] = "elsewhere/" + self.zotero["filename"]
        with self.assertRaises(FormError):
            self.apply("add")
        self.assertEqual(self.api.writes, [("POST", "/documents")])
        self.api.seed(key, self.zotero["filename"], b"Another person's document")["location"] = location
        with self.assertRaises(FormError):
            self.apply("add")
        self.assertEqual(self.api.writes, [("POST", "/documents")])
        self.assertEqual(self.api.docs[key]["run"], "UNSTART")
        self.assertEqual(self.api.docs[key]["meta_fields"], {})

    def test_occupied_filename_requires_review_before_upload(self):
        existing = self.api.seed("existing", self.zotero["filename"], b"Existing document")
        with self.assertRaises(FormError):
            self.apply("add")
        self.assertFalse(self.receipt)
        self.assertEqual(self.api.writes, [])
        self.assertEqual(existing["meta_fields"], {})

    def test_manually_renamed_verified_upload_finishes_from_saved_id_without_writing(self):
        marker = "lodeon-" + "7" * 32 + ".pdf"
        doc = self.api.seed("uploaded", marker, self.source)
        doc.update(run="DONE", chunk_count=2, meta_fields={"title": "Edition", "itemType": "book",
                   "creators": json.dumps(self.zotero["fields"]["creators"], separators=(",", ":"))})
        self.receipt.update(marker=marker, staged="uploaded",
                            metadata="old-metadata-receipt", verifiedStage=doc["content_hash"])
        self.api.deny = (200, 102, "you don't own the dataset")
        with self.assertRaisesRegex(FormError, "document rename.*dataset owner"):
            self.apply("add")
        self.assertEqual(self.api.writes, [("PATCH", "/documents/uploaded")])
        doc["name"] = self.zotero["filename"]
        self.api.writes.clear()
        self.assertEqual(self.apply("add")["document"], "uploaded")
        self.assertEqual(self.api.writes, [])
        self.assertEqual(self.api.downloads, [])

    def test_unreviewed_provider_settings_block_remove_and_replace(self):
        rag = self.existing()
        self.api.docs["old"]["parser_config"] = {"delimiter": "updated"}
        for action in ("remove", "file"):
            with self.assertRaisesRegex(FormError, "changed"):
                self.apply(action, rag)
        self.assertEqual(self.api.writes, [])
        self.api.docs["old"]["parser_config"] = {"delimiter": "\n"}
        self.api.docs["old"].update(update_time=456, run="RUNNING")
        self.api.docs["old"]["meta_fields"]["title"] = "Bibliographic change"
        self.assertEqual(writer.rag_settings_signature(self.api.docs["old"]), rag["settingsSignature"])

    def test_bibliographic_diff_uses_one_metadata_request(self):
        rag = self.existing()
        self.zotero["fields"].update(date="1901", url="https://example.org")
        self.apply("field", rag, ["title", "date", "url"])
        self.assertEqual(self.api.writes, [("POST", "/metadata/update")])
        self.assertEqual(self.api.docs["old"]["meta_fields"],
                         {"title": "Edition", "collection": "private label", "date": "1901", "url": "https://example.org"})

    def test_metadata_resume_and_confirmed_removal(self):
        rag = self.existing()
        self.lose_ack(("POST", "/metadata/update"))
        with self.assertRaisesRegex(FormError, "acknowledge"):
            self.apply("field", rag, "title")
        self.apply("field", rag, "title")
        self.assertEqual(self.api.writes.count(("POST", "/metadata/update")), 1)
        self.assertEqual(self.api.docs["old"]["meta_fields"], {"title": "Edition", "collection": "private label"})
        self.receipt.clear()
        with self.assertRaisesRegex(FormError, "changed"):
            self.apply("remove", rag)
        rag["fields"]["title"] = "Edition"
        self.lose_ack(("DELETE", "/documents"))
        with self.assertRaisesRegex(FormError, "acknowledge"):
            self.apply("remove", rag)
        self.assertEqual(self.apply("remove", rag)["document"], "old")
        self.assertEqual(self.api.writes.count(("DELETE", "/documents")), 1)

    def test_replacement_retains_predecessor_until_verified_index_and_recovers_lost_cutover(self):
        rag = self.existing()

        def fail_index(method, path, key):
            if path == "/documents/parse":
                self.api.docs[key].update(run="FAIL", chunk_count=0)

        self.api.after = fail_index
        with self.assertRaisesRegex(FormError, "searchable chunks"):
            self.apply("file", rag)
        self.assertEqual(self.api.blobs["old"], b"First original")
        self.assertEqual(self.api.docs[self.receipt["staged"]]["status"], "0")
        self.lose_ack(("DELETE", "/documents"))
        with self.assertRaisesRegex(FormError, "acknowledge"):
            self.apply("file", rag)
        new = self.apply("file", rag)["document"]
        self.assertEqual(list(self.api.docs), [new])
        staged = self.api.docs[new]
        self.assertEqual((staged["name"], staged["chunk_method"], staged["status"]),
                         ("Archive/score.pdf", "manual", "1"))
        self.assertEqual(staged["meta_fields"], {"title": "First", "collection": "private label"})
        self.assertEqual(self.api.writes.count(("POST", "/documents")), 1)

    def test_concurrent_predecessor_change_blocks_replacement(self):
        rag = self.existing()

        def edit_predecessor(method, path, key):
            if path == "/documents/parse":
                self.api.docs["old"]["meta_fields"]["collection"] = "A later decision"

        self.api.after = edit_predecessor
        with self.assertRaisesRegex(FormError, "preserved"):
            self.apply("file", rag)
        self.assertIn("old", self.api.docs)
        self.assertNotIn(("DELETE", "/documents"), self.api.writes)

    def test_pinned_pipeline_is_applied_and_rechecked_before_removing_predecessor(self):
        rag = self.existing()
        old = self.api.docs["old"]
        old.update(chunk_method="", pipeline_id="canvas", pipeline_version_id="reviewed",
                   ingestion_status="COMPLETED")
        rag["settingsSignature"] = writer.rag_settings_signature(old)
        old["pipeline_version_id"] = "later"
        with self.assertRaisesRegex(FormError, "Preview the changes again"):
            self.apply("file", rag)
        self.assertFalse(self.api.writes)
        old["pipeline_version_id"] = "reviewed"
        selections = []
        def update(method, path, key):
            staged = self.api.docs.get(key)
            if path == "/documents":
                staged.update(ingestion_status="UNSTART", chunk_method="", pipeline_id="canvas", pipeline_version_id="later")
            elif method == "PATCH" and "parse_type" in staged:
                selections.append((staged.pop("parse_type"), staged["pipeline_id"], staged["pipeline_version_id"]))
            elif path == "/documents/parse":
                staged.update(ingestion_status="COMPLETED", pipeline_version_id="changed-while-indexing")
        self.api.after = update
        with self.assertRaisesRegex(FormError, "parsing settings changed"):
            self.apply("file", rag)
        with self.assertRaisesRegex(FormError, "different parsing settings"):
            self.apply("file", rag)
        self.assertEqual(selections, [(2, "canvas", "reviewed")])
        self.assertIn("old", self.api.docs)
        self.assertNotIn(("DELETE", "/documents"), self.api.writes)
