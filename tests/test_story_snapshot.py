"""Transfer a single requested archive from its live Editor over loopback."""

import json
import re
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import httpx

from lodeon_customizer.http_service import ModelService
from lodeon_customizer.errors import FormError


class StorySnapshotTest(unittest.TestCase):
    origin = "https://stories.example.org"
    instance = origin + "/editor/"
    roster = [{"id": "story", "title": "Closed story"}]

    def setUp(self):
        self.workspace = str(uuid4())
        models = SimpleNamespace(origin=self.origin, instance=self.instance, profile_ids=(),
                                 brokers={}, instance_settings={})
        server = ModelService(("127.0.0.1", 0), models)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False)
        self.addCleanup(self.client.close)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.addCleanup(self.pool.shutdown)
        self.grants = server.grants
        self.addCleanup(self.grants.close)
        self.owner = self.connect()

    def connect(self):
        pair = self.client.post("/v1/connect", headers={"Origin": self.origin}, json={
            "instance": self.instance, "models": False, "knowledgeGraphs": False})
        pair.raise_for_status()
        return {"Origin": self.origin, "Authorization": "Bearer " + pair.json()["grant"]}

    def update(self, tab, stories):
        roster = {"stories": stories, "storyWorkspaceId": self.workspace}
        self.client.post("/v1/update", headers=tab, json=roster).raise_for_status()

    def request_snapshot(self, chats=False):
        self.update(self.owner, self.roster)
        connection = self.grants.story_connection("story")
        future = self.pool.submit(self.grants.capture_story, "story", chats, connection=connection)
        with self.grants.lock:
            owner = self.grants.get(self.origin, self.owner["Authorization"].removeprefix("Bearer "))
            self.assertTrue(self.grants.lock.wait_for(lambda: owner.snapshot is not None, timeout=2))
        poll = self.client.post("/v1/changes", headers=self.owner, json={"revision": ""})
        poll.raise_for_status()
        request = poll.json()["storySnapshot"]
        self.assertEqual(request, {"requestId": request["requestId"], "storyId": "story", "includeChats": chats})
        return future, {**self.owner, "X-LODEON-Request-ID": request["requestId"]}

    def test_published_story_list_requests_over_loopback(self):
        protocol = (Path(__file__).resolve().parents[1] / "PROTOCOL.md").read_text(encoding="utf-8")
        # Use the published JSON bodies so a change to an example is exercised here.
        examples = dict(re.findall(
            r"^`POST (/v1/[\w/-]+)`\n\n```json\n(.*?)\n```$", protocol, re.M | re.S
        ))
        origin = {"Origin": self.origin}
        handshake = json.loads(examples["/v1/connect"])
        for headers in ({}, {"Origin": "null"}, {"Origin": "https://other.example.org"}):
            with self.subTest(headers=headers):
                reply = self.client.post("/v1/connect", headers=headers, json=handshake)
                self.assertEqual(reply.status_code, 403)
                self.assertNotIn("Access-Control-Allow-Origin", reply.headers)
        pair = self.client.post("/v1/connect", headers=origin, json=handshake)
        self.assertEqual(pair.status_code, 200)
        self.assertEqual(pair.headers["Access-Control-Allow-Origin"], self.origin)
        self.assertEqual(pair.headers["Vary"], "Origin")
        self.assertEqual(pair.headers["Cache-Control"], "no-store")
        auth = {**origin, "Authorization": "Bearer " + pair.json()["grant"]}
        roster = json.loads(examples["/v1/update"])
        updated = self.client.post("/v1/update", headers=auth, json=roster)
        self.assertEqual((updated.status_code, updated.json()), (200, {}))
        self.assertEqual(self.client.get("/stories/status").json()["stories"], roster["stories"])
        for route in ("/v1/catalog", "/v1/graphs"):
            self.assertEqual(self.client.get(route, headers=auth).status_code, 403)

    def test_only_requesting_grant_receives_and_answers_once(self):
        other = self.connect()
        future, headers = self.request_snapshot(chats=True)
        route = "/v1/stories/snapshot"
        requested = "authorization,content-type,x-lodeon-request-id"
        preflight = {"Origin": self.origin, "Access-Control-Request-Method": "POST",
                     "Access-Control-Request-Headers": requested}
        self.assertEqual(self.client.options(route, headers=preflight).status_code, 204)
        self.assertEqual(self.client.options("/v1/update", headers=preflight).status_code, 403)
        self.assertNotIn("storySnapshot", self.client.post("/v1/changes", headers=other,
                                                            json={"revision": ""}).json())
        self.assertNotIn("storySnapshot", self.client.post("/v1/changes", headers=self.owner,
                                                            json={"revision": ""}).json())
        for invalid, status in ((self.owner, 400), ({**headers, **other}, 410),
                                ({**headers, "Origin": "https://another.example.org"}, 403)):
            self.assertEqual(self.client.post(route, headers=invalid, json={"error": "unavailable"}).status_code, status)
        archive = b"PK" + b"m" * (2 * 1024 * 1024)
        response = self.client.post(route, headers={**headers, "Content-Type": "application/zip"}, content=archive)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(future.result(timeout=2), archive)
        self.assertEqual(self.client.post(route, headers=headers, json={"error": "unavailable"}).status_code, 410)

    def test_unavailable_missing_oversize_and_invalid_replies_release_the_request(self):
        for reason, message, status in (("asset_missing", "file is missing", 204),
                                        ("unavailable", "could not be read", 204),
                                        ("private error details", "could not be read", 400)):
            with self.subTest(reason=reason):
                future, headers = self.request_snapshot()
                reply = self.client.post("/v1/stories/snapshot", headers=headers, json={"error": reason})
                self.assertEqual(reply.status_code, status)
                with self.assertRaisesRegex(FormError, message):
                    future.result(timeout=2)
        future, headers = self.request_snapshot()
        with patch("lodeon_customizer.http_service.SNAPSHOT_BODY_LIMIT", 4):
            oversized = self.client.post("/v1/stories/snapshot", headers={**headers, "Content-Type": "application/zip"},
                                         content=b"12345")
            self.assertEqual(oversized.status_code, 413)
        with self.assertRaisesRegex(FormError, "transfer limit"):
            future.result(timeout=2)

    def test_changed_roster_or_connection_invalidates_waiting_and_reviewed_transfers(self):
        future, headers = self.request_snapshot()
        self.update(self.owner, [])
        with self.assertRaises(FormError):
            future.result(timeout=2)
        self.assertEqual(self.client.post("/v1/stories/snapshot", headers=headers, json={"error": "unavailable"}).status_code, 410)
        future, _ = self.request_snapshot()
        before = self.grants.story_connection("story")
        self.update(self.connect(), self.roster)
        with self.assertRaises(FormError):
            future.result(timeout=2)
        with self.assertRaisesRegex(FormError, "changed"):
            self.grants.capture_story("story", False, connection=before)

    def test_disconnect_or_expiry_discards_an_in_flight_capture(self):
        for reason in ("disconnect", "expire"):
            with self.subTest(reason=reason):
                self.owner = self.connect()
                future, headers = self.request_snapshot()
                if reason == "disconnect":
                    reply = self.client.post("/v1/disconnect", headers=self.owner)
                    self.assertEqual(reply.status_code, 204)
                else:
                    token = self.owner["Authorization"].removeprefix("Bearer ")
                    with self.grants.lock:
                        self.grants.get(self.origin, token).ends = 0
                        self.grants.lock.notify_all()
                with self.assertRaises(FormError):
                    future.result(timeout=2)
                late = self.client.post("/v1/stories/snapshot", headers=headers, json={"error": "unavailable"})
                self.assertEqual(late.status_code, 403)

    def test_pull_requires_review_and_one_confirmed_claim_on_the_same_tab(self):
        other = self.connect()
        self.owner = self.connect()
        self.update(self.owner, [])
        link = self.grants.story_connection()
        future = self.pool.submit(self.grants.prepare_story_pull, "review", "new", b"ZIP",
                                  include_chats=False, create=True, connection=link)
        def notice():
            return self.client.post("/v1/changes", headers=self.owner,
                                    json={"revision": link}).json()["storyPull"]
        prepare = notice()
        key = prepare["requestId"]
        self.assertEqual(prepare, {"action": "prepare", "requestId": key, "storyId": "new",
                                   "includeChats": False, "create": True})
        uri = "/v1/stories/pull"
        headers = {**self.owner, "X-LODEON-Request-ID": key}
        wrong = {**other, "X-LODEON-Request-ID": key}
        privacy = {"Origin": self.origin, "Access-Control-Request-Headers": "authorization,x-lodeon-request-id"}
        for method in ("GET", "POST"):
            self.assertEqual(self.client.options(uri, headers={**privacy, "Access-Control-Request-Method": method}).status_code, 204)
        self.assertEqual(self.client.get(uri, headers=wrong).status_code, 410)
        self.assertEqual(self.client.get(uri, headers={**headers, "Origin": "https://other.invalid"}).status_code, 403)
        ack = lambda data: self.client.post(uri, headers=headers, json=data).status_code
        self.assertEqual(ack({"action": "claim"}), 400)
        response = self.client.get(uri, headers=headers)
        self.assertEqual((response.status_code, response.headers["Content-Type"], response.content),
                         (200, "application/zip", b"ZIP"))
        self.assertEqual(self.client.get(uri, headers=headers).status_code, 410)
        counts = {"localChatCount": 0, "incomingChatCount": 0}
        self.assertEqual(ack({**counts, "unexpected": "field"}), 400)
        self.assertEqual(ack(counts), 204)
        self.assertEqual(future.result(timeout=2), counts)
        self.assertEqual(ack({"action": "claim"}), 410)
        finish = self.pool.submit(self.grants.apply_story_pull, "review", connection=link)
        self.assertEqual(notice(), {"action": "apply", "requestId": key})
        self.assertEqual(ack({"action": "applied"}), 400)
        self.assertEqual(ack({"action": "claim"}), 204)
        self.assertEqual(ack({"action": "claim"}), 400)
        # Native storage may publish its new row before this tab acknowledges the write.
        self.update(self.owner, [{"id": "new", "title": "Imported"}])
        self.assertEqual(ack({"action": "applied"}), 204)
        self.assertIsNone(finish.result(timeout=2))
        self.assertEqual(ack({"action": "applied"}), 410)
        with self.assertRaises(FormError):
            self.grants.apply_story_pull("review", connection=link)
        with self.assertRaisesRegex(FormError, "already in your Editor. Use its sync settings"):
            self.grants.prepare_story_pull("again", "new", b"ZIP", include_chats=False, create=True, connection=link)
        with self.assertRaisesRegex(FormError, "connected Editor or its story list changed"):
            self.grants.prepare_story_pull("wrong tab", "new", b"ZIP", include_chats=False, create=True, connection="other")

    def test_second_tab_cancellation_and_tab_conflict_release_the_preview(self):
        self.update(self.owner, self.roster)
        link = self.grants.story_connection("story")
        def preparing():
            job = self.pool.submit(self.grants.prepare_story_pull, "review", "story", b"ZIP", include_chats=True,
                                   create=False, connection=link)
            while True:
                notice = self.client.post("/v1/changes", headers=self.owner, json={"revision": link}).json()["storyPull"]
                if notice["action"] == "prepare":
                    return job, {**self.owner, "X-LODEON-Request-ID": notice["requestId"]}
        uri = "/v1/stories/pull"
        future, headers = preparing()
        self.assertEqual(self.client.get(uri, headers=headers).status_code, 200)
        self.assertEqual(self.client.post(uri, headers=headers, json={"error": "open_elsewhere"}).status_code, 204)
        with self.assertRaisesRegex(FormError, "other Editor tab"):
            future.result(timeout=2)
        future, headers = preparing()
        self.grants.cancel_story_pull("review")
        with self.assertRaises(FormError):
            future.result(timeout=2)
        self.assertEqual(self.client.get(uri, headers=headers).status_code, 410)
        future, headers = preparing()
        self.update(self.connect(), self.roster)
        with self.assertRaises(FormError):
            future.result(timeout=2)
        self.assertEqual(self.client.get(uri, headers=headers).status_code, 410)
