"""Verify effective graph resources through the local desktop and the Core registry contracts."""

import html
import json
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
from lodeon_customizer.model_form import FormError
from lodeon_customizer.scenario_workspace import save_scenarios, scenario_state


RULE = '''Feature: Ask again
  Scenario: Recover
    Given the last tool status is "error"
    When follow-ups are evaluated
    Then retry model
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
        (self.root / "shared/recover.feature").write_bytes(RULE.replace("\n", "\r\n").encode("utf-8"))
        self.write("runtime/prompts/registry.yml", yaml.safe_dump({
            "schemaVersion": 1, "prompts": {"recovery-note": {"file": "recover.md"}},
        }))
        self.write("runtime/prompts/recover.md", "Check the error before retrying.")
        self.graphs["first"]["promptRegistryFile"] = "profiles/first/prompts/registry.yml"
        self.write("profiles/first/prompts/registry.yml", yaml.safe_dump({
            "schemaVersion": 1, "rulePrompts": {"ask-again-recover": {"prompt": "recovery-note", "role": "user"}},
        }))
        self.write("config.yml", yaml.safe_dump({"knowledgeGraph": {"profiles": self.graphs}}))
        self.identity, self.models = load_folder(self.root)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_rule_binding_and_inherited_step_prompt_graph_only_save(self):
        server = ModelService(("127.0.0.1", 0), self.models, data=self.root, identity=self.identity)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        address = f"http://127.0.0.1:{server.server_port}"
        base = "/graphs/resources/first"
        core, _ = resource_paths()
        standard = yaml.safe_load((core.parent / "runtime/prompts/registry.yml").read_bytes())
        source = core.parent / "runtime/prompts" / standard["prompts"]["response-style"]["file"]
        original = source.read_bytes().decode("utf-8-sig")
        with httpx.Client(base_url=address, trust_env=False) as client:
            self.assertIn('href="/graphs/edit/first"', client.get("/graphs").text)
            self.assertIn('href="/graphs/scenarios/first"', client.get("/graphs/edit/first").text)
            page = client.get("/graphs/scenarios/first?feature=recover&scenario=0&instruction=recovery-note")
            self.assertEqual(page.status_code, 200)
            data = json.loads(html.unescape(re.search(r'id="scenario-workbench" data-state="([^"]+)"', page.text)[1]))
            scene, = next(f["scenarios"] for f in data["features"] if f["id"] == "recover")
            self.assertEqual((scene["instruction"]["id"], scene["instruction"]["role"]), ("recovery-note", "user"))
            self.assertEqual(client.get(base + "?kind=rules&id=recover").status_code, 404)
            self.assertEqual(client.get(base + "?kind=prompts&id=recovery-note").status_code, 404)
            detail = base + "?kind=prompts&id=response-style"
            self.assertIn("Customize for this graph", client.get(detail).text)
            route = detail + "&edit=1"
            def revision():
                return re.search(r'name="revision" value="(\w+)">\s*<label for="resource-text"', client.get(route).text)[1]
            fields = {"revision": revision(), "content": "Prefer short sentences."}
            self.assertFalse((self.root / "profiles/first/prompts/overrides").exists())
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
        validate_prompt_registry(local, overlay=True)
        self.assertEqual(local["rulePrompts"]["ask-again-recover"], {"prompt": "recovery-note", "role": "user"})
        self.assertEqual(set(local["prompts"]), {"response-style"})
        self.assertEqual((registry.parent / local["prompts"]["response-style"]["file"]).read_text(), fields["content"])
        other = GraphResources(self.root, "second").items["prompts"]["response-style"]
        self.assertEqual((other.text, other.origin), (original, CORE))

    def test_shared_rule_registry_file_overrides_and_unresolved_dependencies(self):
        core, _ = resource_paths()
        registry = core.parent / "runtime/followups/registry.yml"
        original_registry = (self.root / "shared/rules.yml").read_bytes()
        shared_feature = self.root / "shared/recover.feature"
        original_feature = shared_feature.read_bytes()
        save_scenarios(self.root, "second", scenario_state(self.root, "second")["revision"],
                       {"features": {"recover": RULE.replace("Recover", "Try again")}}, self.identity)
        state = GraphResources(self.root, "second")
        graph_registry = self.root / state.graph["followupRegistryFile"]
        actual = load_followup_rules(profile_id="second", registry_path=registry, profile_registry_path=graph_registry)
        self.assertEqual(actual.registry.max_matches_per_turn, 2)
        self.assertEqual(actual.rules[0].scenario_name, "Try again")
        self.assertEqual((self.root / "shared/rules.yml").read_bytes(), original_registry)
        self.assertEqual(shared_feature.read_bytes(), original_feature)
        self.assertEqual(GraphResources(self.root, "first").items["rules"]["recover"].text, original_feature.decode("utf-8"))
        inherited = state.items["prompts"]["response-style"]
        self.write(inherited.path, "Package-wide text.")
        changed = GraphResources(self.root, "first").items["prompts"]["response-style"]
        self.assertEqual((changed.origin, changed.registration, changed.text), (PACKAGE, CORE, "Package-wide text."))
        self.write("profiles/first/prompts/registry.yml", yaml.safe_dump({
            "schemaVersion": 1, "rulePrompts": {"ask-again-recover": {"prompt": "external-only", "role": "user"}},
        }))
        state = GraphResources(self.root, "first")
        self.assertTrue(any("rulePrompts.ask-again-recover" in issue and "unknown_reference" in issue for issue in state.issues))
        self.graphs["first"]["promptRegistryFile"] = "external/missing.yml"
        self.write("config.yml", yaml.safe_dump({"knowledgeGraph": {"profiles": self.graphs}}))
        state = GraphResources(self.root, "first")
        self.assertTrue(any("external/missing.yml" in issue for issue in state.issues))
        self.assertFalse(state.can_customize("prompts", state.items["prompts"]["response-style"]))

    def test_fresh_base_explicit_empty_step_and_scoped_conditions(self):
        path = "profiles/first/prompts/registry.yml"
        self.write(path, yaml.safe_dump({
            "schemaVersion": 1, "systemPrompt": "response-style", "steps": {"starterSuggestions": []},
        }))
        state = GraphResources(self.root, "first")
        self.assertEqual(state.issues, [])
        self.assertEqual(state.system_prompt, "response-style")
        self.assertEqual(state.steps["chat"], [])
        self.assertTrue(state.steps["toolCallingProbe"])
        self.assertEqual(state.rule_prompts, {})

        revision = state.digest.hexdigest()
        entry = {"step": "chat", "role": "user", "position": 0, "when": "queryHandoffPending"}
        with self.assertRaises(FormError):
            state.save("prompts", "new-note", revision, "Describe {{model_task}}.", self.identity,
                       create=True, workflow=entry)
        entry["when"] = "requiredToolUse"
        state.save("prompts", "new-note", revision, "Describe {{model_task}}.", self.identity,
                   create=True, workflow=entry)
        saved = yaml.safe_load((self.root / path).read_bytes())
        validate_prompt_registry(saved, overlay=True)
        self.assertEqual(saved["prompts"]["new-note"]["variables"], ["model_task"])
        self.assertEqual(saved["steps"], {"starterSuggestions": [], "chat": [
            {"prompt": "new-note", "role": "user", "when": "requiredToolUse"}]})
        updated = GraphResources(self.root, "first")
        with self.assertRaisesRegex(FormError, "unavailable_variable"):
            updated.save("prompts", "new-note", updated.digest.hexdigest(), "{{completion_reason}}", self.identity)

    def test_file_shared_across_registries_is_forked_for_the_edited_graph(self):
        directory = "profiles/shared"
        for key, other in (("first", "editor-note"), ("second", "reader-note")):
            registry = f"{directory}/{key}.yml"
            self.graphs[key]["promptRegistryFile"] = registry
            self.write(registry, yaml.safe_dump({
                "schemaVersion": 1, "prompts": {other: {"file": "shared.md"}}}))
        config = {"knowledgeGraph": {"profiles": self.graphs},
                  "assistant": {"modelBrokers": {"external": {"label": "External"}}}}
        self.write("config.yml", yaml.safe_dump(config))
        self.write(f"{directory}/shared.md", "Common instructions.")
        state = GraphResources(self.root, "first")
        state.save("prompts", "editor-note", state.digest.hexdigest(), "Only for this graph.", self.identity)
        self.assertEqual(GraphResources(self.root, "second").items["prompts"]["reader-note"].text, "Common instructions.")
        self.assertEqual(GraphResources(self.root, "first").items["prompts"]["editor-note"].text, "Only for this graph.")
