"""GitLab repository addresses, read access and local credentials for Stories."""

from contextlib import contextmanager
import ipaddress
import re
import sys
from urllib.parse import unquote, urlsplit

from dulwich.client import Urllib3HttpGitClient
from urllib3 import PoolManager
from urllib3.util import parse_url

from .model_form import FormError


_REPOSITORY_ERROR = "Enter the GitLab repository’s HTTPS clone URL, without credentials, parameters or a fragment."


def repository_url(value):
    if not isinstance(value, str):
        raise FormError(_REPOSITORY_ERROR)
    value = value.strip(" ")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value) or any(ch in value for ch in "\\?#;"):
        raise FormError(_REPOSITORY_ERROR)
    try:
        parts = urlsplit(value)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None or "%" in parts.netloc:
            raise ValueError()
        port = parts.port
        if ":" in parts.hostname:
            host = f"[{ipaddress.IPv6Address(parts.hostname).compressed}]"
            if not re.fullmatch(r"\[[^\]]+\](?::[0-9]+)?", parts.netloc):
                raise ValueError()
        else:
            # Use the transport's IDNA rules so a displayed international host
            # and the origin receiving its credential identify the same server.
            host = parse_url("https://" + parts.netloc).host.removesuffix(".")
            label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
            if not re.fullmatch(rf"{label}(?:\.{label})*", host) or parts.netloc.endswith(":"):
                raise ValueError()
        if port == 0:
            raise ValueError()
        authority = host if port in (None, 443) else f"{host}:{port}"
        path = [unquote(segment, errors="strict") for segment in parts.path.removesuffix("/").split("/")[1:]]
        if len(path) < 2:
            raise ValueError()
        if path[-1].lower().endswith(".git"):
            path[-1] = path[-1][:-4]
        if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", segment) or segment in (".", "..") for segment in path):
            raise ValueError()
    except (ValueError, UnicodeError):
        raise FormError(_REPOSITORY_ERROR) from None
    return f"https://{authority}/{'/'.join(path)}.git"


def repository_origin(value):
    return f"https://{urlsplit(repository_url(value)).netloc}"


class _GitLabPool(PoolManager):
    """Keep redirects and server-supplied packfile locations on the user's GitLab host."""

    def __init__(self, address, **options):
        super().__init__(**options)
        endpoint = parse_url(address)
        self.destination = endpoint.host, endpoint.port or 443

    def urlopen(self, method, url, **options):
        target = parse_url(url)
        if target.scheme != "https" or target.auth or (target.host, target.port or 443) != self.destination:
            raise FormError("GitLab requested a different host. Check the repository’s HTTPS address.")
        return super().urlopen(method, url, **options)


class _ScopedReadClient(Urllib3HttpGitClient):
    @staticmethod
    def _warn_filter_objects():
        # Dulwich normally falls back to fetching the entire branch.
        raise FormError("This Git server cannot read a single story without downloading unrelated files.")


@contextmanager
def git_client(url, token, *, scoped_read=False):
    """Keep the supplied credential on one HTTPS origin, including when a project moves."""
    from urllib3.util.retry import Retry

    from .graph_request import certificate_context

    url = repository_url(url)
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]*", token):
        raise FormError("Enter the GitLab access token without spaces or line breaks.")
    # An explicit pool bypasses Dulwich's environment, proxy and Git configuration
    # discovery. A moved project must be reviewed at its new clone address.
    retry = Retry(total=0, redirect=0, raise_on_redirect=False)
    with _GitLabPool(url, ssl_context=certificate_context(), retries=retry) as pool:
        client = _ScopedReadClient if scoped_read else Urllib3HttpGitClient
        yield client(url, pool_manager=pool, username="git" if token else None,
                     password=token or None, timeout=15)


def discover_branches(url, token=""):
    """Request only the smart HTTP ref advertisement, without opening a local repository."""
    from dulwich.client import HTTPUnauthorized
    from dulwich.errors import NotGitRepository
    from dulwich.refs import check_ref_format

    with git_client(url, token) as client:
        try:
            prefix = b"refs/heads/"
            refs = client.get_refs("", protocol_version=1, ref_prefix=[prefix]).refs
            if client.dumb:
                raise ValueError()
            return sorted(ref[len(prefix):].decode("utf-8") for ref in refs
                          if ref.startswith(prefix) and check_ref_format(ref))
        except (HTTPUnauthorized, NotGitRepository):
            raise FormError("GitLab could not grant read access. Check the repository URL and token scope.") from None
        except Exception:
            # Provider and transport exceptions may contain arbitrary response data.
            raise FormError("Could not read branches. Check the HTTPS clone URL, certificate, network and token access.") from None


def _native_keyring():
    # Never select a user-installed file backend or the generic keyring chainer.
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        backend = WinVaultKeyring()
        backend.persist = "local machine"
        return backend
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
    elif sys.platform == "linux":
        from keyring.backends.SecretService import Keyring
    else:
        raise RuntimeError("No supported credential store.")
    return Keyring()


class GitCredentials:
    """Each reference names one token on one normalized HTTPS origin."""

    def __init__(self):
        self._session = {}
        self._remembered = set()

    @staticmethod
    def _key(url, credential_id):
        if not isinstance(credential_id, str) or not credential_id:
            raise FormError("Choose a local Git credential.")
        return ("LODEON Customizer Git " + repository_origin(url), credential_id)

    def resolve(self, url, credential_id):
        key = self._key(url, credential_id)
        if key in self._session:
            return self._session[key]
        try:
            token = _native_keyring().get_password(*key)
        except Exception:
            return ""
        if token:
            self._remembered.add(key)
        return token or ""

    def store(self, url, credential_id, token, remember=False):
        key = self._key(url, credential_id)
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
            raise FormError("Enter the GitLab access token without spaces or line breaks.")
        if remember:
            # If a backend fails midway through writing, removal must still
            # check it for a partially saved credential.
            self._remembered.add(key)
            try:
                _native_keyring().set_password(*key, token)
            except Exception:
                self._session[key] = token
                return "session-only"
            self._session.pop(key, None)
            return "remembered"
        if key in self._remembered and not self.forget(url, credential_id):
            self._session[key] = token
            raise FormError("The token is usable in this session. Unlock the operating system credential store to remove its saved copy.")
        self._session[key] = token
        return "session"

    def forget(self, url, credential_id):
        key = self._key(url, credential_id)
        if self._session.pop(key, None) is not None and key not in self._remembered:
            return True
        try:
            backend = _native_keyring()
            if backend.get_password(*key) is not None:
                backend.delete_password(*key)
        except Exception:
            return False
        self._remembered.discard(key)
        return True
