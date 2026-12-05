"""Batch confirmations with real receipts and immutable, in-memory Git response fixtures."""

from contextlib import nullcontext
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from dulwich.objects import Blob

from lodeon_customizer import story_batch, story_git_pull, story_git_push, story_sync
from lodeon_customizer.configuration import ConfigError
from lodeon_customizer.grants import Grants
from lodeon_customizer.model_form import FormError
from lodeon_customizer.story_destinations import StoryDestinations
from lodeon_customizer.story_outputs import PROJECT, output_digest
from test_story_git_pull import files_client
from test_story_git_push import REF, URL
from test_story_outputs import snapshot, zipped


def files(story, title):
    entries = snapshot()
    project = json.loads(entries[PROJECT])
    project["project"].update(id=story, title=title)
    entries[PROJECT] = json.dumps(project).encode()
    entries["story.md"] = title.encode()
    return entries


class StoryBatchTest(unittest.TestCase):
    def setUp(self):
        self.workspace = str(uuid4())
        root = Path(self.enterContext(TemporaryDirectory()))
        (root / ".data").mkdir()
        self.origin = "https://editor.example.org"
        self.grants = Grants(self.origin, [])
        self.server = SimpleNamespace(data=root, folder_warning="", models=SimpleNamespace(instance=self.origin),
                                      grants=self.grants, settings_lock=RLock(),
                                      git_credentials=SimpleNamespace(resolve=lambda *_: "fixture"))
        self.settings = StoryDestinations(root, self.origin)
        self.repo = self.settings.save_repository(self.revision(), name="Team", url=URL,
                                                  credential_id="account", credential_name="Author", branches=["main"])
        self.author = {"name": "Author", "email": "author@example.org"}
        self.stories = ("outgoing", "incoming", "diverged", "sibling")
        self.editor = {s: files(s, "Original") for s in self.stories}
        self.remote, self.prepared, self.sent = {}, {}, []
        for story in self.stories:
            self.settings.save_destination(self.revision(), story, repo=self.repo, branch="main", folder=story)
        for story in ("incoming", "diverged"):
            manifest = {p: {"oid": Blob.from_string(b).id.decode(), "digest": output_digest(p, b)}
                        for p, b in self.editor[story].items()}
            revision = self.settings.stage_push(self.revision(), story, {"commit": "a" * 40, "base": "b" * 40,
                                                "manifest": manifest, "chats": False}, self.author, workspace=self.workspace)
            self.settings.finish_push(revision, story, "a" * 40, accepted=True)
            self.remote.update({story + "/" + p: b for p, b in files(story, "Edited in Git").items()})
        self.editor["diverged"] = files("diverged", "Edited in the Editor")
        self.connect()
        self.enterContext(patch.object(self.grants, "capture_story",
                                      side_effect=lambda story, *args, **kwargs: zipped(self.editor[story])))
        self.enterContext(patch.object(self.grants, "prepare_story_pull", side_effect=self.prepare_pull))
        self.enterContext(patch.object(self.grants, "apply_story_pull", side_effect=self.apply_pull))
        for module in (story_git_pull, story_git_push):
            self.enterContext(patch.object(module, "git_client",
                                          side_effect=lambda *args, **kwargs: nullcontext(files_client(self.remote))))
        self.push = self.enterContext(patch.object(story_sync, "push_reviewed", side_effect=self.push_story))

    def revision(self):
        return self.settings.snapshot()["revision"]

    def connect(self):
        grant = self.grants.connect(self.origin, models=False, graphs=False)
        roster = {"storyWorkspaceId": self.workspace, "stories": [{"id": s, "title": s} for s in self.stories]}
        self.grants.update(self.origin, grant["grant"], roster, {})

    def prepare_pull(self, key, story, archive, **kwargs):
        with ZipFile(BytesIO(archive)) as entries:
            self.prepared[key] = story, {name: entries.read(name) for name in entries.namelist()}
        return {"localChatCount": 0, "incomingChatCount": 0}

    def apply_pull(self, key, **kwargs):
        story, entries = self.prepared.pop(key)
        self.editor[story] = {**entries, "story.md": json.loads(entries[PROJECT])["project"]["title"].encode()}

    def push_story(self, plan, token, message, name, email, before_send):
        self.assertEqual((message, name, email), ("Update stories", "Author", "author@example.org"))
        self.assertEqual(plan.head, files_client(self.remote).get_refs.return_value.refs[REF].decode())
        updated = self.remote.copy()
        for verb in ("add", "update"):
            for path in plan.changes[verb]:
                updated[plan.folder + "/" + path] = self.editor[plan.folder][path]
        for path in plan.changes["remove"]:
            del updated[plan.folder + "/" + path]
        commit = files_client(updated).get_refs.return_value.refs[REF].decode()
        before_send(commit)
        self.remote = updated
        self.sent.append(plan.folder)
        return commit

    def review(self):
        return story_batch.open_review(self.server, {"reviewId": str(uuid4()), "revision": self.revision()}, self.settings)

    def confirm(self, review, **actions):
        return story_batch.confirm(self.server, {"reviewId": review["reviewId"], "message": "Update stories",
                                   "choices": [{"storyId": s, "action": a} for s, a in actions.items()]}, self.settings)

    def test_selected_push_pull_and_sibling_push_skip_conflict_and_reopen_current(self):
        review = self.review()
        self.assertEqual([r["direction"] for r in review["rows"]], ["push", "pull", "conflict", "push"])
        self.assertFalse(self.grants.story_reviews)
        self.assertFalse(self.sent)
        results = self.confirm(review, outgoing="push", incoming="pull", sibling="push")
        self.assertEqual([r["status"] for r in results], ["pushed", "pulled", "skipped", "pushed"], results)
        self.assertEqual(self.sent, ["outgoing", "sibling"])
        self.assertEqual(self.editor["incoming"]["story.md"], b"Edited in Git")
        self.assertEqual(self.editor["diverged"]["story.md"], b"Edited in the Editor")
        with self.assertRaises(FormError):
            self.confirm(review, outgoing="push")
        retry = self.review()
        self.assertEqual([r["direction"] for r in retry["rows"]], ["current", "current", "conflict", "current"])
        self.assertEqual(self.confirm(retry, diverged="push")[2]["status"], "pushed")
        self.assertEqual(self.sent, ["outgoing", "sibling", "diverged"])

    def test_returning_browser_pulls_the_other_browsers_edit_in_the_same_package(self):
        story = "outgoing"
        original_workspace, original = self.workspace, self.editor[story]
        self.assertEqual(self.confirm(self.review(), outgoing="push")[0]["status"], "pushed")
        self.workspace = str(uuid4())
        grant = self.grants.connect(self.origin, models=False, graphs=False)
        self.grants.update(self.origin, grant["grant"], {"stories": [], "storyWorkspaceId": self.workspace}, {})
        opening = story_sync.review_open(self.server, {"reviewId": str(uuid4()), "revision": self.revision(),
                                         "repo": self.repo, "branch": "main", "folder": story})
        story_sync.confirm_pull(self.server, opening)
        self.connect()
        self.assertEqual(self.review()["rows"][0]["direction"], "current")
        self.editor[story] = files(story, "Edited in browser B")
        self.assertEqual(self.confirm(self.review(), outgoing="push")[0]["status"], "pushed")
        self.workspace, self.editor[story] = original_workspace, original
        self.connect()
        self.assertEqual(self.review()["rows"][0]["direction"], "pull")
        self.editor[story] = files(story, "Independent edit in browser A")
        self.assertEqual(self.review()["rows"][0]["direction"], "conflict")
        self.editor[story] = original
        self.assertEqual(self.confirm(self.review(), outgoing="pull")[0]["status"], "pulled")
        self.assertEqual(self.editor[story]["story.md"], b"Edited in browser B")

    def test_stale_content_external_commit_and_destination_never_reuse_the_decision(self):
        review = self.review()
        self.editor["outgoing"] = files("outgoing", "Unreviewed edit")
        results = self.confirm(review, outgoing="push", sibling="push")
        self.assertEqual([r["status"] for r in results], ["failed", "skipped", "skipped", "pushed"], results)
        self.assertEqual(self.sent, ["sibling"])
        review = self.review()
        self.remote["README"] = b"Unrelated external change"
        self.assertEqual(self.confirm(review, outgoing="push")[0]["status"], "failed")
        review = self.review()
        self.settings.unlink(self.revision(), "sibling")
        with self.assertRaises(ConfigError):
            self.confirm(review, outgoing="push")
        self.assertEqual(self.sent, ["sibling"])

    def test_cancel_replacement_editor_and_unreviewed_directions(self):
        review = self.review()
        with self.assertRaises(FormError):
            self.confirm(review, outgoing="pull")
        story_batch.cancel(self.server, review)
        with self.assertRaises(FormError):
            self.confirm(review, outgoing="push")
        review = self.review()
        self.connect()
        with self.assertRaises(FormError):
            self.confirm(review, outgoing="push")
        self.assertFalse(self.sent)

    def test_cancel_during_read_releases_the_row_and_stops_before_reading_other_stories(self):
        request = {"reviewId": str(uuid4()), "revision": self.revision()}
        read = story_sync.batch_row_review

        def cancel_during_read(*args, **kwargs):
            story_batch.cancel(self.server, request)
            return read(*args, **kwargs)

        with patch.object(story_sync, "batch_row_review", side_effect=cancel_during_read) as reader:
            with self.assertRaisesRegex(FormError, "closed"):
                story_batch.open_review(self.server, request, self.settings)
        self.assertEqual(reader.call_count, 1)
        self.assertIsNone(self.grants.story_batch)
        self.assertFalse(self.grants.story_reviews)

    def test_unknown_push_outcome_blocks_later_sibling_until_a_new_review(self):
        def interrupted(plan, token, message, name, email, before_send):
            before_send("e" * 40)
            raise FormError("The Git server did not confirm the push.")

        self.push.side_effect = interrupted
        results = self.confirm(self.review(), outgoing="push", sibling="push")
        self.assertEqual([r["status"] for r in results], ["failed", "skipped", "skipped", "failed"])
        self.assertIn("earlier push", results[-1]["error"])
        self.assertEqual(self.push.call_count, 1)
        self.assertIn("pendingPush", self.settings.snapshot()["destinations"]["outgoing"])

    def test_external_commit_between_two_selected_siblings_preserves_first_receipt(self):
        def moved_after_push(*args, **kwargs):
            reviewed_commit = self.push_story(*args, **kwargs)
            self.remote["README"] = b"Another author's commit"
            return reviewed_commit

        self.push.side_effect = moved_after_push
        results = self.confirm(self.review(), outgoing="push", sibling="push")
        self.assertEqual([r["status"] for r in results], ["pushed", "skipped", "skipped", "failed"])
        targets = self.settings.snapshot()["destinations"]
        self.assertEqual(targets["outgoing"]["lastPush"]["commit"], results[0]["commit"])
        self.assertNotIn("lastPush", targets["sibling"])
        self.assertEqual(self.sent, ["outgoing"])
