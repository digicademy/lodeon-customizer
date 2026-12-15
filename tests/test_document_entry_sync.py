"""Metadata updates and explicit original verification through the local sync endpoints."""

from contextlib import nullcontext
from hashlib import md5, sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlsplit

import yaml

from lodeon_customizer import document_connections, document_rest, document_write_rag, document_write_zotero, external_tools_page
from lodeon_customizer.configuration import initialize
from test_document_write_rag import DatasetWire, Reply


class DocumentEntrySyncTest(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        initialize(root)
        self.server = SimpleNamespace(data=root, settings_lock=RLock(), folder_warning="",
                                      document_credentials=document_connections.DocumentCredentials())
        self.scope = ("package", "", "archive")
        self.enterContext(patch.object(external_tools_page, "graph_tools",
                                      return_value=({}, {("ragflow", "retrieve")}, self.scope)))
        self.context = external_tools_page.page_context(self.server, self.scope)
        self.dataset = DatasetWire()
        original = b"fixture PDF"
        self.original_md5 = md5(original, usedforsecurity=False).hexdigest()
        self.original_sha256 = sha256(original).hexdigest()
        self.marker = "5" * 32
        self.common = {"title": "Original title", "url": "https://example.org/v1", "date": "1999"}
        self.updated = {"title": "Corrected title", "url": "https://example.org/v2", "date": "2000"}
        doc = self.dataset.seed("score", "score.pdf", original)
        doc.update(size=len(original), source_type="local", update_time=20,
                   meta_fields={"collection": "scores", **self.common})
        self.items = [
            {"key": "BOOK0001", "version": 4, "data": {"itemType": "book", **self.updated}},
            {"key": "FILE0001", "version": 1, "data": {"itemType": "attachment", "parentItem": "BOOK0001",
             "linkMode": "imported_file", "filename": "score.pdf", "md5": self.original_md5}},
        ]
        self.catalogues = []
        self.downloads = []
        for module in (document_rest, document_write_rag, document_write_zotero):
            self.enterContext(patch.object(module, "PoolManager", return_value=nullcontext(self)))
        for provider, options in [
            ("ragflow", {"server": "https://rag.example", "target": "selected"}),
            ("zotero", {"libraryType": "groups", "libraryId": "123", "target": ""}),
        ]:
            self.post(provider + "/save", revision="", key="fixture", **options)
        sources = document_connections.summary(self.server, self.scope)
        self.revisions = {kind: row["revision"] for kind, row in sources.items()}
        history = self.history = document_connections._history_path(root, self.scope, sources)
        history.parent.mkdir(exist_ok=True)
        history.write_text(yaml.safe_dump({"score": {"item": "BOOK0001", "attachment": "FILE0001",
            "fields": self.common, "sha256": self.original_sha256, "ragMarker": self.marker,
            "zoteroMd5": self.original_md5, "ragSize": len(original)}}), encoding="utf-8")
        self.catalogues.clear()

    def request(self, method, url, *, fields=None, **options):
        path = urlsplit(url).path
        if path == "/api/v1/datasets":
            return Reply([{"id": "selected", "name": "Scores", "document_count": len(self.dataset.docs)}])
        if path == "/api/v1/datasets/selected/documents" and method == "GET" and not fields.get("ids"):
            self.catalogues.append("ragflow")
            return Reply({"docs": list(self.dataset.docs.values()), "total": len(self.dataset.docs)})
        if path == "/api/v1/datasets/selected/documents/score/chunks" and method == "GET":
            return Reply({"doc": {"id": "score", "dataset_id": "selected", "source_type": "local",
                                  "content_hash": self.marker}, "total": 1, "chunks": []})
        if path in {"/api/v1/datasets/selected/documents/score", "/groups/123/items/FILE0001/file"} and method == "GET":
            self.downloads.append(path)
            return Reply(self.dataset.blobs["score"])
        if path in {"/api/v1/datasets/selected/documents", "/api/v1/datasets/selected/metadata/update"}:
            return self.dataset.request(method, url, fields=fields, **options)
        if path in {"/groups/123/items", "/groups/123/collections"} and method == "GET":
            rows = self.items if path.endswith("/items") else []
            if not fields.get("includeTrashed"):
                rows = [r for r in rows if not r["data"].get("deleted")]
            if fields.get("itemKey"):
                rows = [r for r in rows if r["key"] in fields["itemKey"].split(",")]
            elif rows:
                self.catalogues.append("zotero")
            return SimpleNamespace(status=200, data=json.dumps(rows).encode(),
                                   headers={"Total-Results": str(len(rows)), "Last-Modified-Version": "4"})
        self.fail(f"Metadata sync requested an original or unexpected operation: {method} {path}")

    def post(self, operation, **fields):
        handler = SimpleNamespace(server=self.server, command="POST", path="/graphs/tools/archive/ragflow/" + operation,
                                  _reply=lambda code, payload: (code, payload))
        with patch.object(external_tools_page, "submission", return_value={"context": self.context, **fields}):
            status, body = external_tools_page.handle(handler)
        self.assertEqual(status, 200, body)
        return body

    def test_three_fields_one_entry_one_write_no_originals_and_no_repeat(self):
        review = self.post("preview", revisions=self.revisions)
        self.assertCountEqual([row["field"] for row in review["rows"]], self.updated)
        self.assertCountEqual(self.catalogues, ["ragflow", "zotero"])
        self.catalogues.clear()
        selection = [{"row": index, "source": "zotero"} for index in range(len(review["rows"]))]
        fields = {"reviewId": review["reviewId"], "revisions": self.revisions}
        started = self.post("apply", selections=selection, **fields)["progress"]
        self.assertEqual((started["done"], started["total"]), (0, 1))
        result = self.post("continue", position=0, **fields)["progress"]
        self.assertEqual((result["state"], result["done"]), ("complete", 1), result)
        self.assertEqual(self.catalogues, [])
        self.assertEqual(self.dataset.docs["score"]["meta_fields"], {"collection": "scores", **self.updated})
        self.assertEqual(self.post("preview", revisions=self.revisions)["rows"], [])
        self.assertEqual(self.dataset.writes, [("POST", "/metadata/update")])
        self.assertEqual(self.downloads, [])

    def test_confirmed_change_pauses_when_zotero_parent_moves_to_trash(self):
        history_before = self.history.read_bytes()
        review = self.post("preview", revisions=self.revisions)
        index, = [i for i, row in enumerate(review["rows"]) if row["field"] == "title"]
        request = {"reviewId": review["reviewId"], "revisions": self.revisions}
        self.post("apply", selections=[{"row": index, "source": "zotero"}], **request)
        self.items[0]["data"]["deleted"] = 1

        progress = self.post("continue", position=0, **request)["progress"]
        self.assertEqual((progress["state"], progress["done"]), ("paused", 0))
        self.assertIn("parent item is in the trash", progress["error"])
        self.post("discard", **request)
        skipped, = self.post("preview", revisions=self.revisions)["rows"]
        self.assertEqual((skipped["kind"], skipped["choices"]), ("skip", []))
        self.assertEqual(self.history.read_bytes(), history_before)
        self.assertEqual(self.dataset.writes, [])
        self.assertEqual(self.downloads, [])

        del self.items[0]["data"]["deleted"]
        restored = self.post("preview", revisions=self.revisions)
        self.assertCountEqual([row["field"] for row in restored["rows"]], self.updated)

    def test_explicit_check_of_both_changed_markers_recognizes_equal_files_without_an_upload(self):
        contents = b"updated on both sides"
        self.dataset.blobs["score"] = contents
        self.dataset.docs["score"]["size"] = len(contents)
        self.marker = "a" * 32
        self.items[1]["data"]["md5"] = md5(contents, usedforsecurity=False).hexdigest()
        preview = self.post("preview", revisions=self.revisions)
        self.assertEqual(self.downloads, [])
        index, = [i for i, row in enumerate(preview["rows"]) if row.get("verify")]
        checked = self.post("verify", reviewId=preview["reviewId"], revisions=self.revisions, row=index)
        self.assertEqual(len(set(self.downloads)), 2)
        fields = [{"row": i, "source": "zotero"} for i, row in enumerate(checked["rows"]) if row["kind"] == "field"]
        self.assertEqual(len(fields), 3)
        self.assertFalse(any(row["kind"] == "file" for row in checked["rows"]))
        request = {"reviewId": checked["reviewId"], "revisions": self.revisions}
        self.post("apply", **request, selections=fields)
        self.assertEqual(self.post("continue", **request, position=0)["progress"]["state"], "complete")
        self.assertEqual(self.post("preview", revisions=self.revisions)["rows"], [])
        self.assertEqual(self.dataset.writes, [("POST", "/metadata/update")])
        self.assertEqual(len(self.downloads), 2)

    def test_check_one_unpaired_original_finds_renamed_attachment_and_reuses_proof(self):
        self.history.unlink()
        self.items[1]["data"]["filename"] = "different-name.pdf"
        preview = self.post("preview", revisions=self.revisions)
        self.assertEqual(self.downloads, [])
        unmatched, = [i for i, row in enumerate(preview["rows"]) if row.get("verify")]
        checked = self.post("verify", reviewId=preview["reviewId"], revisions=self.revisions, row=unmatched)
        self.assertEqual(len(self.downloads), 2)
        fields = [{"row": i, "source": "zotero"} for i, row in enumerate(checked["rows"]) if row["kind"] == "field"]
        self.assertEqual(len(fields), 3)
        request = {"reviewId": checked["reviewId"], "revisions": self.revisions}
        self.post("apply", **request, selections=fields)
        self.assertEqual(self.post("continue", **request, position=0)["progress"]["state"], "complete")
        self.assertEqual(self.post("preview", revisions=self.revisions)["rows"], [])
        self.assertEqual(len(self.downloads), 2)
        self.assertEqual(yaml.safe_load(self.history.read_text())["score"]["ragMarker"], self.marker)

    def review_reupload(self):
        agreed = yaml.safe_load(self.history.read_text())["score"]
        self.history.write_text(yaml.safe_dump({"removed-id": agreed}), encoding="utf-8")
        self.dataset.docs["score"]["meta_fields"] = {"collection": "scores"}
        # A reupload also needs fields that have stayed the same in Zotero since the last sync.
        self.items[0]["data"]["date"] = self.common["date"]
        preview = self.post("preview", revisions=self.revisions)
        index, = [i for i, row in enumerate(preview["rows"]) if row.get("verify") and row["document"] == "score"]
        checked = self.post("verify", reviewId=preview["reviewId"], revisions=self.revisions, row=index)
        return agreed, checked

    def test_check_reuploaded_original_restores_zotero_metadata_and_moves_confirmed_match(self):
        agreed, checked = self.review_reupload()
        expected = {**self.updated, "date": self.common["date"]}
        self.assertEqual(yaml.safe_load(self.history.read_text()), {"removed-id": agreed})
        self.assertEqual(self.dataset.writes, [])
        self.assertEqual(self.downloads, ["/api/v1/datasets/selected/documents/score"])
        self.assertCountEqual([row["field"] for row in checked["rows"]], expected.keys())
        self.assertTrue(all(row["kind"] == "field" and row["default"] == "zotero" for row in checked["rows"]))

        request = {"reviewId": checked["reviewId"], "revisions": self.revisions}
        choices = [{"row": i, "source": "zotero"} for i in range(len(checked["rows"]))]
        self.post("apply", **request, selections=choices)
        result = self.post("continue", **request, position=0)["progress"]
        self.assertEqual(result["state"], "complete", result)
        self.assertEqual(self.dataset.docs["score"]["meta_fields"], {"collection": "scores", **expected})
        history = yaml.safe_load(self.history.read_text())
        self.assertEqual(set(history), {"score"})
        self.assertEqual((history["score"]["item"], history["score"]["attachment"]), ("BOOK0001", "FILE0001"))
        self.assertEqual(history["score"]["sha256"], self.original_sha256)
        self.assertEqual(self.post("preview", revisions=self.revisions)["rows"], [])
        self.assertEqual(self.dataset.writes, [("POST", "/metadata/update")])
        self.assertEqual(self.downloads, ["/api/v1/datasets/selected/documents/score"])

    def test_previous_document_reappearing_before_apply_keeps_history_and_metadata(self):
        agreed, checked = self.review_reupload()
        self.dataset.seed("removed-id", "score.pdf", self.dataset.blobs["score"])
        request = {"reviewId": checked["reviewId"], "revisions": self.revisions}
        title, = [i for i, row in enumerate(checked["rows"]) if row["field"] == "title"]
        self.post("apply", **request, selections=[{"row": title, "source": "zotero"}])
        result = self.post("continue", **request, position=0)["progress"]
        self.assertEqual((result["state"], result["done"]), ("paused", 0), result)
        self.assertIn("previous RAGFlow document", result["error"])
        self.assertEqual(self.dataset.writes, [])
        self.assertEqual(yaml.safe_load(self.history.read_text()), {"removed-id": agreed})
