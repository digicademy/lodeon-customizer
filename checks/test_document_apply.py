"""Drive the desktop's review and resumable apply commands using two isolated catalogues."""

from copy import deepcopy
from hashlib import md5, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from lodeon_customizer import document_connections as documents, document_sync
from lodeon_customizer.configuration import initialize
from lodeon_customizer.model_form import FormError


def doc(uid, text):
    content = text.encode()
    return {"id": uid, "title": text, "fields": {"title": text}, "filename": uid + ".txt",
            "itemType": "document", "refs": [], "status": "Indexed",
            "md5": md5(content, usedforsecurity=False).hexdigest(), "sha256": sha256(content).hexdigest()}


def attached(source, **changes):
    uid = source["id"]
    row = {**deepcopy(source), "id": "a-" + uid, "parent": "p-" + uid,
           "itemType": "attachment", "parentType": "document", "parentVersion": 1, "version": 1,
           "ref": "https://www.zotero.org/groups/42/items/a-" + uid, "parentRef": "",
           "attachmentTitle": source["filename"], "linkMode": "imported_file", "stored": True, "inScope": True}
    row.pop("refs")
    row.pop("status")
    return {**row, **changes}


class DocumentApplyTest(TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory()))
        initialize(path)
        self.server = SimpleNamespace(data=path, settings_lock=RLock(), document_credentials=documents.DocumentCredentials())
        self.scope = ("package", "", "scores")
        self.rag = [doc("one", "One"), doc("two", "Two")]
        self.zotero = []
        self.files = {r["sha256"]: r["title"].encode() for r in self.rag}
        self.failure = ""
        self.enterContext(patch.object(documents, "_read", side_effect=self.browse))
        self.enterContext(patch.object(documents, "read_review_source", side_effect=self.read_source))
        self.writer = self.enterContext(patch.object(document_sync, "apply_to_zotero", side_effect=self.write))
        self.rag_writer = self.enterContext(patch.object(document_sync, "apply_to_ragflow"))
        for provider, options in [
            ("ragflow", {"server": "https://rag.example", "target": "scores"}),
            ("zotero", {"libraryType": "groups", "libraryId": "42", "target": ""}),
        ]:
            documents.action(self.server, self.scope, provider, "save",
                             {"revision": "", "key": "fixture-" + provider, **options}, lambda: None)
        self.revisions = {name: value["revision"] for name, value in documents.summary(self.server, self.scope).items()}

    def browse(self, kind, address, key, *, target=None):
        if target is None:
            return [{"id": "scores", "label": "Scores"}] if kind == "ragflow" else []
        return self.rag if kind == "ragflow" else self.zotero

    def read_source(self, kind, address, key, *, target, known_ids=(), only_ids=None, sink=None, proofs=None):
        self.assertEqual(key, "fixture-" + kind)
        rows = self.rag if kind == "ragflow" else self.zotero
        if only_ids is not None:
            rows = [r for r in rows if r["id"] in only_ids or r.get("parent") in only_ids]
        if sink is not None and len(rows) == 1:
            sink.write(self.files[rows[0]["sha256"]])
        return deepcopy(rows)

    def write(self, address, key, target, row, rag, zotero, original, receipt, checkpoint):
        self.assertEqual(key, "fixture-zotero")
        if self.failure == "deny":
            raise FormError("Zotero denied this change.")
        if row["kind"] == "add":
            item = attached(rag)
            if not receipt:
                receipt.update(item=item["parent"], attachment=item["id"])
                checkpoint()
                self.assertEqual(original.read(), rag["title"].encode())
                self.zotero.append(item)
                if self.failure == "interrupt":
                    raise FormError("Connection interrupted.")
            self.assertEqual(sum(r["id"] == item["id"] for r in self.zotero), 1)
        elif row["kind"] == "remove":
            item = next(r for r in self.zotero if r["id"] == zotero["id"])
            self.zotero.remove(item)
        else:
            raise AssertionError(row)
        return {"document": row["document"], "item": item["parent"], "attachment": item["id"]}

    def preview(self):
        return documents.preview(self.server, self.scope, {"revisions": self.revisions}, lambda: None)

    def sync(self, operation, review_id, **fields):
        return documents.sync(self.server, self.scope, operation,
                              {"revisions": self.revisions, "reviewId": review_id, **fields}, lambda: None)

    def test_two_tabs_cannot_apply_different_selections_and_restart_recovers_the_confirmed_one(self):
        older = self.preview()["reviewId"]
        newer = self.preview()["reviewId"]
        first = [{"row": 0, "source": "ragflow"}]
        second = [{"row": 1, "source": "ragflow"}]
        with self.assertRaises(FormError):
            self.sync("apply", older, selections=first)
        self.sync("apply", newer, selections=second)
        with self.assertRaises(FormError):
            self.sync("apply", newer, selections=first)
        self.writer.assert_not_called()

        self.server.document_credentials = documents.DocumentCredentials()
        self.assertEqual(self.preview()["progress"]["reviewId"], newer)
        paused = self.sync("continue", newer, position=0)["progress"]
        self.assertEqual(paused["state"], "paused")
        self.writer.assert_not_called()
        for kind, options in (("ragflow", {"server": "https://rag.example", "target": "scores"}),
                              ("zotero", {"libraryType": "groups", "libraryId": "42", "target": ""})):
            documents.action(self.server, self.scope, kind, "save",
                {"revision": self.revisions[kind], "key": "fixture-" + kind, **options}, lambda: None)
        self.revisions = {kind: row["revision"] for kind, row in documents.summary(self.server, self.scope).items()}
        self.assertEqual(self.preview()["progress"]["total"], 1)
        self.assertEqual(self.sync("continue", newer, position=0)["progress"]["state"], "complete")
        self.assertEqual([r["id"] for r in self.zotero], ["a-two"])

    def test_partial_apply_resumes_exact_row_and_keeps_confirmed_agreement(self):
        review = self.preview()
        rid = review["reviewId"]
        selections = [{"row": index, "source": "ragflow", "confirmed": False} for index in range(2)]
        start = self.sync("apply", rid, selections=selections)["progress"]
        self.assertEqual((start["done"], start["total"]), (0, 2))
        first = self.sync("continue", rid, position=0)["progress"]
        self.assertEqual(first["done"], 1)
        self.sync("continue", rid, position=0)
        self.assertEqual(self.writer.call_count, 1)
        self.failure = "interrupt"
        paused = self.sync("continue", rid, position=1)["progress"]
        self.assertEqual((paused["state"], paused["done"], paused["canDiscard"]), ("paused", 1, False))
        self.assertEqual(self.preview()["progress"]["reviewId"], rid)
        self.failure = ""
        complete = self.sync("continue", rid, position=1)["progress"]
        self.assertEqual((complete["state"], complete["done"], len(self.zotero)), ("complete", 2, 2))
        self.assertEqual(self.preview()["rows"], [])
        self.rag_writer.assert_not_called()

        self.rag.pop()
        removal = self.preview()
        self.assertEqual([r["kind"] for r in removal["rows"]], ["remove"])
        choice = {"row": 0, "source": "ragflow", "confirmed": False}
        before = self.writer.call_count
        with self.assertRaises(FormError):
            self.sync("apply", removal["reviewId"], selections=[choice])
        self.assertEqual(self.writer.call_count, before)
        self.sync("apply", removal["reviewId"], selections=[{**choice, "confirmed": True}])
        self.sync("continue", removal["reviewId"], position=0)
        self.assertEqual(len(self.zotero), 1)

    def test_changed_source_and_denied_write_can_be_reviewed_again(self):
        rid = self.preview()["reviewId"]
        selected = [{"row": 0, "source": "ragflow", "confirmed": False}]
        self.rag[0]["fields"]["title"] = "Updated before confirmation"
        with self.assertRaisesRegex(FormError, "changed"):
            self.sync("apply", rid, selections=selected)
        self.writer.assert_not_called()
        self.rag[0] = doc("one", "One")
        self.sync("apply", rid, selections=selected)
        self.rag[0]["fields"]["title"] = "Updated after preview"
        changed = self.sync("continue", rid, position=0)["progress"]
        self.assertEqual((changed["state"], changed["done"], changed["canDiscard"]), ("paused", 0, True))
        self.writer.assert_not_called()
        self.sync("discard", rid)
        self.rag[0] = doc("one", "One")
        rid = self.preview()["reviewId"]
        self.sync("apply", rid, selections=selected)
        self.failure = "deny"
        denied = self.sync("continue", rid, position=0)["progress"]
        self.assertEqual((denied["state"], denied["done"], denied["canDiscard"]), ("paused", 0, True))
        self.assertIn("denied", denied["error"])
        self.assertEqual(self.zotero, [])

    def test_reverse_sync_applies_fields_before_replacing_the_bound_original(self):
        source = self.rag.pop(0)
        self.rag.clear()
        item = attached(source)
        self.zotero.append(item)

        def copy_to_rag(address, key, target, row, rag, zotero, stream, receipt, checkpoint):
            self.assertEqual((key, target), ("fixture-ragflow", "scores"))
            if row["kind"] == "add":
                self.rag.append(deepcopy(source))
            dest = self.rag[0]
            if row["kind"] == "field":
                field = row["field"]
                dest["fields"][field] = zotero["fields"][field]
                dest["title"] = dest["fields"]["title"]
            else:
                self.assertEqual(stream.read(), self.files[zotero["sha256"]])
                if row["kind"] == "file":
                    dest.update(id="replacement", sha256=zotero["sha256"], md5=zotero["md5"])
            return {"document": dest["id"], "item": zotero["parent"], "attachment": zotero["id"]}

        self.rag_writer.side_effect = copy_to_rag
        review = self.preview()
        rid = review["reviewId"]
        self.sync("apply", rid, selections=[{"row": 0, "source": "zotero"}])
        self.assertEqual(self.sync("continue", rid, position=0)["progress"]["state"], "complete")
        new = doc("one", "changed bytes")
        self.files[new["sha256"]] = b"changed bytes"
        item.update(title="Revised title", md5=new["md5"], sha256=new["sha256"], version=2, parentVersion=2)
        item["fields"].update(title=item["title"], date="2000")
        review = self.preview()
        rid = review["reviewId"]
        self.assertCountEqual([row["field"] for row in review["rows"]], ["title", "date", "original"])
        choices = [{"row": index, "source": "zotero"} for index in reversed(range(len(review["rows"])))]
        with self.assertRaises(FormError):
            self.sync("apply", rid, selections=choices)
        for choice in choices:
            choice["confirmed"] = review["rows"][choice["row"]]["kind"] == "file"
        self.sync("apply", rid, selections=choices)
        for position in range(len(choices)):
            progress = self.sync("continue", rid, position=position)["progress"]
            self.assertEqual(progress["done"], position + 1, progress["error"])
        self.assertEqual(self.rag[0]["fields"], item["fields"])
        self.assertEqual(self.rag[0]["id"], "replacement")
        self.assertEqual(self.rag_writer.call_args.args[3]["kind"], "file")
        self.assertEqual(self.preview()["rows"], [])
        self.writer.assert_not_called()
