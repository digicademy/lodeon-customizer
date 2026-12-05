"""Private per-graph source selections and independent, read-only catalogue operations."""

from hashlib import sha256
import re
from urllib.parse import urlsplit
from uuid import uuid4

import yaml

from .configuration import ConfigError, instance_origin
from .document_rest import read_catalogue as _read
from .import_source import local_path, mapping
from .local_credentials import LocalCredentials
from .model_form import FormError
from .package_write import replace_bytes


class DocumentCredentials(LocalCredentials):
    def __init__(self):
        super().__init__()
        self.read_counts = {}

    @staticmethod
    def _key(service, reference):
        return ("LODEON Customizer Documents " + service, reference)


def _settings(root):
    private = root / ".data"
    if private.is_symlink() or not private.is_dir():
        raise FormError("Check the open package’s private settings folder.")
    path = local_path(private, "document-connections.yml")
    return path, mapping(path.read_bytes() if path.exists() else None, path.name)


def _scope_key(scope):
    source, instance, graph = scope
    return f"{source}:{instance}#{graph}"


def _saved_sources(settings, name):
    graph = settings.get(name, {})
    if not isinstance(graph, dict) or graph.keys() - {"ragflow", "zotero"}:
        raise FormError("Check the saved document connections for this graph.")
    for kind, row in graph.items():
        if (not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in ("revision", "label", "target"))
                or not re.fullmatch(r"[a-f0-9]{32}", row["revision"])
                or any(type(row.get(k)) is not bool for k in ("remember", "public"))):
            raise FormError("Check the saved document connection settings.")
        _address(kind, row)
    return graph


def _address(kind, fields):
    if kind == "ragflow":
        url = fields.get("server")
        try:
            origin = instance_origin(url)
        except (ConfigError, ValueError):
            raise FormError("Enter the RAGFlow HTTPS address, or a local loopback address.") from None
        return origin + urlsplit(url).path.rstrip("/")
    library, number = fields.get("libraryType"), fields.get("libraryId")
    if library not in ("groups", "users") or not isinstance(number, str) or not re.fullmatch(r"[1-9][0-9]*", number):
        raise FormError("Choose a library type and enter its numeric Zotero library ID.")
    return library + "/" + number


def _credential_args(root, scope, kind, row):
    namespace = sha256((str(root.resolve()) + "\0" + _scope_key(scope)).encode()).hexdigest()
    return f"{kind} {_address(kind, row)}", f"{namespace}/{row['revision']}"


def summary(server, scope):
    with server.settings_lock:
        _, settings = _settings(server.data)
        graph = _saved_sources(settings, _scope_key(scope))
        result = {}
        for kind in ("ragflow", "zotero"):
            row = graph.get(kind)
            if row:
                count = server.document_credentials.read_counts.get(row["revision"])
                keys = ("server",) if kind == "ragflow" else ("libraryType", "libraryId")
                row = {field: row[field] for field in (*keys, "revision", "target", "label", "public", "remember")}
                row.update(count=count, ready=count is not None)
            result[kind] = row
        return result


def action(server, scope, kind, operation, fields, recheck):
    if kind not in ("ragflow", "zotero") or operation not in ("test", "save", "browse", "disconnect"):
        raise FormError("Choose a document source and an available action.")
    name = _scope_key(scope)
    with server.settings_lock:
        recheck()
        root = server.data
        credentials = server.document_credentials

    def current():
        recheck()
        if server.data != root or server.document_credentials is not credentials:
            raise FormError("The open package changed. Reopen External Tools.")
        path, settings = _settings(root)
        row = _saved_sources(settings, name).get(kind)
        if (row or {}).get("revision", "") != fields.get("revision"):
            raise FormError("The connection changed. Reopen its settings and try again.")
        return path, settings, row

    with server.settings_lock:
        _, _, old = current()

    if operation in ("browse", "disconnect") and not old:
        raise FormError("Connect this source first.")
    if operation == "disconnect":
        if not old["public"] and not credentials.forget(*_credential_args(root, scope, kind, old), native=old["remember"]):
            raise FormError("Unlock the operating system credential store and try Disconnect again.")
        with server.settings_lock:
            path, settings, _ = current()
            del settings[name][kind]
            if not settings[name]:
                del settings[name]
            replace_bytes(path, yaml.safe_dump(settings, allow_unicode=True).encode())
            credentials.read_counts.pop(old["revision"], None)
        return {"message": "Source disconnected."}

    options = old if operation == "browse" else fields
    address = _address(kind, options)
    public = options.get("public", False)
    remember = options.get("remember", False)
    key = "" if operation == "browse" else fields.get("key", "")
    if (type(public) is not bool or type(remember) is not bool or not isinstance(key, str)
            or (key and not re.fullmatch(r"[!-~]+", key))
            or (public and (kind != "zotero" or key or remember))):
        raise FormError("Check the API key and its storage selection.")
    if not public and not key and old and not old["public"] and _address(kind, old) == address:
        key = credentials.resolve(*_credential_args(root, scope, kind, old), native=old["remember"])
    if not public and not key:
        if operation == "browse":
            credentials.read_counts.pop(old["revision"], None)
        raise FormError("Enter your API key to read this source.")

    try:
        if operation != "browse":
            choices = _read(kind, address, key)
            if kind == "zotero":
                choices = [{"id": "", "label": "All items"}, *choices]
            with server.settings_lock:
                current()
            if operation == "test":
                return {"choices": choices}
            target = options.get("target")
            choice = next((item for item in choices if item["id"] == target), None)
            if choice is None:
                raise FormError("Select an available dataset or collection and try again.")
        else:
            target = old["target"]
        records = _read(kind, address, key, target=target)
    except FormError:
        if old and operation == "browse":
            credentials.read_counts.pop(old["revision"], None)
        raise
    if operation == "browse":
        with server.settings_lock:
            current()
            credentials.read_counts[old["revision"]] = len(records)
        return {"label": old["label"], "records": records}

    row = {"revision": uuid4().hex, "target": target, "label": choice["label"],
           "public": public, "remember": False}
    if kind == "ragflow":
        row["server"] = address
    else:
        row.update(zip(("libraryType", "libraryId"), address.split("/")))
        row["label"] = f"{'Group' if row['libraryType'] == 'groups' else 'Personal'} library {row['libraryId']} · {choice['label']}"
    message = "Connection saved."
    if not public:
        args = _credential_args(root, scope, kind, row)
        stored = credentials.store(*args, key, remember)
        row["remember"] = stored == "remembered"
        if stored == "session-only":
            message = "Connection saved. The credential store is unavailable. The key is available in this session."
    try:
        with server.settings_lock:
            path, settings, _ = current()
            settings.setdefault(name, {})[kind] = row
            replace_bytes(path, yaml.safe_dump(settings, allow_unicode=True).encode())
            credentials.read_counts[row["revision"]] = len(records)
            if old:
                credentials.read_counts.pop(old["revision"], None)
    except Exception:
        if not public:
            credentials.forget(*args, native=row["remember"])
        raise
    if old and not old["public"] and not credentials.forget(*_credential_args(root, scope, kind, old), native=old["remember"]):
        message += " The previous key could not be removed from the operating system credential store."
    return {"message": message}
