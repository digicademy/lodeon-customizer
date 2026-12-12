"""One disposable graph, model endpoint and approved interface for browser authoring tests."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from zipfile import ZipFile

import yaml
from rdflib import Graph, Literal, RDFS

from browser_rdf import DATA, graph_fixture
from qa_setup import ROOT


def suggestions(request: dict) -> dict:
    if request.get("kind") == "class":
        if request["entry"]["iri"] != str(DATA.Record):
            raise ValueError("Expected the selected Record class.")
        return {"description": "A catalogued archive entry.", "icon": "fa-solid fa-book"}
    if "predicates" in request:

        def term(group: str, iri: str) -> str:
            return next(key for key, entry in request[group].items() if entry["iri"] == str(iri))

        place = term("classes", DATA.Place)
        record = term("classes", DATA.Record)
        subject = term("classes", DATA.Subject)
        names = term("values", "http://www.w3.org/2001/XMLSchema#string")
        paths = [
            ("Location", record, term("predicates", DATA.location), place),
            ("Subject", record, term("predicates", DATA.topic), subject),
            ("Subject name", subject, term("predicates", DATA.heading), names),
        ]
        return {
            "paths": [
                {
                    "label": label,
                    "guidance": f"Look up the {label.lower()}.",
                    "from": start,
                    "predicates": [predicate],
                    "to": end,
                }
                for label, start, predicate, end in paths
            ],
            "existing": [],
        }
    if request.get("request") == "new scenarios":
        return {
            "suggestions": [
                {
                    "title": title,
                    "summary": title,
                    "source": f"Scenario: {title}\n  Given the last tool result has {number} rows\n"
                    '  And the last tool status is "success"\n'
                    "  When follow-ups are evaluated\n  Then continue model loop",
                }
                for title, number in (("Empty report", 0), ("Three rows", 3), ("Five records", 5))
            ]
        }
    if "existingQuestions" in request:
        return {
            "questions": [
                {"wording": f"Which record is marked {marker}?", "guidance": "Identify the record."}
                for marker in ("alpha", "beta", "gamma")
            ]
        }
    if "wording" in request and "guidance" in request:
        return {
            "expectations": ["Cite the place.", "Cite the archive code.", "Show the record title."]
        }
    if request.get("goal") == "Explain the source link." and request.get("passage") == "reference":
        return {
            "additions": [
                "Include the source URL.",
                "Include the archive code.",
                "Distinguish the place.",
            ]
        }
    raise ValueError("Unexpected authoring request.")


class FixtureModel(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_body(self, mime, body):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/approved":
            return self.send_error(404)
        with ZipFile(ROOT / "design/approved-mockup.zip") as archive:
            self.send_body(
                "text/html; charset=utf-8", archive.read("tmp/lodeon-customizer-mockups/index.html")
            )

    def do_POST(self):
        if (
            self.path != "/v1/chat/completions"
            or self.headers.get("Authorization") != "Bearer local-fixture-only"
        ):
            return self.send_error(403)
        messages = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["messages"]
        if [msg["role"] for msg in messages] != ["system", "user"]:
            return self.send_error(400)
        prompt = messages[-1]["content"]
        if prompt.startswith("Find records for a place.\n\nVocabulary:\n"):
            entries = json.loads(prompt.split("Vocabulary:\n", 1)[1])
            selected = next(row["id"] for row in entries if row["label"] == "Documented place")
            answer = json.dumps(
                {
                    "steps": [selected],
                    "label": "Documented place",
                    "guidance": "Follow the declared location of the record.",
                }
            )
        elif prompt.startswith("Compare the places.\n\nVocabulary:\n"):
            answer = (
                "SELECT ?place WHERE { ?record <urn:location> ?place }"
                if "Guidance:" in prompt
                else "SELECT ?place WHERE { VALUES ?place { <urn:other> } }"
            )
        else:
            answer = json.dumps(suggestions(json.loads(prompt)))
        body = {
            "id": "suggestion",
            "object": "chat.completion",
            "created": 1234,
            "model": "fixture",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": answer},
                }
            ],
        }
        self.send_body("application/json", json.dumps(body).encode())


@contextmanager
def package_model_fixture(package: Path) -> Iterator[str]:
    with ThreadingHTTPServer(("127.0.0.1", 0), FixtureModel) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        config = package / "config.yml"
        data = yaml.safe_load(config.read_text(encoding="utf-8"))
        model = {
            "label": "Fixture model",
            "provider": "openai-compatible",
            "model": "fixture",
            "baseURL": url + "/v1",
            "apiKeyEnv": "QA_AUTHOR_KEY",
            "generation": {"temperature": 0},
            "limits": {"maxOutputTokens": 500, "modelRequestTimeoutSeconds": 8},
            "promptCaching": {"enabled": False, "retention": "default"},
        }
        data["assistant"] = {
            "enabled": True,
            "defaultModel": "fixture",
            "modelProfiles": {"fixture": model},
        }
        config.write_text(yaml.safe_dump(data), encoding="utf-8")
        (package / ".env").write_text("QA_AUTHOR_KEY=local-fixture-only\n", encoding="utf-8")
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield url
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def graph_authoring_fixture(package: Path) -> Iterator[str]:
    with graph_fixture(package), package_model_fixture(package) as url:
        yield url
        saved = yaml.safe_load((package / "config.yml").read_text(encoding="utf-8"))
        graph = saved["knowledgeGraph"]["profiles"]["archive"]
        schema_path = package / graph["contextFiles"]["assistantSchema"]
        schema = json.loads(schema_path.read_bytes())
        assert {row["label"] for row in schema["properties"]} == {
            "Archive location",
            "Subject name",
        }
        shapes = Graph().parse(schema_path.with_name("sparnatural.ttl"), format="turtle")
        assert set(shapes.subjects(RDFS.label, Literal("Verzeichniseintrag", lang="de")))
