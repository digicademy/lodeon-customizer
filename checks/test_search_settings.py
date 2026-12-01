"""Search settings must resolve in Core, and preview the selected provider without changing the package."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from rdflib.plugins.sparql.parser import parseQuery
import yaml

from lodeon_customizer.configuration import ConfigError
from lodeon_customizer.folders import load_folder
from lodeon_customizer.model_form import FormError
from lodeon_customizer.search_page import edit, save_search, snapshot


class SearchSettingsTest(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.path = self.root / "config.yml"
        self.connection = {"endpoint": "https://example.org/query", "method": "POST"}
        doc = {"knowledgeGraph": {"profiles": {"one": {"label": "Archive", "sparql": self.connection},
                                               "two": {"description": "Provided by a second package"}}}}
        self.path.write_text(yaml.safe_dump(doc))
        load_folder(self.root)
        self.settings = {
            "enabled": True, "provider": "qlever", "enabledTools": ["search_entities", "search_literals"],
            "defaultLimit": 10, "minScore": 0.1, "language": "de",
            "queryGuidance": {"defaultNextStep": "Follow a record", "literalNextStep": "Cite the passage",
                              "allowInlineFullTextInSparql": False},
            "entityReidentification": {"enabled": True, "patterns": {
                "record": {"type": "iri-anchor", "label": "Record", "anchorVariable": "?id",
                           "nodeVariable": "record", "sparqlPattern": "?record <https://example.org/id> ?id ."}}},
        }

    def test_scoped_save_with_partial_graph_core_validation_and_stale_edits(self):
        sibling = snapshot(self.root, "one")
        state = snapshot(self.root, "two")
        original = self.path.read_bytes()
        self.assertIsNone(state["fullText"])
        save_search(self.root, "two", state, None)
        self.assertEqual(self.path.read_bytes(), original)
        state = save_search(self.root, "two", state, self.settings)
        self.assertEqual(state["fullText"], self.settings)
        graph = yaml.safe_load(self.path.read_bytes())["knowledgeGraph"]["profiles"]["two"]
        self.assertEqual(graph, {"description": "Provided by a second package", "search": {"fullText": self.settings}})
        saved_bytes = self.path.read_bytes()
        for change in ({"provider": "virtuoso"}, {"enabledTools": []}, {"unknown": 1}):
            with self.subTest(change=change), self.assertRaises(FormError):
                save_search(self.root, "two", state, {**self.settings, **change})
        self.assertEqual(self.path.read_bytes(), saved_bytes)
        with self.assertRaises(ConfigError):
            save_search(self.root, "one", sibling, {"enabled": False})
        self.assertEqual(save_search(self.root, "two", state, {"enabled": False})["fullText"], {"enabled": False})

    def test_probes_use_native_read_only_query_and_configured_connection(self):
        state = snapshot(self.root, "one")
        original = self.path.read_bytes()
        rows = [{"label": {"type": "literal", "value": "A"}}] * 6
        with patch("lodeon_customizer.profile_discovery.read_result", return_value={"variables": ["label"], "rows": rows}) as transport:
            for provider in ("qlever", "virtuoso"):
                for tool in ("search_entities", "search_literals"):
                    with self.subTest(provider=provider, tool=tool):
                        transport.return_value = {"variables": ["label"], "rows": deepcopy(rows)}
                        callback = edit(None, self.root, "one", state, {"action": "test", "provider": provider,
                                        "tool": tool, "term": 'Test "A"', "endpoint": "https://unused.invalid"})
                        self.assertEqual(len(callback()["rows"]), 5)
                        connection, query = transport.call_args.args
                        self.assertEqual(connection, self.connection)
                        self.assertEqual(parseQuery(query)[1].name, "SelectQuery")
                        self.assertIn("bif:contains" if provider == "virtuoso" else "ql:contains-word", query)
                        self.assertTrue(query.endswith("LIMIT 5"))
                        self.assertEqual("?literal" in query, tool == "search_literals")
            for provider, term in (("other", "example"), ("qlever", " ")):
                with self.assertRaises(FormError):
                    edit(None, self.root, "one", state, {"action": "test", "provider": provider, "tool": "search_entities", "term": term})
        self.assertEqual(self.path.read_bytes(), original)
