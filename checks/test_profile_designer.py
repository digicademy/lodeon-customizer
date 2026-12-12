"""The source, both artifacts and their registrations survive a normal edit."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import yaml
from rdflib import Graph, Namespace

from lodeon_customizer.configuration import ConfigError, config_revision, initialize
from lodeon_customizer.graph_editorial import read_editorial
from lodeon_customizer.graph_form import save_graph
from lodeon_customizer.model_form import FormError
from lodeon_customizer.model_review import evaluate_drafts
from lodeon_customizer.profile_compiler import compile_profile, new_source
from lodeon_customizer.profile_discovery import ontology_terms
from lodeon_customizer.profile_workspace import DivergentOutputs, preview_outputs, save, saved_files, snapshot
from lodeon_customizer.question_portfolio import portfolio, save_question, save_questions
from lodeon_customizer.sparnatural_preview import preview_panel


class ProfileDesignerTest(TestCase):
    def test_autocomplete_queries_names_within_the_saved_path(self):
        source = new_source("records", {"label": "Records"})
        shapes = Namespace(source["prefixes"]["lodeon"])
        ds = Namespace(source["prefixes"]["datasources"])
        place = dict(id="Place", iri="urn:Place", role="target")
        source["classes"] = [dict(id="Person", iri="urn:Person"), place]
        path = dict(id="bornIn", source="Person", kind="iri", target="Place", path="urn:bornIn")
        source["properties"] = [path]
        data = Graph().parse(format="turtle", data="""
            @prefix skos: <http://www.w3.org/2004/02/skos/core#> .
            @prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
            <urn:City> rdfs:subClassOf <urn:Place> .
            <urn:1> a <urn:City> ; skos:prefLabel "O'Connell"@ga ; <urn:name> "Village" .
            <urn:2> a <urn:Place> ; rdfs:label "Ocean" .
            <urn:3> a <urn:Place> ; skos:prefLabel "Ocean (unrelated place)" .
            <urn:4> a <urn:Mountain> ; skos:prefLabel "Ocean (wrong type)" .
            <urn:localName> rdfs:subPropertyOf <urn:preferred> .
            <urn:preferred> rdfs:subPropertyOf rdfs:label .
            <urn:5> a <urn:City> ; <urn:localName> "Bay" .
            <urn:6> a <urn:City> ; <urn:localName> "A Bay" .
            <urn:person> a <urn:Person> ; <urn:bornIn> <urn:1>, <urn:2>, <urn:4>, <urn:5>, <urn:6> .
        """)

        def find(text):
            model = Graph().parse(data=compile_profile(source)[1], format="turtle")
            lookup = model.value(shapes.Person_bornIn, ds.datasource)
            template = str(model.value(lookup, ds.queryString))
            query = template.replace("$domain", "<urn:Person>").replace("$property", "<urn:bornIn>")
            query = query.replace("$type", "a").replace("$key", text)
            return [str(row.uri) for row in data.query(query)]

        self.assertEqual(find("O'Connell"), ["urn:1"])
        self.assertEqual(find("Ocean"), ["urn:2"])
        self.assertEqual(find("urn:1"), ["urn:1"])
        self.assertEqual(find("Bay"), ["urn:5", "urn:6"])
        place["defaultLabelProperty"] = "rdfs:label"
        self.assertEqual(find("O'Connell"), [])
        self.assertEqual(find("Bay"), [])
        del place["defaultLabelProperty"]
        source["defaults"]["defaultLabelProperty"] = "urn:name"
        self.assertEqual(find("Village"), ["urn:1"])
        self.assertEqual(find("Ocean"), [])
        source["properties"].append(dict(id="name", source="Place", kind="literal", role="label",
                                         path="http://www.w3.org/2004/02/skos/core#prefLabel"))
        self.assertEqual(find("O'Connell"), ["urn:1"])
        source["datasources"] = [dict(id="byName", queryString="SELECT ?uri ?label WHERE { ?uri <urn:name> ?label }")]
        path["datasource"] = "byName"
        model = Graph().parse(data=compile_profile(source)[1], format="turtle")
        self.assertEqual(model.value(shapes.Person_bornIn, ds.datasource), shapes.ByNameDatasource)
        self.assertEqual(list(model.objects(shapes.ByNameDatasource, ds.queryString))[0].toPython(),
                         source["datasources"][0]["queryString"])

    def test_model_review_compares_local_rows_and_rejects_external_graphs(self):
        records = "<urn:first> <urn:title> 'First'. <urn:second> <urn:title> 'Second'."
        reference = "SELECT ?item ?title WHERE { ?item <urn:title> ?title }"
        local = "SELECT ?title ?item WHERE { ?item <urn:title> ?title FILTER(?item = <urn:first>) }"
        external = "SELECT ?item ?title FROM <urn:external> WHERE { ?item <urn:title> ?title }"
        report = evaluate_drafts(records, reference, {"baseline": local, "guided": external})
        self.assertEqual((report["baseline"]["matched"], report["baseline"]["expected"]), (1, 2))
        self.assertEqual(report["baseline"]["missing"][0]["values"]["item"], "<urn:second>")
        self.assertIn("problem", report["guided"])
        with patch.object(Graph, "query") as execute:
            for query in (external, "SELECT * WHERE { SERVICE <urn:external> { ?s ?p ?o } }"):
                with self.assertRaises(FormError):
                    evaluate_drafts(records, query, {})
            execute.assert_not_called()

    def test_endpoint_only_then_design_reopen_and_protect_files(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            initialize(root)
            config = root / "config.yml"
            key = save_graph(config, dict(label="My Library", endpoint="https://example.org/sparql",
                             method="GET", description="", default="on",
                             revision=config_revision(config, config.read_bytes())), creating=True)
            self.assertEqual(key, "my-library")
            state = snapshot(root, key)
            self.assertFalse(any(path.exists() for path in state["paths"]))
            self.assertEqual([file["content"] for file in saved_files(root, state)], [None] * 3)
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
            self.assertEqual([file["content"] for file in saved_files(root, reopened)],
                             [p.read_text() for p in artifacts])
            with self.assertRaises(ConfigError):
                save(root, key, state["revision"], source)
            original = [p.read_bytes() for p in artifacts]
            source["properties"][0]["target"] = "missing"
            with self.assertRaises(FormError):
                save(root, key, revision, source)
            self.assertEqual([p.read_bytes() for p in artifacts], original)
            source = reopened["profile"]
            source["properties"][0]["label"] = "Revised"
            artifacts[0].write_bytes(b"\xef\xbb\xbf# Author's note\r\n" + original[0].replace(b"\n", b"\r\n"))
            artifacts[2].write_bytes(original[2] + b"\n<urn:manual> <urn:holds> <urn:value> .\n")
            state = snapshot(root, key)
            # Saving an unchanged source can refresh output from an earlier generator.
            with self.assertRaises(DivergentOutputs) as unchanged:
                save(root, key, state["revision"], state["profile"])
            self.assertEqual([f["path"] for f in unchanged.exception.files], [node["configFile"]])
            self.assertIn(b"<urn:manual>", artifacts[2].read_bytes())
            review = preview_outputs(root, state, source)
            self.assertEqual([f["divergent"] for f in review["files"]], [False, False, True])
            conflict = review["files"][2]
            self.assertEqual(conflict["existingContent"], artifacts[2].read_text())
            self.assertNotIn("<urn:manual>", conflict["generatedContent"])
            before = [p.read_bytes() for p in (*artifacts, config)]
            with patch("lodeon_customizer.profile_workspace.load_configuration", side_effect=ConfigError("config_changed")):
                with self.assertRaises(ConfigError):
                    save(root, key, state["revision"], source, replace_divergent=True)
            self.assertEqual([p.read_bytes() for p in (*artifacts, config)], before)
            with self.assertRaises(DivergentOutputs) as review_needed:
                save(root, key, state["revision"], source)
            self.assertEqual(review_needed.exception.files, [conflict])
            self.assertIn(b"<urn:manual>", artifacts[2].read_bytes())
            save(root, key, state["revision"], source, replace_divergent=True)
            self.assertTrue(artifacts[0].read_bytes().startswith(b"\xef\xbb\xbf# Author's note\r\n"))
            self.assertNotIn(b"\n", artifacts[0].read_bytes().replace(b"\r\n", b""))
            self.assertNotIn(b"<urn:manual>", artifacts[2].read_bytes())
            turtle_with_path = artifacts[2].read_bytes()
            source["properties"].clear()
            save(root, key, snapshot(root, key)["revision"], source)
            empty = snapshot(root, key)
            self.assertEqual(empty["profile"]["properties"], [])
            self.assertNotIn("<iframe", preview_panel(key, empty))
            artifacts[2].write_bytes(turtle_with_path)
            self.assertIn("<iframe", preview_panel(key, snapshot(root, key)))
            artifacts[0].unlink()
            self.assertTrue(snapshot(root, key)["readonly"])
            independent = root / "graph-schema.json"
            artifacts[1].rename(independent)
            doc = yaml.safe_load(config.read_bytes())
            doc["knowledgeGraph"]["profiles"][key]["contextFiles"]["assistantSchema"] = independent.name
            config.write_text(yaml.safe_dump(doc))
            state = snapshot(root, key)
            self.assertTrue(state["readonly"])
            self.assertEqual(saved_files(root, state)[1], {"path": independent.name, "content": independent.read_text()})

    def test_questions_round_trip_without_generating_or_replacing_graph_outputs(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            identity = initialize(root)
            config = root / "config.yml"
            key = save_graph(config, dict(label="Records", endpoint="https://example.org/sparql",
                             method="GET", description="", default="on",
                             revision=config_revision(config, config.read_bytes())), creating=True)
            entry = dict(title="Stored title", wording="Which records have a title?", guidance="Check the titles.",
                         reference="SELECT * WHERE { ?s ?p ?o }", metadata=dict(id="titles", category="records", enabled=True,
                         suggestion=dict(enabled=True, initial=True, label="Find titles"), benchmark=dict(enabled=False),
                         evaluation=dict(textToSparql=dict(enabled=True, orderMatters=False))))
            book = save_question(root, key, portfolio(root, key)["revision"], "", entry, identity)
            self.assertEqual(read_editorial(root, key, "question-list", {"starter": True}),
                             {"questions": [{"id": "titles", "label": "Find titles"}]})
            self.assertEqual(read_editorial(root, key, "question-reference", {"questionId": "titles"}),
                             {"query": entry["reference"]})
            path = root / book["path"]
            original = path.read_bytes().replace(b"\n", b"\r\n")
            tail = original[original.index(b"## Stored title"):].replace(b"id: titles", b"id: other")
            path.write_bytes(b"\xef\xbb\xbf" + original + b"\r\n" + tail)
            revision = portfolio(root, key)["revision"]
            entry["metadata"]["benchmark"] = dict(enabled=True, type="evidence", expectedMention=["title"])
            entry["guidance"] = "A revised note."
            saved = save_question(root, key, revision, "titles", entry, identity)
            self.assertEqual(saved["questions"][0], entry)
            self.assertTrue(path.read_bytes().endswith(tail))
            self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertFalse(any(p.exists() for p in snapshot(root, key)["paths"]))
            with self.assertRaises(ConfigError):
                save_question(root, key, revision, "titles", entry, identity)
            # A graph sharing the portfolio receives its own registration on first edit.
            doc = yaml.safe_load(config.read_bytes())
            extra = dict(doc["knowledgeGraph"]["profiles"][key], label="Other")
            doc["knowledgeGraph"]["profiles"]["other"] = extra
            config.write_text(yaml.safe_dump(doc), encoding="utf-8")
            before = path.read_bytes()
            shared = portfolio(root, "other")
            self.assertEqual(shared["sharedWith"], ["Records"])
            same = save_question(root, "other", shared["revision"], "titles", entry, identity)
            self.assertEqual(same["path"], book["path"])
            self.assertFalse((root / shared["target"]).exists())
            entry["guidance"] = "Check the title and its language."
            fork = save_question(root, "other", same["revision"], "titles", entry, identity)
            self.assertNotEqual(fork["path"], book["path"])
            self.assertEqual(fork["sharedWith"], [])
            self.assertEqual(before, path.read_bytes())

    def test_ontology_declarations_remain_suggestions(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "test.ttl").write_text("@prefix owl: <http://www.w3.org/2002/07/owl#> . "
                                         "<urn:Book> a owl:Class . <urn:title> a owl:DatatypeProperty .")
            suggestions = ontology_terms(root, {"contextFiles": {"ontologies": ["test.ttl"]}})
            self.assertEqual(suggestions["classes"][0]["iri"], "urn:Book")
            self.assertEqual(suggestions["properties"][0]["kind"], "literal")
            self.assertFalse((root / "profiles").exists())

    def test_selected_questions_are_saved_together_and_keep_reference_notes(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            identity = initialize(root)
            config = root / "config.yml"
            key = save_graph(config, dict(label="Records", endpoint="https://example.org/sparql",
                             method="GET", description="", default="on",
                             revision=config_revision(config, config.read_bytes())), creating=True)
            def addition(ident):
                entry = dict(title=ident, wording=f"Which records show {ident}?", guidance="", reference="ASK {}",
                             metadata=dict(id=ident, category="general", enabled=True,
                                           suggestion=dict(enabled=False, initial=False), benchmark=dict(enabled=False)))
                return {"original": "", "entry": entry}

            first, second = addition("names"), addition("dates")
            book = portfolio(root, key)
            original_config = config.read_bytes()
            second["entry"]["metadata"]["benchmark"]["enabled"] = True
            with self.assertRaises(FormError):
                save_questions(root, key, book["revision"], [first, second], identity)
            self.assertFalse((root / book["target"]).exists())
            self.assertEqual(config.read_bytes(), original_config)

            second["entry"]["metadata"]["benchmark"].update(type="evidence", expectedToolsAny=["run_sparql"],
                                                            maxWarnings=2, requireExactIdentifier=True)
            result = save_questions(root, key, book["revision"], [first, second], identity)
            self.assertEqual(result["questions"], [first["entry"], second["entry"]])
            source = root / result["path"]
            original = source.read_text().replace("```sparql", "Maintainer note.\n\n```sparql", 1)
            source.write_text(original)
            book = portfolio(root, key)
            revised = {**first["entry"], "reference": "SELECT * WHERE { ?s ?p ?o }"}
            result = save_questions(root, key, book["revision"],
                                    [{"original": "names", "entry": revised}, addition("places")], identity)
            self.assertEqual(result["questions"], [revised, second["entry"], addition("places")["entry"]])
            self.assertIn("Maintainer note.\n\n```sparql\nSELECT * WHERE { ?s ?p ?o }\n```", source.read_text())
            self.assertIn(original[original.index("## dates"):], source.read_text())
