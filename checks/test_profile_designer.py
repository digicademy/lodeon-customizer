"""The source, both artifacts and their registrations survive a normal edit."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import yaml
from rdflib import Graph

from lodeon_customizer.configuration import ConfigError, config_revision, initialize
from lodeon_customizer.graph_form import save_graph
from lodeon_customizer.model_form import FormError
from lodeon_customizer.profile_discovery import ontology_terms
from lodeon_customizer.profile_workspace import save, snapshot


class ProfileDesignerTest(TestCase):
    def test_endpoint_only_then_design_reopen_and_protect_files(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            initialize(root)
            config = root / "config.yml"
            key = save_graph(config, dict(id="", label="My Library", original="", endpoint="https://example.org/sparql",
                             method="GET", description="", schema="", ontologies="", default="on",
                             revision=config_revision(config, config.read_bytes())), {"ontologyFiles": [], "schemaFile": []})
            self.assertEqual(key, "my-library")
            state = snapshot(root, key)
            self.assertFalse(any(path.exists() for path in state["paths"]))
            self.assertFalse(state["readonly"])
            self.assertNotIn("contextFiles", state["graph"])
            source = state["profile"]
            source["classes"].append(dict(id="Book", iri="urn:book", label="Book"))
            source["properties"].append(dict(id="owner", label="Owner", source="Book", kind="iri",
                path={"inverse": {"alternative": ["urn:owns", "urn:holds"]}}))
            revision = save(root, key, state["revision"], source)
            reopened = snapshot(root, key)
            self.assertEqual(reopened["profile"], source)
            graph = yaml.safe_load(config.read_bytes())["knowledgeGraph"]["profiles"][key]
            artifacts = reopened["paths"]
            self.assertEqual(root / graph["contextFiles"]["assistantSchema"], artifacts[1])
            node = yaml.safe_load(config.read_bytes())["nodes"]["sparql"]["profiles"][key]
            self.assertEqual(root / node["configFile"], artifacts[2])
            self.assertEqual(json.loads(artifacts[1].read_bytes())["properties"][0]["path"]["type"], "inverse")
            self.assertTrue(len(Graph().parse(artifacts[2])) > 0)
            with self.assertRaises(ConfigError):
                save(root, key, state["revision"], source)
            original = [p.read_bytes() for p in artifacts]
            source["properties"][0]["target"] = "missing"
            with self.assertRaises(FormError):
                save(root, key, revision, source)
            self.assertEqual([p.read_bytes() for p in artifacts], original)
            artifacts[0].unlink()
            self.assertTrue(snapshot(root, key)["readonly"])

    def test_ontology_declarations_remain_suggestions(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "test.ttl").write_text("@prefix owl: <http://www.w3.org/2002/07/owl#> . "
                                         "<urn:Book> a owl:Class . <urn:title> a owl:DatatypeProperty .")
            suggestions = ontology_terms(root, {"contextFiles": {"ontologies": ["test.ttl"]}})
            self.assertEqual(suggestions["classes"][0]["iri"], "urn:Book")
            self.assertEqual(suggestions["properties"][0]["kind"], "literal")
            self.assertFalse((root / "profiles").exists())
