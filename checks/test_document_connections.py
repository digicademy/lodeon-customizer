"""Exercise the desktop's per-graph source selections without contacting either provider."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from lodeon_customizer import document_connections as documents, local_credentials
from lodeon_customizer.configuration import initialize
from lodeon_customizer.model_form import FormError


class DocumentConnectionsTest(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        initialize(self.root)
        self.server = SimpleNamespace(data=self.root, settings_lock=RLock(),
                                      document_credentials=documents.DocumentCredentials())
        self.scope = ("package", "", "graph")
        self.rag = {"server": "https://documents.example", "key": "rag-test-secret", "target": "scores"}
        self.zotero = {"libraryType": "groups", "libraryId": "123", "public": True, "target": ""}
        self.records = {"ragflow": [], "zotero": [{"title": "Fixture record, never stored"}]}
        self.denied = set()
        self.reader = self.enterContext(patch.object(documents, "_read", side_effect=self.read))
        self.native = {}
        backend = Mock()
        backend.get_password.side_effect = lambda *ref: self.native.get(ref)
        backend.set_password.side_effect = lambda service, ref, token: self.native.update({(service, ref): token})
        backend.delete_password.side_effect = lambda *ref: self.native.pop(ref)
        self.keyring = self.enterContext(patch.object(local_credentials, "_native_keyring", return_value=backend))

    def read(self, kind, address, key, *, target=None):
        if kind in self.denied:
            raise FormError("Access denied")
        if target is None:
            return [{"id": "scores", "label": "Scores"}] if kind == "ragflow" else []
        return self.records[kind]

    def run_action(self, kind, operation, *, recheck=lambda: None, **fields):
        current = documents.summary(self.server, self.scope)[kind] or {}
        fields.setdefault("revision", current.get("revision", ""))
        return documents.action(self.server, self.scope, kind, operation, fields, recheck)

    def test_preview_reads_only_the_current_pair_and_never_records_agreement(self):
        self.run_action("ragflow", "save", **self.rag)
        self.run_action("zotero", "save", **self.zotero)
        selections = documents.summary(self.server, self.scope)
        fields = {"revisions": {kind: row["revision"] for kind, row in selections.items()}}
        def private_files():
            return {p: p.read_bytes() for p in (self.root / ".data").rglob("*") if p.is_file()}

        before = private_files()
        with patch.object(documents, "read_review_source", return_value=[]) as provider:
            result = documents.preview(self.server, self.scope, fields, lambda: None)
            self.assertEqual(result["rows"], [])
            self.assertEqual(result["targets"], {kind: row["label"] for kind, row in selections.items()})
            self.assertEqual([call.args[:3] for call in provider.call_args_list],
                             [("ragflow", self.rag["server"], self.rag["key"]), ("zotero", "groups/123", "")])
            self.assertEqual(private_files(), before)

            def replace_during_read(kind, *_args, **_kwargs):
                if kind == "ragflow":
                    self.run_action("zotero", "save", **self.zotero)
                return []

            provider.reset_mock(side_effect=True)
            provider.side_effect = replace_during_read
            with self.assertRaisesRegex(FormError, "source changed"):
                documents.preview(self.server, self.scope, fields, lambda: None)
            provider.assert_called_once()
            provider.reset_mock()
            with self.assertRaisesRegex(FormError, "source changed"):
                documents.preview(self.server, self.scope, fields, lambda: None)
            provider.assert_not_called()

    def test_confirmed_pairs_belong_to_one_graph_and_two_targets(self):
        self.run_action("ragflow", "save", **self.rag)
        self.run_action("zotero", "save", **self.zotero)
        selections = documents.summary(self.server, self.scope)
        target = [*self.scope, self.rag["server"], "scores", "groups/123", ""]
        history = self.root / ".data" / "document-sync"
        history.mkdir()
        state = {"doc1": {"item": "book", "attachment": "file1", "fields": {"title": "Original"}, "sha256": "a" * 64}}
        path = history / (sha256(json.dumps(target).encode()).hexdigest() + ".yml")
        path.write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(documents._confirmed(self.root, self.scope, selections), state)
        other = {**selections, "zotero": {**selections["zotero"], "target": "other-collection"}}
        self.assertEqual(documents._confirmed(self.root, self.scope, other), {})
        self.assertEqual(documents._confirmed(self.root, ("package", "", "another-graph"), selections), {})

    def test_public_library_and_empty_dataset_are_independent(self):
        self.assertEqual(self.run_action("zotero", "test", **self.zotero)["choices"], [{"id": "", "label": "All items"}])
        self.run_action("zotero", "save", **self.zotero)
        self.assertIsNone(documents.summary(self.server, self.scope)["ragflow"])
        self.assertEqual(self.run_action("zotero", "browse")["records"], self.records["zotero"])
        self.reader.assert_called_with("zotero", "groups/123", "", target="")
        self.run_action("ragflow", "save", **self.rag)
        summary = documents.summary(self.server, self.scope)
        self.assertTrue(summary["ragflow"]["ready"])
        self.assertEqual(summary["ragflow"]["count"], 0)
        self.denied.add("ragflow")
        with self.assertRaises(FormError):
            self.run_action("ragflow", "browse")
        summary = documents.summary(self.server, self.scope)
        self.assertFalse(summary["ragflow"]["ready"])
        self.assertTrue(summary["zotero"]["ready"])
        self.run_action("ragflow", "disconnect")
        self.assertEqual(self.run_action("zotero", "browse")["records"], self.records["zotero"])

    def test_restart_retains_only_selected_credentials_and_private_source_choices(self):
        public_config = (self.root / "config.yml").read_bytes()
        self.run_action("ragflow", "save", **self.rag)
        self.assertIsNone(documents.summary(self.server, self.scope)["zotero"])
        self.run_action("zotero", "save", **{**self.zotero, "public": False, "key": "zotero-test-secret", "remember": True})
        instance_scope = ("instance", "https://workbench.example/", "graph")
        self.assertEqual(documents.summary(self.server, instance_scope), {"ragflow": None, "zotero": None})
        self.assertEqual(list(self.native.values()), ["zotero-test-secret"])
        self.assertEqual((self.root / "config.yml").read_bytes(), public_config)
        for path in self.root.rglob("*"):
            if path.is_file():
                contents = path.read_bytes()
                for private in (b"rag-test-secret", b"zotero-test-secret", b"Fixture record, never stored"):
                    self.assertNotIn(private, contents)
                if ".data" not in path.relative_to(self.root).parts:
                    self.assertNotIn(b"documents.example", contents)

        self.server.document_credentials = documents.DocumentCredentials()
        summary = documents.summary(self.server, self.scope)
        self.assertFalse(summary["ragflow"]["ready"])
        self.assertFalse(summary["zotero"]["ready"])
        self.assertEqual(summary["ragflow"]["target"], "scores")
        self.keyring.reset_mock()
        self.keyring.side_effect = RuntimeError("Credential store locked")
        with self.assertRaisesRegex(FormError, "API key"):
            self.run_action("ragflow", "browse")
        self.run_action("ragflow", "disconnect")
        self.keyring.assert_not_called()
        self.keyring.side_effect = None
        self.assertEqual(self.run_action("zotero", "browse")["records"], self.records["zotero"])
        self.reader.assert_called_with("zotero", "groups/123", "zotero-test-secret", target="")
        self.run_action("zotero", "disconnect")
        self.assertFalse(self.native)

    def test_changing_the_provider_address_does_not_send_the_saved_key(self):
        self.run_action("ragflow", "save", **self.rag)
        self.reader.reset_mock()
        with self.assertRaisesRegex(FormError, "API key"):
            self.run_action("ragflow", "test", server="https://another.example")
        self.reader.assert_not_called()
        self.run_action("ragflow", "browse")
        self.reader.assert_called_once_with("ragflow", self.rag["server"], self.rag["key"], target="scores")

    def test_a_withdrawn_target_or_graph_cannot_be_saved(self):
        choices = self.run_action("ragflow", "test", **self.rag)["choices"]
        self.assertEqual(choices[0]["id"], self.rag["target"])
        self.reader.side_effect = lambda *args: []
        with self.assertRaisesRegex(FormError, "Select an available"):
            self.run_action("ragflow", "save", **self.rag)

        allowed = True
        def recheck():
            if not allowed:
                raise FormError("Graph withdrawn")

        def revoke_on_read(*args, target=None):
            nonlocal allowed
            if target is not None:
                allowed = False
            return self.read(*args, target=target)

        self.reader.side_effect = revoke_on_read
        with self.assertRaisesRegex(FormError, "Graph withdrawn"):
            self.run_action("ragflow", "save", recheck=recheck, remember=True, **self.rag)
        self.assertIsNone(documents.summary(self.server, self.scope)["ragflow"])
        self.assertFalse(self.native)

    def test_disconnect_during_a_read_prevents_the_late_result_from_restoring_the_connection(self):
        self.run_action("ragflow", "save", **self.rag)

        def finish_after_disconnect(*args, target=None):
            if target is not None:
                self.run_action("ragflow", "disconnect")
            return self.read(*args, target=target)

        self.reader.side_effect = finish_after_disconnect
        with self.assertRaisesRegex(FormError, "connection changed"):
            self.run_action("ragflow", "save", remember=True, **self.rag)
        self.assertIsNone(documents.summary(self.server, self.scope)["ragflow"])
        self.assertFalse(self.native)
