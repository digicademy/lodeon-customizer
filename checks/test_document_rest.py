"""Exercise the desktop catalogue reader against the two providers' HTTP formats."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from lodeon_customizer import document_connections, document_rest
from lodeon_customizer.model_form import FormError


class CatalogueEndpoint(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        self.server.calls.append((url.path, query, self.headers))
        status, headers, payload = self.server.reply(url.path, query)
        body = json.dumps(payload).encode()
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
