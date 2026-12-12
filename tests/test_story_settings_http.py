"""Exercise the desktop-only Git forms through their HTTP and grant boundaries."""

from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from lodeon_customizer.http_service import ModelService


class StorySettingsHTTPTest(unittest.TestCase):
    def test_only_local_forms_can_manage_destinations_and_only_for_visible_stories(self):
        origin = "https://editor.example.org"
        instance = origin + "/lodeon/"
        models = SimpleNamespace(origin=origin, instance=instance, profile_ids=(), brokers={}, instance_settings={})
        with ExitStack() as stack:
            root = Path(stack.enter_context(TemporaryDirectory()))
            (root / ".data").mkdir()
            server = stack.enter_context(ModelService(("127.0.0.1", 0), models, data=root))
            Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            local = f"http://127.0.0.1:{server.server_port}"
            client = stack.enter_context(httpx.Client(base_url=local, trust_env=False))
            # The OS store and the Git provider are outside the desktop HTTP interface.
            server.git_credentials = SimpleNamespace(store=lambda *args: "session", forget=lambda *args: True,
                                                     resolve=lambda *args: "sample-token")
            read_branches = stack.enter_context(patch("lodeon_customizer.story_settings_page.discover_branches",
                                                       return_value=["main", "review"]))

            def post(action, **fields):
                return client.post("/stories/" + action, json=fields, headers={"Origin": local})

            state = client.get("/stories/settings").json()
            draft = dict(revision=state["revision"], name="Team", url="https://gitlab.example.org/team/stories",
                         credentialName="Research", token="sample-token")
            self.assertEqual(post("test-repository", **draft).json(), {"branches": ["main", "review"]})
            self.assertFalse(any((root / ".data").iterdir()))
            saved = post("save-repository", **draft)
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertNotIn("sample-token", saved.text)
            self.assertNotIn(b"sample-token", next((root / ".data").iterdir()).read_bytes())
            repo = saved.json()["repositories"][0]
            target = dict(revision=saved.json()["revision"], storyId="story", repo=repo["id"], branch="main",
                          folder="stories/bari", html=True)
            self.assertEqual(post("save-destination", **target).status_code, 400)
            grant = client.post("/v1/connect", headers={"Origin": origin},
                                json={"instance": instance, "models": False, "knowledgeGraphs": False}).json()["grant"]
            hosted = {"Origin": origin, "Authorization": "Bearer " + grant}
            roster = {"storyWorkspaceId": str(uuid4()), "stories": [{"id": "story", "title": "Bari"}]}
            client.post("/v1/update", headers=hosted, json=roster).raise_for_status()
            self.assertGreaterEqual(client.get("/stories/settings", headers=hosted).status_code, 400)
            self.assertEqual(client.post("/stories/save-repository", headers=hosted, json=draft).status_code, 403)
            preview = {"reviewId": str(uuid4()), "revision": target["revision"]}
            for path in ("review-all", "confirm-all"):
                self.assertEqual(client.post("/stories/" + path, headers=hosted, json=preview).status_code, 403)
            self.assertEqual(post("review-all", **preview).json(), {"reviewId": preview["reviewId"], "rows": []})
            self.assertEqual(post("cancel-review", **preview).status_code, 200)
            self.assertEqual(post("confirm-all", **preview).status_code, 400)
            self.assertEqual(post("test-repository", revision=target["revision"], url="https://other.example.org/team/repo",
                                  credentialId=repo["credentialId"]).status_code, 400)
            self.assertEqual(read_branches.call_count, 2)
            result = post("save-destination", **target)
            self.assertEqual(result.status_code, 200, result.text)
            self.assertTrue(result.json()["destinations"]["story"]["html"])
            self.assertEqual(post("save-destination", **target).status_code, 409)
            consent = {"repo": repo["id"], "branch": target["branch"], "folder": target["folder"]}
            target.update(revision=result.json()["revision"], chats=True, consent=consent)
            opted_in = post("save-destination", **target).json()
            self.assertTrue(opted_in["destinations"]["story"]["chats"])
            server.git_credentials.resolve = lambda *args: ""
            renewed = post("save-repository", **{**draft, "id": repo["id"], "credentialId": repo["credentialId"],
                                                 "revision": opted_in["revision"]}).json()
            self.assertNotEqual(renewed["repositories"][0]["credentialId"], repo["credentialId"])
            self.assertTrue(renewed["chatConsentReset"])
            self.assertFalse(renewed["destinations"]["story"]["chats"])
            self.assertTrue(renewed["destinations"]["story"]["html"])
            client.post("/v1/disconnect", headers=hosted).raise_for_status()
            disconnected = client.get("/stories/settings").json()
            self.assertEqual(disconnected["destinations"], {})
            self.assertEqual(disconnected["repositories"][0]["linkedStories"], 1)
            removed = post("remove-repository", revision=disconnected["revision"], id=repo["id"])
            self.assertEqual(removed.json()["repositories"], [])
