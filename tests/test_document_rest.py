"""Exercise the desktop catalogue reader against the two providers' HTTP formats."""

import hashlib
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from lodeon_customizer import document_connections, document_rest
from lodeon_customizer.errors import FormError


class CatalogueEndpoint(BaseHTTPRequestHandler):
    # Send our small fixture body with the headers. The reader can reject an
    # invalid download immediately from its headers and close the connection.
    wbufsize = -1

    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        self.server.calls.append((url.path, query, self.headers))
        status, headers, payload = self.server.reply(url.path, query)
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for header, value in headers.items():
            self.send_header(header, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class TargetedParentTest(TestCase):
    def test_metadata_only_parent_gaining_an_attachment_has_no_independent_review_row(self):
        pool = Mock()
        parent = {"key": "BOOK0001", "version": 4, "meta": {"numChildren": 0},
                  "data": {"itemType": "book", "title": "Score", "collections": ["SET00001"]}}
        attachment = {"key": "FILE0001", "version": 2, "data": {
            "itemType": "attachment", "parentItem": "BOOK0001", "linkMode": "imported_file"}}
        children = []
        requests = []

        def reply(method, url, *, fields, **_):
            requests.append((url.rsplit("/", 1)[-1], fields))
            if url.endswith("/items"):
                self.assertEqual(fields["itemKey"], parent["key"])
                rows = [parent]
            else:
                self.assertTrue(url.endswith("/items/BOOK0001/children"))
                self.assertEqual(fields, {"itemType": "attachment", "limit": 1})
                rows = children
            return Mock(status=200, data=json.dumps(rows).encode(),
                        headers={"Last-Modified-Version": "6", "Total-Results": str(len(rows))})

        pool.request.side_effect = reply
        def read():
            return document_rest._zotero(pool, "groups/123", "key", "SET00001", True, (), {parent["key"]})

        self.assertEqual([row["id"] for row in read()], [parent["key"]])
        self.assertEqual(len(requests), 1)
        parent["meta"]["numChildren"] = 1  # A note alone leaves the parent eligible.
        self.assertEqual([row["id"] for row in read()], [parent["key"]])
        children.append(attachment)
        self.assertEqual(read(), [])
        self.assertEqual([name for name, _ in requests], ["items", "items", "children", "items", "children"])


class DocumentRestTest(TestCase):
    def setUp(self):
        self.endpoint = self.enterContext(HTTPServer(("127.0.0.1", 0), CatalogueEndpoint))
        self.endpoint.calls = []
        self.address = f"http://127.0.0.1:{self.endpoint.server_port}"
        self.enterContext(patch.object(document_rest, "ZOTERO_API", self.address))
        worker = Thread(target=self.endpoint.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.endpoint.shutdown)

    def test_ragflow_documents_across_pages_and_empty_dataset(self):
        datasets = [{"id": "letters", "name": "Letters", "document_count": 18},
                    {"id": "scores", "name": "Scores", "document_count": 110}]
        docs = [{"id": str(i), "name": f"{i}.pdf", **({"run": "DONE"} if i % 2 else {"ingestion_status": "COMPLETED"}),
                 "chunk_count": 1, "dataset_id": "scores",
                 "meta_fields": {"title": f"Score {i}"}} for i in range(101)]

        def reply(path, query):
            if path == "/ragflow/api/v1/datasets":
                selected = [row for row in datasets if "id" not in query or row["id"] in query["id"]]
                return 200, {}, {"code": 0, "data": selected}
            if path == "/ragflow/api/v1/datasets/scores/documents":
                start = (int(query["page"][0]) - 1) * 100
                return 200, {}, {"code": 0, "data": {"docs": docs[start:start + 100], "total": len(docs)}}
            return 404, {}, {}

        self.endpoint.reply = reply
        server = self.address + "/ragflow"
        choices = document_connections._read("ragflow", server, "rag-key")
        self.assertEqual([(row["id"], row["label"]) for row in choices], [("letters", "Letters"), ("scores", "Scores")])
        rows = document_connections._read("ragflow", server, "rag-key", target="scores")
        self.assertEqual(len(rows), len(docs))
        self.assertEqual({row["filename"] for row in rows}, {doc["name"] for doc in docs})
        self.assertTrue(all(row["status"] == "Indexed" for row in rows))
        with self.assertRaisesRegex(FormError, "Sync requires a complete inventory"):
            document_rest.read_review_source("ragflow", server, "rag-key", target="scores")
        docs.clear()
        self.assertEqual(document_connections._read("ragflow", server, "rag-key", target="scores"), [])
        for _, _, headers in self.endpoint.calls:
            self.assertEqual(headers["Authorization"], "Bearer rag-key")
            self.assertIsNone(headers["Zotero-API-Key"])

    def test_zotero_public_items_and_private_collection_attachments(self):
        library = "/groups/123"
        book = {"key": "BOOK0001", "version": 1,
                "data": {"key": "BOOK0001", "itemType": "book", "title": "Score"}}
        attachment = {"key": "FILE0001", "version": 1, "data": {
            "key": "FILE0001", "itemType": "attachment", "parentItem": "BOOK0001",
            "title": "Full score", "filename": "score.pdf", "linkMode": "imported_file",
        }}
        resources = {
            "/collections": [{"key": "SET00001", "version": 1, "data": {"key": "SET00001", "name": "Scores"}}],
            "/items": [book, attachment],
            "/collections/SET00001/items/top": [book],
            "/items/BOOK0001/children": [attachment],
        }

        def reply(path, query):
            rows = resources.get(path.removeprefix(library))
            if rows is None:
                return 404, {}, {}
            start = int(query["start"][0])
            return 200, {"Total-Results": str(len(rows)), "Last-Modified-Version": "1"}, rows[start:start + 100]

        self.endpoint.reply = reply
        choices = document_connections._read("zotero", "groups/123", "")
        self.assertEqual([(row["id"], row["label"]) for row in choices], [("SET00001", "Scores")])
        public = document_connections._read("zotero", "groups/123", "", target="")
        for _, _, headers in self.endpoint.calls:
            self.assertIsNone(headers["Zotero-API-Key"])
            self.assertIsNone(headers["Authorization"])
        self.endpoint.calls.clear()
        selected = document_connections._read("zotero", "groups/123", "library-key", target="SET00001")
        for rows in (public, selected):
            self.assertEqual([row["title"] for row in rows], ["Score"])
            self.assertEqual([file["filename"] for file in rows[0]["attachments"]], ["score.pdf"])
        self.assertTrue(any(path.endswith("/children") for path, _, _ in self.endpoint.calls))
        for _, _, headers in self.endpoint.calls:
            self.assertEqual(headers["Zotero-API-Key"], "library-key")
            self.assertEqual(headers["Zotero-API-Version"], "3")
            self.assertIsNone(headers["Authorization"])
        resources["/items"].clear()
        self.assertEqual(document_connections._read("zotero", "groups/123", "", target=""), [])

    def test_rejected_credentials_and_redirects_do_not_return_catalogues(self):
        for status in (403, 302):
            with self.subTest(status=status):
                self.endpoint.calls.clear()
                self.endpoint.reply = lambda *_: (status, {"Location": "/other"}, {"message": "rag-key"})
                with self.assertRaises(FormError) as error:
                    document_connections._read("ragflow", self.address, "rag-key")
                self.assertNotIn("rag-key", str(error.exception))
                self.assertEqual(len(self.endpoint.calls), 1)

    def test_live_attachment_with_trashed_parent_is_visible_and_never_read_as_an_original(self):
        healthy = {"key": "HEALTHY1", "version": 4, "data": {"itemType": "book", "title": "Music"}}
        parent = {"key": "PARENT01", "version": 3,
                  "data": {"itemType": "book", "title": "Old score", "deleted": 1}}
        file = {"key": "CHILD001", "version": 2, "data": {
            "itemType": "attachment", "parentItem": parent["key"], "title": "Score PDF",
            "filename": "score.pdf", "linkMode": "imported_file", "md5": "ab" * 16}}
        live = [healthy, file]
        trash = [parent]
        parent_version = "9"

        def reply(path, query):
            if path != "/groups/123/items":
                return 404, {}, {}
            rows = live + trash if query.get("includeTrashed") == ["1"] else live
            keys = query.get("itemKey")
            if keys:
                rows = [r for r in rows if r["key"] in keys[0].split(",")]
            version = parent_version if keys == [parent["key"]] else "9"
            return 200, {"Total-Results": str(len(rows)), "Last-Modified-Version": version}, rows

        self.endpoint.reply = reply
        args = ("zotero", "groups/123", "key")
        rows = document_rest.read_catalogue(*args, target="")
        self.assertEqual([r["id"] for r in rows], [healthy["key"], file["key"]])
        self.assertEqual(rows[1]["status"], "Parent item in trash")
        self.assertEqual(rows[1]["attachments"][0]["filename"], "score.pdf")
        self.assertEqual(self.endpoint.calls[-1][1],
                         {"itemKey": [parent["key"]], "includeTrashed": ["1"], "limit": ["1"]})
        for options in ({}, {"known_ids": {file["key"]}}, {"only_ids": {file["key"]}, "originals": True}):
            with self.subTest(options=options):
                result = document_rest.read_review_source(*args, target="", **options)
                child = next(r for r in result if r["id"] == file["key"])
                self.assertEqual(child["parent"], parent["key"])
                self.assertEqual(child["md5"], "ab" * 16)
                self.assertTrue(child["parentTrashed"])
                self.assertFalse(child["stored"])
                self.assertNotIn("deleted", child)
                self.assertNotIn(parent["key"], [r["id"] for r in result])
        self.assertTrue(all(path == "/groups/123/items" for path, _, _ in self.endpoint.calls))

        parent_version = "10"
        with self.assertRaisesRegex(FormError, "library changed"):
            document_rest.read_catalogue(*args, target="")
        parent_version = "9"
        del parent["data"]["deleted"]
        with self.assertRaisesRegex(FormError, "incomplete or inconsistent"):
            document_rest.read_catalogue(*args, target="")
        trash.clear()
        with self.assertRaisesRegex(FormError, "incomplete or inconsistent"):
            document_rest.read_catalogue(*args, target="")

    def test_review_reads_ragflow_original_retains_path_and_checks_it_is_a_file(self):
        body = b"Score" * 100_000
        url = "https://www.zotero.org/groups/music/items/FILE0001"
        marker = "ac" * 16
        doc = {"id": "score", "name": "scores/a.pdf", "size": len(body), "source_type": "local", "meta_fields": {
            "title": "Title", "creators": '[{"creatorType":"author","name":"Ensemble"}]', "source_url": url,
        }}
        disposition = {"Content-Disposition": "attachment"}
        detail = {"source_type": "local", "id": "score", "dataset_id": "test", "content_hash": marker}
        marker_status = 200
        replaced_during_download = False
        def reply(path, query):
            if path.endswith("/datasets"):
                return 200, {}, {"code": 0, "data": [{"id": "test", "document_count": 1}]}
            if path.endswith("/documents"):
                return 200, {}, {"code": 0, "data": {"docs": [doc], "total": 1}}
            if path.endswith("/score/chunks"):
                return marker_status, {}, {"code": 0, "data": {"doc": detail}}
            if path.endswith("/datasets/test/documents/score"):
                if replaced_during_download:
                    detail["content_hash"] = "bd" * 16
                return 200, disposition, body
            return 404, {}, {}
        self.endpoint.reply = reply
        read = document_rest.read_review_source
        args = {"target": "test", "only_ids": {"score"}}
        row, = read("ragflow", self.address, "rag-key", target="test")
        self.assertEqual((row["sha256"], row["ragMarker"], row["size"]), ("", "", len(body)))
        self.assertEqual(len(self.endpoint.calls), 2)
        self.endpoint.calls.clear()
        row, = read("ragflow", self.address, "rag-key", markers=True, **args)
        self.assertEqual((row["sha256"], row["ragMarker"]), ("", marker))
        self.assertEqual([(p.split("/")[-1], q) for p, q, _ in self.endpoint.calls], [
            ("documents", {"ids": ["score"], "page_size": ["2"]}), ("chunks", {"page": ["1"], "page_size": ["1"]})])
        detail["source_type"] = "connector"
        row, = read("ragflow", self.address, "rag-key", markers=True, **args)
        self.assertEqual(row["ragMarker"], "")
        detail["dataset_id"] = "other"
        with self.assertRaises(FormError):
            read("ragflow", self.address, "rag-key", markers=True, **args)
        marker_status = 404
        row, = read("ragflow", self.address, "rag-key", markers=True, **args)
        self.assertEqual(row["ragMarker"], "")
        marker_status = 403
        with self.assertRaisesRegex(FormError, "denied access"):
            read("ragflow", self.address, "rag-key", markers=True, **args)
        self.endpoint.calls.clear()
        row, = read("ragflow", self.address, "rag-key", originals=True, **args)
        self.assertEqual(row["sha256"], hashlib.sha256(body).hexdigest())
        self.assertEqual([p.rsplit("/", 1)[-1] for p, _, _ in self.endpoint.calls], ["documents", "score"])
        self.assertEqual(row["refs"], [url])
        self.assertEqual(row["filename"], "scores/a.pdf")
        self.assertEqual(row["fields"], {"title": "Title", "creators": [{"creatorType": "author", "name": "Ensemble"}]})
        disposition.clear()
        with self.assertRaisesRegex(FormError, "original.*scores/a.pdf"):
            read("ragflow", self.address, "rag-key", originals=True, **args)
        disposition["Content-Disposition"] = "attachment"
        detail.update(dataset_id="test", source_type="local")
        marker_status = 200
        replaced_during_download = True
        with self.assertRaisesRegex(FormError, "changed during verification"):
            read("ragflow", self.address, "rag-key", markers=True, originals=True, **args)

    def test_review_reads_only_selected_zotero_files_and_verifies_each_digest(self):
        body = b"Test score"
        checksum = hashlib.md5(body, usedforsecurity=False).hexdigest()
        def record(key, **data):
            return {"key": key, "version": 5, "data": data,
                    "links": {"alternate": {"href": "https://www.zotero.org/groups/music/items/" + key}}}
        book = record("BOOK0001", title="Parent", itemType="book", collections=["SET00001"])
        file = record("FILE0001", title="Child", itemType="attachment", parentItem="BOOK0001",
                      filename="one.pdf", linkMode="imported_file", md5=checksum)
        outside = record("FILE0002", title="Other", itemType="attachment", filename="two.pdf",
                         linkMode="imported_file", md5=checksum)
        trashed = record("TRASH001", title="In the trash", itemType="attachment", deleted=1)
        paths = {"/items": [book, file, outside, trashed], "/collections/SET00001/items/top": [book]}
        def reply(path, query):
            path = path.removeprefix("/groups/123")
            if path == "/items/FILE0001/file":
                return 200, {}, body
            if path == "/deleted" and query.get("since") == ["0"]:
                return 200, {"Last-Modified-Version": "6"}, {"items": ["GONE0001", "TRASH001", "UNKNOWN1"]}
            if path in paths:
                data = paths[path]
                if path == "/items" and query.get("includeTrashed") != ["1"]:
                    data = [row for row in data if not row["data"].get("deleted")]
                if "itemKey" in query:
                    keys = query["itemKey"][0].split(",")
                    data = [row for row in data if row["key"] in keys]
                return 200, {"Last-Modified-Version": "6", "Total-Results": str(len(data))}, data
            return 404, {}, {}
        self.endpoint.reply = reply
        args = {"target": "SET00001", "known_ids": {"GONE0001", "FILE0002", "TRASH001"}}
        rows = document_rest.read_review_source("zotero", "groups/123", "key", **args)
        selected, other, deleted = rows
        self.assertEqual(deleted, {"id": "GONE0001", "deleted": True})
        self.assertEqual((selected["parent"], selected["title"], selected["attachmentTitle"]),
                         ("BOOK0001", "Parent", "Child"))
        self.assertEqual(selected["parentRef"], book["links"]["alternate"]["href"])
        self.assertEqual(selected["ref"], file["links"]["alternate"]["href"])
        self.assertEqual((selected["sha256"], selected["md5"]), ("", checksum))
        self.assertEqual((other["inScope"], other["sha256"], other["md5"]), (False, "", checksum))
        self.assertFalse(any(path.endswith("/file") for path, _, _ in self.endpoint.calls))
        self.endpoint.calls.clear()
        selected, = document_rest.read_review_source("zotero", "groups/123", "key", only_ids={"FILE0001"}, **args)
        self.assertTrue(selected["inScope"])
        self.assertEqual([q["itemKey"] for _, q, _ in self.endpoint.calls], [["FILE0001"], ["BOOK0001"]])
        self.endpoint.calls.clear()
        by_id = {"only_ids": {"FILE0001", "FILE0002", "GONE0001", "TRASH001"}, "originals": True, **args}
        rows = document_rest.read_review_source("zotero", "groups/123", "key", **by_id)
        self.assertEqual(rows[-1], deleted)
        selected = next(row for row in rows if row["id"] == "FILE0001")
        self.assertEqual(selected["sha256"], hashlib.sha256(body).hexdigest())
        self.assertEqual((selected["reportedMd5"], selected["md5"]), (checksum, checksum))
        self.assertEqual([path.rsplit("/", 1)[-1] for path, _, _ in self.endpoint.calls],
                         ["items", "items", "file", "deleted"])
        del file["data"]["md5"]
        row, = document_rest.read_review_source("zotero", "groups/123", "key", target="",
                                                only_ids={"FILE0001"}, originals=True)
        self.assertEqual((row["reportedMd5"], row["md5"]), ("", checksum))
        file["data"]["md5"] = "0" * 32
        with self.assertRaisesRegex(FormError, "original.*changed"):
            document_rest.read_review_source("zotero", "groups/123", "key", **by_id)

    def test_zotero_file_redirect_uses_separate_request_without_credentials(self):
        pool = Mock()
        redirect = Mock(status=302, headers={"Location": "https://storage.example/file?signed=1"})
        file = Mock(status=200, headers={"Content-Length": "5"})
        file.stream.return_value = [b"score"]
        pool.request.side_effect = [redirect, file]
        result = document_rest.original(pool, self.address + "/file", {"Zotero-API-Key": "private"}, "Zotero", "sample")
        self.assertEqual(result["sha256"], hashlib.sha256(b"score").hexdigest())
        storage = pool.request.call_args
        self.assertEqual(storage.args, ("GET", "https://storage.example/file?signed=1"))
        self.assertNotIn("Zotero-API-Key", storage.kwargs["headers"])
        self.assertFalse(storage.kwargs["redirect"])
        redirect.headers["Location"] = "http://storage.example/file"
        pool.request.side_effect = [redirect]
        with self.assertRaises(FormError):
            document_rest.original(pool, self.address + "/file", {}, "Zotero", "sample")
