"""Verify the prompt editor's graph-local changes against the bundled registry."""

import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import yaml

from lodeon_customizer.configuration import ConfigError
from lodeon_customizer.folders import load_folder
from lodeon_customizer.graph_editorial import read_editorial
from lodeon_customizer.graph_resources import GraphResources
from lodeon_customizer.scenario_workspace import save_scenarios, scenario_state
from lodeon_customizer.model_form import FormError
from lodeon_customizer.prompt_workbench import prompt_state, save_prompts


class PromptWorkbenchTest(TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.config = {"knowledgeGraph": {"profiles": {
            key: {"label": key, "sparql": {"endpoint": "https://example.org/query", "method": "POST"}}
            for key in ("one", "two")}}}
        (self.root / "config.yml").write_text(yaml.safe_dump(self.config))
        self.identity, _ = load_folder(self.root)

    def save(self, changes):
        state = prompt_state(self.root, "one")
        return save_prompts(self.root, "one", state["revision"], changes, self.identity)

    def test_connected_step_discloses_only_its_active_wording(self):
        inherited = prompt_state(self.root, "one")["instance"]["systemPrompt"]
        conditional = {"prompt": "evidence", "role": "user", "when": "requiredToolUse"}
        self.save({"wording": {inherited: "Selected base", "evidence": "Selected tool instruction",
                               "another-step": "Only for final synthesis"},
                   "steps": {"chat": [conditional], "finalSynthesis": [{"prompt": "another-step", "role": "system"}]}})
        request = {"step": "chat", "facts": {"requiredToolUse": False}, "ruleId": None,
                   "policy": {"schemaVersion": 1, "systemPrompt": inherited, "steps": {"chat": []}}}
        projected = read_editorial(self.root, "one", "prompt-step", request)
        self.assertEqual(projected["policy"]["steps"], {"chat": [conditional]})
        self.assertEqual(projected["definitions"][inherited]["text"], "Selected base")
        self.assertNotIn("text", projected["definitions"]["evidence"])
        self.assertNotIn("another-step", projected["definitions"])
        request["facts"]["requiredToolUse"] = True
        self.assertEqual(read_editorial(self.root, "one", "prompt-step", request)["definitions"]["evidence"]["text"],
                         "Selected tool instruction")

    def test_inherited_requests_only_read_locally_assigned_step_and_scenario_wording(self):
        state = self.save({"wording": {"force-tool-use": "Required only", "synthesis-final-system": "Final only"}})
        runtime = self.root / "runtime/prompts"
        runtime.mkdir(parents=True, exist_ok=True)
        (runtime / "registry.yml").write_text(yaml.safe_dump({"schemaVersion": 1, "prompts": {
            "router": {"file": "router.md"}, "unassigned": {"file": "unused.md"}}}))
        (runtime / "router.md").write_text("Personal broker guidance")
        (runtime / "unused.md").write_text("Unassigned guidance")
        self.config = yaml.safe_load((self.root / "config.yml").read_text())
        self.config["assistant"] = {"modelBrokers": {"mixed": {
            "label": "Mixed", "router": {"model": "worker", "prompt": "router", "objective": "choose"},
            "members": {"worker": {"routingHint": "research"}},
            "tasks": {"plan": {"strategy": "routed", "candidates": ["worker"], "fallbacks": []}}}}}
        (self.root / "config.yml").write_text(yaml.safe_dump(self.config))
        resources = GraphResources(self.root, "one")
        rule, binding = next((name, row) for name, row in resources.rule_prompts.items()
                             if row["prompt"] == "empty-sparql-result")
        scenario_file = self.root / resources.items["prompts"][binding["prompt"]].path
        scenario_file.parent.mkdir(parents=True, exist_ok=True)
        scenario_file.write_text("After an empty result")

        def definitions(step, assignments, *, base=None, facts=None, scenario=None):
            policy = {"schemaVersion": 1, "systemPrompt": base or state["instance"]["systemPrompt"],
                      "steps": {step: assignments}, "rulePrompts": {rule: binding} if scenario else {}}
            return read_editorial(self.root, "one", "prompt-step",
                                  {"step": step, "facts": facts or {}, "policy": policy, "ruleId": scenario})["definitions"]

        outside = [{"prompt": key, "role": "system"} for key in
                   ("router", "unassigned", "synthesis-final-system", "force-tool-use", binding["prompt"])]
        self.assertEqual(definitions("chat", outside, base="router"), {})
        conditional = {"prompt": "force-tool-use", "role": "system", "when": "requiredToolUse"}
        self.assertNotIn("text", definitions("chat", [conditional])["force-tool-use"])
        self.assertEqual(definitions("chat", [conditional], facts={"requiredToolUse": True})
                         ["force-tool-use"]["text"], "Required only")
        self.assertNotIn(binding["prompt"], definitions("starterSuggestions", [], scenario=rule))
        self.assertEqual(definitions("synthesisContinuation", [], scenario=rule)[binding["prompt"]]["text"],
                         "After an empty result")

    def test_edit_assign_clear_and_inherit_with_separate_probe(self):
        before = prompt_state(self.root, "one")
        base = before["instance"]["systemPrompt"]
        rule = next(iter(before["rulePromptIds"]))
        self.assertNotIn(rule, before["items"])
        system = {"prompt": "citations", "role": "system", "when": "requiredToolUse"}
        user = {"prompt": "citations", "role": "user", "when": "turnToolEventsAvailable"}
        texts = {base: "# Graph Assistant\n\nWork on {{model_task}}.", "citations": "# Citations\n\nShow a source."}
        state = self.save({"wording": texts, "steps": {"chat": [system], "finalSynthesis": [user]}})
        entry = state["items"][base]
        self.assertEqual((entry["origin"], entry["inherited"]["origin"], entry["variables"]),
                         ("Package", "Core", ["model_task"]))
        self.assertEqual(entry["path"], before["items"][base]["destination"])
        self.assertEqual(state["overlay"], {"steps": {"chat": [system], "finalSynthesis": [user]}})
        with self.assertRaises(ConfigError):
            save_prompts(self.root, "one", before["revision"], {"steps": {"chat": []}}, self.identity)
        registry = self.root / state["registry"]
        saved = registry.read_bytes()
        with self.assertRaisesRegex(FormError, "unavailable_variable"):
            self.save({"wording": {"citations": "Only for {{completion_reason}}"}})
        with self.assertRaises(FormError):
            self.save({"wording": {rule: "Replace scenario wording."}})
        with self.assertRaises(FormError):
            self.save({"steps": {"chat": [{"prompt": "citations", "role": "system", "when": "queryHandoffPending"}]}})
        with self.assertRaisesRegex(FormError, "Remove the uses"):
            self.save({"remove": ["citations"]})
        self.assertEqual(registry.read_bytes(), saved)
        self.assertEqual((self.root / state["items"]["citations"]["path"]).read_text(), texts["citations"])

        self.save({"steps": {"finalSynthesis": []}})
        reopened = GraphResources(self.root, "one")
        self.assertEqual(reopened.steps["chat"], [system])
        self.assertEqual(reopened.steps["finalSynthesis"], [])
        fresh = self.save({"systemPrompt": base, "steps": {"chat": None, "finalSynthesis": None},
                           "clearRulePrompts": True})
        self.assertFalse((self.root / ".data/one.detached-scenarios.json").exists())
        effective = GraphResources(self.root, "one")
        self.assertEqual((effective.steps["chat"], effective.rule_prompts), ([], {}))
        self.assertEqual(effective.steps["toolCallingProbe"], before["instance"]["steps"]["toolCallingProbe"])
        self.assertNotIn(rule, fresh["items"])
        with self.assertRaisesRegex(FormError, "available system prompt"):
            self.save({"systemPrompt": rule})
        with self.assertRaisesRegex(FormError, "available prompt"):
            self.save({"steps": {"chat": [{"prompt": rule, "role": "system"}]}})
        restored = self.save({"systemPrompt": None, "remove": [base, "citations"], "steps": {"chat": []}})
        self.assertFalse((self.root / entry["path"]).exists())
        self.assertNotIn("citations", restored["items"])
        self.assertEqual(restored["overlay"], {"steps": {"chat": []}})
        inherited = self.save({"steps": {"chat": None}})
        self.assertEqual(inherited["overlay"], {})
        self.assertEqual(GraphResources(self.root, "one").steps, GraphResources(self.root, "two").steps)

    def test_shared_registry_and_files_keep_sibling_content(self):
        common = "profiles/common/instructions.yml"
        folder = self.root / "profiles/common"
        folder.mkdir(parents=True)
        old = "# Shared instructions"
        (folder / "shared.md").write_text(old)
        (folder / "instructions.yml").write_text(yaml.safe_dump({
            "schemaVersion": 1, "prompts": {"note": {"file": "shared.md"}, "also-note": {"file": "shared.md"}}
        }))
        for graph in self.config["knowledgeGraph"]["profiles"].values():
            graph["promptRegistryFile"] = common
        (self.root / "config.yml").write_text(yaml.safe_dump(self.config))
        original = (folder / "instructions.yml").read_bytes()
        before = prompt_state(self.root, "one")
        self.assertTrue(before["items"]["note"]["sharedRegistration"])
        with self.assertRaises(FormError):
            self.save({"remove": ["note"]})
        after = self.save({"wording": {"note": "# For one graph"}})
        self.assertEqual(after["items"]["note"]["path"], before["items"]["note"]["destination"])
        self.assertEqual(after["items"]["also-note"]["text"], old)
        self.assertEqual(prompt_state(self.root, "two")["items"]["note"]["text"], old)
        self.assertEqual((folder / "instructions.yml").read_bytes(), original)
        self.save({"remove": ["also-note"]})
        self.assertEqual((folder / "shared.md").read_text(), old)
        owned = self.root / after["items"]["note"]["path"]
        with patch("lodeon_customizer.package_write.LocalModels.load", side_effect=ValueError("test rollback")):
            with self.assertRaisesRegex(ValueError, "test rollback"):
                self.save({"remove": ["note"]})
        self.assertEqual(owned.read_text(), "# For one graph")
        self.assertEqual(prompt_state(self.root, "one")["items"]["note"]["text"], "# For one graph")

    def test_scenario_only_ownership_follows_the_effective_graph_policy(self):
        state = prompt_state(self.root, "one")
        base = state["instance"]["systemPrompt"]
        rule, binding = next(iter(state["instance"]["rulePrompts"].items()))
        inherited_id = binding["prompt"]
        registry = self.root / "profiles/one/registry.yml"
        registry.parent.mkdir(parents=True)
        path = registry.parent / "scenario.md"
        path.write_text("# Scenario instructions")
        self.config["knowledgeGraph"]["profiles"]["one"]["promptRegistryFile"] = "profiles/one/registry.yml"
        (self.root / "config.yml").write_text(yaml.safe_dump(self.config))
        registry.write_text(yaml.safe_dump({
            "schemaVersion": 1, "prompts": {"scenario-note": {"file": "scenario.md"}},
            "rulePrompts": {rule: {"prompt": "scenario-note", "role": "system"}},
        }))
        state = prompt_state(self.root, "one")
        self.assertNotIn("scenario-note", state["items"])
        self.assertNotIn(inherited_id, state["items"])
        with patch("lodeon_customizer.package_write.LocalModels.load", side_effect=ValueError("test rollback")):
            with self.assertRaisesRegex(ValueError, "test rollback"):
                self.save({"systemPrompt": base, "clearRulePrompts": True})
        self.assertFalse((self.root / ".data/one.detached-scenarios.json").exists())
        cleared = self.save({"systemPrompt": base, "clearRulePrompts": True})
        self.assertNotIn("scenario-note", cleared["items"])
        self.assertNotIn(inherited_id, cleared["items"])
        self.assertEqual(path.read_text(), "# Scenario instructions")
        stored = yaml.safe_load(registry.read_bytes())
        self.assertEqual(stored["prompts"]["scenario-note"], {"file": "scenario.md"})
        self.assertNotIn("rulePrompts", stored)
        scenarios = scenario_state(self.root, "one")
        scene = next(scene for feature in scenarios["features"] for scene in feature["scenarios"] if scene["id"] == rule)
        note = next(row for row in scene["retainedInstructions"] if row["id"] == "scenario-note")
        self.assertFalse(note["active"])
        save_scenarios(self.root, "one", scenarios["revision"], {"instructions": {rule: {
            "id": note["id"], "role": note["role"], "active": False, "text": "# Revised inactive note"}}}, self.identity)
        self.assertEqual(path.read_text(), "# Revised inactive note")
        self.assertFalse(GraphResources(self.root, "one").rule_prompts)
        self.assertNotIn("scenario-note", prompt_state(self.root, "one")["items"])
        stored["steps"] = {"chat": [{"prompt": "scenario-note", "role": "system"}]}
        registry.write_text(yaml.safe_dump(stored))
        self.assertIn("scenario-note", prompt_state(self.root, "one")["items"])

        # A published graph can explicitly reuse a dormant instance rule ID in a different role.
        registry.write_text(yaml.safe_dump({"schemaVersion": 1, "systemPrompt": inherited_id}))
        editorial = prompt_state(self.root, "one")
        self.assertEqual(editorial["issues"], [])
        self.assertIn(inherited_id, editorial["items"])
        self.assertNotIn(inherited_id, editorial["rulePromptIds"])
        inherited = self.save({"systemPrompt": None})
        self.assertNotIn(inherited_id, inherited["items"])
        self.assertIn(inherited_id, inherited["rulePromptIds"])
        other_registry = self.root / "profiles/two/registry.yml"
        other_registry.parent.mkdir(parents=True)
        other_registry.write_text(yaml.safe_dump({"schemaVersion": 1, "rulePrompts": {rule: binding}}))
        self.config["knowledgeGraph"]["profiles"]["two"]["promptRegistryFile"] = "profiles/two/registry.yml"
        (self.root / "config.yml").write_text(yaml.safe_dump(self.config))
        before = prompt_state(self.root, "two")
        after = save_prompts(self.root, "two", before["revision"], {"systemPrompt":base, "clearRulePrompts":True}, self.identity)
        self.assertNotIn(inherited_id, after["items"])
        self.assertFalse((self.root / ".data/two.detached-scenarios.json").exists())

    def test_incomplete_package_keeps_existing_references_and_files(self):
        state = self.save({"wording": {"note": "# Original"}, "steps": {
            "finalSynthesis": [{"prompt": "note", "role": "system"}]}})
        original = self.root / state["items"]["note"]["path"]
        registry = self.root / state["registry"]
        overlay = yaml.safe_load(registry.read_bytes())
        overlay["steps"]["chat"] = [{"prompt": "unpublished", "role": "system"}]
        registry.write_text(yaml.safe_dump(overlay))
        config = yaml.safe_load((self.root / "config.yml").read_bytes())
        config["knowledgeGraph"]["profiles"]["two"]["promptRegistryFile"] = str(
            (registry.parent / "unpublished.yml").relative_to(self.root))
        (self.root / "config.yml").write_text(yaml.safe_dump(config))
        before = prompt_state(self.root, "one")
        self.assertTrue(before["issues"])
        self.assertTrue(before["items"]["note"]["sharedFile"])
        with self.assertRaisesRegex(FormError, "Remove the uses"):
            self.save({"remove": ["note"]})
        with self.assertRaisesRegex(FormError, "unknown_reference"):
            self.save({"wording": {"note": "# Invalid draft"}})
        self.assertEqual(original.read_text(), "# Original")
        self.assertFalse((self.root / before["items"]["note"]["destination"]).exists())
        fork = self.save({"wording": {"note": "# First edit"}, "steps": {"chat": None}})
        again = self.save({"wording": {"note": "# Second edit"}})
        self.assertEqual(original.read_text(), "# Original")
        self.assertEqual((self.root / fork["items"]["note"]["path"]).read_text(), "# First edit")
        self.assertEqual(again["items"]["note"]["text"], "# Second edit")
