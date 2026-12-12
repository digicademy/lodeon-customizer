"""Credential storage shared by local desktop connections."""

import re
import sys

from .errors import FormError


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


class LocalCredentials:
    """Session and native storage. Subclasses bind each token to its own service and reference."""

    def __init__(self):
        self._session = {}
        self._remembered = set()

    def resolve(self, url, credential_id, *, native=True):
        key = self._key(url, credential_id)
        if key in self._session:
            return self._session[key]
        if not native:
            return ""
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
            raise FormError("Enter the access token without spaces or line breaks.")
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
            raise FormError(
                "The token is usable in this session. Unlock the operating system credential store to remove its saved copy."
            )
        self._session[key] = token
        return "session"

    def forget(self, url, credential_id, *, native=True):
        key = self._key(url, credential_id)
        session_token = self._session.pop(key, None)
        if key not in self._remembered and (session_token is not None or not native):
            return True
        try:
            backend = _native_keyring()
            if backend.get_password(*key) is not None:
                backend.delete_password(*key)
        except Exception:
            return False
        self._remembered.discard(key)
        return True
