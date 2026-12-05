"""Exercise Git's read advertisement and the local token lifecycle without a Git repository."""

import base64
import os
import ssl
import sys
import unittest
from io import BytesIO
from unittest.mock import Mock, patch

from urllib3 import HTTPResponse
from urllib3.connectionpool import HTTPSConnectionPool

from lodeon_customizer import local_credentials
from lodeon_customizer import story_git_access as git


URL = "https://git.example/group/subgroup/story.git"
OTHER_ORIGIN = "https://git.example:8443/group/other.git"
TOKEN = "fixture-only"
ADVERTISEMENT = {"Content-Type": "application/x-git-upload-pack-advertisement"}


def packet(line):
    return f"{len(line) + 4:04x}".encode() + line


class StoryGitAccessTest(unittest.TestCase):
    def test_https_clone_address_normalizes_equivalent_forms_and_preserves_mount(self):
        self.assertEqual(git.repository_url(" https://GIT.Example.:443/Mount/st%6fry/ "), "https://git.example/Mount/story.git")
        self.assertEqual(git.repository_origin("https://faß.example/group/story"), "https://xn--fa-hia.example")
        self.assertEqual(git.repository_origin("https://[0:0:0:0:0:0:0:1]:8443/group/a"), "https://[::1]:8443")
        self.assertEqual(git.repository_origin(URL), git.repository_origin("https://git.example/another/group/project"))
        for value in ("http://git.example/a/b", "file:///a/b", "https://user:fixture-only@git.example/a/b",
                      URL + "#", URL + "?private", URL + ";v", URL + "%2fother", URL + "%5c",
                      URL + "/%2E%2e/project", URL + "/..", URL + "//another", URL + "%252fother",
                      URL + "\n", "https://git.example:0/a/b", "https://[::1]other/a/b",
                      "https://git.example/only-one", "https://bad%40host.example/a/b"):
            with self.subTest(value=value), self.assertRaises(ValueError) as error:
                git.repository_url(value)
            self.assertNotIn(TOKEN, str(error.exception))

    def wire(self, status, headers, body):
        requests = []

        def respond(pool, connection, method, url, **kwargs):
            requests.append((pool, method, url, kwargs["headers"]))
            return HTTPResponse(status=status, headers=headers, body=BytesIO(body), request_url=url,
                                retries=kwargs["retries"], preload_content=False)

        self.enterContext(patch.object(HTTPSConnectionPool, "_make_request", respond))
        return requests

    def test_lists_only_advertised_branches_with_scoped_basic_auth_and_verified_tls(self):
        refs = [b"HEAD\x00symref=HEAD:refs/heads/main", b"refs/tags/release", b"refs/heads/main",
                b"refs/heads/feature/one", "refs/heads/étude".encode(), b"refs/notes/a"]
        body = packet(b"# service=git-upload-pack\n") + b"0000"
        body += b"".join(packet(b"1" * 40 + b" " + ref + b"\n") for ref in refs) + b"0000"
        requests = self.wire(200, ADVERTISEMENT, body)
        with patch.dict(os.environ, {"GIT_SSL_NO_VERIFY": "true", "HTTPS_PROXY": "http://unused.invalid:3128"}), \
                patch("dulwich.client.default_urllib3_manager", side_effect=AssertionError), \
                patch("dulwich.config.StackedConfig.default", side_effect=AssertionError):
            self.assertEqual(git.discover_branches(URL, TOKEN), ["feature/one", "main", "étude"])
        self.assertEqual(len(requests), 1)
        pool, method, path, headers = requests[0]
        self.assertEqual((pool.host, method, path), ("git.example", "GET", "/group/subgroup/story.git/info/refs?service=git-upload-pack"))
        self.assertEqual(headers["authorization"], "Basic " + base64.b64encode(b"git:fixture-only").decode())
        self.assertEqual(pool.conn_kw["ssl_context"].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(pool.conn_kw["ssl_context"].check_hostname)

    def test_empty_gitlab_repository_exposes_no_existing_branch(self):
        empty = packet(b"# service=git-upload-pack\n") + b"0000" + packet(b"0" * 40 + b" capabilities^{}\x00multi_ack\n") + b"0000"
        requests = self.wire(200, ADVERTISEMENT, empty)
        self.assertEqual(git.discover_branches(URL), [])
        self.assertNotIn("authorization", requests[0][3])

    def test_transport_refuses_redirects_without_contacting_next_origin(self):
        requests = self.wire(302, {"Location": "https://another.example/group/story.git/info/refs"}, b"")
        with self.assertRaises(ValueError):
            git.discover_branches(URL, TOKEN)
        self.assertEqual([row[0].host for row in requests], ["git.example"])

    def test_access_denied_and_malformed_replies_do_not_echo_remote_errors(self):
        for status, headers, body in [(401, {"WWW-Authenticate": TOKEN}, b""),
                                     (403, {}, TOKEN.encode()),
                                     (200, {"Content-Type": "text/html"}, b""),
                                     (200, ADVERTISEMENT, packet(b"ERR " + TOKEN.encode()) + b"0000")]:
            with self.subTest(status=status, headers=headers):
                self.wire(status, headers, body)
                with self.assertRaises(ValueError) as error:
                    git.discover_branches(URL, TOKEN)
                self.assertNotIn(TOKEN, str(error.exception))

    def test_default_session_never_saves_a_token_and_origin_includes_the_port(self):
        backend = Mock()
        backend.get_password.return_value = None
        refs = git.GitCredentials()
        with patch.object(local_credentials, "_native_keyring", return_value=backend) as native:
            self.assertEqual(refs.store(URL, "id", TOKEN), "session")
            self.assertEqual(refs.resolve(URL, "id"), TOKEN)
            native.assert_not_called()
            self.assertEqual(refs.resolve(OTHER_ORIGIN, "id"), "")
            self.assertEqual(git.GitCredentials().resolve(URL, "id"), "")
            self.assertTrue(refs.forget(URL, "id"))
            self.assertEqual(refs.resolve(URL, "id"), "")
        backend.set_password.assert_not_called()

    def test_native_store_remembers_and_forgets_only_the_selected_origin_and_reference(self):
        values = {}
        backend = Mock()
        backend.set_password.side_effect = lambda service, ref, token: values.update({(service, ref): token})
        backend.get_password.side_effect = lambda *key: values.get(key)
        backend.delete_password.side_effect = lambda *key: values.pop(key)
        with patch.object(local_credentials, "_native_keyring", return_value=backend):
            refs = git.GitCredentials()
            self.assertEqual(refs.store(URL, "id", TOKEN, True), "remembered")
            self.assertEqual(refs.store(URL, "other-account", "another-token", True), "remembered")
            reopened = git.GitCredentials()
            self.assertEqual(reopened.resolve(OTHER_ORIGIN, "id"), "")
            self.assertEqual(reopened.resolve(URL, "id"), TOKEN)
            self.assertEqual(reopened.store(URL, "id", TOKEN), "session")
            self.assertEqual(reopened.resolve(URL, "id"), TOKEN)
            self.assertEqual(git.GitCredentials().resolve(URL, "id"), "")
            self.assertEqual(reopened.resolve(URL, "other-account"), "another-token")
            self.assertTrue(reopened.forget(URL, "other-account"))
            self.assertFalse(values)

    def test_locked_store_uses_session_only(self):
        with patch.object(local_credentials, "_native_keyring", side_effect=RuntimeError(TOKEN)):
            refs = git.GitCredentials()
            self.assertEqual(refs.store(URL, "id", TOKEN, True), "session-only")
            self.assertEqual(refs.resolve(URL, "id"), TOKEN)
            self.assertEqual(git.GitCredentials().resolve(URL, "id"), "")

    def test_locked_store_reports_incomplete_deletion_and_can_retry(self):
        backend = Mock()
        with patch.object(local_credentials, "_native_keyring", return_value=backend):
            refs = git.GitCredentials()
            refs.store(URL, "id", TOKEN, True)
            backend.get_password.side_effect = RuntimeError(TOKEN)
            with self.assertRaisesRegex(ValueError, "Unlock") as error:
                refs.store(URL, "id", TOKEN, False)
            self.assertNotIn(TOKEN, str(error.exception))
            self.assertEqual(refs.resolve(URL, "id"), TOKEN)
            backend.get_password.side_effect = None
            backend.get_password.return_value = TOKEN
            self.assertTrue(refs.forget(URL, "id"))
            backend.delete_password.assert_called_once()

    def test_desktop_uses_the_bundled_native_backend_without_plugin_selection(self):
        modules = {"darwin": "macOS", "win32": "Windows", "linux": "SecretService"}
        with patch.dict(os.environ, {"PYTHON_KEYRING_BACKEND": "untrusted.Keyring"}), \
                patch("keyring.core.get_keyring", side_effect=AssertionError):
            self.assertEqual(type(local_credentials._native_keyring()).__module__, "keyring.backends." + modules[sys.platform])
