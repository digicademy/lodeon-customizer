"""Exercise the local Files editor's public scope and package-bound revisions."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase

import httpx

from lodeon_customizer.folders import load_folder
from lodeon_customizer.http_service import ModelService


class PackageFilesTest(TestCase):
    def test_edit_public_source_and_reject_stale_or_private_targets(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "one"
            root.mkdir()
            identity, models = load_folder(root)
            query = root / "example.rq"
            query.write_bytes(b"\xef\xbb\xbfSELECT * WHERE {}\r\n")
            (root / ".env").write_text("KEY=private-test-key")
            server = ModelService(("127.0.0.1", 0), models, data=root, identity=identity)
            self.addCleanup(server.server_close)
            Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.shutdown)
            origin = f"http://127.0.0.1:{server.server_port}"
            route = "/files?path=example.rq&edit=1"
            with httpx.Client(base_url=origin, trust_env=False) as client:
                def revision():
                    response = client.get(route)
                    self.assertEqual(response.status_code, 200)
                    return re.search(r'<input type="hidden" name="revision" value="(\w+)">', response.text.split('id="pf-form"', 1)[1])[1]

                raw = query.read_bytes()
                fields = dict(revision=revision(), content="SELECT ?x WHERE {}\n")
                self.assertEqual(client.post(route, data=fields, headers={"Origin": "https://example.org"}).status_code, 403)
                self.assertEqual(query.read_bytes(), raw)
                self.assertEqual(client.post(route, data=fields, headers={"Origin": origin}).status_code, 303)
                current = b"\xef\xbb\xbfSELECT ?x WHERE {}\r\n"
                self.assertEqual(query.read_bytes(), current)
                readback = client.get("/files", params={"path": "example.rq"})
                self.assertIn("SELECT ?x WHERE {}", readback.text)
                self.assertEqual(client.post(route, data=fields, headers={"Origin": origin}).status_code, 409)
                fields["revision"] = revision()
                other = root.parent / "two"
                other.mkdir()
                (other / query.name).write_bytes(current)
                switch = client.post("/folder", headers={"Origin": origin},
                                     data=dict(current=str(root), folder=str(other), method="load"))
                self.assertEqual(switch.status_code, 200)
                fields["content"] = "Wrong destination"
                self.assertEqual(client.post(route, data=fields, headers={"Origin": origin}).status_code, 409)
                self.assertEqual((other / query.name).read_bytes(), current)
                private = [".env", ".data/customizer.yml", "../one/.env"]
                try:
                    (other / "alias.rq").symlink_to(root / ".env")
                except OSError:
                    pass  # Creating symlinks requires extra privileges on some Windows installations.
                else:
                    private.append("alias.rq")
                for name in private:
                    response = client.get("/files", params={"path": name})
                    self.assertEqual(response.status_code, 404)
                    self.assertNotIn("private-test-key", response.text)
