"""Run the installed desktop with isolated Editor, Git and document provider fixtures."""

from contextlib import ExitStack, contextmanager, nullcontext
from hashlib import md5
from io import BytesIO
import json
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZipFile

import yaml
from dulwich.objects import Tree

from lodeon_customizer import (
    document_rest,
    document_write_rag,
    document_write_zotero,
)
from lodeon_customizer import local_credentials, story_git_pull, story_git_push, story_settings_page
from lodeon_customizer.configuration import PRIVATE_SETTINGS, initialize
from lodeon_customizer.http_service import ModelService
from lodeon_customizer.profiles import LocalModels
from lodeon_customizer.story_destinations import StoryDestinations
from qa_credentials import GIT_KEY, RAGFLOW_KEY, ZOTERO_KEY, check_public
from test_document_write_rag import DatasetWire, Reply
from test_story_git_pull import files_client
from test_story_git_push import REF
from test_story_outputs import PROJECT, snapshot, zipped


class GitPeer:
    """Consume the reviewed wire payload in memory. No Git filesystem or server is involved."""

    def __init__(self, files):
        self.files = files
        self.head = None
        self.attempts = 0
        self.transfers = []

    def connect(self, address, token, **options):
        assert address == "https://gitlab.example.test/readers/stories.git" and token == GIT_KEY
        client = files_client(self.files, head=self.head)

        def receive(path, update_refs, pack):
            self.attempts += 1
            if self.attempts == 1:
                # Another author adds a file after the first push preview.
                self.files["reader-note.txt"] = b"Keep this separate file"
                changed = files_client(self.files)
                update_refs(changed.get_refs("").refs)
                raise AssertionError("The desktop accepted a stale push.")
            old = client.get_refs("").refs
            wanted = update_refs(old)
            count, records = pack(old.values(), wanted.values())
            objects = [record.sha_file() for record in records]
            assert count == len(objects)
            wire = {**client.tree_objects, **{obj.id: obj for obj in objects}}
            self.head = wire[wanted[REF]]
            assert self.head.parents == [old[REF]]

            def entries(tree, prefix=""):
                for name, mode, oid in tree.items():
                    relative = prefix + name.decode()
                    item = wire[oid]
                    if isinstance(item, Tree):
                        yield from entries(item, relative + "/")
                    else:
                        yield relative, item.data

            self.files = dict(entries(wire[self.head.tree]))
            self.transfers.append((self.head.author, self.head.message.strip(), self.files))
            return SimpleNamespace(ref_status={REF: None})

        client.send_pack.side_effect = receive
        return nullcontext(client)


