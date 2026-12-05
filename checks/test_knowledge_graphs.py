"""Exercise the local package graph connections and their independent test requests."""

from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from unittest import TestCase
from unittest.mock import patch

import httpx
import yaml

from lodeon_customizer.configuration import PRIVATE_SETTINGS, config_revision, initialize
from lodeon_customizer.folders import load_folder
from lodeon_customizer.graph_form import save_graph
from lodeon_customizer.graph_offers import SOURCES
from lodeon_customizer.model_form import FIELDS, values_for
from lodeon_customizer.http_service import ModelService
from lodeon_customizer.profiles import LocalModels


class KnowledgeGraphTest(TestCase):
    def test_external_tools_follow_the_selected_graph_and_current_grant(self):
        origin = "https://workbench.example"
        ragflow = {"server": "ragflow", "tool": "retrieve"}
        other = {"server": "another", "tool": "retrieve"}
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            identity = initialize(root)
            with (root / PRIVATE_SETTINGS).open("a") as out:
                out.write(f"instance: {origin}/\n")
            config = root / "config.yml"
            models = LocalModels.load(config, identity)
            local = {"label": "Independent", "sparql": {"endpoint": "https://example.org/sparql", "method": "POST"},
                     "externalMcpTools": [{**ragflow, "fixedArguments": {"dataset": "private-dataset"}}]}
            config.write_text(yaml.safe_dump({"knowledgeGraph": {"profiles": {
                "same": local, "overlay": {"label": "Overlay"}, "narrow": {"externalMcpTools": [other]},
                "elsewhere": local}}}))
            (root / ".data" / SOURCES).write_text(yaml.safe_dump({"elsewhere": "https://different.example/"}))
            service = stack.enter_context(ModelService(("127.0.0.1", 0), models, data=root, identity=identity))
            Thread(target=service.serve_forever, daemon=True).start()
            stack.callback(service.shutdown)
            client = stack.enter_context(httpx.Client(base_url=f"http://127.0.0.1:{service.server_port}", trust_env=False))
            def available(prefix, key, expected):
                route = f"/{prefix}/tools/{key}"
                hub = client.get(route)
                self.assertEqual(hub.status_code, 200)
                self.assertEqual(f'href="{route}/ragflow"' in hub.text, expected)
                self.assertNotIn("private-dataset", hub.text)
                self.assertNotIn("Technical details", hub.text)
                self.assertEqual(client.get(route + "/ragflow").status_code, 200 if expected else 404)

            available("graphs", "same", True)
            self.assertEqual(client.get("/instance-graphs/tools/same/ragflow").status_code, 404)
            grant = client.post("/v1/connect", headers={"Origin": origin},
                                json={"instance": origin + "/", "knowledgeGraphs": True, "models": False}).json()["grant"]
            headers = {"Origin": origin, "Authorization": "Bearer " + grant}
            roster = [{"id": key, "label": key, "externalTools": [ragflow]}
                      for key in ("installed", "overlay", "narrow", "elsewhere")]
            roster.append({"id": "same", "label": "Installed", "externalToolCount": 2,
                           "externalTools": [other, {**other, "tool": "list_documents"}]})
            def update(graphs):
                return client.post("/v1/update", headers=headers, json={"knowledgeGraphs": graphs}).status_code

            for invalid in ([{**ragflow, "fixedArguments": {"dataset": "private"}}], [{}], [ragflow, ragflow], 2):
                self.assertEqual(update([{**roster[0], "externalTools": invalid}]), 400)
            self.assertEqual(update(roster), 200)
            for key in ("installed", "same"):
                self.assertIn(f'href="/instance-graphs/tools/{key}"', client.get(f"/instance-graphs/edit/{key}").text)
            available("instance-graphs", "installed", True)
            workspace = "/instance-graphs/tools/installed/ragflow"
            view = client.get(workspace).text
            self.assertIn("Connect RAGFlow", view)
            self.assertIn("Connect Zotero", view)
            context = re.search(r'data-context="([^"]+)"', view)[1]
            local = {"Origin": f"http://127.0.0.1:{service.server_port}"}
            test = workspace + "/zotero/test"
            draft = {"context": context, "revision": "", "libraryType": "groups", "libraryId": "123", "public": True}
            preview = workspace + "/preview"
            self.assertEqual(client.post(preview, json={"context": context}, headers={"Origin": origin}).status_code, 403)
            self.assertEqual(client.post(preview, json={"context": "other-package"}, headers=local).status_code, 409)
            with patch("lodeon_customizer.document_connections._read", return_value=[]) as provider:
                self.assertEqual(client.post(test, json=draft, headers={"Origin": origin}).status_code, 403)
                self.assertEqual(client.post(test, json={**draft, "context": "other-package"}, headers=local).status_code, 409)
                provider.assert_not_called()
                self.assertEqual(client.post(test, json=draft, headers=local).json()["choices"], [{"id": "", "label": "All items"}])
                provider.assert_called_once_with("zotero", "groups/123", "")
            available("instance-graphs", "same", False)
            available("graphs", "overlay", True)
            available("graphs", "narrow", False)
            available("graphs", "elsewhere", False)
            self.assertEqual(update([{**row, "externalTools": []} for row in roster]), 200)
            self.assertEqual(client.post(test, json=draft, headers=local).status_code, 404)
            self.assertEqual(client.post(preview, json={"context": context}, headers=local).status_code, 404)
            available("instance-graphs", "installed", False)
            available("graphs", "overlay", False)
            available("graphs", "same", True)
            self.assertEqual(client.post("/v1/disconnect", headers=headers).status_code, 204)
            self.assertEqual(client.get("/instance-graphs/tools/installed").status_code, 404)

    def test_saving_connection_keeps_inherited_fields_and_untouched_yaml(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            initialize(root)
            config = root / "config.yml"
            original = b"# Inherits the graph name and endpoint.\nknowledgeGraph: {profiles: {shared: {}}}\n"
            config.write_bytes(original)
            fields = dict(label="shared", description="", endpoint="", method="", revision=config_revision(config, original))
            save_graph(config, fields, key="shared")
            self.assertEqual(config.read_bytes(), original)
            save_graph(config, dict(fields, description="For students"), key="shared")
            self.assertEqual(yaml.safe_load(config.read_bytes())["knowledgeGraph"]["profiles"]["shared"],
                             {"description": "For students"})

    def test_author_reopen_check_and_remove(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            identity = initialize(root)
            config = root / "config.yml"
            queries = []
            server = ModelService(("127.0.0.1", 0), LocalModels.load(config, identity), data=root, identity=identity)
            class Endpoint(BaseHTTPRequestHandler):
                def ask(self, data):
                    queries.append((self.command, parse_qs(data)["query"][0]))
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"boolean":false}')

                def do_GET(self):
                    self.ask(urlsplit(self.path).query)

                def do_POST(self):
                    self.ask(self.rfile.read(int(self.headers["Content-Length"])).decode())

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
                        self.assertIn('data-dialog-open="add-graph"', client.get("/graphs").text)
                        def revision():
                            return config_revision(config, config.read_bytes())
                        initial = dict(revision=revision(), label="Demo", endpoint="https://example.org/sparql")
                        self.assertEqual(client.post("/graphs/add", headers={"Origin": "https://example.org"},
                                                     data=initial).status_code, 403)
                        response = client.post("/graphs/add", headers=local, data=initial)
                        self.assertEqual(response.status_code, 303, response.text)
                        self.assertIn("Graph saved", client.get(response.headers["Location"]).text)
                        self.assertEqual(client.post("/graphs/add", headers=local, data=initial).status_code, 409)
                        stored = config.read_bytes()
                        graph = yaml.safe_load(stored)["knowledgeGraph"]
                        self.assertEqual(graph["defaultProfile"], "demo")
                        self.assertEqual(graph["profiles"]["demo"], {"label": "Demo", "sparql": {
                            "endpoint": initial["endpoint"], "method": "GET"}})
                        self.assertEqual(queries, [])
                        draft = dict(id="demo", instance="", revision=revision(),
                                     endpoint=f"http://127.0.0.1:{endpoint.server_port}/sparql")
                        for method in ("GET", "POST"):
                            tested = client.post("/graphs/test", headers=local, data=dict(draft, method=method))
                            self.assertEqual(tested.status_code, 200, tested.text)
                            self.assertIn("SPARQL result", tested.json()["message"])
                        self.assertEqual(queries, [("GET", "ASK WHERE { ?s ?p ?o }"), ("POST", "ASK WHERE { ?s ?p ?o }")])
                        self.assertEqual(config.read_bytes(), stored)
                        response = client.post("/graphs/save", headers=local, data=dict(draft, label="Demo",
                            description="Updated", method="POST", default="on"))
                        self.assertEqual(response.status_code, 303, response.text)
                        self.assertIn("Updated", client.get("/graphs/edit/demo").text)
                        self.assertEqual(yaml.safe_load(config.read_bytes())["knowledgeGraph"]["profiles"]["demo"]["sparql"],
                                         {"method": "POST", "endpoint": draft["endpoint"]})
                        self.assertEqual(client.post("/graphs/remove", headers=local,
                                                    data={"id": "demo", "revision": revision()}).status_code, 303)
                        self.assertNotIn("demo", yaml.safe_load(config.read_bytes())["knowledgeGraph"]["profiles"])
                finally:
                    endpoint.shutdown()
                    server.shutdown()

    def test_open_mixed_package_offline_edit_reload_and_switch(self):
        with TemporaryDirectory() as directory:
            first, second = (Path(directory).resolve() / name for name in ("first", "second"))
            for root in (first, second):
                root.mkdir()
                (root / "lodeon.package.yml").write_text(f"schemaVersion: 1\nid: test/{root.name}\nversion: 1\n")
            config = first / "config.yml"
            model = dict(label="Offline model", provider="ollama", model="fixture", baseURLEnv="ENDPOINT",
                         promptCaching=dict(enabled=False, retention="default"))
            config.write_text(yaml.safe_dump({
                "assistant": {"enabled": False, "modelProfiles": {"worker": model},
                              "defaultModel": "from-another-package", "modelBrokers": {"overlay": {"description": "Partial broker"}}},
                "knowledgeGraph": {"customizeKGs": False, "profiles": {"graph": {
                    "label": "Offline graph", "sparql": {"endpoint": "https://example.org/sparql", "method": "GET"},
                    "contextFiles": {"ontologies": ["owned.ttl", "shared.ttl"]}, "promptRegistryFile": "prompts/registry.yml"}}}}))
            (first / "prompts").mkdir()
            resources = {"owned.ttl": b"# ontology\r\n", "notes.txt": b"notes\r\n", ".env": b"KEY=test-only\n",
                         "prompts/registry.yml": b"prompts: {guide: {file: guide.md}}\n", "prompts/guide.md": b"Guidance\n"}
            for name, content in resources.items():
                (first / name).write_bytes(content)
            identity, models = load_folder(first)
            self.assertFalse(models.profile_ids)
            with ExitStack() as stack:
                server = stack.enter_context(ModelService(("127.0.0.1", 0), models, data=first, identity=identity))
                Thread(target=server.serve_forever, daemon=True).start()
                stack.callback(server.shutdown)
                address = f"http://127.0.0.1:{server.server_port}"
                with httpx.Client(base_url=address, trust_env=False) as client:
                    local = {"Origin": address}
                    def switch(folder):
                        return client.post("/folder", headers=local, data=dict(current=str(server.data), folder=str(folder), method="load"))
                    self.assertIn("Offline model", client.get("/models").text)
                    self.assertIn('href="/brokers/edit/overlay"', client.get("/brokers").text)
                    graph_page = client.get("/graphs").text
                    self.assertIn("Offline graph", graph_page)
                    self.assertNotIn('action="/folder"', graph_page)
                    inventory = client.get("/files")
                    self.assertEqual(inventory.status_code, 200)
                    for name in ("test/first", "owned.ttl", "notes.txt", "prompts/guide.md", "Assistant prompt",
                                 "shared.ttl", "from-another-package", "modelBrokers.overlay"):
                        self.assertIn(name, inventory.text)
                    self.assertNotIn("<code>.env</code>", inventory.text)
                    self.assertNotIn("test-only", inventory.text)
                    self.assertEqual(client.get("/files", headers={"Origin": "https://example.org"}).status_code, 403)
                    form = dict.fromkeys(FIELDS, "")
                    form.update(values_for("worker", model, None), revision=config_revision(config, config.read_bytes()),
                                label="Edited model")
                    self.assertEqual(client.post("/model", headers=local, data=form).status_code, 303)
                    graph = dict(id="graph", instance="", label="Edited graph", description="",
                                 endpoint="https://example.org/sparql", method="GET",
                                 revision=config_revision(config, config.read_bytes()))
                    self.assertEqual(client.post("/graphs/save", headers=local, data=graph).status_code, 303)
                    self.assertEqual(switch(first).status_code, 200)
                    self.assertIn("Edited model", client.get("/models").text)
                    self.assertIn("Edited graph", client.get("/graphs").text)
                    saved = config.read_bytes()
                    saved_graph = yaml.safe_load(saved)["knowledgeGraph"]["profiles"]["graph"]
                    self.assertEqual(saved_graph["contextFiles"]["ontologies"], ["owned.ttl", "shared.ttl"])
                    self.assertEqual(saved_graph["promptRegistryFile"], "prompts/registry.yml")
                    form["revision"] = config_revision(config, saved)
                    self.assertEqual(switch(second).status_code, 200)
                    self.assertIn("test/second", client.get("/files").text)
                    self.assertNotIn("Edited graph", client.get("/graphs").text)
                    self.assertEqual(client.post("/model", headers=local, data=form).status_code, 409)
                    self.assertEqual(yaml.safe_load((second / "config.yml").read_bytes()), {})
                    self.assertEqual(switch(first).status_code, 200)
                    self.assertEqual(config.read_bytes(), saved)
                    self.assertEqual({name: (first / name).read_bytes() for name in resources}, resources)
