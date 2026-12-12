"""Read canonical story content through Git pack responses without a local repository."""

from contextlib import nullcontext
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from dulwich.object_format import DEFAULT_OBJECT_FORMAT
from dulwich.objects import Blob
from dulwich.pack import PackChunkGenerator, deltify_pack_objects, full_unpacked_object
from urllib3 import HTTPResponse
from urllib3.connectionpool import HTTPSConnectionPool

from lodeon_customizer import story_git_pull as git
from test_story_git_push import REF, URL, directory, packet, revision
from lodeon_customizer.story_outputs import ARCHIVE, story_outputs
from test_story_outputs import PROJECT, snapshot, zipped


def files_client(files, *, head=None):
    """Provide one immutable Git tree and smart-protocol pack responses for selected object IDs."""
    hierarchy, objects, trees = {}, {}, []
    for path, content in files.items():
        current = hierarchy
        *parents, name = path.split("/")
        for parent in parents:
            current = current.setdefault(parent, {})
        mode, data = content if isinstance(content, tuple) else (0o100644, content)
        blob = Blob.from_string(data)
        objects[blob.id] = blob
        current[name] = (mode, blob.id)

    def visit(entries):
        tree = directory(**{name: (0o40000, visit(item)) if isinstance(item, dict) else item
                            for name, item in entries.items()})
        trees.append(tree)
        return tree.id

    visit(hierarchy)
    head = head or revision(trees[-1])
    assert head.tree == trees[-1].id
    refs = {REF: head.id}
    client = Mock(dumb=False)
    client.wants = []
    client.tree_objects = {**objects, **{tree.id: tree for tree in trees}}
    client.get_refs.return_value = SimpleNamespace(refs=refs)

    def fetch(path, want, walker, write, **args):
        ids = want(refs, depth=args["depth"])
        client.wants.append(ids)
        if args["filter_spec"] == b"blob:none":
            assert ids == [head.id]
            records = [head, *trees]
        else:
            records = [objects[oid] for oid in ids]
        packed = (full_unpacked_object(obj) for obj in records) if args["filter_spec"] else deltify_pack_objects(iter(records))
        for chunk in PackChunkGenerator(DEFAULT_OBJECT_FORMAT, len(records), packed):
            write(chunk)
        return SimpleNamespace(refs=refs)

    client.fetch_pack.side_effect = fetch
    return client


