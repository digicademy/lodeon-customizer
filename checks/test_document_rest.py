"""Exercise the desktop catalogue reader against the two providers' HTTP formats."""

import hashlib
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from lodeon_customizer import document_connections, document_rest
from lodeon_customizer.model_form import FormError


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
        datasets = [{"id": "scores", "name": "Scores", "document_count": 101}]
        docs = [{"id": str(i), "name": f"{i}.pdf", "run": "DONE", "chunk_count": 1, "dataset_id": "scores",
                 "meta_fields": {"title": f"Score {i}"}} for i in range(101)]

        def reply(path, query):
            if path == "/ragflow/api/v1/datasets":
                return 200, {}, {"code": 0, "data": datasets}
            if path == "/ragflow/api/v1/datasets/scores/documents":
                start = (int(query["page"][0]) - 1) * 100
                return 200, {}, {"code": 0, "data": {"docs": docs[start:start + 100], "total": len(docs)}}
            return 404, {}, {}

        self.endpoint.reply = reply
        server = self.address + "/ragflow"
        choices = document_connections._read("ragflow", server, "rag-key")
        self.assertEqual([(row["id"], row["label"]) for row in choices], [("scores", "Scores")])
        rows = document_connections._read("ragflow", server, "rag-key", target="scores")
        self.assertEqual(len(rows), len(docs))
        self.assertEqual({row["filename"] for row in rows}, {doc["name"] for doc in docs})
        self.assertTrue(all(row["status"] == "Indexed" for row in rows))
        docs.clear()
        datasets[0]["document_count"] = 0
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

    def test_review_reads_ragflow_original_retains_path_and_checks_it_is_a_file(self):
        body = b"Score" * 100_000
        url = "https://www.zotero.org/groups/music/items/FILE0001"
        doc = {"id": "score", "name": "scores/a.pdf", "meta_fields": {
            "title": "Title", "creators": '[{"creatorType":"author","name":"Ensemble"}]', "source_url": url,
        }}
        disposition = {"Content-Disposition": "attachment"}
        def reply(path, query):
            if path.endswith("/datasets"):
                return 200, {}, {"code": 0, "data": [{"id": "test", "document_count": 1}]}
            if path.endswith("/documents"):
                return 200, {}, {"code": 0, "data": {"docs": [doc], "total": 1}}
            if path.endswith("/datasets/test/documents/score"):
                return 200, disposition, body
            return 404, {}, {}
        self.endpoint.reply = reply
        read = document_rest.read_review_source
        row, = read("ragflow", self.address, "rag-key", target="test")
        self.assertEqual(row["sha256"], hashlib.sha256(body).hexdigest())
        self.assertEqual(row["refs"], [url])
        self.assertEqual(row["filename"], "scores/a.pdf")
        self.assertEqual(row["fields"], {"title": "Title", "creators": [{"creatorType": "author", "name": "Ensemble"}]})
        disposition.clear()
        with self.assertRaisesRegex(FormError, "original.*scores/a.pdf"):
            read("ragflow", self.address, "rag-key", target="test")

    def test_review_reads_only_selected_zotero_files_and_verifies_each_digest(self):
        body = b"Test score"
        checksum = hashlib.md5(body, usedforsecurity=False).hexdigest()
        def record(key, **data):
            return {"key": key, "version": 5, "data": data,
                    "links": {"alternate": {"href": "https://www.zotero.org/groups/music/items/" + key}}}
        book = record("BOOK0001", title="Parent", itemType="book")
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
        self.assertEqual(selected["sha256"], hashlib.sha256(body).hexdigest())
        self.assertEqual((other["inScope"], other["sha256"], other["md5"]), (False, "", checksum))
        file["data"]["md5"] = "0" * 32
        with self.assertRaisesRegex(FormError, "original.*changed"):
            document_rest.read_review_source("zotero", "groups/123", "key", **args)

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