@contextmanager
def story_peers(app):
    """Read back the project, chat projection and both confirmed transfers at their destinations."""
    store = StoryDestinations(app.data, app.models.instance)
    workspace = str(uuid4())
    grant = app.grants.connect(app.models.origin, models=False, graphs=False)["grant"]
    app.grants.update(
        app.models.origin,
        grant,
        {"storyWorkspaceId": workspace, "stories": [{"id": "one", "title": "Archive notes"}]},
        {},
    )
    remote = snapshot(chats=True)
    project = json.loads(remote[PROJECT])
    project["project"]["title"] = "Revision from the repository"
    remote[PROJECT] = json.dumps(project).encode()
    files = {"stories/archive-notes/" + path: body for path, body in remote.items()}
    extra = snapshot(chats=True)
    extra_project = json.loads(extra[PROJECT])
    extra_project["project"].update(id="two", title="Library guide")
    extra[PROJECT] = json.dumps(extra_project).encode()
    files.update({"stories/library-guide/" + path: body for path, body in extra.items()})
    git = GitPeer(files)
    local = snapshot()
    previews, applied = [], []
    pending = {}

    def prepare(key, story, archive, *, include_chats, create, **kwargs):
        assert story == ("two" if create else "one")
        with ZipFile(BytesIO(archive)) as zip_file:
            entries = {path: zip_file.read(path) for path in zip_file.namelist()}
        incoming = json.loads(entries[PROJECT])["project"]
        count = len(incoming["assistant"]["chats"])
        expected = extra_project if create else project
        assert count == int(include_chats) and incoming["title"] == expected["project"]["title"]
        previews.append(include_chats)
        pending[key] = entries
        return {"localChatCount": 0, "incomingChatCount": count}

    def apply(key, **kwargs):
        entries = pending.pop(key)
        applied.append(json.loads(entries[PROJECT])["project"])
        # The Editor exports fresh Markdown and chat transcripts alongside the imported project.
        if applied[-1]["id"] == "one":
            local.update(snapshot(chats=bool(applied[-1]["assistant"]["chats"])))
            local.update(entries)
        else:
            app.grants.update(
                app.models.origin,
                grant,
                {
                    "storyWorkspaceId": workspace,
                    "stories": [
                        {"id": "one", "title": "Archive notes"},
                        {"id": "two", "title": "Library guide"},
                    ],
                },
                {},
            )

    with ExitStack() as peers:
        peers.enter_context(
            patch.object(story_settings_page, "discover_branches", return_value=["main"])
        )
        for module in (story_git_push, story_git_pull):
            peers.enter_context(patch.object(module, "git_client", side_effect=git.connect))
        peers.enter_context(
            patch.object(app.grants, "capture_story", side_effect=lambda *a, **k: zipped(local))
        )
        peers.enter_context(patch.object(app.grants, "prepare_story_pull", side_effect=prepare))
        peers.enter_context(patch.object(app.grants, "apply_story_pull", side_effect=apply))
        yield
    assert False in previews and True in previews
    assert [entry["assistant"]["chats"] for entry in applied] == [
        project["project"]["assistant"]["chats"],
        [],
    ]
    assert applied[0]["title"] == project["project"]["title"]
    assert applied[1]["title"] == "Library guide"
    destinations = store.snapshot()["destinations"]
    assert destinations.keys() == {"one"}
    receipt = destinations["one"]["lastPush"]
    assert git.attempts == 3 and git.head.id.decode() == receipt["commit"]
    published, updated = git.transfers
    assert published[:2] == (b"Fixture Reader <reader@example.test>", b"Publish the reviewed story")
    assert updated[:2] == (b"Fixture Reader <reader@example.test>", b"Remove the published website")
    for _, _, files in git.transfers:
        for name, body in files.items():
            check_public(body, "Git transfer")
            if name.endswith(".lodeon.zip"):
                with ZipFile(BytesIO(body)) as archive:
                    for member in archive.namelist():
                        check_public(archive.read(member), "exported story ZIP")
    assert git.files["reader-note.txt"] == b"Keep this separate file"
    assert b"<html" in published[2]["stories/archive-notes/site/index.html"]
    assert "stories/archive-notes/site/index.html" not in git.files
    with ZipFile(BytesIO(git.files["stories/archive-notes/story.lodeon.zip"])) as exported:
        assert json.loads(exported.read(PROJECT))["project"] == applied[0]


