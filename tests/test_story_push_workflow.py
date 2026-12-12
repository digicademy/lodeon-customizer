"""Verify the boundary between the user's review, Git confirmation and local receipt."""

from contextlib import ExitStack, nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import yaml

from lodeon_customizer import story_git_pull, story_git_push, story_sync
from lodeon_customizer.grants import Grants
from lodeon_customizer.model_form import FormError
from lodeon_customizer.story_destinations import StoryDestinations
from lodeon_customizer.story_outputs import ARCHIVE, PROJECT, story_outputs
from lodeon_customizer.story_settings_page import _view
from test_story_git_pull import files_client
from test_story_outputs import snapshot, zipped


class StoryPushWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.workspace = str(uuid4())
        stack = self.stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory()))
        (root / ".data").mkdir()
        instance = "https://editor.example.org/workbench/"
        self.store = StoryDestinations(root, instance)
        self.repo = self.store.save_repository(self.revision(), name="Team", url="https://gitlab.example.org/team/data",
                                              credential_id="account", credential_name="Research", branches=["main"])
        self.store.save_destination(self.revision(), "one", repo=self.repo, branch="main", folder="stories/one")
        self.origin = "https://editor.example.org"
        grants = Grants(self.origin, [])
        self.server = SimpleNamespace(data=root, folder_warning="", models=SimpleNamespace(instance=instance),
                                      settings_lock=RLock(), git_credentials=Mock(), grants=grants)
        self.connection = self.connect()
        outputs = SimpleNamespace(files={"story.md": b"Text"}, digests={"story.md": "a" * 64},
                                  fingerprint="capture-1", chat_count=0)
        self.capture = stack.enter_context(patch.object(story_sync, "_capture", return_value=outputs))
        self.commit = "c" * 40
        self.plan = SimpleNamespace(head="b" * 40, manifest={"story.md": {"digest": "a" * 64, "oid": "a" * 40}},
                                    changes={"add": ["story.md"], "update": [], "remove": []})
        self.prepare = stack.enter_context(patch.object(story_sync, "prepare_push", return_value=self.plan))
        self.push = stack.enter_context(patch.object(story_sync, "push_reviewed", side_effect=self.deliver))
        self.outcome = stack.enter_context(patch.object(story_sync, "push_outcome", return_value="accepted"))

    def revision(self):
        return self.store.snapshot()["revision"]

    def connect(self):
        grants = self.server.grants
        connection = grants.connect(self.origin, models=False, graphs=False)
        roster = {"storyWorkspaceId": self.workspace, "stories": [{"id": "one", "title": "Bari"}]}
        grants.update(self.origin, connection["grant"], roster, {})
        return connection

    def review(self):
        key = str(uuid4())
        return story_sync.open_review(self.server, {"storyId": "one", "reviewId": key, "revision": self.revision()})

    def confirm(self, review):
        return story_sync.confirm_push(self.server, {"reviewId": review["reviewId"], "message": "Correct the title",
                                                     "name": "Story Author", "email": "author@example.org"})

    def versions(self, editor, remote):
        self.capture.side_effect = lambda server, story, target, owner: story_outputs(
            zipped(editor), story, chats=target["chats"], html=target["html"], zip=target["zip"])
        self.prepare.side_effect = story_git_push.prepare_push
        for module in (story_git_push, story_git_pull):
            self.stack.enter_context(patch.object(module, "git_client", side_effect=lambda *a, **k: nullcontext(
                files_client({"stories/one/" + name: content for name, content in remote.items()}))))
        self.stack.enter_context(patch.object(self.server.grants, "prepare_story_pull",
                                              return_value={"localChatCount": 0, "incomingChatCount": 0}))
        self.stack.enter_context(patch.object(self.server.grants, "apply_story_pull"))

    def test_explicit_identical_first_binding_then_convergence_and_later_edit(self):
        editor, remote = snapshot(), snapshot()
        self.versions(editor, remote)
        first = self.review()
        self.assertEqual((first["direction"], first["firstSync"], first["push"]["changed"]), ("conflict", True, False))
        story_sync.confirm_push(self.server, {"reviewId": first["reviewId"]})
        self.push.assert_not_called()
        self.assertNotIn("account", self.store.snapshot()["authors"])
        self.assertEqual(self.review()["direction"], "current")
        for entries in (editor, remote):
            project = json.loads(entries[PROJECT])
            project["project"]["title"] = "The same independent change"
            entries.update({PROJECT: json.dumps(project).encode(), "story.md": b"Both versions agree"})
        same = self.review()
        self.assertEqual(same["direction"], "current")
        self.assertEqual(self.store.snapshot()["destinations"]["one"]["lastPull"]["commit"], same["head"])
        editor["assets/images/public.png"] = b"edited"
        self.assertEqual(self.review()["direction"], "push")
        project = json.loads(remote[PROJECT])
        project["project"]["id"] = "another"
        remote[PROJECT] = json.dumps(project).encode()
        with self.assertRaisesRegex(FormError, "different story"):
            self.review()

    def test_pull_with_chats_off_and_zip_on_preserves_the_git_only_conversation(self):
        editor, remote = snapshot(), snapshot(chats=True)
        remote[ARCHIVE] = zipped(remote)
        self.store.save_destination(self.revision(), "one", repo=self.repo, branch="main",
                                    folder="stories/one", chats=False, zip=True)
        self.versions(editor, remote)
        first = self.review()
        self.assertEqual(first["direction"], "conflict")
        self.assertIn("error", first["push"])
        story_sync.confirm_pull(self.server, {**first, "useGitVersion": True})
        self.assertEqual(self.review()["direction"], "current")
        editor["assets/images/public.png"] = b"edited"
        with self.assertRaisesRegex(FormError, "overlaps"):
            self.review()
        self.push.assert_not_called()

    def test_open_uses_the_bound_targets_chat_projection_for_the_new_workspace(self):
        editor, remote = snapshot(), snapshot(chats=True)
        remote[ARCHIVE] = zipped(remote)
        self.versions(editor, remote)
        for chats in (True, False):
            with self.subTest(import_chats=chats):
                # The one-time import's chat choice is independent of the
                # destination. The next sync sees the Editor's chosen projection.
                self.store.save_destination(self.revision(), "one", repo=self.repo, branch="main",
                                            folder="stories/one", chats=not chats, zip=True)
                self.workspace = str(uuid4())
                owner = self.connect()
                self.server.grants.update(self.origin, owner["grant"], {"storyWorkspaceId": self.workspace, "stories": []}, {})
                opening = story_sync.review_open(self.server, {"repo": self.repo, "branch": "main", "folder": "stories/one",
                    "chats": chats, "revision": self.revision(), "reviewId": str(uuid4())})
                story_sync.confirm_pull(self.server, opening)
                self.connect()
                self.assertEqual(self.review()["direction"], "current")

    def deliver(self, plan, token, message, name, email, before_send):
        before_send(self.commit)
        self.assertEqual(self.store.snapshot()["destinations"]["one"]["pendingPush"]["commit"], self.commit)
        return self.commit

    def test_confirm_once_and_recover_an_interrupted_receipt(self):
        review = self.review()
        self.push.assert_not_called()
        self.assertIsNone(review["author"])
        with patch.object(StoryDestinations, "finish_push", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(FormError, "GitLab accepted the push"):
                self.confirm(review)
        with self.assertRaises(FormError):
            self.confirm(review)
        self.assertEqual(self.push.call_count, 1)
        self.plan.changes = {"add": [], "update": [], "remove": []}
        reopened = self.review()
        self.assertFalse(reopened["changed"])
        self.assertEqual(reopened["author"]["email"], "author@example.org")
        target = self.store.snapshot()["destinations"]["one"]
        self.assertNotIn("pendingPush", target)
        self.assertEqual(target["lastPush"]["commit"], self.commit)
        self.assertEqual(self.prepare.call_args.args[-1], self.plan.manifest)

    def test_cancel_changed_story_and_changed_grant_block_submission(self):
        review = self.review()
        story_sync.cancel_review(self.server, review)
        with self.assertRaises(FormError):
            self.confirm(review)
        review = self.review()
        self.capture.return_value.fingerprint = "capture-2"
        with self.assertRaisesRegex(FormError, "changed after the preview"):
            self.confirm(review)
        review = self.review()
        self.connect()
        with self.assertRaisesRegex(FormError, "preview is closed"):
            self.confirm(review)
        self.push.assert_not_called()

    def test_pending_recovery_preserves_the_original_browser_unassigned_receipts_need_first_review(self):
        editor, remote = snapshot(), {}
        self.versions(editor, remote)
        original_workspace = self.workspace
        with patch.object(StoryDestinations, "finish_push", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(FormError, "accepted"):
                self.confirm(self.review())
        remote.update(editor)
        self.workspace = str(uuid4())
        self.connect()
        first = self.review()
        self.assertTrue(first["firstSync"])
        target = self.store.snapshot()["destinations"]["one"]
        self.assertEqual(set(target["workspaces"]), {original_workspace})
        self.assertNotIn("lastCommit", _view(self.server, self.store.snapshot())["destinations"]["one"])
        # A destination saved before its Editor supplied workspace identities
        # can still prove file ownership, but cannot identify this browser.
        document = yaml.safe_load(self.store.path.read_bytes())
        del document["destinations"][self.store.instance]["one"]["workspaces"]
        self.store.path.write_text(yaml.safe_dump(document), encoding="utf-8")
        self.workspace = original_workspace
        self.connect()
        self.assertTrue(self.review()["firstSync"])

    def test_orphan_previews_release_their_snapshot_after_expiry_revoke_and_roster_changes(self):
        grants = self.server.grants
        self.review()
        self.assertTrue(grants.story_reviews)
        grants.get(self.origin, self.connection["grant"]).ends = 0
        grants.prune_story_reviews(blocking=False)
        self.assertFalse(grants.story_reviews)
        connection = self.connect()
        self.review()
        grants.revoke(connection["connectionId"])
        self.assertFalse(grants.story_reviews)
        connection = self.connect()
        self.review()
        grants.update(self.origin, connection["grant"], {"storyWorkspaceId": self.workspace, "stories": []}, {})
        self.assertFalse(grants.story_reviews)
        self.connect()
        self.review()
        grants.prune_story_reviews(revision="changed settings")
        self.assertFalse(grants.story_reviews)
        self.review()
        grants.close()
        self.assertFalse(grants.story_reviews)

    def setup_pull(self):
        grants = self.server.grants
        remote = SimpleNamespace(story_id="one", title="Updated story", head="b" * 40, archive=b"editor archive",
                                 repository_chats=True, projected_project_digest="3" * 64, exports={}, withheld_zip=None,
                                 manifest={PROJECT: {"oid": "b" * 40, "digest": "2" * 64},
                                           "assets/new.png": {"oid": "d" * 40, "digest": "d" * 64}})
        self.read = self.stack.enter_context(patch.object(story_sync, "read_story", return_value=remote))
        self.head = self.stack.enter_context(patch.object(story_sync, "verify_story_head"))
        self.stage = self.stack.enter_context(patch.object(grants, "prepare_story_pull", return_value={
            "localChatCount": 2, "incomingChatCount": 0}))
        self.apply = self.stack.enter_context(patch.object(grants, "apply_story_pull"))
        self.prepare.side_effect = story_sync.RemoteStoryChanged("Changed editable story.")
        self.capture.return_value.digests = {PROJECT: "1" * 64, "assets/old.jpg": "e" * 64}

    def test_pull_review_checks_both_ends_and_preserves_owned_exports(self):
        self.setup_pull()
        old = {PROJECT: {"oid": "1" * 40, "digest": "1" * 64},
               "assets/old.jpg": {"oid": "e" * 40, "digest": "e" * 64},
               "story.md": {"oid": "a" * 40, "digest": "a" * 64}}
        self.store.stage_push(self.revision(), "one", {"commit": self.commit, "base": "a" * 40, "manifest": old,
                              "chats": False}, {"name": "Author", "email": "author@example.org"}, workspace=self.workspace)
        self.store.finish_push(self.revision(), "one", self.commit, accepted=True)
        review = self.review()
        self.assertEqual(review["direction"], "pull")
        self.assertFalse(review["requiresChoice"])
        self.assertEqual(review["changes"], {"add": ["assets/new.png"], "remove": ["assets/old.jpg"], "update": [PROJECT]})
        self.assertFalse(review["chats"])
        self.assertEqual((review["localChatCount"], review["incomingChatCount"]), (2, 0))
        self.apply.assert_not_called()
        self.head.side_effect = FormError("branch changed")
        with self.assertRaisesRegex(FormError, "branch changed"):
            story_sync.confirm_pull(self.server, review)
        self.assertIn("lastPush", self.store.snapshot()["destinations"]["one"])
        self.head.side_effect = None
        review = self.review()
        self.capture.return_value.digests[PROJECT] = "4" * 64
        with self.assertRaisesRegex(FormError, "changed after the preview"):
            story_sync.confirm_pull(self.server, review)
        review = self.review()
        self.assertTrue(review["requiresChoice"])
        with self.assertRaisesRegex(FormError, "Use Git version"):
            story_sync.confirm_pull(self.server, review)
        self.apply.assert_not_called()
        review = self.review()
        result = story_sync.confirm_pull(self.server, {**review, "useGitVersion": True})
        self.apply.assert_called_once_with(review["reviewId"], connection=self.connection["connectionId"])
        self.assertFalse(result["created"])
        snapshot = self.store.snapshot()
        target = snapshot["destinations"]["one"]
        self.assertNotIn("lastPush", target)
        self.assertEqual(target["lastPull"]["manifest"], {**self.read.return_value.manifest, "story.md": old["story.md"]})
        self.assertEqual(target["lastPull"]["localProjectDigest"], "3" * 64)
        self.assertEqual(set(_view(self.server, snapshot)["destinations"]["one"]),
                         {"repo", "branch", "folder", "chats", "html", "zip", "lastCommit"})
        with self.assertRaisesRegex(FormError, "preview is closed"):
            story_sync.confirm_pull(self.server, review)

    def test_open_keeps_an_existing_link_for_an_absent_id_and_starts_chats_off(self):
        self.setup_pull()
        self.store.save_destination(self.revision(), "one", repo=self.repo, branch="main",
                                    folder="stories/one", chats=True)
        self.store.stage_push(self.revision(), "one", {"commit": self.commit, "base": "a" * 40,
                              "manifest": self.plan.manifest, "chats": True},
                              {"name": "Author", "email": "author@example.org"}, workspace=self.workspace)
        self.store.finish_push(self.revision(), "one", self.commit, accepted=True)
        snapshot = self.store.snapshot()
        self.server.grants.update(self.origin, self.connection["grant"], {"storyWorkspaceId": self.workspace, "stories": []}, {})
        source = {"reviewId": str(uuid4()), "revision": self.revision(), "repo": self.repo,
                  "branch": "main", "folder": "other/source"}
        review = story_sync.review_open(self.server, source)
        self.assertEqual(review["existingDestination"], {"repository": "Team", "branch": "main",
                                                         "folder": "stories/one", "chats": True})
        self.assertTrue(review["create"])
        self.assertFalse(review["chats"])
        self.read.assert_called_once_with(self.store.snapshot()["repositories"][0]["url"],
            self.server.git_credentials.resolve.return_value, "main", "other/source", chats=False, expected_story=None)
        result = story_sync.confirm_pull(self.server, review)
        self.assertTrue(result["created"])
        self.assertEqual(self.store.snapshot(), snapshot)
        self.read.return_value.story_id = "another"
        review = story_sync.review_open(self.server, {**source, "reviewId": str(uuid4()), "chats": True})
        self.assertNotIn("existingDestination", review)
        self.assertTrue(review["chats"])
        story_sync.confirm_pull(self.server, review)
        self.capture.assert_not_called()
        self.assertEqual(self.store.snapshot(), snapshot)
