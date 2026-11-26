"""Review and import public package selections through the local desktop interface."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

import httpx
import yaml
from resolver.resource_schemas import BROKER_ROUTING_VARIABLES

from lodeon_customizer.folders import load_folder
from lodeon_customizer.http_service import ModelService
from lodeon_customizer.import_source import open_source
from lodeon_customizer.package_import import make_plan


def model(label):
    return dict(label=label, provider="ollama", model="test-model", baseURLEnv="LOCAL_ENDPOINT",
                promptCaching=dict(enabled=False, retention="default"))


class PackageImportTest(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.source = self.root / "source"
        self.dest = self.root / "destination"
        self.source.mkdir()
        self.dest.mkdir()
        self.config = self.dest / "config.yml"
        self.config.write_text(yaml.safe_dump({"assistant": {"defaultModel": "existing", "modelProfiles": {"existing": model("Existing")}}}))
        self.identity, self.models = load_folder(self.dest)
        self.fixture("lodeon.package.yml", "schemaVersion: 1\nid: test/source\nversion: 1\n")
        self.fixture("profiles/book/profile.yml", "schemaVersion: 1\ntitle: Books\n")
        self.fixture("schema.json", '{"classes": []}')
        self.fixture("book.ttl", "# visual\r\n")
        self.fixture("terms.ttl", "# ontology")
        self.fixture("questions.md", "# questions")
        self.fixture("instructions/registry.yml", "prompts: {help: {file: help.md, variables: []}}")
        self.fixture("instructions/help.md", "Help")
        self.fixture("rules/registry.yml", "rules: {find: {file: files/find.feature}}")
        self.fixture("rules/files/find.feature", 'Feature: Find\n  Scenario: Search\n    Then execute tool "run_sparql" with query template "queries/find.sparql"\n')
        self.fixture("rules/queries/find.sparql", "SELECT * WHERE { ?s ?p ?o }\r\n")
        self.fixture("runtime/prompts/registry.yml", yaml.safe_dump({"schemaVersion": 1, "prompts": {
            "choose": {"file": "router.md", "variables": sorted(BROKER_ROUTING_VARIABLES)}}}))
        self.fixture("runtime/prompts/router.md", "Choose from {{candidates}}.")
        self.fixture(".env", "PRIVATE=secret-from-env")
        self.fixture("notes.txt", "unrelated")
        graph = dict(label="Books", sparql=dict(endpoint="https://example.org/sparql", method="GET"),
                     contextFiles=dict(assistantSchema="schema.json", ontologies=["terms.ttl"]),
                     promptRegistryFile="instructions/registry.yml", followupRegistryFile="rules/registry.yml",
                     competencyQuestionsFile="questions.md")
        tasks = {k: dict(strategy="fixed", model="worker", fallbacks=[]) for k in
                 ("plan", "query", "answer", "propose", "probe", "suggest", "retry")}
        tasks["query"] = dict(strategy="routed", candidates=["worker", "external"], fallbacks=[])
        broker = dict(label="Mixed", members={k: dict(routingHint=k) for k in ("worker", "external")},
                      router=dict(model="worker", prompt="choose", objective="Choose"), tasks=tasks)
        self.fixture("config.yml", yaml.safe_dump({"assistant": {"modelProfiles": {
            "worker": {**model("Worker"), "apiKey": "secret-inline"}}, "modelBrokers": {"mixed": broker}},
            "knowledgeGraph": {"defaultProfile": "book", "profiles": {"book": graph}},
            "nodes": {"sparql": {"profiles": {"book": {"configFile": "book.ttl"}}},
                      "graphExplorer": {"profiles": {"book": {"maxDepth": 3}}}}}))

    def fixture(self, name, text):
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def test_desktop_folder_and_wrapped_zip(self):
        archive = self.root / "package.zip"
        with ZipFile(archive, "w") as zipped:
            for path in self.source.rglob("*"):
                if path.is_file():
                    zipped.write(path, "wrapper/" + path.relative_to(self.source).as_posix())
        server = ModelService(("127.0.0.1", 0), self.models, data=self.dest, identity=self.identity)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        address = f"http://127.0.0.1:{server.server_port}"
        manifest = (self.dest / "lodeon.package.yml").read_bytes()
        with httpx.Client(base_url=address, trust_env=False) as client:
            def field(name, response):
                self.assertEqual(response.status_code, 200)
                return re.findall(f'name="{name}" value="([^"]+)"', response.text.split("<main", 1)[1])[-1]
            for area, origin in (("graphs", self.source), ("models", archive)):
                route = "/import/" + area
                data = {"source": str(origin), "action": "open", "revision": field("revision", client.get(route))}
                def post():
                    return client.post(route, headers={"Origin": address}, data=data)
                page = post()
                self.assertEqual(page.status_code, 200, re.findall(r'role="alert">([^<]+)', page.text))
                if area == "models":
                    self.assertIn("Broker · Mixed", page.text)
                    data.update(action="review", entry=["broker/mixed", "model/worker"])
                    page = post()
                    self.assertIn("requires an authorized instance model", page.text)
                    self.assertNotIn("secret-inline", page.text)
                    data["approveScope"] = "on"
                else:
                    data["entry"] = "graph/book"
                    self.assertIn("rules/queries/find.sparql", page.text)
                    self.assertFalse((self.dest / "terms.ttl").exists())
                    self.assertEqual(client.get("/graphs").status_code, 200)  # Cancel before confirming.
                    self.assertNotIn("knowledgeGraph", yaml.safe_load(self.config.read_bytes()))
                data.update(action="apply", stamp=field("stamp", page))
                self.assertEqual(client.post(route, headers={"Origin": "https://example.org"}, data=data).status_code, 403)
                if area == "models":
                    del data["approveScope"]
                    self.assertEqual(post().status_code, 400)
                    data["approveScope"] = "on"
                else:
                    self.fixture("questions.md", "changed after review")
                    self.assertEqual(post().status_code, 409)
                    self.assertFalse((self.dest / "terms.ttl").exists())
                    self.fixture("questions.md", "# questions")
                self.assertEqual(post().status_code, 200)
        self.source.rename(self.root / "source moved")
        archive.unlink()
        _, models = load_folder(self.dest, reload=True)
        self.assertEqual(models.selected_broker(models.target("mixed"), {"mixed", "worker"})["routingPrompt"], "Choose from {{candidates}}.")
        self.assertEqual(models.default_model, "existing")
        doc = yaml.safe_load(self.config.read_bytes())
        self.assertNotIn("defaultProfile", doc["knowledgeGraph"])
        self.assertEqual(doc["assistant"]["modelProfiles"]["worker"]["apiKeyEnv"], "LODEON_WORKER_API_KEY")
        self.assertEqual(doc["nodes"]["graphExplorer"]["profiles"]["book"], {"maxDepth": 3})
        self.assertEqual((self.dest / "rules/queries/find.sparql").read_bytes(), b"SELECT * WHERE { ?s ?p ?o }\r\n")
        self.assertEqual((self.dest / "lodeon.package.yml").read_bytes(), manifest)
        for name in (".env", "notes.txt"):
            self.assertFalse((self.dest / name).exists())
        self.assertNotIn(b"secret-inline", self.config.read_bytes())

    def test_conflicts_missing_files_and_rollback(self):
        saved = self.config.read_bytes()
        with open_source(str(self.source), self.dest) as source:
            def preview():
                return make_plan(source, self.dest, "graphs", ["graph/book"])
            (self.dest / "schema.json").write_text("other content")
            with self.assertRaisesRegex(ValueError, "different destination file"):
                preview()
            (self.dest / "schema.json").unlink()
            plan = preview()
            with patch("lodeon_customizer.package_import.LocalModels.load", side_effect=ValueError("invalid config")):
                with self.assertRaises(ValueError):
                    plan.apply(self.identity)
            self.assertFalse((self.dest / "rules").exists())
            self.assertFalse((self.dest / "profiles").exists())
        (self.source / "rules/queries/find.sparql").unlink()
        with open_source(str(self.source), self.dest) as source, self.assertRaisesRegex(ValueError, "missing"):
            make_plan(source, self.dest, "graphs", ["graph/book"])
        self.assertEqual(self.config.read_bytes(), saved)
