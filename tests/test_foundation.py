"""Verify the wheel consumer and the public boundary using only synthetic credentials."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

import yaml
from lodeon_model_runtime.wire import effective_limits, validate_payload
from lodeon_customizer.authoring_prompts import authoring_system_prompt
from lodeon_customizer.configuration import config_revision, data_directory, initialize
from lodeon_customizer.errors import FormError
from lodeon_customizer.model_form import FIELDS, key_revision, save_model, values_for
from lodeon_customizer.execution import execute_model
from lodeon_customizer.profiles import ConfigError, LocalModels
from lodeon_customizer.authoring_model import claim_review, generate_review, invoke_personal, prepare_review
from lodeon_customizer.authoring_selection import available_models
from lodeon_customizer.grants import Grants
from lodeon_customizer.profile_authoring import prepare_question_authoring
from qa_credentials import MODEL_FAILURE_KEY as SENTINEL
from lodeon_customizer.profile_workspace import snapshot
from lodeon_customizer.query_builder_assistance import prepare_query_authoring
from lodeon_customizer.query_builder_page import handle as handle_authoring
from lodeon_customizer.questions_assistance import prepare_questions_assistance

SERVICE = UUID("866af3ff-f622-48e6-8660-25e10bac2fec")
CALL = dict(
    operation_id="op",
    connection_id="connection",
    call_id="call",
    messages=[{"role": "user", "content": "Hello"}],
    tools=[],
    generation={},
    bounds={"maxInputCharacters": 2048, "maxOutputTokens": 16, "modelRequestTimeoutSeconds": 10},
)


class FoundationTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        initialize(self.root)
        self.ollama = self.config("local-gemma", {
            "label": "Local Gemma", "provider": "ollama", "model": "gemma4:12b",
            "baseURLEnv": "OLLAMA_BASE_URL", "generation": {"temperature": 0},
            "limits": {"maxOutputTokens": 256, "modelRequestTimeoutSeconds": 90},
            "access": {"allowedGroups": ["staff"]},
        })
        self.keyed = self.config("personal-sonnet", {
            "label": "Personal Sonnet", "provider": "anthropic", "model": "claude-sonnet",
            "baseURL": "https://api.anthropic.com", "apiKeyEnv": "PERSONAL_ANTHROPIC_API_KEY",
        })

    def config(self, model_id, profile):
        profile["promptCaching"] = {"enabled": False, "retention": "default"}
        path = self.root / (model_id + ".yml")
        path.write_text(yaml.safe_dump({"assistant": {
            "defaultModel": model_id, "modelProfiles": {model_id: profile},
        }}))
        return path

    def test_new_package_preserves_existing_gitignore_and_manifest(self):
        folder = self.root / "Other Package"
        folder.mkdir()
        ignore = folder / ".gitignore"
        ignore.write_text("owner-file\n!.env")
        identity = initialize(folder)
        manifest = folder / "lodeon.package.yml"
        self.assertEqual(yaml.safe_load(manifest.read_bytes()), {
            "schemaVersion": 1, "id": "local/other-package", "version": "0.1.0",
        })
        self.assertFalse((folder / "models").exists())
        protected = ignore.read_text()
        self.assertIn("owner-file\n!.env\n.env\n", protected)
        manifest.write_text("schemaVersion: 1\nid: test/owner\nversion: 2.0.0\n")
        self.assertEqual(initialize(folder), identity)
        self.assertEqual(ignore.read_text(), protected)
        self.assertEqual(yaml.safe_load(manifest.read_bytes())["id"], "test/owner")

    def test_private_configuration_and_strict_projection(self):
        ollama = LocalModels.load(
            self.ollama, SERVICE, {"OLLAMA_BASE_URL": "http://127.0.0.1:11434"}
        )
        keyed = LocalModels.load(
            self.keyed, SERVICE, {"PERSONAL_ANTHROPIC_API_KEY": SENTINEL}
        )
        self.assertEqual(ollama.catalog([])["models"], [])
        for models, private_values in [
            (ollama, ["127.0.0.1", "OLLAMA_BASE_URL", "gemma4:12b"]),
            (keyed, [SENTINEL, "PERSONAL_ANTHROPIC_API_KEY", "api.anthropic.com", "claude-sonnet"]),
        ]:
            catalog = models.catalog(models.profile_ids)
            self.assertEqual(len(catalog["models"]), 1)
            self.assertTrue(all(value not in json.dumps(catalog) for value in private_values))
            catalog["models"][0]["limits"]["apiKey"] = SENTINEL
            with self.assertRaisesRegex(ValueError, "^invalid_request$"):
                validate_payload("catalog", catalog)

    def test_configuration_uses_core_schema_and_model_file(self):
        path = self.root / "config.yml"
        path.write_text("assistant: {enabled: true, modelProfiles: {}}\nknowledgeGraph: {}\n")
        self.assertEqual(LocalModels.load(path, SERVICE).profile_ids, ())
        path.write_text("assistant: {unsupportedField: true}\n")
        with self.assertRaises(ConfigError):
            LocalModels.load(path, SERVICE)
        models = LocalModels.load(self.keyed, SERVICE)
        env_path = self.root / ".env"
        for key in [SENTINEL, "rotated-test-value"]:
            env_path.write_text("PERSONAL_ANTHROPIC_API_KEY=" + key + "\n")
            request = models.prepare("personal-sonnet", {}, CALL["bounds"], CALL["messages"], [])
            self.assertEqual(request.kwargs["api_key"], key)
        env_path.unlink()
        with self.assertRaisesRegex(ConfigError, "^missing_local_setting$"):
            models.prepare("personal-sonnet", {}, CALL["bounds"], CALL["messages"], [])

    def test_form_edits_preserve_yaml_and_detect_a_stale_form(self):
        path = self.ollama
        path.write_text("# Personal configuration\n" + path.read_text())
        key = "local-gemma"
        original = yaml.safe_load(path.read_bytes())["assistant"]["modelProfiles"][key]
        fields = dict.fromkeys(FIELDS, "")
        fields.update({k: str(v) for k, v in values_for(key, original, key).items()})
        fields.update(revision=config_revision(path, path.read_bytes()), temperature="0.65")
        def check(candidate):
            return LocalModels.load(candidate, SERVICE)

        _, models = save_model(path, fields, check)
        self.assertEqual(models.catalog(models.profile_ids)["models"][0]["generation"]["temperature"], 0.65)
        self.assertIn("# Personal configuration", path.read_text())
        saved = path.read_bytes()
        with self.assertRaisesRegex(ConfigError, "config_changed"):
            save_model(path, fields, check)
        self.assertEqual(saved, path.read_bytes())
        fields.update(revision=config_revision(path, saved), temperature="")
        _, models = save_model(path, fields, check)
        self.assertNotIn("temperature", models.catalog(models.profile_ids)["models"][0]["generation"])
        stored = yaml.safe_load(path.read_bytes())["assistant"]["modelProfiles"][key]
        for name in ("access", "baseURLEnv", "limits", "promptCaching"):
            self.assertEqual(stored[name], original[name])
        fields.update(revision=config_revision(path, path.read_bytes()), endpoint="http://localhost:11435")
        save_model(path, fields, check)
        stored = yaml.safe_load(path.read_bytes())["assistant"]["modelProfiles"][key]
        self.assertEqual(stored["baseURL"], fields["endpoint"])
        self.assertNotIn("baseURLEnv", stored)

    def test_create_keyed_profile_and_rotate_credential_without_exposing_it(self):
        path = self.root / "config.yml"
        path.write_text("assistant: {modelProfiles: {}}\n")
        env = self.root / ".env"
        env.write_text("# Retain unrelated settings\nOTHER=ok\n")
        form = dict.fromkeys(FIELDS, "")
        form.update(values_for("", {}, None), label="Research model", provider="anthropic", model="test",
                    topP="0.8", credential="personal", secret=SENTINEL, keyRevision=key_revision(env),
                    default="on", revision=config_revision(path, path.read_bytes()))
        def check(candidate):
            return LocalModels.load(candidate, SERVICE)
        key, models = save_model(path, form, check)
        self.assertEqual(models.default_model, key)
        self.assertEqual(models.prepare(key, {"topP": 0.8}, CALL["bounds"], CALL["messages"], []).kwargs["api_key"], SENTINEL)
        content = path.read_bytes()
        self.assertNotIn(SENTINEL.encode(), content)
        form["revision"] = config_revision(path, content)
        with self.assertRaises(FormError):
            save_model(path, form, check)
        self.assertEqual(path.read_bytes(), content)
        form.update(original=key, id=key, secret="rotated-'token")
        with self.assertRaisesRegex(ConfigError, "config_changed"):
            save_model(path, form, check)
        self.assertEqual(path.read_bytes(), content)
        form["keyRevision"] = key_revision(env)
        _, reloaded = save_model(path, form, check)
        req = reloaded.prepare(key, {"topP": 0.8}, CALL["bounds"], CALL["messages"], [])
        self.assertEqual(req.kwargs["api_key"], form["secret"])
        self.assertIn("# Retain unrelated settings\nOTHER=ok", env.read_text())
        self.assertEqual(path.read_bytes(), content)
        self.assertNotIn(form["secret"], json.dumps(reloaded.targets({key})))

        # If publishing config.yml fails after staging the new key, keep the working pair.
        original_env = env.read_bytes()
        form.update(keyRevision=key_revision(env), secret="failed-rotation")
        replace = os.replace
        def fail_config(source, target):
            if target == path:
                raise OSError("config write failed")
            return replace(source, target)
        with patch("os.replace", side_effect=fail_config), self.assertRaises(OSError):
            save_model(path, form, check)
        self.assertEqual(env.read_bytes(), original_env)
        self.assertEqual(path.read_bytes(), content)

    def test_default_data_folder_has_the_application_filename(self):
        with patch("pathlib.Path.home", return_value=self.root), patch.dict(
            "os.environ", XDG_DATA_HOME=str(self.root), LOCALAPPDATA=str(self.root)
        ):
            self.assertEqual(data_directory().parts[-2:], ("LODEON-Customizer", "data"))

    def test_keyed_completion_and_safe_failure(self):
        models = LocalModels.load(
            self.keyed, SERVICE, {"PERSONAL_ANTHROPIC_API_KEY": SENTINEL}
        )
        message = {
            "content": "ok",
            "reasoning": "private reasoning",
            "tool_calls": [
                {"id": "tool-1", "function": {"name": "lookup", "arguments": '{"q":"item"}'}}
            ],
        }
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason="tool_use")],
            usage={"completion_tokens": 2},
        )
        with patch("lodeon_customizer.execution._call_provider", return_value=response) as provider:
            result = execute_model(models, "personal-sonnet", **CALL)
            self.assertEqual(provider.call_args.args[0]["api_key"], SENTINEL)
            self.assertEqual(
                result["completion"],
                {
                    "content": "ok",
                    "finishReason": "tool_calls",
                    "usage": {"outputTokens": 2},
                    "toolCalls": [{"id": "tool-1", "name": "lookup", "arguments": {"q": "item"}}],
                },
            )
            provider.side_effect = RuntimeError("invalid api key " + SENTINEL)
            failure = execute_model(models, "personal-sonnet", **CALL)
            self.assertEqual(failure["error"], {"code": "assistant.model.credentials_rejected"})
            self.assertNotIn(SENTINEL, json.dumps(failure))
            validate_payload("result", failure)
            with self.assertRaises(ValueError):
                validate_payload("result", {**result, "error": failure["error"]})

    def test_query_builder_suggestions_resolve_only_supplied_terms_and_select_lookups(self):
        ontology = {"classes": [{"iri": "urn:Item", "label": "Item"}],
                    "properties": [{"iri": "urn:title", "label": "Title", "kind": "literal"}]}
        fields = {"suggestion": "paths", "profile": {}, "model": "local-gemma", "question": "What is the title?"}
        candidate = {"label": "Title", "guidance": "Find the item title.", "from": "c1", "to": "v1", "predicates": ["p1"]}
        query = "SELECT ?uri WHERE { ?item $property ?uri }"
        paths = prepare_query_authoring(fields, ontology)
        path, = paths.decode([json.dumps({"paths": [candidate], "existing": []})])["paths"]
        self.assertEqual((path["path"], path["from"]["iri"], path["literal"]), (["urn:title"], "urn:Item", True))
        with self.assertRaises(FormError):
            paths.decode([json.dumps({"paths": [{**candidate, "predicates": ["unknown"]}], "existing": []})])
        fields.update(suggestion="setting", kind="datasource", entry={"id": "item-title"})
        lookup = prepare_query_authoring(fields, ontology)
        with self.assertRaises(FormError):
            lookup.decode([json.dumps({"queryString": "ASK {} # SELECT"})])
        self.assertEqual(lookup.decode([json.dumps({"queryString": query})]), {"values": {"queryString": query}})

        item = {"id": "item", "iri": "urn:Item", "label": "Item"}
        title = {"id": "title", "source": "item", "path": "urn:title", "label": "Title"}
        other = {"id": "unrelated", "iri": "urn:Other", "label": "Unrelated class"}
        other_path = {"id": "other-path", "source": "unrelated", "path": "urn:other-property"}
        ontology["classes"].append(other)
        ontology["properties"].append({"iri": "urn:other-property", "label": "Unrelated predicate"})
        fields["profile"] = {"classes": [item, other], "properties": [title, other_path]}
        for setting, entry in (("class", item), ("property", title)):
            task = prepare_query_authoring({**fields, "kind": setting, "entry": {**entry, "busy": True}}, ontology)
            payload = json.loads(task.inputs[0][1])
            self.assertEqual(payload["entry"], entry)
            self.assertNotIn("existingPaths", payload)
            for private in ("unrelated", "urn:Other", "urn:other-property"):
                self.assertNotIn(private, task.inputs[0][1])
        self.assertEqual(payload["classes"], [item])
        self.assertEqual(payload["predicates"], [ontology["properties"][0]])

    def test_question_authoring_shares_only_the_wording_needed_for_each_action(self):
        graph = {"label": "Catalogue", "sparql": {"endpoint": "https://example.test/private", "method": "GET"}}
        (self.root / "config.yml").write_text(yaml.safe_dump({"knowledgeGraph": {"profiles": {"catalogue": graph}}}))
        state = {"key": "catalogue", "graph": graph, "questions": [
            {"wording": "Which titles are recorded?", "reference": SENTINEL, "guidance": SENTINEL,
             "metadata": {"benchmark": {"expectedMention": [SENTINEL]}}}]}
        task = prepare_questions_assistance(self.root, state, {"suggestion": "questions"})
        self.assertEqual(json.loads(task.inputs[0][1]), {
            "graph": {"label": "Catalogue"}, "existingQuestions": ["Which titles are recorded?"],
            "classes": [], "paths": []})
        task = prepare_questions_assistance(self.root, state, {"suggestion": "expectation", "wording": "Who wrote it?",
                                                               "guidance": "Identify the author."})
        self.assertEqual(json.loads(task.inputs[0][1]), {
            "graph": {"label": "Catalogue"}, "wording": "Who wrote it?", "guidance": "Identify the author."})

    def test_graph_authoring_sends_registered_instructions_and_separate_author_inputs(self):
        models = LocalModels.load(self.ollama, SERVICE, {"OLLAMA_BASE_URL": "http://localhost:11434"})
        fields = {"model": "local-gemma", "question": "Who owns the item?",
                  "vocabulary": '[{"id": "owner", "label": "Owner"}]', "guidance": "Use the owner relation."}
        suggestion = {"steps": ["owner"], "label": "Item owners", "guidance": "Follow the owner relation."}
        query = "SELECT ?item ?owner WHERE { ?item <urn:owner> ?owner }"
        responses = [SimpleNamespace(choices=[SimpleNamespace(message={"content": text})])
                     for text in (json.dumps(suggestion), query, query)]
        server = SimpleNamespace(models=models, grants=Grants(None, models.profile_ids))
        model, = available_models(server)
        requests = {}
        scope = (self.root, "graph", "revision", models.revision)
        reviewed = []
        with patch("lodeon_customizer.execution._call_provider", side_effect=responses) as provider:
            for action in ("suggest-path", "model-check"):
                task = prepare_question_authoring({**fields, "suggestion": action})
                preview = prepare_review(requests, scope, model, task)
                token = preview["requestId"]
                self.assertEqual(provider.call_count, len(reviewed))
                reviewed.extend(call["messages"] for call in preview["calls"])
                with self.assertRaises(FormError):
                    claim_review(requests, scope, token, "another-model")
                request = claim_review(requests, scope, token, model)
                with self.assertRaises(FormError):
                    claim_review(requests, scope, token, model)
                result = generate_review(request, lambda messages: invoke_personal(models, model["id"], messages, token),
                                         lambda: None)
                self.assertEqual(result.pop("model"), preview["model"])
                if action == "suggest-path":
                    self.assertEqual(result["steps"], ["owner"])
                else:
                    self.assertEqual(result, {"baseline": query, "guided": query})
            self.assertEqual([call.args[0]["messages"] for call in provider.call_args_list], reviewed)
        inputs = fields["question"] + "\n\nVocabulary:\n" + fields["vocabulary"]
        for call, action, user_text in zip(provider.call_args_list, ("suggest-path", "model-check", "model-check"),
                                           (inputs, inputs, inputs + "\n\nGuidance:\n" + fields["guidance"]), strict=True):
            self.assertEqual(call.args[0]["messages"], [
                {"role": "system", "content": authoring_system_prompt(action)},
                {"role": "user", "content": user_text},
            ])
        self.assertNotEqual(authoring_system_prompt("suggest-path"), authoring_system_prompt("model-check"))

    def test_authoring_request_is_revoked_by_switch_cancel_and_changed_package(self):
        models = LocalModels.load(self.ollama, SERVICE, {"OLLAMA_BASE_URL": "http://localhost:11434"})
        server = SimpleNamespace(data=self.root, models=models, grants=Grants(None, models.profile_ids),
                                 authoring_requests={}, authoring_choices={},
                                 settings_lock=RLock(), folder_warning="")
        handler = SimpleNamespace(path="/graphs/query-builder/test", command="POST", server=server,
                                  _reply=lambda status, data: (status, data))
        config = self.root / "config.yml"
        config.write_text("knowledgeGraph: {profiles: {test: {label: Test}}}\n")
        original = config.read_bytes()
        revision = snapshot(self.root, "test")["revision"]

        def post(action, **fields):
            with patch("lodeon_customizer.graph_authoring_page.submission",
                       return_value={"action": action, "revision": revision, **fields}):
                return handle_authoring(handler)

        def prepare():
            status, data = post("prepare", model="local-gemma", suggestion="model-check", question="What is its title?",
                                vocabulary="[]", guidance="Use the title.", records=SENTINEL, reference=SENTINEL)
            self.assertEqual(status, 200)
            self.assertNotIn(SENTINEL, json.dumps(data))
            return data["requestId"]

        with patch("lodeon_customizer.execution._call_provider") as provider:
            token = prepare()
            for model in ("", "local-gemma"):
                self.assertEqual(post("choose-model", model=model)[0], 200)
            self.assertEqual(post("generate", requestId=token)[0], 400)
            status, _ = post("choose-model", model="missing-model")
            self.assertEqual(status, 400)
            token = prepare()
            self.assertEqual(post("generate", requestId=token, messages=[])[0], 400)
            provider.assert_not_called()

            def cancel_during_first_call(kwargs):
                self.assertEqual(post("cancel", requestId=token), (200, {"cancelled": True}))
                return SimpleNamespace(choices=[SimpleNamespace(message={"content": "SELECT * WHERE {}"})])

            provider.side_effect = cancel_during_first_call
            self.assertIn("cancelled", post("generate", requestId=token)[1]["message"])
            self.assertEqual(provider.call_count, 1)
            self.assertEqual(server.authoring_requests, {})
            self.assertEqual(config.read_bytes(), original)
            token = prepare()
            config.write_bytes(original + b"# an independent edit\n")
            self.assertEqual(post("generate", requestId=token)[0], 409)
            self.assertEqual(post("cancel", requestId=token)[0], 200)
            self.assertEqual(server.authoring_requests, {})
            self.assertEqual(provider.call_count, 1)

    def test_bounds_are_enforced_before_provider_execution(self):
        models = LocalModels.load(
            self.ollama, SERVICE, {"OLLAMA_BASE_URL": "http://localhost:11434"}
        )
        bounds = CALL["bounds"]
        self.assertEqual(
            effective_limits(bounds, {"maxOutputTokens": 8}), {**bounds, "maxOutputTokens": 8}
        )
        with patch("lodeon_customizer.execution._call_provider") as provider:
            for changes, code in [
                ({"generation": {}}, "conflict"),
                ({"bounds": {**bounds, "maxOutputTokens": 257}}, "conflict"),
                (
                    {"bounds": {**bounds, "maxInputCharacters": 2}},
                    "assistant.model.context_limit_exceeded",
                ),
                ({"bounds": {**bounds, "baseURL": "invalid"}}, "invalid_request"),
            ]:
                call = {**CALL, "generation": {"temperature": 0}, **changes}
                self.assertEqual(
                    execute_model(models, "local-gemma", **call)["error"]["code"], code
                )
            provider.assert_not_called()


if __name__ == "__main__":
    unittest.main()
