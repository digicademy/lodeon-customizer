"""Exercise the local authoring routes with browser-style file uploads."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

import httpx
import yaml

from lodeon_customizer.configuration import config_revision, initialize
from lodeon_customizer.http_service import ModelService
from lodeon_customizer.profiles import LocalModels


class KnowledgeGraphTest(TestCase):
    def test_author_reopen_check_and_remove(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            identity = initialize(root)
            config = root / "config.yml"
            existing = config.read_bytes()
            server = ModelService(("127.0.0.1", 0), LocalModels.load(config, identity), data=root, identity=identity)
            class Endpoint(BaseHTTPRequestHandler):
                def do_POST(self):
                    self.server.query = self.rfile.read(int(self.headers["Content-Length"]))
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"boolean":false}')

                def log_message(self, *_):
                    pass

            with server, ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as endpoint:
                for service in (server, endpoint):
                    Thread(target=service.serve_forever, daemon=True).start()
                try:
                    address = f"http://127.0.0.1:{server.server_port}"
                    local = {"Origin": address}
                    with httpx.Client(base_url=address, trust_env=False) as client:
                        self.assertIn('href="/graphs"', client.get("/").text)
                        self.assertIn('href="/graphs/new"', client.get("/graphs").text)
                        self.assertIn('id="graph-address"', client.get("/graphs/new").text)
                        revision = lambda: config_revision(config, config.read_bytes())
                        fields = dict(original="", revision=revision(), id="demo", label="Demo", description="",
                                      schema="", ontologies="", endpoint=f"http://127.0.0.1:{endpoint.server_port}/sparql",
                                      method="POST", default="on")
                        schema = b'{"classes":[]}\n'
                        ontology = "@prefix : <urn:demo:> .\r\n:x :title \"Étude\" .\r\n".encode()
                        files = [("schemaFile", ("schema.json", schema, "application/json")),
                                 ("ontologyFiles", ("music.ttl", ontology, "text/turtle"))]
                        def save(resources):
                            return client.post("/graphs/save", headers=local, data=fields, files=resources)
                        self.assertEqual(client.post("/graphs/save", headers={"Origin": "https://example.org"},
                                                     data=fields, files=files).status_code, 403)
                        self.assertEqual(save([("schemaFile", ("bad.json", b"{"))]).status_code, 400)
                        self.assertEqual(config.read_bytes(), existing)
                        response = save(files)
                        self.assertEqual(response.status_code, 303, response.text)
                        self.assertIn("Graph saved", client.get(response.headers["Location"]).text)
                        self.assertEqual(save(files).status_code, 409)
                        graph = yaml.safe_load(config.read_bytes())["knowledgeGraph"]
                        self.assertEqual(graph["defaultProfile"], "demo")
                        context = graph["profiles"]["demo"]["contextFiles"]
                        self.assertEqual((root / context["assistantSchema"]).read_bytes(), schema)
                        self.assertEqual((root / context["ontologies"][0]).read_bytes(), ontology)
                        fields.update(original="demo", description="Updated", revision=revision(),
                                      schema=context["assistantSchema"], ontologies=context["ontologies"][0])
                        before = config.read_bytes()
                        conflict = [("ontologyFiles", ("new.ttl", ontology)),
                                    ("ontologyFiles", ("schema.ttl", ontology))]
                        (root / "profiles/demo/schema.ttl").write_text("other")
                        self.assertEqual(save(conflict).status_code, 400)
                        self.assertFalse((root / "profiles/demo/new.ttl").exists())
                        self.assertEqual(config.read_bytes(), before)
                        # Actual browsers submit an empty file part for an unselected picker.
                        self.assertEqual(save([("schemaFile", ("", b""))]).status_code, 303)
                        self.assertIn("Updated", client.get("/graphs/edit/demo").text)
                        self.assertIn('name="ontologyFiles"', client.get("/graphs/edit/demo").text)
                        self.assertIn("Updated", config.read_text())
                        fields["revision"] = revision()
                        response = client.post("/graphs/save-test", headers=local, data=fields,
                                               files=[("schemaFile", ("", b""))])
                        action = {"profile": "demo", "revision": revision()}
                        self.assertIn("returned a SPARQL result", response.text)
                        self.assertIn(b"ASK", endpoint.query)
                        self.assertIn("Remove graph", client.get("/graphs/remove/demo").text)
                        self.assertEqual(client.post("/graphs/remove", headers=local, data=action).status_code, 303)
                        self.assertNotIn("demo", yaml.safe_load(config.read_bytes())["knowledgeGraph"]["profiles"])
                        self.assertEqual((root / context["assistantSchema"]).read_bytes(), schema)
                finally:
                    endpoint.shutdown()
                    server.shutdown()
