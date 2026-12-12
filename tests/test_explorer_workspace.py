"""Verify graph-scoped package saves and Core traversal against a small local RDF endpoint."""

from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from urllib.parse import parse_qs, urlsplit

from rdflib import Graph
from resolver.configuration_schema import _graph_explorer_profile
import yaml

from lodeon_customizer.configuration import ConfigError
from lodeon_customizer.explorer_page import edit, save_settings, snapshot
from lodeon_customizer.folders import load_folder
from lodeon_customizer.model_form import FormError


class QueryService(BaseHTTPRequestHandler):
    def reply(self, body):
        query, = parse_qs(body)["query"]
        self.server.calls.append(self.command)
        result = self.server.rdf.query(query).serialize(format="json")
        self.send_response(200)
        self.send_header("Content-Type", "application/sparql-results+json")
        self.send_header("Content-Length", str(len(result)))
        self.end_headers()
        self.wfile.write(result)

    def do_GET(self):
        self.reply(urlsplit(self.path).query)

    def do_POST(self):
        self.reply(self.rfile.read(int(self.headers["Content-Length"])).decode())

    def log_message(self, *_):
        pass


class ExplorerWorkspaceTest(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.config = self.root / "config.yml"
        self.graph = {"label": "Archive", "sparql": {"endpoint": "https://example.org/query", "method": "POST"}}
        self.partial = {"defaultDepth": 3, "colorSchemes": {"archive": {"edgeColors": {"incoming": "navy"}}}}
        self.doc = {"knowledgeGraph": {"profiles": {"one": self.graph, "two": {"label": "Second"}}},
                    "nodes": {"graphExplorer": {"profiles": {"one": self.partial, "two": {"maxNodes": 12}}}}}
        self.config.write_text(yaml.safe_dump(self.doc))
        load_folder(self.root)

    def test_partial_completion_preserves_sibling_and_requires_explicit_save(self):
        original = self.config.read_bytes()
        state = snapshot(self.root, "one")
        self.assertFalse(state["complete"])
        suggested = state["completeSettings"]
        self.assertEqual(len(suggested), 16)
        self.assertEqual(suggested["maxDepth"], 3)
        self.assertEqual(suggested["defaultColorScheme"], "archive")
        self.assertEqual(suggested["colorSchemes"]["archive"]["edgeColors"]["incoming"], "navy")
        self.assertNotIn("outgoing", suggested["colorSchemes"]["archive"]["edgeColors"])
        self.assertEqual(self.config.read_bytes(), original)
        with self.assertRaises(FormError):
            edit(None, self.root, "one", state, {"action": "expand", "iris": ["urn:a"]})
        state = save_settings(self.root, "one", state["revision"], suggested)
        self.assertTrue(state["complete"])
        _graph_explorer_profile(state["settings"], "test")
        saved = self.config.read_bytes()
        bad = deepcopy(suggested)
        bad["nodePopup"]["properties"] = [{"label": "Missing predicate"}]
        with self.assertRaises(FormError):
            save_settings(self.root, "one", state["revision"], bad)
        self.assertEqual(self.config.read_bytes(), saved)
        self.config.write_bytes(saved + b"\n")
        with self.assertRaises(ConfigError):
            save_settings(self.root, "one", state["revision"], None)
        save_settings(self.root, "one", snapshot(self.root, "one")["revision"], None)
        result = yaml.safe_load(self.config.read_bytes())
        self.assertEqual(result["knowledgeGraph"], self.doc["knowledgeGraph"])
        self.assertEqual(result["nodes"]["graphExplorer"]["profiles"], {"two": {"maxNodes": 12}})

    def test_saved_settings_drive_expansions_and_only_select_reaches_endpoint(self):
        service = ThreadingHTTPServer(("127.0.0.1", 0), QueryService)
        self.addCleanup(service.server_close)
        self.addCleanup(service.shutdown)
        service.calls = []
        service.rdf = Graph().parse(format="turtle", data="""
            @prefix ex: <https://example.org/> .
            @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
            ex:a ex:next ex:b ; rdfs:label "First" ; ex:title "Alternate title" ; ex:note "Reopened" .
            ex:b ex:next ex:c .
        """)
        Thread(target=service.serve_forever, daemon=True).start()
        for method in ("GET", "POST"):
            with self.subTest(method=method):
                self.graph["sparql"] = {"endpoint": f"http://127.0.0.1:{service.server_port}/query", "method": method}
                self.config.write_text(yaml.safe_dump(self.doc))
                state = snapshot(self.root, "one")
                settings = state["completeSettings"]
                settings.update(defaultDirection="outgoing", defaultDepth=1)
                settings["nodePopup"]["properties"] = [{"id": "note", "label": "Note", "predicate": "https://example.org/note",
                                                         "link": False, "maxValues": 1}]
                state = save_settings(self.root, "one", state["revision"], settings)
                service.calls.clear()

                def request(action, **fields):
                    return edit(None, self.root, "one", state, {"action": action, **fields})()

                with self.assertRaises(FormError):
                    request("query", query="ASK {}")
                with self.assertRaises(FormError):
                    request("query", query="CLEAR ALL")
                self.assertEqual(service.calls, [])
                result = request("query", query="SELECT ?resource WHERE { VALUES ?resource { <https://example.org/a> } }")
                start = result["results"]["bindings"][0]["resource"]["value"]
                initial = request("expand", iris=[start])
                self.assertEqual(initial["request"]["direction"], "outgoing")
                node = next(n for n in initial["nodes"] if n["iri"] == start)
                self.assertEqual(node["label"], "First")
                self.assertIn("Reopened", json.dumps(node["properties"]))
                self.assertTrue(any(e["target"] == "https://example.org/b" for e in initial["edges"]))
                next_graph = request("expand", iris=["https://example.org/b"])
                self.assertTrue(any(e["target"] == "https://example.org/c" for e in next_graph["edges"]))
                settings["labelProperties"] = ["https://example.org/title"]
                state = save_settings(self.root, "one", state["revision"], settings)
                after = request("expand", iris=[start])
                self.assertEqual(next(n["label"] for n in after["nodes"] if n["iri"] == start), "Alternate title")
                self.assertEqual(set(service.calls), {method})

    def test_incomplete_connection_and_invalid_settings_do_not_start_a_query(self):
        state = snapshot(self.root, "one")
        settings = state["completeSettings"]
        save_settings(self.root, "one", state["revision"], settings)
        document = yaml.safe_load(self.config.read_text())
        del document["knowledgeGraph"]["profiles"]["one"]["sparql"]["method"]
        self.config.write_text(yaml.safe_dump(document))
        question = {"action": "query", "query": "SELECT ?resource WHERE { ?resource ?p ?o }"}
        with self.assertRaisesRegex(FormError, "endpoint and request method"):
            edit(None, self.root, "one", snapshot(self.root, "one"), question)
        document["knowledgeGraph"]["profiles"]["one"]["sparql"]["method"] = "POST"
        document["nodes"]["graphExplorer"]["profiles"]["one"]["maxNodes"] = 0
        self.config.write_text(yaml.safe_dump(document))
        with self.assertRaisesRegex(FormError, "maxNodes"):
            edit(None, self.root, "one", snapshot(self.root, "one"), question)
