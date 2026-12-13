"""Exercise the production loopback service with a local grant and one provider fixture."""

import json
import socket
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection, HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

import yaml

from lodeon_customizer.configuration import PRIVATE_SETTINGS, config_revision, initialize
from lodeon_customizer import broker_form, cli
from lodeon_customizer.http_service import ModelService
from lodeon_customizer.profiles import LocalModels


class TransportTest(unittest.TestCase):
    def test_denied_graph_post_delivers_response_while_client_is_still_sending(self):
        origin = "https://lodeon.example"
        models = SimpleNamespace(origin=origin, instance=origin, profile_ids=(), brokers={})
        with ModelService(("127.0.0.1", 0), models) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                body = json.dumps({"query": " " * (256 * 1024)}).encode()
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as conn:
                    conn.connect()
                    conn.sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 8192)
                    conn.putrequest("POST", "/v1/graph")
                    conn.putheader("Origin", origin)
                    conn.putheader("Authorization", "Bearer expired")
                    conn.putheader("Content-Type", "application/json")
                    conn.putheader("Content-Length", str(len(body)))
                    conn.endheaders()
                    # The denial can cross the upload in flight. Control their order without a sleep.
                    with HTTPResponse(conn.sock) as response:
                        response.begin()
                        conn.send(body)
                        self.assertEqual(response.status, 403)
                        self.assertEqual(json.loads(response.read()), {"error": {"code": "denied"}})
            finally:
                server.shutdown()

    def test_reviewed_graph_call_only_reaches_the_chosen_editor(self):
        origin = "https://lodeon.example"
        models = SimpleNamespace(origin=origin, instance=origin, profile_ids=(), brokers={}, instance_settings={})
        with ModelService(("127.0.0.1", 0), models) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                def post(route, body, token=None):
                    headers = {"Origin": origin, "Content-Type": "application/json"}
                    if token:
                        headers["Authorization"] = "Bearer " + token
                    with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as conn:
                        conn.request("POST", "/v1/" + route, json.dumps(body) if body is not None else None, headers)
                        response = conn.getresponse()
                        content = response.read()
                        return response.status, json.loads(content) if content else None

                next_call = "graph-authoring/next"
                result = "graph-authoring/result"
                models_only = post("connect", {"instance": origin, "models": True, "knowledgeGraphs": False})[1]["grant"]
                self.assertEqual(post(next_call, {}, models_only)[0], 403)
                self.assertEqual(post(result, {"callId": "x", "content": "x"}, models_only)[0], 403)
                model = {"id": "worker", "label": "Worker", "provider": "ollama", "sampling": {}}

                def connect():
                    status, pair = post("connect", {"instance": origin, "models": True, "knowledgeGraphs": True})
                    self.assertEqual(status, 200)
                    self.assertEqual(post("update", {"models": [model], "knowledgeGraphs": []}, pair["grant"]),
                                     (200, {"modelSettings": {}}))
                    return pair

                owner = connect()
                other = connect()
                self.assertEqual(server.grants.authoring_models(), (None, {}))
                with patch("lodeon_customizer.grants.AUTHORING_POLL_SECONDS", 0):
                    self.assertEqual(post(next_call, {}, owner["grant"])[0], 204)
                    self.assertEqual(server.grants.authoring_models(), (owner["connectionId"], {"worker": model}))

                messages = [{"role": "system", "content": "Suggest a path."}, {"role": "user", "content": "Terms"}]
                with ThreadPoolExecutor(max_workers=1) as pool:
                    def begin():
                        return pool.submit(server.grants.invoke_authoring, owner["connectionId"], "worker",
                                           messages, "review", threading.Event())

                    future = begin()
                    with patch("lodeon_customizer.grants.AUTHORING_POLL_SECONDS", 0):
                        self.assertEqual(post(next_call, {}, other["grant"])[0], 204)
                        self.assertEqual(server.grants.authoring_models()[0], other["connectionId"])
                        self.assertEqual(server.grants.authoring_models(owner["connectionId"])[0], owner["connectionId"])
                    status, call = post(next_call, {}, owner["grant"])
                    self.assertEqual(status, 200)
                    self.assertEqual(call, {"callId": call["callId"], "modelProfileId": "worker", "messages": messages})
                    reply = {"callId": call["callId"], "content": "Candidate"}
                    self.assertEqual(post(result, reply, other["grant"])[0], 410)
                    self.assertEqual(post(result, {**reply, "toolCalls": []}, owner["grant"])[0], 400)
                    with patch("lodeon_customizer.grants.AUTHORING_POLL_SECONDS", 0):
                        self.assertEqual(post(next_call, {}, owner["grant"])[0], 204)
                    self.assertEqual(post(result, reply, owner["grant"])[0], 204)
                    self.assertEqual(future.result(timeout=2), "Candidate")
                    self.assertEqual(post(result, reply, owner["grant"])[0], 410)

                    future = begin()
                    _, call = post(next_call, {}, owner["grant"])
                    server.grants.cancel_authoring("review")
                    with self.assertRaisesRegex(ValueError, "cancelled"):
                        future.result(timeout=2)
                    self.assertEqual(post(result, {"callId": call["callId"], "content": "Late"}, owner["grant"])[0], 410)
                    future = begin()
                    post(next_call, {}, owner["grant"])
                    self.assertEqual(post("disconnect", None, owner["grant"])[0], 204)
                    with self.assertRaisesRegex(ValueError, "no longer available"):
                        future.result(timeout=2)
            finally:
                server.shutdown()

    def test_save_local_instance_and_connect_from_its_origin(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        data = Path(directory.name)
        config = data / "config.yml"
        config.write_text("assistant: {modelProfiles: {}}\n", encoding="utf-8")
        identity = initialize(data)
        private = data / PRIVATE_SETTINGS
        server = ModelService(("127.0.0.1", 0), LocalModels.load(config, identity),
                              data=data, identity=identity)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def request(method, route, *, origin=None, form=None, payload=None, token=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            headers = {"Origin": origin} if origin else {}
            body = json.dumps(payload) if payload is not None else None
            if token:
                headers["Authorization"] = "Bearer " + token
            if payload is not None:
                headers["Content-Type"] = "application/json"
            if form:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            try:
                connection.request(method, route, urlencode(form) if form else body, headers)
                response = connection.getresponse()
                return response.status, response.getheader("Location") or response.read().decode()
            finally:
                connection.close()

        def save(address):
            return request("POST", "/instance", origin=f"http://127.0.0.1:{server.server_port}",
                           form={"instance": address, "revision": config_revision(private, private.read_bytes())})

        origin = "http://localhost:7014"
        address = origin + "/lodeon/"
        status, html = save(address)
        self.assertEqual(status, 200)
        self.assertIn("Instance saved.", html)
        self.assertIn('href="/models"', html)
        self.assertIn('href="/models/new"', request("GET", "/models")[1])
        status, new_model = request("GET", "/models/new")
        self.assertEqual(status, 200)
        form = new_model.split('id="personal-model"', 1)[1].split("</form>", 1)[0]
        authentication = form.split('<fieldset id="provider-key">', 1)[1].split("</fieldset>", 1)[0]
        self.assertIn('name="credential"', authentication)
        self.assertRegex(authentication, r'<input [^>]*type="password"[^>]*name="secret"')
        self.assertNotIn("Endpoint URL or variable", form)
        self.assertNotIn('name="keyVariable"', form)
        for route in ("/model", "/models/remove", "/brokers/remove"):
            self.assertEqual(request("POST", route, origin=origin, form={"secret": "fixture"})[0], 403)
        self.assertEqual(yaml.safe_load(private.read_bytes())["instance"], address)
        self.assertNotIn("instance", yaml.safe_load(config.read_bytes()))
        status, html = save("http://stories.example.org/lodeon/")
        self.assertEqual(status, 400)
        self.assertIn("Enter an HTTPS instance URL", html)
        self.assertIn(f'value="{address}"', request("GET", "/")[1])
        server.set_models(LocalModels.load(config, identity))
        handshake = {"instance": address, "models": False, "knowledgeGraphs": False}
        status, result = request("POST", "/v1/connect", origin=origin, payload=handshake)
        self.assertEqual(status, 200)
        basic = json.loads(result)["grant"]
        self.assertTrue(json.loads(request("GET", "/connection-status")[1])["connected"])
        self.assertNotEqual(request("GET", "/connection-status", origin=origin)[0], 200)
        for method, route in (("GET", "catalog"), ("GET", "targets"), ("GET", "graphs"),
                              ("POST", "broker"), ("POST", "invoke"), ("POST", "cancel")):
            with self.subTest(route=route):
                self.assertEqual(request(method, "/v1/" + route, origin=origin, token=basic)[0], 403)
        self.assertEqual(request("POST", "/v1/disconnect", origin=origin, token=basic)[0], 204)
        self.assertFalse(json.loads(request("GET", "/connection-status")[1])["connected"])
        self.assertIsNone(server.grants.visible_graphs())
        graph = {"id": "index", "label": "Open index", "description": "Music", "active": True, "externalToolCount": 2}
        for records in ([], [graph]):
            status, paired = request("POST", "/v1/connect", origin=origin,
                                     payload={**handshake, "knowledgeGraphs": True})
            self.assertEqual(status, 200, paired)
            token = json.loads(paired)["grant"]
            for invalid in (None, [dict(graph, sparql={"endpoint": "private"})], [graph, graph]):
                self.assertEqual(request("POST", "/v1/update", origin=origin, token=token,
                                         payload={"knowledgeGraphs": invalid})[0], 400)
            self.assertEqual(request("POST", "/v1/update", origin=origin, token=token,
                                     payload={"knowledgeGraphs": records}), (200, "{}"))
            self.assertEqual(server.grants.visible_graphs(), {item["id"]: item for item in records})
            self.assertEqual(request("GET", "/v1/targets", origin=origin, token=token)[0], 403)
            self.assertEqual(request("POST", "/v1/disconnect", origin=origin, token=token)[0], 204)
            self.assertIsNone(server.grants.visible_graphs())
        for invalid in (None, {}, {"instance": address, "models": True}, {**handshake, "models": 1},
                        {**handshake, "git": True}, {**handshake, "knowledgeGraphs": [graph]},
                        {**handshake, "models": []}, {**handshake, "stories": []}):
            self.assertEqual(request("POST", "/v1/connect", origin=origin, payload=invalid)[0], 400)
        for other in ("http://localhost:7015", "http://127.0.0.1:7014", "https://localhost:7014"):
            with self.subTest(origin=other):
                self.assertEqual(request("POST", "/v1/connect", origin=other)[0], 403)

        local = f"http://127.0.0.1:{server.server_port}"
        token = json.loads(request("POST", "/v1/connect", origin=origin, payload={**handshake, "models": True})[1])["grant"]
        shared = {"models": [{"id": "worker", "label": "Hosted model", "provider": "ollama", "sampling": {"topP": 1}}]}
        def share(grant):
            return request("POST", "/v1/update", origin=origin, payload=shared, token=grant)
        self.assertEqual(json.loads(share(token)[1]), {"modelSettings": {}})
        self.assertIn("Hosted model", request("GET", "/models")[1])
        self.assertNotIn(">Customized<", request("GET", "/models")[1])
        revision = lambda: config_revision(config, config.read_bytes())
        form = {"profile": "worker", "temperature": "0", "topP": "", "revision": config_revision(private, private.read_bytes())}
        self.assertEqual(request("POST", "/instance-model", origin=origin, form=form)[0], 403)
        self.assertEqual(request("POST", "/instance-model", origin=local, form=form), (303, "/models?saved=settings"))
        self.assertEqual(json.loads(share(token)[1]), {"modelSettings": {"worker": {"temperature": 0}}})
        self.assertIn(">Customized<", request("GET", "/models")[1])
        edit = request("GET", "/instance-models/edit/worker")[1]
        self.assertIn('name="reset" value="1"', edit)
        reset = {**form, "reset": "1", "temperature": "invalid"}
        self.assertEqual(request("POST", "/instance-model", origin=local, form=reset)[0], 409)
        reset["revision"] = config_revision(private, private.read_bytes())
        self.assertEqual(request("POST", "/instance-model", origin=local, form=reset), (303, "/models?reset"))
        self.assertEqual(json.loads(share(token)[1]), {"modelSettings": {}})
        overview = request("GET", "/models?reset")[1]
        self.assertIn("Instance settings restored.", overview)
        self.assertNotIn(">Customized<", overview)
        self.assertNotIn("instanceModelSettings", yaml.safe_load(private.read_bytes()))
        form["revision"] = config_revision(private, private.read_bytes())
        self.assertEqual(request("POST", "/instance-model", origin=local, form=form)[0], 303)
        broker = broker_form.values_for("", {}, None)
        broker.update(label="Catalog broker", router="worker",
                      content="Choose one of {{candidates}}.", promptRevision="",
                      revision=revision(), **{"query-strategy": "routed", "member.worker": "on", "hint.worker": "Hosted model"})
        for task in broker_form.TASKS:
            broker[f"{task}-workers"] = "worker"
        for key in ("assistant-guidance", "empty-sparql-result"):
            status, body = request("POST", "/broker", origin=local, form={**broker, "prompt": key})
            self.assertEqual(status, 400)
            self.assertIn("separate routing prompt", body)
            self.assertEqual(revision(), broker["revision"])
        for task in ("plan", "query"):
            response, body = request("POST", "/broker", origin=local, form={**broker, f"{task}-workers": ""})
            self.assertEqual(response, 400)
            self.assertIn(f"to {task} before saving", body)
            self.assertEqual(broker["revision"], revision())
        self.assertEqual(request("POST", "/broker", origin=local, form=broker), (303, "/brokers?saved"))
        self.assertEqual(share(token)[0], 200)
        prompt_page = request("GET", "/brokers/edit/catalog-broker")
        self.assertEqual(prompt_page[0], 200, prompt_page[1][:200])
        self.assertIn('action="/broker"', prompt_page[1])
        self.assertIn("Choose one of {{candidates}}.", prompt_page[1])
        target = server.models.target("catalog-broker")
        self.assertEqual(server.models.selected_broker(target, {"catalog-broker"})["routingPrompt"], broker["content"])
        registry_file = data / "runtime/prompts/registry.yml"
        registry = yaml.safe_load(registry_file.read_bytes())
        self.assertEqual(registry["prompts"]["catalog-broker-routing"]["variables"], ["candidates"])
        *_, stamp = broker_form.prompt_files(config, "catalog-broker-routing")
        edit_broker = dict(broker, original="catalog-broker", id="catalog-broker", prompt="catalog-broker-routing",
                           revision=revision(), promptRevision=stamp, content="Choose a worker for {{task}}.")
        self.assertEqual(request("POST", "/broker", origin=local, form=edit_broker)[0], 303)
        self.assertEqual(server.models.selected_broker(target, {"catalog-broker"})["routingPrompt"], edit_broker["content"])
        registry = yaml.safe_load(registry_file.read_bytes())
        self.assertEqual(registry["prompts"]["catalog-broker-routing"]["variables"], ["task"])
        # Switch the same broker to fixed workers. Reopen it from disk and select it on the live grant.
        fixed = {**edit_broker, "query-strategy": "fixed", "router": "", "content": "", "revision": revision(),
                 "promptRevision": broker_form.prompt_files(config, edit_broker["prompt"])[-1]}
        self.assertEqual(request("POST", "/broker", origin=local, form=fixed), (303, "/brokers?saved"))
        stored = yaml.safe_load(config.read_bytes())["assistant"]["modelBrokers"]["catalog-broker"]
        self.assertNotIn("router", stored)
        server.set_models(LocalModels.load(config, identity))
        catalog = json.loads(request("GET", "/v1/targets", origin=origin, token=token)[1])
        target = next(b["target"] for b in catalog["brokers"] if b["target"]["profileId"] == "catalog-broker")
        status, body = request("POST", "/v1/broker", origin=origin, token=token,
                               payload={"target": target, "revision": catalog["revision"]})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["policy"], stored)
        self.assertNotIn("routingPrompt", json.loads(body))
        other = data / "other folder"
        other.mkdir()
        server.folder_preference = data / "preference"
        def switch(folder):
            return request("POST", "/folder", origin=local, form={"method": "load", "folder": str(folder), "current": str(server.data)})
        browse = {"method": "browse", "folder": "", "current": str(server.data)}
        with patch("lodeon_customizer.desktop.pick_folder", side_effect=["", str(other)]):
            self.assertEqual(request("POST", "/folder", origin=local, form=browse), (204, ""))
            self.assertEqual(server.data, data)
            self.assertEqual(request("POST", "/folder", origin=local, form=browse)[0], 200)
        self.assertFalse(server.models.brokers)
        self.assertEqual(server.folder_preference.read_text(), str(other.resolve()))
        self.assertEqual(request("POST", "/broker", origin=local, form=broker)[0], 409)
        self.assertEqual(switch(data)[0], 200)
        self.assertIn("catalog-broker", server.models.brokers)
        self.assertEqual(server.models.instance_settings["worker"], {"temperature": 0})

        # Removal changes only the named private definition. Instance-only IDs cannot be removed.
        self.assertEqual(request("GET", "/models/edit/worker")[0], 404)
        self.assertEqual(request("POST", "/models/remove", origin=local,
                                 form={"profile": "worker", "revision": revision()})[0], 409)
        doc = yaml.safe_load(config.read_bytes())
        assistant = doc["assistant"]
        assistant["modelProfiles"]["worker"] = {"label": "Personal worker", "model": "example",
            "provider": "ollama", "baseURL": "http://localhost:11434", "apiKeyEnv": "MODEL_KEY",
            "promptCaching": {"enabled": False, "retention": "default"}}
        assistant["defaultModel"] = "worker"
        config.write_text(yaml.safe_dump(doc))
        env = data / ".env"
        env.write_text("MODEL_KEY=fixture\n")
        server.set_models(LocalModels.load(config, identity))
        manifest = data / "lodeon.package.yml"
        fields = {"packageId": "test/package", "version": "1.0.0", "revision": config_revision(manifest, manifest.read_bytes())}
        self.assertEqual(request("POST", "/package", origin=local, form=fields)[0], 200)
        self.assertEqual(yaml.safe_load(manifest.read_bytes()), {"schemaVersion": 1, "id": "test/package", "version": "1.0.0"})
        self.assertEqual(request("POST", "/package", origin=local, form=fields)[0], 409)
        model_snapshot = server.models
        config.rename(data / "config.backup")
        self.assertEqual(switch(data)[0], 400)
        self.assertIs(server.models, model_snapshot)
        self.assertFalse(config.exists())
        (data / "config.backup").rename(config)
        self.assertIn("Configuration reloaded from disk.", switch(data)[1])
        self.assertNotIn("instanceModelSettings", yaml.safe_load(config.read_bytes()))
        before = revision()
        self.assertIn('/brokers/edit/catalog-broker', request("GET", "/models/edit/worker")[1])
        def remove(group, key, stamp):
            return request("POST", f"/{group}/remove", origin=local, form={"profile": key, "revision": stamp})[0]
        self.assertEqual(remove("models", "worker", before), 400)
        self.assertEqual(revision(), before)
        self.assertEqual(remove("brokers", "catalog-broker", before), 303)
        self.assertEqual(remove("models", "worker", before), 409)
        self.assertIn("clears your personal default", request("GET", "/models/edit/worker")[1])
        self.assertEqual(remove("models", "worker", revision()), 303)
        self.assertFalse(server.models.profile_ids)
        self.assertFalse(server.models.default_model)
        self.assertEqual(env.read_text(), "MODEL_KEY=fixture\n")
        self.assertEqual(server.models.instance_settings, {"worker": {"temperature": 0}})

    def test_launch_remembers_folder_and_handles_an_unavailable_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            selected = base / "My settings"
            selected.mkdir()
            initialize(selected)
            with (selected / PRIVATE_SETTINGS).open("a") as stream:
                stream.write("instance: https://example.org/lodeon/\n")
            preference = base / "settings-folder"
            preference.write_text(str(selected))
            observed = []
            service = ModelService
            def start(address, models, **args):
                server = service(("127.0.0.1", 0), models, **args)
                server.serve_forever = lambda: observed.append((server.data, models.instance, server.folder_warning))
                return server
            with (patch.object(cli, "data_directory", return_value=base / "data"),
                  patch.object(cli, "ModelService", side_effect=start), patch("sys.argv", ["customizer", "--no-browser"])):
                self.assertEqual(cli.main(), 0)
                self.assertEqual(observed[-1], (selected.resolve(), "https://example.org/lodeon/", ""))
                selected.rename(base / "disconnected")
                self.assertEqual(cli.main(), 0)
                self.assertTrue(observed[-1][2])
                self.assertEqual(observed[-1][1], "")
                self.assertEqual(preference.read_text(), str(selected))
                self.assertFalse((base / "data").exists())

    def test_scoped_model_and_selected_broker(self):
        tasks = {
            k: {"strategy": "fixed", "model": "local", "fallbacks": ["hosted"]}
            for k in ("plan", "query", "answer", "propose", "probe", "suggest", "retry")
        }
        broker = {
            "label": "Mixed",
            "router": {"model": "hosted", "prompt": "router", "objective": "private goal"},
            "members": {
                "local": {"routingHint": "private hint"},
                "hosted": {"routingHint": "query"},
            },
            "tasks": tasks,
        }
        limits = {
            "maxInputCharacters": 2048,
            "maxOutputTokens": 32,
            "modelRequestTimeoutSeconds": 5,
        }
        origin = "https://lodeon.example"
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        data = Path(directory.name)
        root = data / "runtime/prompts"
        root.mkdir(parents=True)
        (root / "registry.yml").write_text(yaml.safe_dump({
            "schemaVersion": 1,
            "prompts": {"router": {"file": "route.md", "variables": ["candidates"]}},
            "steps": {"chat": [{"prompt": "force-tool-use", "role": "system", "when": "requiredToolUse"}]},
        }), encoding="utf-8")
        template = "Private routing instructions for {{candidates}}"
        prompt_file = root / "route.md"
        prompt_file.write_text(template, encoding="utf-8")
        config = data / "config.yml"
        routed = {**broker, "tasks": {**tasks, "query": {
            "strategy": "routed", "candidates": ["hosted"], "fallbacks": ["local"],
        }}}
        identity = initialize(data)
        with (data / PRIVATE_SETTINGS).open("a") as stream:
            stream.write(f"instance: {origin}\n")
        config.write_text(yaml.safe_dump({"assistant": {
            "enabled": True,
            "modelProfiles": {"local": {
                "provider": "ollama", "label": "Local", "model": "private-native",
                "baseURL": "http://localhost:11434",
                "promptCaching": {"enabled": False, "retention": "default"},
            }},
            "modelBrokers": {"mixed": routed, "other": {**broker, "label": "Other"}},
            "limits": limits, "defaultModel": "mixed",
        }}), encoding="utf-8")
        models = LocalModels.load(config, identity)
        self.assertNotIn("routingPrompt", models.selected_broker(models.target("other"), {"local", "other"}))
        prompt_file.unlink()
        reloaded = LocalModels.load(config, identity)
        with self.assertRaisesRegex(ValueError, "routing_prompt_unavailable"):
            reloaded.selected_broker(reloaded.target("mixed"), {"local", "mixed"})
        server = ModelService(("127.0.0.1", 0), models)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        from lodeon_customizer.grants import Grants
        server.grants = Grants(origin, {"local", "mixed"}, calls=3, tokens=96, lifetime=60)

        def request(route, token=None, payload=None, **overrides):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                method = "GET" if route in ("catalog", "targets") else "POST"
                conn.request(
                    method,
                    "/v1/" + route,
                    None if payload is None else json.dumps(payload),
                    {
                        "Origin": origin,
                        "Content-Type": "application/json",
                        **({"Authorization": "Bearer " + token} if token else {}),
                        **overrides,
                    },
                )
                response = conn.getresponse()
                body = response.read()
                return response.status, json.loads(body) if body else None
            finally:
                conn.close()

        self.assertEqual(request("connect", Origin="https://foreign.example")[0], 403)
        status, pair = request("connect", payload={"instance": origin, "models": True, "knowledgeGraphs": False})
        self.assertEqual(status, 200, pair)
        token = pair["grant"]
        self.assertEqual(request("targets", token, Host="foreign.example")[0], 403)
        status, catalog = request("targets", token)
        self.assertEqual(status, 200, catalog)
        self.assertEqual([b["target"]["profileId"] for b in catalog["brokers"]], ["mixed"])
        self.assertEqual(catalog["defaultTarget"], catalog["brokers"][0]["target"])
        self.assertNotIn("private", json.dumps(catalog))
        self.assertNotIn(template, json.dumps(catalog))
        choice = {"target": catalog["defaultTarget"], "revision": catalog["revision"]}
        status, selected = request("broker", token, choice)
        self.assertEqual(status, 200)
        self.assertEqual(selected["routingPrompt"], template)
        self.assertNotIn(str(root), json.dumps(selected))
        self.assertEqual(selected["policy"]["router"]["objective"], "private goal")
        self.assertEqual(
            request(
                "broker", token, {**choice, "target": {**choice["target"], "profileId": "other"}}
            )[0],
            403,
        )
        call = {
            "target": catalog["models"][0]["target"],
            "revision": catalog["revision"],
            "generation": {},
            "bounds": limits,
            "messages": [{"role": "user", "content": "Hello"}],
            "tools": [],
            "connectionId": pair["connectionId"],
            "operationId": "op",
            "callId": "call",
            "task": "answer",
        }
        with patch("lodeon_customizer.execution._call_provider") as provider:
            provider.return_value = SimpleNamespace(
                choices=[SimpleNamespace(message={"content": "Ready"}, finish_reason="stop")]
            )
            self.assertEqual(request("invoke", token, {**call, "baseURL": "bogus"})[0], 400)
            status, result = request("invoke", token, call)
            self.assertEqual(status, 200, result)
            self.assertEqual(result["completion"]["content"], "Ready")
            self.assertEqual(request("invoke", token, call)[0], 409)
            cancellation = {
                "operationId": "op",
                "callId": "other",
                "connectionId": pair["connectionId"],
            }
            self.assertEqual(request("cancel", token, cancellation)[0], 204)
            self.assertEqual(request("invoke", token, {**call, **cancellation})[0], 409)
            provider.assert_called_once()

            # The provider finishes a request after the Editor cancels that same call.
            in_flight = {**cancellation, "callId": "in-flight"}

            def cancel_before_return(_kwargs):
                request("cancel", token, in_flight)
                return provider.return_value

            provider.side_effect = cancel_before_return
            self.assertEqual(
                request("invoke", token, {**call, **in_flight}), (410, {"error": {"code": "closed"}})
            )
            self.assertEqual(request("invoke", token, {**call, "callId": "over-budget"})[0], 429)
            self.assertEqual(provider.call_count, 2)
        self.assertEqual(request("disconnect", token)[0], 204)
        self.assertEqual(request("targets", token)[0], 403)
