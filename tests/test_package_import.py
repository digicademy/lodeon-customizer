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

from qa_credentials import IMPORT_ENV_KEY, IMPORT_INLINE_KEY, IMPORT_PRIVATE_VALUE, check_public
from lodeon_customizer import broker_form
from lodeon_customizer.configuration import config_revision, load_configuration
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
        self.fixture("instructions/registry.yml", yaml.safe_dump({
            "schemaVersion": 1, "prompts": {"help": {"file": "help.md"}},
            "steps": {"chat": [{"prompt": "help", "role": "system"}], "finalSynthesis": []},
        }))
        self.fixture("instructions/help.md", "Help")
        self.fixture("rules/registry.yml", "rules: {find: {file: files/find.feature}}")
        self.fixture("rules/files/find.feature", 'Feature: Find\n  Scenario: Search\n    Then execute tool "run_sparql" with query template "queries/find.sparql"\n')
        self.fixture("rules/queries/find.sparql", "SELECT * WHERE { ?s ?p ?o }\r\n")
        self.fixture("runtime/prompts/registry.yml", yaml.safe_dump({"schemaVersion": 1, "prompts": {
            "choose": {"file": "router.md", "variables": ["candidates"]}}}))
        self.fixture("runtime/prompts/router.md", "Choose from {{candidates}}.")
        self.fixture(".env", "PRIVATE=" + IMPORT_ENV_KEY)
        self.fixture(".data/private-note", IMPORT_PRIVATE_VALUE)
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
            "worker": {**model("Worker"), "apiKey": IMPORT_INLINE_KEY}}, "modelBrokers": {"mixed": broker}},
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
            for area, origin in (("graphs", self.source), ("models", archive), ("brokers", archive)):
                route = "/import/" + area
                data = {"source": str(origin), "action": "open", "revision": field("revision", client.get(route))}
                def post():
                    return client.post(route, headers={"Origin": address}, data=data)
                page = post()
                self.assertEqual(page.status_code, 200, re.findall(r'role="alert">([^<]+)', page.text))
                self.assertIn('aria-current="step">2 Select definitions', page.text)
                if area != "graphs":
                    self.assertIn("Broker · Mixed", page.text)
                    data.update(action="review", entry=["broker/mixed", "model/worker"])
                    page = post()
                    self.assertIn("requires an authorized instance model", page.text)
                    check_public(page.content, "import review")
                    if area == "models":
                        self.assertIn('href="/models">Cancel', page.text)
                        self.assertNotIn("modelBrokers", yaml.safe_load(self.config.read_bytes())["assistant"])
                        continue
                    data["approveScope"] = "on"
                else:
                    self.assertIn('name="runtime"', page.text)
                    data.update(action="source", entry="graph/book", runtime="on")
                    back = post()
                    self.assertIn('type="hidden" name="entry" value="graph/book"', back.text)
                    self.assertIn('type="hidden" name="runtime" value="on"', back.text)
                    data.update(action="open", selectionSource=field("selectionSource", back))
                    again = post()
                    self.assertIn('value="graph/book" checked', again.text)
                    self.assertIn('name="runtime" checked', again.text)
                    data["source"] = str(archive)
                    self.assertNotIn('value="graph/book" checked', post().text)
                    data.update(source=str(origin))
                    del data["runtime"]
                    data.update(action="review", entry="graph/book")
                    page = post()
                    self.assertIn("rules/queries/find.sparql", page.text)
                    self.assertFalse((self.dest / "terms.ttl").exists())
                    self.assertEqual(client.get("/graphs").status_code, 200)  # Cancel before confirming.
                    self.assertNotIn("knowledgeGraph", yaml.safe_load(self.config.read_bytes()))
                data.update(action="apply", stamp=field("stamp", page))
                self.assertEqual(client.post(route, headers={"Origin": "https://example.org"}, data=data).status_code, 403)
                if area == "brokers":
                    del data["approveScope"]
                    self.assertEqual(post().status_code, 400)
                    data["approveScope"] = "on"
                else:
                    self.fixture("questions.md", "changed after review")
                    self.assertEqual(post().status_code, 409)
                    self.assertFalse((self.dest / "terms.ttl").exists())
                    self.fixture("questions.md", "# questions")
                done = post()
                self.assertEqual(done.status_code, 303)
                self.assertEqual(done.headers["location"], f"/{area}?imported")
                self.assertEqual(client.get(done.headers["location"]).status_code, 200)
                if area == "brokers":
                    self.assertIn('href="/models/edit/worker#provider-key"', client.get("/models").text)
                    self.assertIn('id="provider-key"', client.get("/models/edit/worker").text)
                conflict = client.post(route, headers={"Origin": address}, data={
                    "action": "review", "source": str(origin), "entry": data["entry"],
                    "revision": field("revision", client.get(route))})
                self.assertEqual(conflict.status_code, 400)
                self.assertIn('value="apply" disabled', conflict.text)
                self.assertIn("Definitions in config.yml", conflict.text)
                self.assertIn('<details class="import-files" open>', conflict.text)
                if area == "graphs":
                    self.assertIn("rules/queries/find.sparql", conflict.text)
                    self.assertIn("nodes.graphExplorer.profiles.book", conflict.text)
                else:
                    self.assertIn("assistant.modelBrokers.mixed", conflict.text)
                    self.assertIn("assistant.modelProfiles.worker", conflict.text)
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
        for name in (".env", ".data/private-note", "notes.txt"):
            self.assertFalse((self.dest / name).exists())
        for path in self.dest.rglob("*"):
            if path.is_file():
                check_public(path.read_bytes(), "imported package")

    def test_conflicts_missing_files_and_rollback(self):
        saved = self.config.read_bytes()
        with open_source(str(self.source), self.dest) as source:
            def preview():
                return make_plan(source, self.dest, "graphs", ["graph/book"])
            (self.dest / "schema.json").write_text("other content")
            (self.dest / "terms.ttl").write_text("other terms")
            blocked = preview()
            self.assertEqual(set(blocked.conflicts), {"schema.json", "terms.ttl"})
            self.assertIn("rules/queries/find.sparql", blocked.files)
            with self.assertRaisesRegex(ValueError, "conflicts"):
                blocked.apply(self.identity)
            self.assertEqual((self.dest / "terms.ttl").read_text(), "other terms")
            (self.dest / "terms.ttl").unlink()
            (self.dest / "schema.json").unlink()
            plan = preview()
            with patch("lodeon_customizer.package_write.LocalModels.load", side_effect=ValueError("invalid config")):
                with self.assertRaises(ValueError):
                    plan.apply(self.identity)
            self.assertFalse((self.dest / "rules").exists())
            self.assertFalse((self.dest / "profiles").exists())
        (self.source / "rules/queries/find.sparql").unlink()
        (self.dest / "terms.ttl").write_text("destination ontology")
        with open_source(str(self.source), self.dest) as source:
            blocked = make_plan(source, self.dest, "graphs", ["graph/book"])
            self.assertEqual(set(blocked.conflicts), {"terms.ttl", "rules/queries/find.sparql"})
            self.assertIn("missing", blocked.conflicts["rules/queries/find.sparql"][0])
            self.assertIn("instructions/help.md", blocked.files)
            with self.assertRaisesRegex(ValueError, "conflicts"):
                blocked.apply(self.identity)
        self.assertEqual(self.config.read_bytes(), saved)

    def test_router_import_preserves_active_assistant_instructions(self):
        doc = yaml.safe_load((self.source / "config.yml").read_bytes())
        for key, file in (("assistant-guidance", "router.md"), ("choose", "chat/assistant-guidance.md")):
            with self.subTest(key=key):
                doc["assistant"]["modelBrokers"]["mixed"]["router"]["prompt"] = key
                self.fixture("config.yml", yaml.safe_dump(doc))
                self.fixture("runtime/prompts/registry.yml", yaml.safe_dump({
                    "schemaVersion": 1, "prompts": {key: {"file": file}},
                }))
                self.fixture("runtime/prompts/" + file, "Choose one model.")
                with open_source(str(self.source), self.dest) as source:
                    plan = make_plan(source, self.dest, "models", ["broker/mixed"])
                    self.assertIn("separate routing prompt", " ".join(plan.conflicts["runtime/prompts/registry.yml"]))
                    with self.assertRaisesRegex(ValueError, "conflicts"):
                        plan.apply(self.identity)
                self.assertFalse((self.dest / "runtime").exists())

    def test_existing_shared_static_prompt_can_be_reused_and_read(self):
        name = "runtime/prompts/registry.yml"
        words = "Consider the available evidence."
        entry = {"file": "router.md"}
        self.fixture(name, yaml.safe_dump({"schemaVersion": 1, "prompts": {"choose": entry}}))
        self.fixture("runtime/prompts/router.md", words)
        registry = self.dest / name
        registry.parent.mkdir(parents=True)
        registry.write_text(yaml.safe_dump({"schemaVersion": 1, "prompts": {"choose": entry},
            "steps": {"chat": [{"prompt": "choose", "role": "system"}]}}))
        (registry.parent / "router.md").write_text(words)
        with open_source(str(self.source), self.dest) as source:
            make_plan(source, self.dest, "models", ["broker/mixed", "model/worker"]).apply(self.identity)
        assistant = yaml.safe_load(self.config.read_bytes())["assistant"]
        form = broker_form.values_for("mixed", assistant["modelBrokers"]["mixed"], assistant["defaultModel"])
        _, _, _, content, stamp = broker_form.prompt_files(self.config, "choose")
        self.assertEqual(content, words)
        before = registry.read_bytes()
        form.update(label="Renamed", revision=config_revision(self.config, self.config.read_bytes()),
                    content=content, promptRevision=stamp)
        broker_form.save_broker(self.config, form, load_configuration)
        form.update(content="Different wording.", revision=config_revision(self.config, self.config.read_bytes()))
        form["promptRevision"] = broker_form.prompt_files(self.config, "choose")[-1]
        with self.assertRaisesRegex(ValueError, "separate routing prompt"):
            broker_form.save_broker(self.config, form, load_configuration)
        self.assertEqual(registry.read_bytes(), before)
        self.assertEqual((registry.parent / "router.md").read_text(), words)
