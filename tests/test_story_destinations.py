"""Verify private, deployment-bound Git settings without opening a Git repository."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import yaml

from lodeon_customizer.configuration import ConfigError
from lodeon_customizer.model_form import FormError
from lodeon_customizer.story_destinations import StoryDestinations


class StoryDestinationsTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "package"
        (self.root / ".data").mkdir(parents=True)
        self.store = StoryDestinations(self.root, "https://editor.example/team")
        self.second = StoryDestinations(self.root, "https://editor.example/another")
        self.repo_fields = {"name": "Shared stories", "url": "https://gitlab.example/team/stories",
                            "credential_id": "account1", "credential_name": "Team", "branches": ["main", "review"]}
        self.repo = self.repository()

    def repository(self, **fields):
        return self.store.save_repository(self.store.snapshot()["revision"], **(self.repo_fields | fields))

    def bind(self, store, story, folder, **choices):
        options = {"repo": self.repo, "branch": "main", "folder": folder} | choices
        store.save_destination(store.snapshot()["revision"], story, **options)

    def test_siblings_and_private_outputs_survive_restart_independently_of_titles(self):
        self.bind(self.store, "a", "stories/first/")
        self.bind(self.store, "a", "stories/first", chats=True, zip=True)
        self.bind(self.store, "b", "stories/second", html=True)
        self.bind(self.second, "a", "stories/another")
        restarted = StoryDestinations(self.root, "https://EDITOR.example:443/team/").snapshot()
        self.assertEqual(restarted["repositories"][0]["linkedStories"], 3)
        self.assertEqual(restarted["destinations"], {
            "a": dict(repo=self.repo, branch="main", folder="stories/first", chats=True, html=False, zip=True),
            "b": dict(repo=self.repo, branch="main", folder="stories/second", chats=False, html=True, zip=False),
        })
        self.assertEqual(self.second.snapshot()["destinations"]["a"]["folder"], "stories/another")
        self.assertEqual([path.relative_to(self.root).as_posix() for path in self.root.rglob("*") if path.is_file()],
                         [".data/story-sync.yml"])
        disk = yaml.safe_load(self.store.path.read_bytes())
        self.assertEqual(set(disk["repositories"][self.repo]), {"name", "url", "credentialId", "credentialName", "branches"})

    def test_noop_updates_and_failed_publication_preserve_original_bytes(self):
        self.bind(self.store, "a", "catalogue")
        inode = self.store.path.stat().st_ino
        raw = self.store.path.read_bytes()
        self.repository(repository_id=self.repo, branches=["review", "main", "main"])
        self.bind(self.store, "a", "catalogue/")
        self.assertEqual(self.store.path.read_bytes(), raw)
        self.assertEqual(self.store.path.stat().st_ino, inode)
        with patch("lodeon_customizer.package_write.os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.bind(self.store, "a", "changed", html=True)
        self.assertEqual(self.store.path.read_bytes(), raw)
        self.assertEqual(list(self.store.path.parent.iterdir()), [self.store.path])

    def test_overlapping_folders_across_deployments_and_repo_aliases(self):
        self.bind(self.store, "a", "stories/one")
        with self.assertRaisesRegex(FormError, "already"):
            self.repository(url="https://GITLAB.example:443/Team/STORIES.git/")
        for folder in (".", "stories", "stories/one", "stories/one/deeper"):
            with self.subTest(folder=folder), self.assertRaisesRegex(FormError, "overlaps"):
                self.bind(self.second, "a", folder)
        self.bind(self.second, "b", "stories/one-more")
        self.bind(self.second, "a", ".", branch="review")
        with self.assertRaisesRegex(FormError, "overlaps"):
            self.bind(self.store, "c", "anything", branch="review")
        other = self.repository(url="https://gitlab.example/team/elsewhere")
        self.bind(self.store, "c", ".", repo=other)
        with self.assertRaisesRegex(FormError, "already"):
            self.repository(repository_id=other, url="https://gitlab.example/team/stories.git")
        self.assertEqual(self.store.snapshot()["destinations"]["c"]["repo"], other)

    def test_existing_repository_aliases_cannot_claim_the_same_tree(self):
        self.bind(self.store, "a", "published")
        # A package owner may have edited the private settings outside the app.
        state = yaml.safe_load(self.store.path.read_bytes())
        state["repositories"]["alias"] = {**state["repositories"][self.repo],
                                           "url": "https://gitlab.example/Team/Stories.git"}
        self.store.path.write_text(yaml.safe_dump(state))
        with self.assertRaisesRegex(FormError, "overlaps"):
            self.bind(self.second, "b", "published/subfolder", repo="alias")

    def test_retarget_requires_fresh_chat_consent_for_the_selected_location(self):
        origin = {"repo": self.repo, "branch": "main", "folder": "a"}
        self.bind(self.store, "one", "a", chats=True)
        self.assertFalse(self.store.snapshot()["destinations"]["one"]["chats"])
        self.bind(self.store, "one", "a", chats=True)
        self.bind(self.store, "one", "a", branch="review", chats=True, consent=origin)
        self.assertFalse(self.store.snapshot()["destinations"]["one"]["chats"])
        self.bind(self.store, "one", "a", branch="review", chats=True)
        self.bind(self.store, "one", "b", branch="review", chats=True)
        self.assertFalse(self.store.snapshot()["destinations"]["one"]["chats"])
        self.bind(self.store, "one", "a", chats=True, consent=origin)
        self.assertTrue(self.store.snapshot()["destinations"]["one"]["chats"])
        other = self.repository(url="https://gitlab.example/team/another")
        self.bind(self.store, "one", "a", repo=other, chats=True)
        self.assertFalse(self.store.snapshot()["destinations"]["one"]["chats"])

    def test_repo_edits_and_removal_apply_to_all_bindings_including_other_deployments(self):
        for store in (self.store, self.second):
            folder = store.instance.rstrip("/").rsplit("/", 1)[1]
            self.bind(store, "one", folder)
            self.bind(store, "one", folder, chats=True, zip=True)
        self.repository(repository_id=self.repo, name="Renamed", url="https://gitlab.example/team/stories.git/")
        self.assertTrue(self.store.snapshot()["destinations"]["one"]["chats"])
        with self.assertRaisesRegex(FormError, "origin"):
            self.repository(repository_id=self.repo, url="https://other.example/team/stories")
        self.repository(repository_id=self.repo, credential_id="account2", credential_name="Another")
        for store in (self.store, self.second):
            target = store.snapshot()["destinations"]["one"]
            self.assertFalse(target["chats"])
            self.assertTrue(target["zip"])
            self.bind(store, "one", target["folder"], chats=True, zip=True)
        self.repository(repository_id=self.repo, url="https://gitlab.example/team/new", branches=None,
                        credential_id="account2", credential_name="Another")
        self.assertEqual(self.store.snapshot()["repositories"][0]["branches"], [])
        self.assertFalse(self.second.snapshot()["destinations"]["one"]["chats"])
        self.second.unlink(self.second.snapshot()["revision"], "one")
        self.assertEqual(self.store.snapshot()["repositories"][0]["linkedStories"], 1)
        self.store.remove_repository(self.store.snapshot()["revision"], self.repo)
        self.assertEqual(self.store.snapshot()["repositories"], [])
        self.assertEqual(self.store.snapshot()["destinations"], {})
        self.assertEqual(self.second.snapshot()["destinations"], {})

    def test_unknown_branches_relative_paths_and_strict_output_types(self):
        for folder in ("", "/", "/relative", "../up", "a/../b", "a//b", "a/./b", "a/.Git/config", "C:/escape",
                       "a\\folder", "invalid\nfolder"):
            with self.subTest(folder=folder), self.assertRaises(FormError):
                self.bind(self.store, "story", folder)
        with self.assertRaisesRegex(FormError, "branch"):
            self.bind(self.store, "story", ".", branch="arbitrary")
        with self.assertRaises(FormError):
            self.bind(self.store, "story", ".", chats="true")
        self.bind(self.store, "story", ".", branch="main")
        self.repository(repository_id=self.repo, branches=[])
        self.bind(self.store, "story", ".", branch="main", html=True)
        with self.assertRaises(FormError):
            self.bind(self.store, "story", "another", branch="main")
        self.store.unlink(self.store.snapshot()["revision"], "story")
        self.assertEqual(self.store.snapshot()["destinations"], {})

    def test_stale_dialogs_and_simultaneous_updates(self):
        rev = self.store.snapshot()["revision"]
        for root, instance in ((self.root.parent / "other", self.store.instance), (self.root, self.second.instance)):
            (root / ".data").mkdir(parents=True, exist_ok=True)
            with self.assertRaisesRegex(ConfigError, "config_changed"):
                StoryDestinations(root, instance).remove_repository(rev, self.repo)

        def bind(story):
            try:
                self.store.save_destination(rev, story, repo=self.repo, branch="main", folder=story)
            except ConfigError as exc:
                return str(exc)
            return "saved"

        with ThreadPoolExecutor(2) as executor:
            results = list(executor.map(bind, ["first", "second"]))
        self.assertCountEqual(results, ["saved", "config_changed"])
        self.assertEqual(len(self.store.snapshot()["destinations"]), 1)

    def test_invalid_or_symlinked_storage_stays_untouched(self):
        self.store.path.write_bytes(b"{}")
        with self.assertRaises(FormError):
            self.store.snapshot()
        self.assertEqual(self.store.path.read_bytes(), b"{}")
        outside = self.root.parent / "outside.yml"
        self.store.path.rename(outside)
        try:
            self.store.path.symlink_to(outside)
        except OSError:
            self.skipTest("Symbolic links are unavailable on this system.")
        with self.assertRaises(FormError):
            self.store.snapshot()
        self.assertEqual(outside.read_bytes(), b"{}")
