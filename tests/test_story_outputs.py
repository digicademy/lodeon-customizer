"""Editable and public files built from the same privacy-projected story ZIP."""

import io
import json
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from lodeon_customizer.model_form import FormError
from lodeon_customizer.story_outputs import ARCHIVE, MARKDOWN, PROJECT, output_digest, story_outputs


def element(kind, attrs=None, children=None):
    return {"type": kind, "attrs": attrs or {}, "content": children or []}


def snapshot(chats=False, date=4):
    pictures = [{"assetId": key, "path": f"assets/images/{key}.png", "kind": "image",
                 "mimeType": "image/png", "size": len(key), "caption": "Caption for " + key} for key in ("public", "private")]
    media = lambda key: element("mediaAssetNode", {"items": [{"source": "local", "assetId": key}], "viewMode": "single"})
    graph = {"nodes": [{"id": "a", "label": "Library"}, {"id": "b", "label": "Archive"}],
             "edges": [{"source": "a", "target": "b", "label": "holds"}]}
    docs = element("doc", children=[
        element("paragraph", children=[{"type": "text", "text": "The example", "marks": [{"type": "italic"}]}]),
        element("semanticContainer", {"title": "Collection"}, [media("public"), element("sparqlNode", {
            "title": "Stored results", "source": "SELECT * WHERE {}", "result": {"status": "success",
            "variables": ["resource"], "rows": [{"resource": {"type": "literal", "value": "Book & Score"}}],
            "endpointUrl": "https://private-instance.test/sparql"}})]),
        element("graphExplorerNode", {"graphData": graph}), element("storyMetadataNode"),
        element("semanticContainer", {"excludeFromRender": True}, [media("private")]),
        element("embedNode", {"url":"javascript:alert(1)", "title":"<script>unsafe</script>"}),
    ])
    project = {"id":"one","format":"lodeon-datastory","version":1,"canonical":"prosemirror","title":"A story",
               "document":docs, "assets":pictures, "updatedAt":f"2026-12-0{date}T12:00:00Z",
               "metadata":{"language":"en","description":"Hidden by the instance metadata panel"},
               "assistant":{"keepChatsEnabled":chats,"chats":[{"id":"chat", "title":"Private chat"}] if chats else [],
                            "toolTrace":[{"id":"trace-secret"}] if chats else []}}
    envelope = {"format":"lodeon-project-package","version":1,"generator":{"name":"LODEON"},
                "exportedAt":project["updatedAt"], "project":project}
    markdown = b'<section class="tile lodeon-story-metadata"><dl><dt>Creator</dt><dd>Ada</dd></dl></section>'
    entries = {PROJECT: json.dumps(envelope).encode(), MARKDOWN: markdown}
    entries.update({asset["path"]: asset["assetId"].encode() for asset in pictures})
    if chats:
        entries["chats/001-private-chat.md"] = b"Private chat and trace-secret"
    return entries


def zipped(entries, date=4):
    result = io.BytesIO()
    with ZipFile(result, "w") as archive:
        for name, content in entries.items():
            archive.writestr(ZipInfo(name, (2026, 12, date, 12, 0, 0)), content, ZIP_DEFLATED)
    return result.getvalue()


class StoryOutputsTest(unittest.TestCase):
    def test_selected_outputs_are_independent_and_standalone(self):
        for chats in (True, False):
            entries = snapshot(chats)
            archive = zipped(entries)
            for html in (True, False):
                for zip in (True, False):
                    with self.subTest(chats=chats, html=html, zip=zip):
                        result = story_outputs(archive, "one", chats=chats, html=html, zip=zip)
                        self.assertEqual(result.chat_count, int(chats))
                        self.assertEqual(result.files[PROJECT], entries[PROJECT])
                        self.assertEqual(result.files.get(ARCHIVE), archive if zip else None)
                        self.assertEqual("site/index.html" in result.files, html)
                        self.assertEqual("chats/001-private-chat.md" in result.files, chats)
                        self.assertEqual(set(result.files), set(result.digests))
                        if html:
                            page = result.files["site/index.html"].decode()
                            for text in ('href="style.css"', 'src="assets/images/public.png"', "Book &amp; Score",
                                         "Library", "holds", "Archive", "Creator", "Ada", "<em>The example</em>"):
                                self.assertIn(text, page)
                            for text in ("https://private-instance", "assets/images/private", "trace-secret",
                                         "Private chat", "<script>", "javascript:", "Hidden by the instance"):
                                self.assertNotIn(text, page)
                            self.assertEqual(result.files["site/assets/images/public.png"], b"public")
                            self.assertNotIn("site/assets/images/private.png", result.files)

    def test_content_comparison_ignores_only_export_bookkeeping(self):
        inputs = [zipped(snapshot(date=date), date) for date in (4, 5)]
        first, later = [story_outputs(data, "one", chats=False, html=True, zip=True) for data in inputs]
        self.assertNotEqual(first.files[ARCHIVE], later.files[ARCHIVE])
        self.assertEqual(first.digests, later.digests)
        self.assertEqual(first.fingerprint, later.fingerprint)
        self.assertEqual(output_digest(ARCHIVE, inputs[0]), first.digests[ARCHIVE])
        edited = snapshot()
        edited["assets/images/public.png"] = b"edited"
        self.assertNotEqual(story_outputs(zipped(edited), "one", chats=False, html=True, zip=True).fingerprint,
                            first.fingerprint)

    def test_only_the_two_generated_markdown_dates_ignore_an_editor_import_timestamp(self):
        body = b"\nupdatedAt: 2026-12-01T10:00:00.000Z\n"
        def dated(date, body=body, alternate=False):
            stamp = f"2026-12-0{date}T10:00:00.000Z".encode()
            derived = b"2020-01-01T10:00:00.000Z" if alternate else stamp
            return (b"---\ntitle: A story\nupdatedAt: " + stamp + b"\nlodeon:\n  jsonLd:\n    dateModified: "
                    + derived + b"\n---\n" + body)
        first = {**snapshot(date=4), MARKDOWN: dated(4)}
        later = {**snapshot(date=5), MARKDOWN: dated(5)}
        self.assertEqual(output_digest(ARCHIVE, zipped(first)), output_digest(ARCHIVE, zipped(later)))
        self.assertNotEqual(output_digest(MARKDOWN, dated(4)), output_digest(MARKDOWN, dated(4, body.upper())))
        self.assertNotEqual(output_digest(MARKDOWN, dated(4)), output_digest(MARKDOWN, dated(4, alternate=True)))

    def test_rejects_mismatched_stories_chat_exposure_and_ambiguous_entries(self):
        def check(entries, story="one"):
            with self.assertRaises(FormError):
                story_outputs(zipped(entries), story, chats=False, html=False, zip=False)
        check(snapshot(True))
        check(snapshot(), story="another")
        for bad in ("../project.lodeon.json", ".git/config", "assets/../file", "assets/images/PUBLIC.png",
                    "assets/images/public.png/child", "site/index.html", "chats/001-extra.md"):
            check({**snapshot(), bad: b"bad"})
        entries = snapshot()
        del entries["assets/images/public.png"]
        check(entries)
        with patch("lodeon_customizer.story_outputs.ZIP_READ_LIMIT", 4):
            check(snapshot())
