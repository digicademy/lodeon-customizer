"""Check the states and HTTP preconditions of confirmed Zotero library and file writes."""

from contextlib import nullcontext
from hashlib import md5, sha256
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs

from urllib3 import HTTPResponse

from lodeon_customizer import document_write_zotero as writer
from lodeon_customizer.model_form import FormError


def reply(status, data=None):
    return HTTPResponse(status=status, body=json.dumps(data).encode())


class LibraryFixture:
    base = "https://api.zotero.org/groups/42/items"
    storage = "https://storage.example/upload"

    def __init__(self):
        self.items = {}
        self.files = {}
        self.posts = []
        self.pending = {}
        self.filebody = None
        self.fail = ""
        self.deny = False

    def request(self, method, url, *, headers, body=None, **options):
        assert options["redirect"] is False and options["retries"] is False
        if url == self.storage:
            assert "Zotero-API-Key" not in headers and "Authorization" not in headers
            packet = b"".join(body)
            assert packet[:3] == b"pre" and packet[-4:] == b"post" and len(packet) == int(headers["Content-Length"])
            self.filebody = packet[3:-4]
            return reply(201)
        assert headers["Zotero-API-Key"] == "fixture" and url.startswith(self.base)
        uid, _, file = url[len(self.base):].strip("/").partition("/")
        if method == "GET":
            if file:
                return HTTPResponse(status=200, body=BytesIO(self.files[uid]), preload_content=False)
            if uid not in self.items:
                return reply(404)
            return reply(200, {"key": uid, "version": self.items[uid]["version"], "data": self.items[uid]})
        assert self.last_checkpoint == self.receipt and self.receipt
        self.posts.append((method, uid, file, dict(headers)))
        if self.deny:
            return reply(403)
        if not uid:
            rows = json.loads(body)
            for row in rows:
                assert row["key"] not in self.items and row["version"] == 0
                self.items[row["key"]] = {**row, "version": 1}
            if self.fail == "create":
                raise OSError()
            return reply(200, {"successful": {str(n): {"key": obj["key"]} for n, obj in enumerate(rows)}, "failed": {}})
        remote = self.items[uid]
        if method == "PATCH":
            assert headers["If-Unmodified-Since-Version"] == str(remote["version"])
            remote.update(json.loads(body), version=remote["version"] + 1)
            if self.fail == "patch":
                raise OSError()
            return reply(204)
        assert method == "POST" and file == "file"
        if remote.get("md5"):
            assert headers["If-Match"] == remote["md5"] and "If-None-Match" not in headers
        else:
            assert headers["If-None-Match"] == "*" and "If-Match" not in headers
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        if "upload" not in form:
            self.pending = form
            return reply(200, {"prefix": "pre", "suffix": "post", "uploadKey": "register",
                               "contentType": "multipart/form-data", "url": self.storage})
        assert form == {"upload": "register"}
        assert self.pending["md5"] == md5(self.filebody, usedforsecurity=False).hexdigest()
        assert int(self.pending["filesize"]) == len(self.filebody)
        self.files[uid] = self.filebody
        remote.update(filename=self.pending["filename"], md5=self.pending["md5"], version=remote["version"] + 1)
        if self.fail == "register":
            raise OSError()
        return reply(204)


