"""Ontology edits update only the selected graph's references and new public files."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import yaml

from lodeon_customizer.configuration import ConfigError, config_revision, initialize
from lodeon_customizer.model_form import FormError
from lodeon_customizer.ontology_files import available_ontologies, file_terms, prepare_uploads, save_ontologies

TERMS = b"""@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
<urn:Book> a owl:Class .
<urn:title> a owl:AnnotationProperty ; rdfs:label "Title"@en .
"""


class OntologyFilesTest(TestCase):
    def test_save_order_and_repair_missing_file_without_changing_other_graph_settings(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            initialize(root)
            config = root / "config.yml"
            graph = {"label": "Books", "sparql": {"endpoint": "https://example.org/sparql", "method": "GET"},
                     "contextFiles": {"assistantSchema": "stored.json", "ontologies": ["missing/terms.ttl"]}}
            doc = {"knowledgeGraph": {"defaultProfile": "books", "profiles": {"books": graph}}}
            config.write_text(yaml.safe_dump(doc))
            initial = config_revision(config, config.read_bytes())
            (root / "already.ttl").write_bytes(TERMS)
            uploads = prepare_uploads(root, "books", doc, ["missing/terms.ttl"], [("terms.ttl", TERMS)])
            self.assertEqual(list(uploads), ["missing/terms.ttl"])
            self.assertFalse((root / "missing").exists())
            self.assertEqual(file_terms(root, "missing/terms.ttl", TERMS)["properties"][0]["label"], "Title")
            names = ["already.ttl", "missing/terms.ttl"]
            save_ontologies(config, "books", initial, names, uploads, doc)
            graph["contextFiles"]["ontologies"] = names
            self.assertEqual(yaml.safe_load(config.read_bytes()), doc)
            self.assertEqual((root / "missing/terms.ttl").read_bytes(), TERMS)
            with self.assertRaises(ConfigError):
                save_ontologies(config, "books", initial, names[::-1], {}, doc)
            fresh = config_revision(config, config.read_bytes())
            with self.assertRaises(FormError):
                save_ontologies(config, "books", fresh, ["new.ttl", "bad.ttl"], {"new.ttl": TERMS, "bad.ttl": b"("}, doc)
            self.assertFalse((root / "new.ttl").exists())
            self.assertEqual(yaml.safe_load(config.read_bytes()), doc)

    def test_picker_excludes_builder_and_private_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".data").mkdir()
            (root / ".data/private.ttl").write_bytes(TERMS)
            (root / "public.ttl").write_bytes(TERMS)
            (root / "builder.ttl").write_bytes(TERMS)
            doc = {"nodes": {"sparql": {"profiles": {"books": {"configFile": "builder.ttl"}}}}}
            self.assertEqual(available_ontologies(root, doc), (["public.ttl"], []))
            with self.assertRaises(FormError):
                file_terms(root, ".data/private.ttl")
