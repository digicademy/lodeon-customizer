"""Verify effective graph resources through the local desktop and the Core registry contracts."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

import httpx
import yaml
from assistant.followups.registry import load_followup_rules
from resolver.resource_schemas import validate_prompt_registry

from lodeon_customizer.configuration import resource_paths
from lodeon_customizer.folders import load_folder
from lodeon_customizer.graph_resources import CORE, PACKAGE, GraphResources
from lodeon_customizer.http_service import ModelService


RULE = '''Feature: Ask again
  Scenario: Recover
    Given the last tool status is "error"
    When follow-ups are evaluated
    Then retry model with prompt "response-style"
'''


class GraphResourceTest(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.graphs = {key: {"label": key.title(), "sparql": {"endpoint": "https://example.org/query", "method": "GET"}}
                       for key in ("first", "second")}
        self.graphs["first"]["followupRegistryFile"] = "shared/rules.yml"
        self.graphs["second"]["followupRegistryFile"] = "shared/rules.yml"
        self.write("config.yml", yaml.safe_dump({"knowledgeGraph": {"profiles": self.graphs}}))
        self.write("shared/rules.yml", yaml.safe_dump({"schemaVersion": 1, "rules": {"recover": {"file": "recover.feature"}},
                   "chain": ["recover", "empty-sparql-result"], "limits": {"maxMatchesPerTurn": 2, "oncePerRulePerTurn": True}}))
        self.write("shared/recover.feature", RULE)
        self.identity, self.models = load_folder(self.root)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_rule_to_inherited_prompt_and_graph_only_save(self):
        server = ModelService(("127.0.0.1", 0), self.models, data=self.root, identity=self.identity)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        address = f"http://127.0.0.1:{server.server_port}"
        base = "/graphs/resources/first"
        core, _ = resource_paths()
        standard = yaml.safe_load((core.parent / "runtime/prompts/registry.yml").read_bytes())
        original = (core.parent / "runtime/prompts" / standard["prompts"]["response-style"]["file"]).read_text()
        with httpx.Client(base_url=address, trust_env=False) as client:
            self.assertIn(base, client.get("/graphs").text)
            page = client.get(base + "?kind=rules&id=recover")
            self.assertEqual(page.status_code, 200)
            self.assertIn('href="?kind=prompts&amp;id=response-style"', page.text)
            detail = base + "?kind=prompts&id=response-style"
            self.assertIn("Customize for this graph", client.get(detail).text)
            route = detail + "&edit=1"
            def revision():
                return re.search(r'name="revision" value="(\w+)">\s*<label for="resource-text"', client.get(route).text)[1]
            fields = {"revision": revision(), "content": "Prefer short sentences."}
            self.assertFalse((self.root / "profiles").exists())
            self.assertEqual(client.post(route, data=fields, headers={"Origin": "https://example.org"}).status_code, 403)
            self.write("shared/recover.feature", RULE + "\n")
            self.assertEqual(client.post(route, data=fields, headers={"Origin": address}).status_code, 409)
            fields["revision"] = revision()
            redirect = client.post(route, data=fields, headers={"Origin": address})
            self.assertEqual(redirect.status_code, 303, redirect.text)
            saved = client.get(redirect.headers["Location"])
            self.assertIn("Saved for this graph.", saved.text)
            self.assertIn("Prefer short sentences.", saved.text)
            self.assertIn(PACKAGE, saved.text)
        graph = yaml.safe_load((self.root / "config.yml").read_bytes())["knowledgeGraph"]["profiles"]["first"]
        registry = self.root / graph["promptRegistryFile"]
        local = yaml.safe_load(registry.read_bytes())
        validate_prompt_registry(local, inherited_prompt_ids=frozenset(standard["prompts"]))
        self.assertEqual(set(local["prompts"]), {"response-style"})
        self.assertEqual((registry.parent / local["prompts"]["response-style"]["file"]).read_text(), fields["content"])
        other = GraphResources(self.root, "second").items["prompts"]["response-style"]
        self.assertEqual((other.text, other.origin), (original, CORE))

    def test_shared_rule_registry_file_overrides_and_unresolved_dependencies(self):
        state = GraphResources(self.root, "first")
        core, _ = resource_paths()
        registry = core.parent / "runtime/followups/registry.yml"
        original = (self.root / "shared/rules.yml").read_bytes()
        state.save("rules", "recover", state.digest.hexdigest(), RULE.replace("Recover", "Try again"), self.identity)
        state = GraphResources(self.root, "first")
        graph_registry = self.root / state.graph["followupRegistryFile"]
        actual = load_followup_rules(profile_id="first", registry_path=registry, profile_registry_path=graph_registry)
        self.assertEqual(actual.registry.max_matches_per_turn, 2)
        self.assertEqual(actual.rules[0].scenario_name, "Try again")
        self.assertEqual((self.root / "shared/rules.yml").read_bytes(), original)
        self.assertEqual(GraphResources(self.root, "second").items["rules"]["recover"].text, RULE)
        inherited = state.items["prompts"]["response-style"]
        self.write(inherited.path, "Package-wide text.")
        changed = GraphResources(self.root, "first").items["prompts"]["response-style"]
        self.assertEqual((changed.origin, changed.registration, changed.text), (PACKAGE, CORE, "Package-wide text."))
        self.write("shared/recover.feature", RULE.replace("response-style", "external-only"))
        state = GraphResources(self.root, "second")
        self.assertTrue(any("unresolved prompt external-only" in issue for issue in state.issues))
        self.graphs["first"]["promptRegistryFile"] = "external/missing.yml"
        self.write("config.yml", yaml.safe_dump({"knowledgeGraph": {"profiles": self.graphs}}))
        state = GraphResources(self.root, "first")
        self.assertTrue(any("external/missing.yml" in issue for issue in state.issues))
        self.assertFalse(state.can_customize("prompts", state.items["prompts"]["response-style"]))
