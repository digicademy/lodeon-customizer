"""Review proposals must neither invent a record identity nor discard an unconfirmed edit."""

from unittest import TestCase

from lodeon_customizer.document_comparison import compare_documents


def document(uid, title, digest, *, filename=None, refs=(), **fields):
    return {"id": uid, "title": title, "filename": filename or uid + ".pdf", "sha256": digest,
            "md5": "md5-" + digest, "refs": refs, "fields": {"title": title, **fields}}


def attachment(uid, title, digest, *, parent="book", in_scope=True, filename=None, **fields):
    return {"id": uid, "parent": parent, "itemType": "attachment", "title": title, "attachmentTitle": "",
            "inScope": in_scope, "stored": True, "filename": filename or uid + ".pdf", "sha256": digest,
            "md5": "md5-" + digest, "ref": f"https://www.zotero.org/groups/x/items/{uid}",
            "parentRef": f"https://www.zotero.org/groups/x/items/{parent}" if parent else "",
            "fields": {"title": title, **fields}}


def bound(record):
    return {"item": record["parent"] or record["id"], "attachment": record["id"],
            "fields": dict(record["fields"]), "sha256": record["sha256"]}


class DocumentComparisonTest(TestCase):
    def test_bidirectional_adds_conflict_and_read_only_library(self):
        docs = [document("d", "Atlas", "same"), document("new", "Field notes", "z")]
        items = [attachment("a", "Revised atlas", "same"), attachment("b", "Catalogue", "y")]
        rows = compare_documents(docs, items, zotero_writable=False)
        conflict, to_zotero, to_rag = rows
        self.assertEqual((conflict["kind"], conflict["field"], conflict["default"]), ("field", "title", ""))
        self.assertEqual([c["value"] for c in conflict["choices"]], ["Atlas", "Revised atlas"])
        self.assertIn("disabledReason", conflict["choices"][0])
        self.assertEqual((to_zotero["kind"], to_zotero["default"]), ("add", ""))
        self.assertIn("disabledReason", to_zotero["choices"][0])
        self.assertEqual((to_rag["kind"], to_rag["default"]), ("add", "zotero"))
        self.assertEqual(compare_documents([], []), [])

    def test_names_parent_links_and_duplicates_never_prove_a_file_identity(self):
        a = attachment("a", "Edition", "bytes")
        b = attachment("b", "Edition", "other")
        for doc, items in ((document("d", "Edition", "different"), [a]),
                           (document("d", "A", "different", refs=[a["parentRef"]]), [a, b]),
                           (document("d", "A", "different", refs=[a["ref"]]), [a]),
                           (document("d", "A", "bytes"), [a, {**b, "sha256": "bytes"}]),
                           (document("d", "A", "other", refs=[a["ref"]]), [a, b])):
            with self.subTest(links=doc["refs"], digest=doc["sha256"]):
                rows = compare_documents([doc], items)
                self.assertEqual([r["kind"] for r in rows], ["skip"])
                self.assertFalse(rows[0]["choices"])
        rows = compare_documents([document("d", "A", "bytes"), document("e", "B", "bytes")], [a])
        self.assertEqual([r["kind"] for r in rows], ["skip", "skip"])

    def test_three_way_fields_and_file_replacements_are_independent(self):
        a = attachment("a", "Original title", "old", date="1900", language="de")
        before = {"d": bound(a)}
        updated = attachment("a", "New title", "z-file", date="1901", language="de")
        doc = document("d", "Original title", "r-file", date="1902", language="en")
        by_field = {r["field"]: r for r in compare_documents([doc], [updated], before)}
        self.assertEqual({field: row["default"] for field, row in by_field.items()},
                         {"title": "zotero", "date": "", "language": "ragflow", "original": ""})
        self.assertEqual(len(by_field["original"]["choices"]), 2)
        self.assertEqual(compare_documents([document("d", "Original title", "old", date="1900", language="de")], [a], before), [])
        del doc["fields"]["language"]
        self.assertNotIn("language", [r["field"] for r in compare_documents([doc], [updated], before)])

    def test_metadata_only_and_collection_boundaries(self):
        source = attachment("p", "Book record", "", parent="")
        source.update(itemType="book", stored=False, filename="")
        self.assertEqual(compare_documents([], [source])[0]["kind"], "skip")
        rows = compare_documents([document("d", "Linked title", "bytes", refs=[source["ref"]])], [source])
        self.assertEqual([(r["item"], r["attachment"], r["field"]) for r in rows], [("p", "", "title")])
        outside = attachment("a", "External", "", in_scope=False)
        outside["md5"] = "md5-match"
        rows = compare_documents([document("d", "New", "match")], [outside])
        self.assertEqual([r["kind"] for r in rows], ["skip"])
        self.assertIn("outside", rows[0]["detail"])
        self.assertFalse(compare_documents([], [outside]))

    def test_only_a_proven_unchanged_counterpart_can_be_removed(self):
        a = attachment("a", "Book", "same")
        prior = {"d": bound(a)}
        doc = document("d", "Book", "same")
        deleted = [{"id": "a", "deleted": True}]
        removal = compare_documents([doc], deleted, prior)[0]
        self.assertEqual((removal["kind"], removal["attachment"], removal["default"]), ("remove", "a", ""))
        for live, other in ((doc, []), ({**doc, "fields": {**doc["fields"], "DOI": "new"}}, deleted),
                            ({**doc, "sha256": "changed"}, deleted)):
            self.assertEqual(compare_documents([live], other, prior)[0]["kind"], "skip")
        self.assertEqual(compare_documents([], [a], prior)[0]["kind"], "remove")
        for survivor in ({**a, "parent": "new-parent"}, {**a, "inScope": False}):
            self.assertEqual(compare_documents([], [survivor], prior)[0]["kind"], "skip")
        different = document("replacement", "Book", "other")
        self.assertTrue(all(r["kind"] == "skip" for r in compare_documents([different], [a], prior)))

    def test_reupload_needs_a_unique_original_and_the_previously_bound_attachment(self):
        record = attachment("a", "Revised title", "same")
        prior = {"old": bound(record)}
        new = document("new", "Book", "same")
        for case, documents, records, history in (
                ("two live matches", [new, {**new, "id": "copy"}], [record], prior),
                ("old ID still present", [new, {**new, "id": "old"}], [record], prior),
                ("two prior owners", [new], [record], {**prior, "missing": bound(record)}),
                ("different parent", [new], [{**record, "parent": "moved"}], prior),
                ("outside collection", [new], [{**record, "inScope": False}], prior),
                ("different from historical original", [new], [record],
                 {"old": {**bound(record), "sha256": "old-bytes"}})):
            with self.subTest(case=case):
                rows = compare_documents(documents, records, history)
                self.assertTrue(rows)
                self.assertFalse(any(row["choices"] for row in rows), rows)

    def test_attachment_with_trashed_parent_is_reserved_and_never_actionable(self):
        active = attachment("a", "Catalogue", "original")
        trashed = {**active, "parentTrashed": True, "stored": False, "sha256": ""}
        prior = {"d": bound(active)}
        linked = document("d", "Changed title", "", refs=[active["ref"]])
        for case, docs, records, history in (
                ("attachment only", [], [trashed], {}),
                ("known document", [linked], [trashed], prior),
                ("missing document", [], [trashed], prior),
                ("link to parent", [{**linked, "refs": [active["parentRef"]]}], [trashed], {}),
                ("renamed original", [document("new", "New filename", "original")], [trashed], {}),
                ("ambiguous", [linked], [trashed, attachment("b", "Other", "x")],
                 {"d": bound(attachment("b", "Other", "x"))})):
            with self.subTest(case=case):
                rows = compare_documents(docs, records, history)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["kind"], "skip")
                self.assertIn("trash", rows[0]["detail"])
                self.assertFalse(rows[0]["choices"])
                self.assertFalse(rows[0].get("verify"))

        unaffected = attachment("c", "Unrelated book", "different", parent="other")
        rows = compare_documents([linked], [trashed, unaffected])
        self.assertEqual([(r["attachment"], r["kind"]) for r in rows], [("a", "skip"), ("c", "add")])

        # A filename match alone still leaves an unverified RAGFlow original in the library.
        unverified = {**linked, "filename": trashed["filename"], "refs": []}
        rows = compare_documents([unverified], [trashed, unaffected])
        self.assertEqual([r["kind"] for r in rows], ["skip", "skip"])
        self.assertFalse(any(r["choices"] for r in rows))

    def test_equal_reupload_without_metadata_changes_offers_only_to_remember_the_match(self):
        record = attachment("a", "Catalogue", "same")
        rows = compare_documents([document("new", "Catalogue", "same")], [record], {"old": bound(record)})
        self.assertEqual([(row["document"], row["kind"], row["default"]) for row in rows],
                         [("new", "pair", "both")])

    def test_sibling_changes_to_the_same_parent_need_a_single_choice(self):
        a = attachment("a", "Book", "first")
        b = attachment("b", "Book", "second")
        rows = compare_documents([document("d", "First title", "first"), document("e", "Second title", "second")],
                                 [a, b], {"d": bound(a), "e": bound(b)})
        self.assertEqual([r["sharedField"] for r in rows], ["book/title", "book/title"])
        self.assertTrue(all(r["default"] == "" for r in rows))

    def test_verified_folder_namesakes_are_kept_separate(self):
        a = attachment("a", "File", "existing", filename="intro.md")
        rows = compare_documents([document("d", "File", "existing", filename="A/intro.md"),
                                  document("e", "File", "new", filename="B/intro.md")], [a], {"d": bound(a)})
        self.assertEqual([r["kind"] for r in rows], ["add"])
        self.assertIn("B/intro.md", rows[0]["detail"])
