"""Verify reviewed Git transfers with byte fixtures and a recording transport."""

from contextlib import nullcontext
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from dulwich.object_format import DEFAULT_OBJECT_FORMAT
from dulwich.objects import Blob, Commit, Tree
from dulwich.pack import PackChunkGenerator, full_unpacked_object
from urllib3 import HTTPResponse
from urllib3.connectionpool import HTTPSConnectionPool

from lodeon_customizer import story_git_push as git


URL = "https://git.example/group/archive"
REF = b"refs/heads/main"
DUMMY = b"0" * 40
GIT_CLIENT = git.git_client


def packet(line):
    return f"{len(line) + 4:04x}".encode() + line


def directory(**entries):
    tree = Tree()
    for name, (mode, oid) in entries.items():
        tree[name.encode()] = (mode, oid)
    return tree


def revision(tree, *parents):
    obj = Commit()
    obj.tree = tree.id
    obj.parents = list(parents)
    obj.author = obj.committer = b"Example <example@example.invalid>"
    obj.author_time = obj.commit_time = obj.author_timezone = obj.commit_timezone = 0
    obj.message = b"Fixture"
    return obj


class StoryGitPushTest(unittest.TestCase):
    def setUp(self):
        self.client = Mock(dumb=False)
        self.connection = self.enterContext(patch.object(git, "git_client", return_value=nullcontext(self.client)))

    def advertise(self, head, *objects):
        # A plain HTTP response body. There is no repository or mutable branch.
        records = [head, *objects]
        body = b"".join(PackChunkGenerator(DEFAULT_OBJECT_FORMAT, len(records),
                                           (full_unpacked_object(obj) for obj in records)))
        refs = {REF: head.id}
        self.client.get_refs.return_value = SimpleNamespace(refs=refs)

        def fetch(path, want, walker, write, **args):
            self.assertEqual(args["ref_prefix"], [REF])
            self.assertEqual(want(refs, args["depth"]), [head.id])
            write(body)
            return SimpleNamespace(refs=refs)

        self.client.fetch_pack.side_effect = fetch

    def prepare(self, files, previous=None, folder="stories/bari", digests=None):
        return git.prepare_push(URL, "fixture", "main", folder, files,
                                digests or {path: sha256(value).hexdigest() for path, value in files.items()}, previous)

    def test_scoped_patch_preserves_siblings_and_unchanged_zip_bytes(self):
        old_zip = Blob.from_string(b"previous zip with earlier dates")
        previous = {"story.lodeon.zip": {"oid": old_zip.id.decode(), "digest": "same story"},
                    "chats/001.md": {"oid": DUMMY.decode(), "digest": "old chat"}}
        chats = directory(**{"001.md": (0o100644, DUMMY)})
        bari = directory(**{"chats": (0o40000, chats.id), "story.lodeon.zip": (0o100644, old_zip.id),
                            "README": (0o100644, DUMMY)})
        siblings = directory(bari=(0o40000, bari.id), rome=(0o40000, DUMMY))
        root = directory(stories=(0o40000, siblings.id))
        self.advertise(revision(root), root, siblings, bari, chats)
        plan = self.prepare({"story.md": b"Updated", "story.lodeon.zip": b"updated dates"},
                            previous, digests={"story.md": "new", "story.lodeon.zip": "same story"})
        self.assertEqual(plan.changes, {"add": ["story.md"], "update": [], "remove": ["chats/001.md"]})
        self.assertEqual(plan.manifest["story.lodeon.zip"], previous["story.lodeon.zip"])
        objects = {o.id: o for o in plan.outgoing}
        resulting = objects[plan.root_tree]
        siblings = objects[resulting[b"stories"][1]]
        result = objects[siblings[b"bari"][1]]
        self.assertEqual(siblings[b"rome"], (0o40000, DUMMY))
        self.assertEqual(result[b"README"], (0o100644, DUMMY))
        self.assertEqual(result[b"story.lodeon.zip"][1], old_zip.id)
        self.assertNotIn(b"chats", result)

    def test_first_push_conflicts_remote_changes_and_special_entries(self):
        root = directory(**{"story.md": (0o100644, DUMMY), "link": (0o120000, DUMMY),
                            "submodule": (0o160000, DUMMY), "site": (0o100755, DUMMY)})
        self.advertise(revision(root), root)
        with self.assertRaisesRegex(git.FormError, "empty folder"):
            self.prepare({"story.md": b"first"}, folder=".")
        for folder in ("link/nested", "submodule", "site/nested", "../outside"):
            with self.subTest(folder=folder), self.assertRaises(git.FormError):
                self.prepare({"story.md": b"first"}, folder=folder)
        previous = {"story.md": {"oid": DUMMY.decode(), "digest": "previous"}}
        with self.assertRaisesRegex(git.FormError, "overlaps"):
            self.prepare({"site/index.html": b"web"}, previous, ".")
        with self.assertRaisesRegex(git.FormError, "changed in Git"):
            self.prepare({"story.md": b"edit"}, {"story.md": {"oid": "1" * 40, "digest": "previous"}}, ".")
        same = self.prepare({"story.md": b"identical logical content"}, previous, ".", {"story.md": "previous"})
        self.assertEqual(same.outgoing, ())
        with self.assertRaisesRegex(git.FormError, "up to date"):
            git.push_reviewed(same, "token", "msg", "Author", "author@example.org")
        self.client.send_pack.assert_not_called()

    def test_commit_confirms_reviewed_parent_and_checks_ref_result(self):
        root = directory()
        head = revision(root)
        self.advertise(head, root)
        plan = self.prepare({"story.md": b"New"}, folder=".")
        staged = []
        def receive(path, update, pack):
            refs = update({REF: head.id, b"refs/heads/another": DUMMY})
            self.assertEqual(refs, {REF: staged[-1].encode()})
            count, records = pack([], list(refs.values()), ofs_delta=True)
            self.assertEqual(len(list(records)), count)
            return SimpleNamespace(ref_status={REF: None})
        self.client.send_pack.side_effect = receive
        outcome = git.push_reviewed(plan, "fixture", "Reviewed update", "Researcher", "git@example.org", staged.append)
        self.assertEqual(staged, [outcome])
        self.client.send_pack.side_effect = lambda path, update, pack: update({REF: DUMMY})
        with self.assertRaisesRegex(git.FormError, "branch changed"):
            git.push_reviewed(plan, "fixture", "Reviewed update", "Researcher", "git@example.org", staged.append)
        self.assertEqual(staged, [outcome])
        self.client.send_pack.side_effect = lambda *args: SimpleNamespace(ref_status={REF: "Sensitive remote reason"})
        with self.assertRaisesRegex(git.FormError, "declined the push to 'main'") as error:
            git.push_reviewed(plan, "fixture", "Reviewed update", "Researcher", "git@example.org")
        self.assertIn("write_repository", str(error.exception))
        self.assertIn("Allowed to push and merge", str(error.exception))
        self.assertNotIn("Sensitive", str(error.exception))

    def test_editable_git_changes_select_pull_before_derived_conflicts_and_reuse_identical_exports(self):
        project = Blob.from_string(b"remote project")
        markdown = Blob.from_string(b"same regenerated markdown")
        root = directory(**{"project.lodeon.json": (0o100644, project.id), "story.md": (0o100644, markdown.id)})
        self.advertise(revision(root), root)
        files = {"project.lodeon.json": b"remote project", "story.md": b"same regenerated markdown"}
        with self.assertRaises(git.RemoteStoryChanged):
            self.prepare(files, folder=".")
        previous = {p: {"oid": DUMMY.decode(), "digest": "older"} for p in files}
        with self.assertRaises(git.RemoteStoryChanged):
            self.prepare(files, previous, ".")
        previous["project.lodeon.json"] = {"oid": project.id.decode(), "digest": sha256(files["project.lodeon.json"]).hexdigest()}
        for tracked in (True, False):
            if not tracked:
                del previous["story.md"]
            plan = self.prepare(files, previous, ".")
            self.assertFalse(any(plan.changes.values()))
            self.assertEqual(plan.manifest["story.md"]["oid"], markdown.id.decode())
            with self.assertRaises(git.FormError):
                self.prepare({**files, "story.md": b"other content"}, previous, ".")

    def test_receipt_recovery_follows_commit_parents_after_another_story_push(self):
        root = directory()
        base = revision(root)
        intended = revision(root, base.id)
        later = revision(root, intended.id)
        def outcome():
            return git.push_outcome(URL, "fixture", "main", base=base.id.decode(), commit=intended.id.decode())
        self.advertise(base)
        self.assertEqual(outcome(), "not_applied")
        self.advertise(intended)
        self.assertEqual(outcome(), "accepted")
        self.advertise(later, intended)
        self.assertEqual(outcome(), "accepted")
        sibling = revision(root, base.id)
        sibling.message = b"Another story"
        self.advertise(sibling)
        self.assertEqual(outcome(), "not_applied")
        other = revision(root)
        other.message = b"Rewritten history"
        self.advertise(other)
        with self.assertRaisesRegex(git.FormError, "previous push"):
            outcome()

    def test_smart_https_receive_pack_sends_one_expected_ref_and_reads_remote_status(self):
        root = directory()
        head = revision(root)
        self.advertise(head, root)
        plan = self.prepare({"story.md": b"New"}, folder=".")
        self.connection.side_effect = GIT_CLIENT
        receipt, posts = [], []
        statuses = iter([b"ok " + REF, b"ng " + REF + b" protected branch"])
        def respond(pool, connection, method, url, **options):
            if method == "GET":
                self.assertEqual(url, "/group/archive.git/info/refs?service=git-receive-pack")
                mime = "application/x-git-receive-pack-advertisement"
                body = (packet(b"# service=git-receive-pack\n") + b"0000" +
                        packet(head.id + b" " + REF + b"\0report-status\n") + b"0000")
            else:
                self.assertEqual((method, url), ("POST", "/group/archive.git/git-receive-pack"))
                body = options["body"]
                posts.append(body if isinstance(body, bytes) else b"".join(body))
                mime = "application/x-git-receive-pack-result"
                body = packet(b"unpack ok\n") + packet(next(statuses) + b"\n") + b"0000"
            return HTTPResponse(status=200, headers={"Content-Type": mime}, body=BytesIO(body),
                                request_url=url, retries=options["retries"], preload_content=False)
        with patch.object(HTTPSConnectionPool, "_make_request", respond):
            commit = git.push_reviewed(plan, "fixture", "Reviewed update", "Researcher", "git@example.org", receipt.append)
            self.assertEqual(receipt, [commit])
            self.assertIn(head.id + b" " + commit.encode() + b" " + REF, posts[0])
            self.assertIn(b"0000PACK", posts[0])
            with self.assertRaisesRegex(git.FormError, "declined"):
                git.push_reviewed(plan, "fixture", "Reviewed update", "Researcher", "git@example.org")
        self.assertEqual(len(posts), 2)
