"""One real endpoint and two tab grants exercise the saved graph operation boundary."""

from contextlib import ExitStack
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from urllib.error import URLError

import httpx
from rdflib import Graph, Literal, URIRef
from resolver.followup_actions import scenario_id
import yaml

from lodeon_customizer import cli
from lodeon_customizer.configuration import PRIVATE_SETTINGS, initialize
from lodeon_customizer.graph_execution import execute_tool, graph_action
from lodeon_customizer.graph_offers import SOURCES
from lodeon_customizer.graph_request import PREVIEW_MAX_BYTES, certificate_context
from lodeon_customizer.http_service import ModelService
from lodeon_customizer.model_form import FormError
from lodeon_customizer.profile_discovery import query_endpoint
from lodeon_customizer.profiles import LocalModels
from test_explorer_workspace import QueryService


class ConnectedGraphTest(TestCase):
    def test_desktop_assistant_query_uses_the_graph_certificate_context(self):
        def run_query():
            execute_tool("run_sparql", {"query": "ASK {}", "__serverEndpoint": "https://127.0.0.1/sparql",
                                        "__sparqlMethod": "GET"}, None)

        with TemporaryDirectory() as folder:
            args = ["customizer", "--no-browser", "--data", folder, "--test-port-file", str(Path(folder) / "port")]
            with (patch("sys.argv", args), patch("urllib.request._opener", None),
                  patch.object(ModelService, "serve_forever", side_effect=run_query),
                  patch("urllib.request.HTTPSHandler.do_open", side_effect=URLError("offline test")) as https):
                self.assertEqual(cli.main(), 0)
                self.assertIs(https.call_args.kwargs["context"], certificate_context())

    def test_partial_overlays_preserve_transport_and_only_disclose_selected_tool_inputs(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            initialize(root)
            graph = {"label": "Overlay", "sparql": {"method": "GET"},
                     "contextFiles": {"assistantSchema": "paths.json"},
                     "externalMcpTools": [{"server": "library", "tool": "search",
                                           "fixedArguments": {"collection": "private-collection"}}]}
            config = {"knowledgeGraph": {"profiles": {"one": graph}}}
            (root / "config.yml").write_text(yaml.safe_dump(config))
            (root / "paths.json").write_text(json.dumps({"classes": [
                {"id": "book", "iri": "urn:book", "label": "Book"},
                {"id": "other", "iri": "urn:unrelated", "label": "Unrelated"}], "properties": []}))
            overlay = {"target": {"profileId": "one"}, "instanceProfileId": "one"}
            run = lambda action, data: graph_action(root, overlay, config, action, data)
            self.assertEqual(run("settings", {})["method"], "GET")
            capabilities = run("assistant", {})
            self.assertFalse(capabilities["hasLocalEndpoint"])
            self.assertEqual(capabilities["method"], "GET")
            self.assertNotIn("private-collection", json.dumps(capabilities))
            self.assertEqual(len(capabilities["externalTools"][0]["fixedArgumentsHash"]), 64)
            projected = run("tool-inputs", {"name": "get_class_profile", "arguments": {"classId": "book"}})
            self.assertEqual([row["id"] for row in projected["schema"]["classes"]], ["book"])
            self.assertNotIn("urn:unrelated", json.dumps(projected))
            graph["sparql"] = {"endpoint": "https://local.example"}
            (root / "config.yml").write_text(yaml.safe_dump(config))
            self.assertTrue(run("assistant", {})["needsInstanceMethod"])
            with self.assertRaisesRegex(ValueError, "graph_resource_unavailable"):
                run("query", {"query": "ASK {}"})
            pending = graph_action(root, overlay, config, "query", {"query": "ASK {}"}, "GET")
            self.assertEqual(pending.args[0], {"endpoint": "https://local.example", "method": "GET"})
            with self.assertRaisesRegex(ValueError, "invalid_request"):
                graph_action(root, {"target": overlay["target"]}, config, "query", {"query": "ASK {}"}, "GET")

    def test_inherited_schema_prefixes_and_local_ontology_share_one_call(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "terms.ttl").write_text('@prefix owl: <http://www.w3.org/2002/07/owl#> .\n'
                                            '<https://example.test/Book> a owl:Class .')
            context = {"ontologies": ["terms.ttl"]}
            config = {"knowledgeGraph": {"profiles": {"one": {"contextFiles": context}}}}
            offer = {"target": {"profileId": "one"}, "instanceProfileId": "one"}
            args = {"name": "get_ontology_term", "arguments": {"term": "lib:Book"},
                    "maxResponseBytes": 10000, "schemaPrefixes": {"lib": "https://example.test/"}}
            result = graph_action(root, offer, config, "tool", args)()
            self.assertEqual(result["term"]["iri"], "https://example.test/Book")
            with self.assertRaisesRegex(ValueError, "invalid_request"):
                graph_action(root, offer, config, "tool", {**args, "name": "run_sparql"})
            context["assistantSchema"] = "schema.json"
            (root / "schema.json").write_text(json.dumps({"prefixes": {"lib": "https://example.test/"},
                                                          "classes": [{"id": "private-class"}]}))
            self.assertEqual(graph_action(root, offer, config, "tool-inputs",
                                         {"name": "list_ontologies", "arguments": {}}),
                             {"schema": {"prefixes": {"lib": "https://example.test/"}}})
            with self.assertRaisesRegex(ValueError, "invalid_request"):
                graph_action(root, offer, config, "tool", args)

    def test_scoped_operations_revision_and_public_results(self):
        origin = "https://editor.example"
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory())).resolve()
            identity = initialize(root)
            private = root / PRIVATE_SETTINGS
            with private.open("a") as stream:
                stream.write(f"instance: {origin}/\n")
            endpoint = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), QueryService))
            endpoint.rdf = Graph().parse(data='<urn:one> <urn:link> <urn:two> .', format="turtle")
            endpoint.calls = []
            long_value = "x" * PREVIEW_MAX_BYTES
            endpoint.rdf.add((URIRef("urn:large"), URIRef("urn:text"), Literal(long_value)))
            address = f"http://127.0.0.1:{endpoint.server_port}/?privateEndpoint=1"
            config = root / "config.yml"
            config.write_text(yaml.safe_dump({"knowledgeGraph": {"profiles": {
                "shared": {"label": "Local", "sparql": {"method": "GET", "endpoint": address},
                           "contextFiles": {"ontologies": ["terms.ttl"]}, "followupRegistryFile": "rules.yml"},
                "restricted": {"label": "My instance overlay"}}},
                "nodes": {"sparql": {"profiles": {"shared": {"configFile": "builder.ttl"}}},
                          "graphExplorer": {"profiles": {"shared": {"defaultDirection": "outgoing"}}}}}))
            (root / ".data" / SOURCES).write_text(yaml.safe_dump({"restricted": origin + "/"}))
            (root / "builder.ttl").write_text("# first saved builder")
            (root / "terms.ttl").write_text('@prefix owl: <http://www.w3.org/2002/07/owl#> .\n<urn:Book> a owl:Class .')
            (root / "rules.yml").write_text(yaml.safe_dump({"schemaVersion": 1, "chain": ["instance-only", "feature"],
                "rules": {"feature": {"file": "local.feature"}}, "limits": {"maxMatchesPerTurn": 1, "oncePerRulePerTurn": True}}))
            (root / "queries").mkdir()
            (root / "queries" / "count.sparql").write_text("SELECT ?s WHERE {?s ?p ?o}")
            (root / "local.feature").write_text('''Feature: Local checks
  Scenario: Count records
    Given the follow-up phase is "tool-loop"
    When follow-ups are evaluated
    Then execute tool "run_sparql" with query template "queries/count.sparql"

  Scenario: Other phase
    Given the follow-up phase is "before-model"
    When follow-ups are evaluated
    Then execute tool "run_sparql" with query template "queries/count.sparql"
''')
            models = LocalModels.load(config, identity)
            server = stack.enter_context(ModelService(("127.0.0.1", 0), models, data=root, identity=identity))
            for service in (server, endpoint):
                Thread(target=service.serve_forever, daemon=True).start()
                stack.callback(service.shutdown)
            client = stack.enter_context(httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}",
                                                      headers={"Origin": origin}, trust_env=False))

            def connect(ids):
                reply = client.post("/v1/connect", json={"instance": origin + "/", "models": False, "knowledgeGraphs": True})
                auth = {"Authorization": "Bearer " + reply.json()["grant"]}
                client.post("/v1/update", headers=auth, json={"knowledgeGraphs": [{"id": key, "label": key} for key in ids]}).raise_for_status()
                return auth

            authorized = connect(["restricted", "shared"])
            second = connect([])
            catalog = client.get("/v1/graphs", headers=authorized).json()["graphs"]
            local, restricted = (next(g for g in catalog if g["target"]["profileId"] == key) for key in ("shared", "restricted"))

            def call(action, data, offer=local, headers=authorized):
                return client.post("/v1/graph", headers=headers, json={"target": offer["target"],
                                   "revision": offer["revision"], "action": action, "input": data})

            self.assertNotIn("instanceProfileId", local)
            self.assertEqual(call("settings", {}, restricted, second).status_code, 403)
            self.assertEqual(call("settings", {}, restricted).json()["connection"], "instance")
            settings = call("settings", {}).json()
            self.assertTrue(settings["hasTurtle"])
            self.assertNotIn(address, str(settings))
            self.assertEqual(call("turtle", {}).json(), {"turtle": "# first saved builder"})
            query = "SELECT ?value WHERE { <urn:one> <urn:link> ?value }"
            self.assertEqual(call("query", {"query": query}).json()["results"]["bindings"][0]["value"]["value"], "urn:two")
            large_query = "SELECT ?value WHERE { <urn:large> <urn:text> ?value }"
            full = call("query", {"query": large_query})
            full.raise_for_status()
            self.assertEqual(full.json()["results"]["bindings"][0]["value"]["value"], long_value)
            with self.assertRaisesRegex(FormError, "more data than this preview"):
                query_endpoint({"sparql": {"method": "GET", "endpoint": address}}, large_query)
            self.assertEqual(call("query", {"query": "DELETE WHERE { ?s ?p ?o }"}).status_code, 400)
            self.assertEqual(call("query", {"query": query, "endpoint": address}).status_code, 400)
            explorer = call("expand", {"iris": ["urn:one"], "depth": 1}).json()
            self.assertEqual([edge["target"] for edge in explorer["edges"]], ["urn:two"])

            def tool(name, args):
                return call("tool", {"name": name, "arguments": args, "maxResponseBytes": 262144})

            result = tool("run_sparql", {"query": query}).json()
            self.assertEqual(result["rows"][0]["value"]["value"], "urn:two")
            self.assertNotIn("privateEndpoint", json.dumps(result))
            ontology = tool("list_ontologies", {}).json()
            self.assertEqual(ontology["files"][0]["name"], "terms.ttl")
            self.assertNotIn(str(root), json.dumps(ontology))
            self.assertEqual(tool("run_sparql", {"query": query, "__serverEndpoint": address}).status_code, 400)
            self.assertTrue(call("assistant", {}).json()["hasScenarios"])
            rules = call("scenarios", {"phase": "tool-loop", "modelTask": "plan"}).json()
            self.assertEqual(rules["chain"], ["instance-only", "feature"])
            self.assertNotIn("instance-only", rules["features"])
            self.assertIn("Count records", rules["features"]["feature"])
            self.assertNotIn("Other phase", rules["features"]["feature"])
            scene = scenario_id("Local checks", None, "Count records")
            self.assertEqual(call("scenario-query", {"ruleId": scene, "template": "queries/count.sparql"}).json(),
                             {"text": "SELECT ?s WHERE {?s ?p ?o}"})
            self.assertEqual(call("scenario-query", {"ruleId": scene, "template": "queries/other.sparql"}).status_code, 403)
            doc = yaml.safe_load(config.read_text())
            doc["knowledgeGraph"]["profiles"]["restricted"]["label"] = "Another graph changed"
            config.write_text(yaml.safe_dump(doc))
            self.assertEqual(call("turtle", {}).json(), {"turtle": "# first saved builder"})
            # A disk edit must invalidate a running operation even before the next
            # explicit reload or a catalog notification from a Customizer save.
            (root / "builder.ttl").write_text("# next saved builder")
            self.assertEqual(call("turtle", {}).status_code, 409)
            current = next(g for g in client.get("/v1/graphs", headers=authorized).json()["graphs"] if g["target"] == local["target"])
            self.assertEqual(call("turtle", {}, current).json(), {"turtle": "# next saved builder"})
            self.assertEqual(client.post("/v1/disconnect", headers=authorized).status_code, 204)
            self.assertEqual(call("turtle", {}, current).status_code, 403)
