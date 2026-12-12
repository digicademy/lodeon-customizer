"""Keep the board palette, model proposals and example checks on the bundled grammar."""

import json
from unittest import TestCase

from lodeon_customizer.scenarios_assistance import example_result, prepare_scenario_assistance, read_scenario, scenario_grammar


def scenario(condition='the last tool status is "success"', action="continue model loop"):
    return f"Scenario: Examine the result\n  Given {condition}\n  When follow-ups are evaluated\n  Then {action}"


class ScenarioAssistanceTest(TestCase):
    def test_every_palette_card_can_be_read_by_core(self):
        values = dict(tool="run_sparql", status="success", count="0", positive="1", phase="tool-loop",
                      task="plan", worker="query", pattern="title", argument="query", value="abc",
                      template="queries/find.sparql", variable="query", error="assistant.tool_call_required")
        for card in scenario_grammar():
            with self.subTest(card=card["id"]):
                step = card["pattern"].format(**values)
                if card["id"] == "scope":
                    step += "\n    | run_sparql |"
                rule = read_scenario(scenario(condition=step) if card["lane"] == "conditions" else scenario(action=step))
                self.assertEqual(len(rule.conditions), 1)
                self.assertEqual(len(rule.actions), 1)

    def test_only_supplied_facts_establish_a_match(self):
        source = scenario("the last tool result has 0 rows")
        self.assertIs(example_result(source, "empty")["match"], True)
        self.assertIs(example_result(source, "rows")["match"], False)
        self.assertIsNone(example_result(source, "error")["match"])
        self.assertIsNone(example_result(scenario('the user message matches "check"'), "rows")["match"])
        self.assertIs(example_result(scenario('the user message matches "check"\n  And story proposals are enabled'), "rows")["match"], False)

    def test_only_valid_suggestions_using_available_templates_reach_the_board(self):
        task = prepare_scenario_assistance(None, {"label": "Archive", "templates": {"queries/find.sparql": "private-package-folder/queries/find.sparql"}},
                                           {"suggestion": "scenario", "goal": "Check empty results.", "creating": True})
        model_input = task.inputs[0][1]
        self.assertIn("queries/find.sparql", model_input)
        self.assertNotIn("private-package-folder", model_input)
        valid = scenario(action='execute tool "run_sparql" with query template "queries/find.sparql"')
        result = task.decode([json.dumps({"suggestions": [
            {"source": valid, "summary": "Use the registered query."}, {"source": valid},
            {"source": valid.replace("find.sparql", "unknown.sparql")}, {"source": "invented behavior"}]})])
        self.assertEqual(result["suggestions"], [{"title": "Examine the result", "source": valid, "summary": "Use the registered query."}])