class StoryGitPullTest(unittest.TestCase):
    def read(self, files, *, folder=".", **options):
        self.client = files_client(files)
        with patch.object(git, "git_client", return_value=nullcontext(self.client)):
            return git.read_story(URL, "fixture", "main", folder, **options)

    def test_optional_outputs_need_the_matching_story_and_private_archives_are_never_loaded(self):
        plain = snapshot()
        generated = story_outputs(zipped(plain), "one", chats=False, html=True, zip=True)
        remote = dict(generated.files)
        incoming = self.read(remote, expected_story="one", html=True, zip=True)
        for path in (ARCHIVE, "site/index.html", "site/style.css", "site/assets/images/public.png"):
            self.assertEqual(incoming.exports[path]["digest"], generated.digests[path])
        self.read(remote, expected_story="one", html=True, zip=True, known=incoming.exports)
        archive_oid = Blob.from_string(remote[ARCHIVE]).id
        self.assertNotIn(archive_oid, [oid for wants in self.client.wants for oid in wants])
        remote["site/index.html"] = b"Independent website, standard stylesheet"
        remote[ARCHIVE] = zipped({**plain, "story.md": b"Independent document"})
        unknown = self.read(remote, expected_story="one", html=True, zip=True)
        self.assertFalse(any(path.startswith("site/") or path == ARCHIVE for path in unknown.exports))
        with_chats = snapshot(chats=True)
        private_archive = zipped(with_chats)
        hidden = self.read({**with_chats, ARCHIVE: private_archive}, expected_story="one", zip=True)
        private_oid = Blob.from_string(private_archive).id
        self.assertEqual(hidden.withheld_zip, private_oid.decode())
        self.assertNotIn(ARCHIVE, hidden.exports)
        self.assertNotIn(private_oid, [oid for wants in self.client.wants for oid in wants])

    def test_only_canonical_files_are_read_and_the_original_digest_survives_chat_projection(self):
        raw = snapshot(chats=True)
        project = json.loads(raw[PROJECT])
        project["project"]["assistant"].update(activeChatId="chat", memory={"note": "Kept"})
        raw[PROJECT] = json.dumps(project).encode()
        raw.pop("story.md")
        raw.pop("chats/001-private-chat.md")
        repo = {"stories/one/" + name: data for name, data in raw.items()}
        repo.update({"stories/one/site/index.html": b"private site", "stories/one/story.lodeon.zip": b"stale export",
                     "stories/two/project.lodeon.json": b"unrelated"})
        repo["stories/one/assets/images/private.png"] = (0o100755, b"private")
        for consent in (False, True):
            with self.subTest(chats=consent):
                pull = self.read(repo, folder="stories/one", chats=consent, expected_story="one")
                self.assertEqual(pull.repository_chat_count, 1)
                self.assertEqual(pull.chat_count, int(consent))
                self.assertEqual(pull.title, "A story")
                self.assertEqual(set(pull.paths), set(raw))
                allowed = {Blob.from_string(data).id for data in raw.values()}
                self.assertEqual({oid for batch in self.client.wants[1:] for oid in batch}, allowed)
                self.assertEqual(len(self.client.wants), 3)
                with ZipFile(BytesIO(pull.archive)) as archive:
                    self.assertEqual(set(archive.namelist()), set(raw))
                    result = archive.read(PROJECT)
                    assistant = json.loads(result)["project"]["assistant"]
                    self.assertEqual(assistant["memory"], {"note": "Kept"})
                    self.assertEqual(assistant["keepChatsEnabled"], consent)
                    self.assertEqual(bool(assistant["toolTrace"]), consent)
                    self.assertEqual("activeChatId" in assistant, consent)
                    self.assertEqual(result == raw[PROJECT], consent)
                    self.assertEqual(archive.read("assets/images/private.png"), b"private")
                self.assertEqual(pull.manifest[PROJECT], {"oid": Blob.from_string(raw[PROJECT]).id.decode(),
                                                         "digest": git.output_digest(PROJECT, raw[PROJECT])})
                with patch.object(git, "git_client", return_value=nullcontext(self.client)):
                    git.verify_story_head(URL, "fixture", "main", pull.head)
                    with self.assertRaisesRegex(git.FormError, "branch changed"):
                        git.verify_story_head(URL, "fixture", "main", "a" * 40)

    def test_missing_optional_inventory_and_assistant_are_preserved(self):
        project = json.loads(snapshot()[PROJECT])
        del project["project"]["assistant"], project["project"]["assets"]
        raw = json.dumps(project).encode()
        result = self.read({PROJECT: raw})
        with ZipFile(BytesIO(result.archive)) as archive:
            self.assertEqual(archive.namelist(), [PROJECT])
            self.assertEqual(archive.read(PROJECT), raw)

    def test_wrong_story_missing_asset_link_and_size_mismatch_are_rejected(self):
        raw = snapshot()
        path = "assets/images/public.png"
        with self.assertRaisesRegex(git.FormError, "different story"):
            self.read(raw, expected_story="other")
        self.assertEqual(len(self.client.wants), 2)
        for tag, files in [("missing", {name: data for name, data in raw.items() if name != path}),
                           ("symlink", {**raw, path: (0o120000, b"public")}),
                           ("size", {**raw, path: b"bad"})]:
            with self.subTest(tag=tag), self.assertRaises(git.FormError):
                self.read(files)
        with patch.object(git, "ZIP_READ_LIMIT", 24), self.assertRaisesRegex(git.FormError, "size budget|64 MiB"):
            self.read(raw)
        invalid = json.loads(raw[PROJECT])
        invalid["project"]["assets"][0]["path"] = "assets/../project.lodeon.json"
        with self.assertRaises(git.FormError):
            self.read({**raw, PROJECT: json.dumps(invalid).encode()})
        self.assertEqual(len(self.client.wants), 2)

    def test_oversize_blob_rejected_before_decompression(self):
        client = files_client({"data": b"a" * 10000})
        head = client.get_refs.return_value.refs[REF]
        with patch.object(git, "unpack_object_at", side_effect=AssertionError("inflated oversized data")):
            with self.assertRaisesRegex(git.FormError, "64 MiB"):
                git._blobs(client, REF, head, {Blob.from_string(b"a" * 10000).id}, 100)

    def test_similar_assets_in_a_delta_pack_can_be_read_with_the_same_size_budget(self):
        prefix = bytes(range(256)) * 16
        files = {"first": prefix + b"first", "second": prefix + b"second"}
        client = files_client(files)
        head = client.get_refs.return_value.refs[REF]
        expected = {Blob.from_string(value).id: value for value in files.values()}
        self.assertEqual(git._blobs(client, REF, head, set(expected), sum(map(len, files.values()))), expected)
        self.assertGreater(len(client.wants), 1)

    def test_unfiltered_remote_is_rejected_before_any_file_download(self):
        refs = packet(b"# service=git-upload-pack\n") + b"0000"
        refs += packet(b"1" * 40 + b" HEAD\x00shallow symref=HEAD:refs/heads/main\n")
        refs += packet(b"1" * 40 + b" " + REF + b"\n") + b"0000"
        def respond(pool, connection, method, url, **options):
            self.assertEqual(method, "GET")
            return HTTPResponse(status=200, headers={"Content-Type": "application/x-git-upload-pack-advertisement"},
                                body=BytesIO(refs), preload_content=False)
        with patch.object(HTTPSConnectionPool, "_make_request", respond):
            with self.assertRaisesRegex(git.FormError, "downloading unrelated files"):
                git.read_story(URL, "fixture", "main", ".")
