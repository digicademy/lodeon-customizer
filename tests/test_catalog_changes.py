"""Connect two real tabs, save a package, and follow its authorized catalog over HTTP."""

import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx
import yaml

from lodeon_customizer.configuration import PRIVATE_SETTINGS, config_revision, initialize
from lodeon_customizer.graph_offers import SOURCES, graph_offers
from lodeon_customizer.grants import Grants
from lodeon_customizer.http_service import ModelService
from lodeon_customizer.profiles import LocalModels


class ConnectedCatalogTest(unittest.TestCase):
    def test_partial_updates_and_story_visibility_follow_live_grants(self):
        origin = "https://stories.example.org"
        instance = origin + "/editor/"
        models = SimpleNamespace(origin=origin, instance=instance, profile_ids=(), brokers={},
                                 instance_settings={"hosted": {"temperature": 0}, "other": {"topP": 0.9}})
        with ModelService(("127.0.0.1", 0), models) as server, ExitStack() as cleanup:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            cleanup.callback(server.shutdown)
            client = cleanup.enter_context(httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False))

            def connect(scoped):
                reply = client.post("/v1/connect", headers={"Origin": origin},
                                    json={"instance": instance, "models": scoped, "knowledgeGraphs": scoped})
                reply.raise_for_status()
                return {"Origin": origin, "Authorization": "Bearer " + reply.json()["grant"]}

            workspace = str(uuid4())

            def update(auth, **sections):
                return client.post("/v1/update", headers=auth, json=sections)

            def check(status, stories):
                reply = client.get("/stories/status")
                self.assertEqual(reply.json(), {"instance": instance, "connected": status != "disconnected",
                                                "status": status, "stories": stories})
                self.assertEqual(reply.headers["Cache-Control"], "no-store")

            model = {"id": "hosted", "label": "Hosted", "provider": "ollama", "sampling": {}}
            graph = {"id": "index", "label": "Index"}
            first = [{"id": "one", "title": "First"}, {"id": "two", "title": "Second"}]
            renamed = [dict(first[0], title="Renamed")]
            check("disconnected", [])
            owner = connect(True)
            check("unavailable", [])
            self.assertEqual(update(owner, storyWorkspaceId=workspace, stories=first, models=[model], knowledgeGraphs=[graph]).json(),
                             {"modelSettings": {"hosted": {"temperature": 0}}})
            check("ready", first)
            self.assertEqual(update(owner, storyWorkspaceId=workspace, stories=renamed).json(), {})
            self.assertEqual(server.grants.visible_models(), {"hosted": model})
            self.assertEqual(server.grants.visible_graphs(), {"index": graph})
            self.assertEqual(update(owner, models=[]).json(), {"modelSettings": {}})
            self.assertEqual(server.grants.visible_models(), {})
            self.assertEqual(update(owner, knowledgeGraphs=[]).json(), {})
            self.assertEqual(server.grants.visible_graphs(), {})
            check("ready", renamed)

            basic = connect(False)
            check("ready", renamed)
            self.assertEqual(update(basic, storyWorkspaceId=workspace, stories=[]).json(), {})
            check("ready", [])
            for sections in ({"models": []}, {"knowledgeGraphs": []}, {"models": [], "stories": first}):
                self.assertEqual(update(basic, **sections).status_code, 403)
            self.assertEqual(update(basic, storyWorkspaceId=workspace, stories=first).json(), {})
            for invalid in ({}, {"files": []}, {"stories": first + first}, {"stories": "unavailable"},
                            {"stories": [{"id": 2, "title": "Second"}]}, {"stories": [{"id": "one", "title": 1}]},
                            {"stories": [dict(first[0], content="private")]}):
                fields = {"storyWorkspaceId": workspace, **invalid} if "stories" in invalid else invalid
                self.assertEqual(update(basic, **fields).status_code, 400)
            for invalid in ({"stories": first}, {"storyWorkspaceId": workspace},
                            {"stories": None, "storyWorkspaceId": workspace},
                            {"stories": first, "storyWorkspaceId": "invalid"},
                            {"stories": first, "storyWorkspaceId": str(uuid4())}):
                self.assertEqual(update(basic, **invalid).status_code, 400)
            check("ready", first)
            self.assertEqual(update(basic, stories=None).json(), {})
            check("unavailable", [])
            self.assertEqual(update(owner, models=[model], knowledgeGraphs=[graph]).status_code, 200)
            check("unavailable", [])
            for headers in ({"Origin": origin}, {**basic, "Origin": "https://elsewhere.example.org"}):
                self.assertEqual(update(headers, stories=first).status_code, 403)
            self.assertEqual(client.get("/stories/status", headers=basic).status_code, 404)
            self.assertEqual(client.post("/v1/instance-models", headers=owner, json={"models": []}).status_code, 404)
            self.assertEqual(client.post("/v1/disconnect", headers=basic).status_code, 204)
            self.assertEqual(update(basic, storyWorkspaceId=workspace, stories=first).status_code, 403)
            check("ready", renamed)
            server.grants.get(origin, owner["Authorization"].removeprefix("Bearer ")).ends = 0
            check("disconnected", [])
            self.assertEqual(update(owner, stories=first).status_code, 403)

    def test_graph_offers_and_file_changes_follow_each_tabs_grant(self):
        origin = "https://stories.example.org"
        instance = origin + "/editor/"
        with TemporaryDirectory() as folder:
            root = Path(folder)
            identity = initialize(root)
            private = root / PRIVATE_SETTINGS
            with private.open("a") as stream:
                stream.write(f"instance: {instance}\n")
            config = root / "config.yml"
            config.write_text(yaml.safe_dump({"knowledgeGraph": {"profiles": {
                "standalone": {"label": "Personal graph", "followupRegistryFile": "rules.yml",
                               "sparql": {"endpoint": "https://private.example/query", "method": "GET"}},
                "partial": {"description": "Notes for readers"},
            }}}))
            (root / "rules.yml").write_text(yaml.safe_dump({"schemaVersion": 1, "rules": {"find": {"file": "find.feature"}},
                                                            "chain": ["find"], "limits": {"maxMatchesPerTurn": 1,
                                                            "oncePerRulePerTurn": True}}))
            (root / "find.feature").write_text('Feature: Locate records\n  Scenario: Find\n'
                                                '    Given the last tool call is "search_entities"\n'
                                                '    When follow-ups are evaluated\n'
                                                '    Then execute tool "run_sparql" with query template "queries/start.sparql"\n')
            query = root / "queries/start.sparql"
            query.parent.mkdir()
            query.write_text("SELECT * WHERE {}")
            models = LocalModels.load(config, identity)
            with ModelService(("127.0.0.1", 0), models, data=root, identity=identity) as server, ExitStack() as cleanup:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                cleanup.callback(server.shutdown)
                local = f"http://127.0.0.1:{server.server_port}"
                with httpx.Client(base_url=local, timeout=4, trust_env=False) as client:
                    def connect(graphs, address=instance, models=False):
                        body = {"models": models, "instance": address, "knowledgeGraphs": graphs is not None}
                        pair = client.post("/v1/connect", headers={"Origin": origin}, json=body)
                        if pair.is_success and graphs is not None:
                            roster = [{"id": name, "label": name.title()} for name in graphs]
                            client.post("/v1/update", headers=auth(pair), json={"knowledgeGraphs": roster}).raise_for_status()
                        return pair

                    def auth(pair):
                        return {"Origin": origin, "Authorization": "Bearer " + pair.json()["grant"]}

                    def watch(headers, cursor=""):
                        return client.post("/v1/changes", headers=headers, json={"revision": cursor})

                    def offers(headers):
                        return client.get("/v1/graphs", headers=headers)

                    self.assertEqual(connect([], origin + "/another/").status_code, 403)
                    second = auth(connect([]))
                    first = auth(connect(["standalone", "partial", "restricted"], instance.rstrip("/")))
                    only_models = auth(connect(None, models=True))
                    self.assertEqual(offers(only_models).status_code, 403)
                    self.assertEqual(client.get("/v1/targets", headers=second).status_code, 403)
                    self.assertEqual(offers({**first, "Origin": "https://other.example"}).status_code, 403)
                    cursor = watch(first).json()["revision"]
                    model_cursor = watch(only_models).json()["revision"]

                    # Make the override self-contained too: losing access must still hide it.
                    private_endpoint = "https://secret.example/sparql"
                    revision = lambda: config_revision(config, config.read_bytes())
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        pending = pool.submit(watch, first, cursor)
                        result = client.post("/graphs/save", headers={"Origin": local}, data={
                            "id": "restricted", "instance": instance, "revision": revision(), "method": "GET",
                            "endpoint": private_endpoint, "description": "Only for this graph", "label": "Revised",
                            "default": "on"})
                        self.assertEqual(result.status_code, 303)
                        update = pending.result(timeout=3).json()["revision"]
                        self.assertNotEqual(update, cursor)
                        payload = offers(first).json()
                        rows = {g["target"]["profileId"]: g for g in payload["graphs"]}
                        self.assertEqual(payload["defaultTarget"], rows["restricted"]["target"])
                        self.assertEqual(rows["restricted"]["instanceProfileId"], "restricted")
                        self.assertEqual(rows["partial"]["label"], "Partial")
                        self.assertNotIn("instanceProfileId", rows["standalone"])
                        self.assertEqual(offers(second).json(), {"graphs": [rows["standalone"]]})
                        self.assertNotIn(private_endpoint, str(payload))
                        self.assertEqual(yaml.safe_load((root / ".data" / SOURCES).read_text()), {"restricted": instance})
                        fresh = LocalModels.load(config, identity)
                        self.assertEqual(graph_offers(root, fresh, {}), offers(second).json())

                        # A file-only write wakes both subscriptions. A failed write does not.
                        before = config.read_bytes()
                        edit_url = "/files?path=queries/start.sparql&edit=1"
                        self.assertIn("Personal graph", client.get(edit_url).text)
                        waiting = [pool.submit(watch, tab, update) for tab in (first, second)]
                        def edit(stamp):
                            return client.post(edit_url, headers={"Origin": local},
                                               data={"content": "SELECT ?resource WHERE {}", "revision": stamp})
                        self.assertEqual(edit("stale").status_code, 409)
                        self.assertEqual(edit(config_revision(query, query.read_bytes())).status_code, 303)
                        changes = [p.result(timeout=3).json()["revision"] for p in waiting]
                        self.assertEqual(changes[0], changes[1])
                        self.assertNotEqual(changes[0], update)
                        self.assertEqual(config.read_bytes(), before)
                        self.assertEqual(watch(only_models).json()["revision"], model_cursor)
                        pending = pool.submit(watch, first, changes[0])
                        self.assertEqual(client.post("/v1/disconnect", headers=first).status_code, 204)
                        self.assertEqual(pending.result(timeout=3).status_code, 403)
                    self.assertEqual(offers(first).status_code, 403)
                    self.assertEqual(offers(second).status_code, 200)

    def test_watch_expires_and_an_empty_scope_exposes_no_catalog_changes(self):
        grants = Grants("https://example.org", [], lifetime=60)
        origin = grants.origin
        pair = grants.connect(origin, models=False, graphs=False)
        token = pair["grant"]
        cursor = grants.next_change(origin, token, "")
        grants.catalog_changed(models=True, graphs=True)
        with patch("lodeon_customizer.grants.CATALOG_POLL_SECONDS", 0):
            self.assertEqual(grants.next_change(origin, token, cursor["revision"]), cursor)
        grant = grants.get(origin, token)
        grant.catalog_polling = True
        with self.assertRaisesRegex(ValueError, "busy"):
            grants.next_change(origin, token, "")
        grant.ends = 0
        with self.assertRaisesRegex(ValueError, "denied"):
            grants.next_change(origin, token, cursor["revision"])