class ZoteroApplyTests(TestCase):
    def setUp(self):
        self.api = LibraryFixture()
        self.api.receipt = {}
        self.api.last_checkpoint = {}
        self.new = b"reviewed new text"
        self.rag = dict(id="doc", itemType="book", fields={"title": "Notes"}, filename="folder/notes.txt",
                        md5=md5(self.new, usedforsecurity=False).hexdigest(), sha256=sha256(self.new).hexdigest())
        pool = patch.object(writer, "PoolManager", side_effect=lambda **unused: nullcontext(self.api))
        pool.start()
        self.addCleanup(pool.stop)

    def apply(self, kind, zotero=None, **keys):
        row = dict(kind=kind, document="doc", item="", attachment="", **({"fields": ["title"]} if kind == "field" else {}))
        row.update(keys)

        def checkpoint():
            self.api.last_checkpoint = dict(self.api.receipt)

        return writer.apply_to_zotero("groups/42", "fixture", "books", row, self.rag, zotero, BytesIO(self.new),
                                      self.api.receipt, checkpoint)

    def existing(self):
        old = b"earlier original"
        stored_md5 = md5(old, usedforsecurity=False).hexdigest()
        self.api.items.update(P=dict(itemType="book", collections=["books"], title="Old", version=8),
                              A=dict(itemType="attachment", linkMode="imported_file", parentItem="P",
                                     filename="draft.md", md5=stored_md5, version=3, contentType="text/markdown"))
        self.api.files["A"] = old
        return dict(id="A", parent="P", parentType="book", version=3, parentVersion=8, filename="draft.md",
                    inScope=True, fields={"title": "Old"}, md5=stored_md5, sha256=sha256(old).hexdigest())

    def test_partial_create_and_registered_upload_recover_without_second_item_or_upload(self):
        self.rag["fields"] = {"language": "en"}
        for stage in ["create", "register"]:
            self.api.fail = stage
            with self.assertRaisesRegex(FormError, "interrupted"):
                self.apply("add")
        self.api.fail = ""
        result = self.apply("add")
        self.assertEqual(self.api.items[result["item"]]["collections"], ["books"])
        self.assertNotIn("title", self.api.items[result["item"]])
        self.assertEqual(self.api.files[result["attachment"]], self.new)
        self.assertEqual(len(self.api.items), 2)
        self.assertEqual(len(self.api.posts), 3)

    def test_replacement_uses_old_hash_and_updates_changed_file_type(self):
        record = self.existing()
        self.apply("file", record, item="P", attachment="A")
        child = self.api.items["A"]
        self.assertEqual((child["filename"], child["contentType"], self.api.files["A"]),
                         ("notes.txt", "text/plain", self.new))
        self.assertEqual([entry[3]["If-Match"] for entry in self.api.posts if entry[2]], [record["md5"]] * 2)

    def test_versioned_patch_and_trash_check_scope_and_keep_parent(self):
        record = self.existing()
        self.api.fail = "patch"
        with self.assertRaisesRegex(FormError, "interrupted"):
            self.apply("field", record, item="P", attachment="A")
        self.api.fail = ""
        self.apply("field", record, item="P", attachment="A")
        self.assertEqual(self.api.items["P"]["title"], "Notes")
        self.assertEqual(len(self.api.posts), 1)
        self.api.receipt.clear()
        record["parentVersion"] = self.api.items["P"]["version"]
        self.api.items["P"]["collections"] = ["other"]
        with self.assertRaisesRegex(FormError, "changed"):
            self.apply("remove", record, item="P", attachment="A")
        self.api.items["P"]["collections"] = ["books"]
        self.apply("remove", record, item="P", attachment="A")
        self.assertEqual(self.api.items["A"]["deleted"], 1)
        self.assertNotIn("deleted", self.api.items["P"])

    def test_multiple_fields_use_one_versioned_patch(self):
        record = self.existing()
        record["fields"]["date"] = self.api.items["P"]["date"] = "1900"
        self.rag["fields"]["date"] = "1901"
        self.apply("field", record, item="P", attachment="A", fields=["title", "date"])
        self.assertEqual(len(self.api.posts), 1)
        self.assertEqual((self.api.items["P"]["title"], self.api.items["P"]["date"]), ("Notes", "1901"))

    def test_denied_or_stale_change_preserves_library(self):
        record = self.existing()
        self.api.deny = True
        with self.assertRaisesRegex(FormError, "denied"):
            self.apply("field", record, item="P", attachment="A")
        self.assertFalse(self.api.receipt)
        self.api.deny = False
        self.api.items["P"]["version"] += 1
        with self.assertRaisesRegex(FormError, "changed"):
            self.apply("field", record, item="P", attachment="A")
        self.assertEqual(len(self.api.posts), 1)
        self.assertEqual(self.api.items["P"]["title"], "Old")
