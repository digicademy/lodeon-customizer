"""Verify the boundary between the user's review, Git confirmation and local receipt."""

from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from lodeon_customizer import story_push
from lodeon_customizer.grants import Grants
from lodeon_customizer.model_form import FormError
from lodeon_customizer.story_destinations import StoryDestinations


class StoryPushWorkflowTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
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
        self.capture = stack.enter_context(patch.object(story_push, "_capture", return_value=outputs))
        self.commit = "c" * 40
        self.plan = SimpleNamespace(head="b" * 40, manifest={"story.md": {"digest": "a" * 64, "oid": "a" * 40}},
                                    changes={"add": ["story.md"], "update": [], "remove": []})
        self.prepare = stack.enter_context(patch.object(story_push, "prepare_push", return_value=self.plan))
        self.push = stack.enter_context(patch.object(story_push, "push_reviewed", side_effect=self.deliver))
        self.outcome = stack.enter_context(patch.object(story_push, "push_outcome", return_value="accepted"))

    def revision(self):
        return self.store.snapshot()["revision"]

    def connect(self):
        grants = self.server.grants
        connection = grants.connect(self.origin, models=False, graphs=False)
        grants.update(self.origin, connection["grant"], {"stories": [{"id": "one", "title": "Bari"}]}, {})
        return connection

    def review(self):
        key = str(uuid4())
        return story_push.open_review(self.server, {"storyId": "one", "reviewId": key, "revision": self.revision()})

    def confirm(self, review):
        return story_push.confirm_review(self.server, {"reviewId": review["reviewId"], "message": "Correct the title",
                                                     "name": "Story Author", "email": "author@example.org"})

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
        story_push.cancel_review(self.server, review)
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
        grants.update(self.origin, connection["grant"], {"stories": []}, {})
        self.assertFalse(grants.story_reviews)
        self.connect()
        self.review()
        grants.prune_story_reviews(revision="changed settings")
        self.assertFalse(grants.story_reviews)
        self.review()
        grants.close()
        self.assertFalse(grants.story_reviews)
