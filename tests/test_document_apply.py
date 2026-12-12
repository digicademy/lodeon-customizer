"""Drive the desktop's review and resumable apply commands using two isolated catalogues."""

from copy import deepcopy
from hashlib import md5, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import yaml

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
        self.reads = []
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

    def read_source(self, kind, address, key, *, target, known_ids=(), only_ids=None, sink=None, originals=False, markers=False):
        self.assertEqual(key, "fixture-" + kind)
        self.reads.append((kind, only_ids, originals, sink is not None))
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
        # Confirmation reuses the exact preview. The selected entry is checked at its write boundary.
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
                for field in row["fields"]:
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
        progress = self.sync("continue", rid, position=0)["progress"]
        self.assertEqual((progress["done"], progress["total"]), (1, 1), progress["error"])
        self.assertEqual(self.rag[0]["fields"], item["fields"])
        self.assertEqual(self.rag[0]["id"], "replacement")
        self.assertEqual(self.rag_writer.call_args.args[3]["kind"], "file")
        self.assertEqual(self.preview()["rows"], [])
        self.writer.assert_not_called()

    def test_multiple_changes_form_one_diff_and_read_no_original(self):
        rag = self.rag[0]
        self.rag = [rag]
        item = attached(rag)
        self.zotero = [item]
        rag["fields"].update(date="1901", url="", language="")
        item["fields"].update(title="New title", date="1899", url="https://example.org", language="de")
        rag["refs"] = [item["ref"]]
        review = documents.DocumentReview(self.server, self.scope, {"revisions": self.revisions}, lambda: None)
        review.path.parent.mkdir(parents=True, exist_ok=True)
        review.path.write_text(yaml.safe_dump({rag["id"]: {"item": item["parent"], "attachment": item["id"],
            "sha256": rag["sha256"], "fields": {"title": "One", "date": "1899", "url": "", "language": ""}}}))
        plan = self.preview()
        decisions = [{"row": index, "source": r["default"]} for index, r in enumerate(plan["rows"]) if r["kind"] == "field"]
        self.assertEqual(len(decisions), 4)

        def copy_fields(address, key, target, row, r, z, stream, receipt, checkpoint):
            self.assertIsNone(stream)
            destination, source = (item, r) if key == "fixture-zotero" else (rag, z)
            destination["fields"].update({f: source["fields"][f] for f in row["fields"]})
            return {k: row[k] for k in ("document", "item", "attachment")}

        self.writer.side_effect = self.rag_writer.side_effect = copy_fields
        self.assertFalse(any(binary or stream for _, _, binary, stream in self.reads))
        self.reads.clear()
        rid = plan["reviewId"]
        start = self.sync("apply", rid, selections=decisions)["progress"]
        self.assertEqual(start["total"], 1)
        self.assertEqual(self.reads, [])
        complete = self.sync("continue", rid, position=0)["progress"]
        self.assertEqual(complete["state"], "complete", complete["error"])
        self.assertTrue(all(ids and not binary and not stream for _, ids, binary, stream in self.reads))
        self.assertEqual(self.writer.call_count, 1)
        self.assertEqual(self.writer.call_args.args[3]["fields"], ["date"])
        self.assertEqual(self.rag_writer.call_count, 1)
        self.assertCountEqual(self.rag_writer.call_args.args[3]["fields"], ["title", "url", "language"])
        self.assertEqual(rag["fields"], item["fields"])
        self.assertFalse(any(r["kind"] == "field" for r in self.preview()["rows"]))

    def test_sibling_documents_update_their_shared_zotero_parent_once(self):
        one, two = self.rag
        first, second = attached(one), attached(two, parent="p-one")
        self.zotero = [first, second]
        one["refs"], two["refs"] = [first["ref"]], [second["ref"]]
        for row in self.rag + self.zotero:
            row["fields"] = {"title": "Original", "date": "1999"}
        one["fields"]["title"] = "Updated"
        two["fields"]["date"] = "2000"
        review = documents.DocumentReview(self.server, self.scope, {"revisions": self.revisions}, lambda: None)
        review.path.parent.mkdir(parents=True, exist_ok=True)
        prior = {rag["id"]: {"item": "p-one", "attachment": item["id"], "sha256": rag["sha256"],
                             "fields": {"title": "Original", "date": "1999"}}
                 for rag, item in zip(self.rag, self.zotero)}
        review.path.write_text(yaml.safe_dump(prior))
        plan = self.preview()
        decisions = [{"row": index, "source": "ragflow"} for index, row in enumerate(plan["rows"]) if row["kind"] == "field"]
        self.assertEqual(len(decisions), 2)

        def copy_parent(address, key, target, row, rag, zotero, stream, receipt, checkpoint):
            for item in self.zotero:
                item["fields"].update({field: rag["fields"][field] for field in row["fields"]})
                item["parentVersion"] += 1
            return {k: row[k] for k in ("document", "item", "attachment")}

        self.writer.side_effect = copy_parent
        rid = plan["reviewId"]
        self.assertEqual(self.sync("apply", rid, selections=decisions)["progress"]["total"], 2)
        for pos in (0, 1):
            progress = self.sync("continue", rid, position=pos)["progress"]
            self.assertEqual(progress["done"], pos + 1, progress["error"])
        self.assertEqual(self.writer.call_count, 1)
        self.assertCountEqual(self.writer.call_args.args[3]["fields"], ["title", "date"])

    def test_previous_pending_write_is_verified_before_remaining_fields_are_reviewed(self):
        rag = self.rag[0]
        before = deepcopy(rag)
        zotero = attached(rag)
        # Simulate the old process losing the acknowledgement after RAGFlow wrote the title.
        rag["fields"]["title"] = zotero["fields"]["title"] = "Changed"
        self.zotero = [zotero]
        ids = {"document": rag["id"], "item": zotero["parent"], "attachment": zotero["id"]}
        operation = {"row": {**ids, "kind": "field", "field": "title", "title": "Title"},
                     "label": "Use Zotero title", "ragflow": before, "zotero": zotero,
                     "source": "zotero", "receipt": {"metadata": "before"}}
        review = documents.DocumentReview(self.server, self.scope, {"revisions": self.revisions}, lambda: None)
        review.path.parent.mkdir(parents=True, exist_ok=True)
        document_sync._save(document_sync._journal(review.path), {"reviewId": "old-review", "done": 0,
                            "operations": [operation, {**operation, "receipt": {}}]})
        progress = self.preview()["progress"]
        self.assertTrue(progress["oldReview"] and progress["canResume"])
        self.assertFalse(progress["canDiscard"])
        progress = self.sync("continue", "old-review", position=0)["progress"]
        self.assertEqual(progress["done"], 1, progress["error"])
        self.assertTrue(progress["canDiscard"] and progress["oldReview"])
        self.assertFalse(progress["canResume"])
        self.rag_writer.assert_not_called()
        self.sync("discard", "old-review")
        self.assertEqual(review.confirmed()[rag["id"]]["fields"]["title"], "Changed")

    def test_interrupted_replacement_never_overwrites_a_third_file(self):
        rag = self.rag[0]
        rag["ragMarker"] = "a" * 32
        item = attached(rag)
        self.zotero = [item]
        ids = {"document": rag["id"], "item": item["parent"], "attachment": item["id"]}
        review = documents.DocumentReview(self.server, self.scope, {"revisions": self.revisions}, lambda: None)
        for source, target, key, receipt in (
            ("ragflow", item, "md5", {"uploading": True}),
            ("zotero", rag, "ragMarker", {"staged": "replacement"}),
        ):
            with self.subTest(source=source):
                entry = {"row": ids, "file": {"kind": "file", "source": source}, "ragflow": deepcopy(rag),
                         "zotero": deepcopy(item), "receipt": {"file": receipt},
                         "proof": {"md5": rag["md5"], "sha256": rag["sha256"]}}
                reviewed = target[key]
                target[key] = "b" * 32
                with self.assertRaisesRegex(FormError, "destination file changed"):
                    document_sync._transfer(review, entry, lambda: None)
                self.writer.assert_not_called()
                self.rag_writer.assert_not_called()
                target[key] = reviewed

    def test_new_hash_only_match_rechecks_each_original_before_writing_metadata(self):
        rag = self.rag[0]
        self.rag = [rag]
        rag["ragMarker"] = "9" * 32
        item = attached(rag)
        item["fields"]["title"] = "Revised title"
        self.zotero = [item]
        for remote, field in ((rag, "ragMarker"), (item, "md5")):
            with self.subTest(field=field):
                plan = self.preview()
                index, = [i for i, row in enumerate(plan["rows"]) if row.get("field") == "title"]
                rid = plan["reviewId"]
                self.sync("apply", rid, selections=[{"row": index, "source": "zotero"}])
                previous = remote[field]
                remote[field] = "f" * 32
                progress = self.sync("continue", rid, position=0)["progress"]
                self.assertEqual((progress["state"], progress["done"]), ("paused", 0), progress)
                self.assertIn("originals used to match", progress["error"])
                self.writer.assert_not_called()
                self.rag_writer.assert_not_called()
                review = documents.DocumentReview(self.server, self.scope, {"revisions": self.revisions}, lambda: None)
                self.assertEqual(review.confirmed(), {})
                self.sync("discard", rid)
                remote[field] = previous

    def test_previous_pending_upload_resumes_for_an_existing_stored_file(self):
        uploaded = self.rag[0]
        item = attached(uploaded)
        self.zotero = [{**item, "snapshot": False}]
        ids = {"document": "", "item": item["parent"], "attachment": item["id"]}
        operation = {"row": {**ids, "kind": "add"}, "source": "zotero", "label": "Add attachment",
                     "ragflow": None, "zotero": item, "receipt": {"staged": uploaded["id"]}}
        review = documents.DocumentReview(self.server, self.scope, {"revisions": self.revisions}, lambda: None)
        review.path.parent.mkdir(parents=True, exist_ok=True)
        document_sync._save(document_sync._journal(review.path), {"reviewId": "old", "done": 0, "operations": [operation]})
        self.rag_writer.return_value = {**ids, "document": uploaded["id"]}
        progress = self.sync("continue", "old", position=0)["progress"]
        self.assertEqual(progress["state"], "complete", progress["error"])
        self.assertTrue(progress["oldReview"])
        self.assertEqual(self.rag_writer.call_args.args[7]["staged"], uploaded["id"])
        self.assertFalse(any(binary or stream for _, _, binary, stream in self.reads))