class DocumentPeers:
    """A Zotero-only attachment and a shared original with conflicting catalogue titles."""

    def __init__(self):
        self.dataset = DatasetWire(markers=True, key=RAGFLOW_KEY)
        self.blobs = {
            "FILE0001": b"Notes from the reading room.\n",
            "FILE0002": b"Existing catalogue card\n",
        }
        self.items = {}
        for uid, name, title in [
            ("FILE0001", "notes.txt", "Reading room notes"),
            ("FILE0002", "card.txt", "Draft catalogue title"),
        ]:
            self.items[uid] = {
                "key": uid,
                "version": 1,
                "data": {
                    "key": uid,
                    "version": 1,
                    "itemType": "attachment",
                    "linkMode": "imported_file",
                    "contentType": "text/plain",
                    "filename": name,
                    "title": title,
                    "md5": md5(self.blobs[uid], usedforsecurity=False).hexdigest(),
                },
            }
        self.items["PARENT03"] = {
            "key": "PARENT03",
            "version": 1,
            "data": {"itemType": "document", "title": "Archived reference", "deleted": 1},
        }
        self.items["FILE0003"] = {
            "key": "FILE0003",
            "version": 1,
            "data": {
                "itemType": "attachment",
                "linkMode": "imported_file",
                "parentItem": "PARENT03",
                "filename": "archived-scan.pdf",
                "title": "Archived scan",
            },
        }
        existing = self.dataset.seed("card", "card.txt", self.blobs["FILE0002"])
        existing.update(
            size=len(self.blobs["FILE0002"]), meta_fields={"title": "Reviewed catalogue title"}
        )
        self.zotero_writes = []
        self.dataset.after = self.lose_upload_ack

    def lose_upload_ack(self, method, path, key):
        if (method, path) == ("POST", "/documents"):
            self.dataset.after = lambda *_: None
            raise OSError("Reply lost after storing the document")

    def request(self, method, url, *, fields=None, **options):
        path = urlsplit(url).path
        if path.startswith("/api/v1/"):
            assert options["headers"]["Authorization"] == "Bearer " + RAGFLOW_KEY
            if path == "/api/v1/datasets":
                datasets = [
                    {"id": "other", "name": "Catalogue"},
                    {
                        "id": "selected",
                        "name": "Reading room",
                        "document_count": len(self.dataset.docs),
                    },
                ]
                return Reply(
                    [row for row in datasets if not fields.get("id") or row["id"] == fields["id"]]
                )
            assert path.startswith("/api/v1/datasets/selected/")
            if (
                method == "GET"
                and path.endswith("/documents")
                and not ({"ids", "keywords"} & fields.keys())
            ):
                docs = list(self.dataset.docs.values())
                return Reply({"docs": docs, "total": len(docs)})
            return self.dataset.request(method, url, fields=fields, **options)
        if options["headers"]["Zotero-API-Key"] == "expired":
            return Reply(b"", status=403)
        assert options["headers"]["Zotero-API-Key"] == ZOTERO_KEY
        if path.startswith("/groups/123/items/"):
            uid = path.split("/")[4]
            item = self.items[uid]
            if method == "PATCH":
                assert options["headers"]["If-Unmodified-Since-Version"] == str(item["version"])
                values = json.loads(options["body"])
                self.zotero_writes.append((uid, values))
                item["version"] += 1
                item["data"].update(values, version=item["version"])
                return Reply(b"", status=204)
            assert method == "GET"
            return Reply(self.blobs[uid] if path.endswith("/file") else json.dumps(item).encode())
        assert method == "GET"
        if path == "/groups/123/collections":
            rows = [{"key": "EMPTY001", "data": {"name": "Uncatalogued"}}]
        elif path == "/groups/123/collections/EMPTY001/items/top":
            rows = []
        else:
            assert path == "/groups/123/items", path
            rows = [
                row
                for row in self.items.values()
                if fields.get("includeTrashed") or not row["data"].get("deleted")
            ]
        if fields.get("itemKey"):
            rows = [row for row in rows if row["key"] in fields["itemKey"].split(",")]
        return SimpleNamespace(
            status=200,
            data=json.dumps(rows).encode(),
            headers={
                "Total-Results": str(len(rows)),
                "Last-Modified-Version": str(max(row["version"] for row in self.items.values())),
            },
        )


@contextmanager
def document_peers():
    peers = DocumentPeers()
    with ExitStack() as providers:
        for module in (document_rest, document_write_rag, document_write_zotero):
            providers.enter_context(
                patch.object(module, "PoolManager", return_value=nullcontext(peers))
            )
        yield
    (doc,) = [item for item in peers.dataset.docs.values() if item["name"] == "notes.txt"]
    assert len(peers.dataset.docs) == 2 and doc["run"] == "DONE"
    assert peers.dataset.blobs == {
        "card": peers.blobs["FILE0002"],
        doc["id"]: peers.blobs["FILE0001"],
    }
    assert peers.zotero_writes == [("FILE0002", {"title": "Reviewed catalogue title"})]
    assert peers.dataset.writes.count(("POST", "/documents")) == 1
    assert peers.dataset.writes.count(("POST", "/documents/parse")) == 1


@contextmanager
def sync_desktop(package, scenario):
    identity = initialize(package)
    if scenario == "documents":
        graph = {
            "label": "Archive",
            "sparql": {"endpoint": "https://example.test/query", "method": "POST"},
            "externalMcpTools": [{"server": "ragflow", "tool": "retrieve"}],
        }
        (package / "config.yml").write_text(
            yaml.safe_dump(
                {"knowledgeGraph": {"defaultProfile": "archive", "profiles": {"archive": graph}}}
            ),
            encoding="utf-8",
        )
    elif scenario == "stories":
        (package / PRIVATE_SETTINGS).write_text(
            yaml.safe_dump(
                {"serviceId": str(identity), "instance": "https://editor.example.test/"}
            ),
            encoding="utf-8",
        )
    else:
        raise ValueError(f"Unsupported sync scenario {scenario}")
    models = LocalModels.load(package / "config.yml", identity)
    with ModelService(("127.0.0.1", 0), models, data=package, identity=identity) as server:
        with (
            story_peers(server) if scenario == "stories" else document_peers(),
            patch.object(
                local_credentials,
                "_native_keyring",
                side_effect=AssertionError("Unexpected credential store access"),
            ) as keyring,
        ):
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                worker.join()
            keyring.assert_not_called()
