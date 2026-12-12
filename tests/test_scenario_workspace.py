"""Round-trip graph-local scenarios through the same feature and prompt registries as Core."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import yaml
from assistant.followups.registry import load_followup_rules

from lodeon_customizer.configuration import ConfigError, resource_paths
from lodeon_customizer.files_catalog import catalog
from lodeon_customizer.folders import load_folder
from lodeon_customizer.graph_resources import GraphResources
from lodeon_customizer.model_form import FormError
from lodeon_customizer.prompt_workbench import prompt_state, save_prompts
from lodeon_customizer.scenario_workspace import save_scenarios, scenario_state


class ScenarioWorkspaceTest(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        graphs = {key: {"label": key, "sparql": {"endpoint": "https://example.org/query", "method": "GET"}}
                  for key in ("first", "second")}
        self.write("config.yml", yaml.safe_dump({"knowledgeGraph": {"profiles": graphs}}))
        self.identity, _ = load_folder(self.root)
        self.state = scenario_state(self.root, "first")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def save(self, changes):
        self.state = save_scenarios(self.root, "first", self.state["revision"], changes, self.identity)

    def feature(self, key):
        return next(f for f in self.state["features"] if f["id"] == key)

    def test_feature_rename_gherkin_and_inline_binding_survive_disable_and_restore(self):
        key = "tool-call-retry"
        base = self.feature(key)
        before = base["scenarios"][0]
        self.assertEqual(before["group"], "Required tool use")
        self.assertTrue(before["instruction"]["active"])
        old = before["source"]
        text = base["text"].replace("Feature: Runtime tool-call retry follow-ups", "Feature: Research recovery")
        self.save({"features": {key: text}})
        first = self.feature(key)["scenarios"][0]
        self.assertNotEqual(first["id"], before["id"])
        self.assertEqual(first["inherited"]["source"], old)
        self.assertEqual(first["instruction"]["id"], before["instruction"]["id"])
        instruction = {"text": "Check the {{model_task}} request.", "role": "user"}
        self.save({"instructions": {first["id"]: instruction}})
        prompt = self.feature(key)["scenarios"][0]["instruction"]
        self.assertEqual(prompt["role"], "user")
        self.assertNotIn(prompt["id"], prompt_state(self.root, "first")["items"])
        self.assertNotIn(prompt["id"], GraphResources(self.root, "second").items["prompts"])
        order = self.state["order"]
        self.save({"order": [fid for fid in order if fid != key], "limits": {"maxMatchesPerTurn": 3, "oncePerRulePerTurn": False}})
        disabled = self.feature(key)["scenarios"][0]["instruction"]
        self.assertEqual((disabled["id"], disabled["role"], disabled["active"]), (prompt["id"], "user", False))
        self.save({"order": [key, *(fid for fid in order if fid != key)]})
        self.assertTrue(self.feature(key)["scenarios"][0]["instruction"]["active"])
        registry = GraphResources(self.root, "first").graph["followupRegistryFile"]
        core, _ = resource_paths()
        loaded = load_followup_rules(profile_id="first", registry_path=core.parent / "runtime/followups/registry.yml",
                                     profile_registry_path=self.root / registry)
        self.assertEqual(loaded.rules[0].id, first["id"])
        self.assertEqual(loaded.registry.max_matches_per_turn, 3)
        self.save({"features": {key: None}, "instructions": {before["id"]: "inherit"}})
        restored = self.feature(key)
        self.assertFalse(restored["local"])
        self.assertEqual(restored["scenarios"][0]["instruction"]["text"], before["instruction"]["text"])
        self.assertFalse((self.root / prompt["path"]).exists())

    def test_atomic_validation_of_feature_and_instruction_and_external_changes(self):
        original = (self.root / "config.yml").read_bytes()
        feature = self.feature("empty-sparql-result")
        sid = feature["scenarios"][0]["id"]
        with self.assertRaises(FormError):
            self.save({"features": {feature["id"]: feature["text"]}, "instructions": {sid:
                       {"text": "Invalid {{unsupported}}.", "role": "system"}}})
        rules = self.feature("tool-call-retry")
        ambiguous = rules["text"].replace(rules["scenarios"][0]["title"], "New research request")
        with self.assertRaisesRegex(FormError, "Rename the scenario"):
            self.save({"features": {rules["id"]: ambiguous}})
        self.assertEqual(original, (self.root / "config.yml").read_bytes())
        self.assertFalse((self.root / "profiles").exists())
        self.write("config.yml", original.decode() + "\n")
        with self.assertRaises(ConfigError):
            self.save({"features": {feature["id"]: feature["text"]}})

    def test_dormant_wording_stays_in_scenarios_until_explicitly_assigned(self):
        key = "empty-sparql-result"
        sid = self.feature(key)["scenarios"][0]["id"]
        self.save({"instructions": {sid: {"text": "Graph wording.", "role": "user"}}})
        pid = self.feature(key)["scenarios"][0]["instruction"]["id"]
        prompts = prompt_state(self.root, "first")
        save_prompts(self.root, "first", prompts["revision"], {
            "systemPrompt": prompts["instance"]["systemPrompt"], "clearRulePrompts": True}, self.identity)
        self.state = scenario_state(self.root, "first")
        scene = self.feature(key)["scenarios"][0]
        self.assertIsNone(scene["instruction"])
        self.assertIn((pid, "user"), [(note["id"], note["role"]) for note in scene["retainedInstructions"]])
        note = {"id": pid, "role": "system", "text": "Reviewed wording.", "active": False}
        self.save({"instructions": {sid: note}})
        self.assertNotIn(sid, GraphResources(self.root, "first").rule_prompts)
        self.assertNotIn(pid, prompt_state(self.root, "first")["items"])
        self.save({"instructions": {sid: dict(note, active=True)}})
        self.assertEqual(self.feature(key)["scenarios"][0]["instruction"]["text"], note["text"])
        self.save({"instructions": {sid: None}})
        self.assertNotIn(pid, GraphResources(self.root, "first").items["prompts"])

    def test_files_opens_inactive_instruction_and_its_other_registered_use(self):
        key = "tool-call-retry"
        sid = self.feature(key)["scenarios"][0]["id"]
        self.save({"instructions": {sid: {"text": "Personal retry.", "role": "user"}}})
        note = self.feature(key)["scenarios"][0]["instruction"]
        self.save({"order": [fid for fid in self.state["order"] if fid != key]})
        r = GraphResources(self.root, "first")
        self.assertNotIn(sid, r.scenario_locations)
        path = Path(r.graph["promptRegistryFile"]).with_name("second.yml").as_posix()
        self.write(path, yaml.safe_dump({"schemaVersion": 1, "prompts": {
            "shared-wording": {"file": r.items["prompts"][note["id"]].entry["file"]}}}))
        config = yaml.safe_load((self.root / "config.yml").read_bytes())
        config["knowledgeGraph"]["profiles"]["second"]["promptRegistryFile"] = path
        self.write("config.yml", yaml.safe_dump(config))
        use = catalog(self.root)[0][note["path"]]
        self.assertEqual(use.kind, "Rule instruction")
        self.assertEqual(use.owners, {"first", "second"})
        self.assertEqual(set(use.editors), {
            f'/graphs/scenarios/first?feature={key}&scenario=0&instruction={note["id"]}',
            "/graphs/prompts/second?id=shared-wording"})

    def test_sibling_registries_files_and_query_templates_are_preserved(self):
        config = yaml.safe_load((self.root / "config.yml").read_bytes())
        for graph in config["knowledgeGraph"]["profiles"].values():
            graph["followupRegistryFile"] = "shared/features.yml"
        self.write("config.yml", yaml.safe_dump(config))
        feature = ('Feature: Resolve\n  This is shared.\n\n  Scenario: Lookup\n'
                   '    Given the last tool call is "search_entities"\n    When follow-ups are evaluated\n'
                   '    Then bind query variable "name" from last tool argument "label"\n'
                   '    And execute tool "run_sparql" with query template "queries/lookup.sparql"\n')
        query = 'SELECT ?s WHERE { ?s ?p {{ name | sparql_string }} }'
        self.write("shared/queries/lookup.sparql", query)
        self.write("shared/lookup.feature", feature)
        registry = {"schemaVersion": 1, "chain": ["lookup"], "rules": {"lookup": {"file": "lookup.feature"}},
                    "limits": {"maxMatchesPerTurn": 1, "oncePerRulePerTurn": True}}
        self.write("shared/features.yml", yaml.safe_dump(registry))
        self.state = scenario_state(self.root, "first")
        self.save({"features": {"lookup": feature.replace("This is shared.", "Only the first graph.")}})
        template = self.state["templates"]["queries/lookup.sparql"]
        self.assertEqual((self.root / template).read_text(), query)
        self.assertEqual((self.root / "shared/lookup.feature").read_text(), feature)
        self.assertEqual(yaml.safe_load((self.root / "shared/features.yml").read_bytes()), registry)
        self.assertEqual(scenario_state(self.root, "second")["order"], ["lookup"])
        self.assertNotEqual(self.feature("lookup")["path"], "shared/lookup.feature")
