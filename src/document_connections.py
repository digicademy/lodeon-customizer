"""Private per-graph source selections and reviewed desktop sync operations."""

from hashlib import sha256
import json
import re
from tempfile import TemporaryFile
from urllib.parse import urlsplit
from uuid import uuid4

import yaml

from . import document_sync
from .configuration import ConfigError, instance_origin
from .document_comparison import compare_documents
from .document_originals import CheckedOriginals, marker, version
from .document_rest import read_catalogue as _read, read_review_source
from .import_source import local_path, mapping
from .local_credentials import LocalCredentials
from .errors import FormError
from .package_write import replace_bytes


class DocumentCredentials(LocalCredentials):
    def __init__(self):
        super().__init__()
        self.read_counts = {}
        self.previews = {}
        self.originals = CheckedOriginals()

    @staticmethod
    def _key(service, reference):
        return ("LODEON Customizer Documents " + service, reference)

    def invalidate(self, revision):
        self.read_counts.pop(revision, None)
        self.originals.clear(revision=revision)
        for path, ticket in list(self.previews.items()):
            if revision in ticket["revisions"].values():
                self.previews.pop(path, None)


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
        if (
            not isinstance(row, dict)
            or not all(isinstance(row.get(k), str) for k in ("revision", "label", "target"))
            or not re.fullmatch(r"[a-f0-9]{32}", row["revision"])
            or any(type(row.get(k)) is not bool for k in ("remember", "public"))
        ):
            raise FormError("Check the saved document connection settings.")
        _address(kind, row)
    return graph


def _address(kind, fields):
    if kind == "ragflow":
        url = fields.get("server")
        try:
            origin = instance_origin(url)
        except (ConfigError, ValueError):
            raise FormError(
                "Enter the RAGFlow HTTPS address, or a local loopback address."
            ) from None
        return origin + urlsplit(url).path.rstrip("/")
    library, number = fields.get("libraryType"), fields.get("libraryId")
    if (
        library not in ("groups", "users")
        or not isinstance(number, str)
        or not re.fullmatch(r"[1-9][0-9]*", number)
    ):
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
                row = {
                    field: row[field]
                    for field in (*keys, "revision", "target", "label", "public", "remember")
                }
                row.update(count=count, ready=count is not None)
            result[kind] = row
        return result


def _history_path(root, scope, sources):
    # Keep agreement with the same two targets when a key is renewed. Another
    # library, collection, dataset or graph has its own comparison history.
    rag, zotero = sources["ragflow"], sources["zotero"]
    target = [
        *scope,
        _address("ragflow", rag).removesuffix("/api/v1"),
        rag["target"],
        _address("zotero", zotero),
        zotero["target"],
    ]
    stamp = sha256(json.dumps(target, ensure_ascii=True).encode()).hexdigest()
    return local_path(root / ".data", f"document-sync/{stamp}.yml")


def _confirmed(root, scope, sources):
    path = _history_path(root, scope, sources)
    confirmed = mapping(path.read_bytes() if path.exists() else None, path.name)
    attachments = set()
    for doc, pair in confirmed.items():
        if (
            not isinstance(doc, str)
            or not doc
            or not isinstance(pair, dict)
            or not isinstance(pair.get("item"), str)
            or not pair["item"]
            or not isinstance(pair.get("attachment"), str)
            or pair["attachment"] in attachments
            or not isinstance(pair.get("fields"), dict)
            or not isinstance(pair.get("sha256"), str)
            or not re.fullmatch(r"(?:[a-f0-9]{64})?", pair["sha256"])
            or any(
                not isinstance(pair.get(k, ""), str)
                or not re.fullmatch(r"(?:[a-f0-9]{32})?", pair.get(k, ""))
                for k in ("ragMarker", "zoteroMd5")
            )
            or pair.get("ragSize") is not None
            and (type(pair["ragSize"]) is not int or pair["ragSize"] < 0)
            or type(pair.get("zoteroSnapshot", False)) is not bool
        ):
            raise FormError(
                "The saved document sync history could not be read. Check the open package."
            )
        if pair["attachment"]:
            attachments.add(pair["attachment"])
    return confirmed


class DocumentReview:
    def __init__(self, server, scope, fields, recheck):
        self.server, self.scope = server, scope
        self.revisions, self.recheck = fields.get("revisions"), recheck
        with server.settings_lock:
            self.root, self.credentials = server.data, server.document_credentials
            self.rows = self.check()
            self.path = _history_path(self.root, scope, self.rows)
            self.proof_scope = (self.path, *sorted(self.revisions.items()))

    def check(self, *, require_browse=False):
        with self.server.settings_lock:
            self.recheck()
            if (
                self.server.data != self.root
                or self.server.document_credentials is not self.credentials
            ):
                raise FormError("The open package changed. Reopen External Tools.")
            _, settings = _settings(self.root)
            rows = _saved_sources(settings, _scope_key(self.scope))
            if set(rows) != {"ragflow", "zotero"}:
                raise FormError("Connect both sources before syncing.")
            if self.revisions != {kind: row["revision"] for kind, row in rows.items()}:
                raise FormError("A source changed. Reopen External Tools and preview again.")
            if require_browse and any(
                row["revision"] not in self.credentials.read_counts for row in rows.values()
            ):
                raise FormError("Browse both sources successfully before previewing a sync.")
            return rows

    def connection(self, kind):
        row = self.check()[kind]
        key = (
            ""
            if row["public"]
            else self.credentials.resolve(
                *_credential_args(self.root, self.scope, kind, row), native=row["remember"]
            )
        )
        if not row["public"] and not key:
            name = "RAGFlow" if kind == "ragflow" else "Zotero"
            raise FormError(f"Open the {name} connection and enter your API key, then try again.")
        return _address(kind, row), key, row["target"]

    def read(self, kind, **options):
        address, key, target = self.connection(kind)
        originals = options.get("originals")
        if originals and options.get("only_ids") and len(options["only_ids"]) == 1:
            (uid,) = options["only_ids"]
            checked = self.credentials.originals
            with checked.lock:
                cached = (self.proof_scope, kind, uid) in checked.files
            if cached:
                catalogue = read_review_source(
                    kind,
                    address,
                    key,
                    target=target,
                    only_ids={uid},
                    markers=kind == "ragflow",
                    known_ids=options.get("known_ids", ()),
                )
                if len(catalogue) == 1 and checked.restore(
                    self.proof_scope, kind, catalogue[0], options.get("sink")
                ):
                    self.check()
                    return catalogue
        result = read_review_source(kind, address, key, target=target, **options)
        self.check()
        return result

    def confirmed(self):
        return _confirmed(self.root, self.scope, self.rows)

    def inventory(self, *, sync=False, observed=None):
        confirmed = self.confirmed()
        known = {pair["attachment"] for pair in confirmed.values() if pair["attachment"]}
        options = {"ragflow": {"markers": not sync}, "zotero": {"known_ids": known}}
        sources = {kind: self.read(kind, **args) for kind, args in options.items()}
        if sync:
            # At a creation/removal boundary read markers only where file identity matters.
            expected = (observed or {}).get("ragflow") or {}
            checked = self.credentials.originals.ids(self.proof_scope, "ragflow")
            live = {r["id"] for r in sources["zotero"] if not r.get("deleted")}
            removal = (observed or {}).get("file", {}).get("kind") == "remove"
            ids = {
                r["id"]
                for r in sources["ragflow"]
                if not r.get("ragMarker")
                and (
                    r["id"] == expected.get("id")
                    or r["id"] in checked
                    or removal
                    and r["id"] not in confirmed
                    or r["id"] in confirmed
                    and confirmed[r["id"]]["attachment"] not in live
                )
            }
            marked = (
                {r["id"]: r for r in self.read("ragflow", only_ids=ids, markers=True)}
                if ids
                else {}
            )
            sources["ragflow"] = [marked.get(r["id"], r) for r in sources["ragflow"]]
            # The selected original will be rechecked at the file-write boundary.
            # For an unmarked provider, the reviewed bytes only identify candidates
            # in this fresh catalogue; never promote them to a confirmed file marker.
            for kind, records in sources.items():
                old = (observed or {}).get(kind) or {}
                if old.get("sha256") and not marker(kind, old):
                    for record in records:
                        if (
                            record["id"] == old["id"]
                            and not marker(kind, record)
                            and not record.get("deleted")
                        ):
                            record.update(sha256=old["sha256"], md5=old.get("md5", ""))
        return self.comparison(sources, confirmed)

    def comparison(self, sources, confirmed):
        attachments = {p["attachment"]: p for p in confirmed.values() if p["attachment"]}
        for kind, records in sources.items():
            for record in records:
                if record.get("deleted"):
                    continue
                self.credentials.originals.restore(self.proof_scope, kind, record)
                prior = (confirmed if kind == "ragflow" else attachments).get(record["id"], {})
                key = "ragMarker" if kind == "ragflow" else "zoteroMd5"
                if (
                    prior.get("sha256")
                    and prior.get(key)
                    and prior[key] == marker(kind, record)
                    and (
                        kind == "ragflow"
                        or bool(record.get("snapshot")) == prior.get("zoteroSnapshot", False)
                    )
                    and not record.get("sha256")
                    and record.get("inScope", True)
                ):
                    record["sha256"] = prior["sha256"]
                    if kind == "ragflow":
                        record["md5"] = prior.get("zoteroMd5", "")
        rows = compare_documents(
            sources["ragflow"],
            sources["zotero"],
            confirmed,
            zotero_writable=not self.rows["zotero"]["public"],
        )
        if self.confirmed() != confirmed:
            raise FormError("The last confirmed sync changed. Preview again.")
        return rows, sources


def pending(server, scope, summary):
    if not all(summary.values()):
        return None
    return document_sync.pending(_history_path(server.data, scope, summary))


def preview(server, scope, fields, recheck, *, verify=False):
    review = DocumentReview(server, scope, fields, recheck)
    result = {"targets": {kind: row["label"] for kind, row in review.rows.items()}}
    current = document_sync.pending(review.path)
    if current:
        return {**result, "progress": current}
    review.check(require_browse=True)
    previous = review.credentials.previews.get(review.path)
    if verify:
        if (
            not previous
            or previous["id"] != fields.get("reviewId")
            or previous["revisions"] != review.revisions
        ):
            raise FormError("Reopen the current review before checking an original.")
        index = fields.get("row")
        if (
            type(index) is not int
            or not 0 <= index < len(previous["rows"])
            or not previous["rows"][index].get("verify")
        ):
            raise FormError("Choose an original from the current review.")
        confirmed = previous["confirmed"]
        if review.confirmed() != confirmed:
            raise FormError("The last confirmed sync changed. Preview again.")
        sources = _verify_row(review, previous["rows"][index], previous["sources"])
        rows, sources = review.comparison(sources, confirmed)
    else:
        review.credentials.originals.clear(review.proof_scope)
        confirmed = review.confirmed()
        rows, sources = review.inventory()
    review_id = uuid4().hex
    with server.settings_lock:
        review.check()
        if (
            verify and review.credentials.previews.get(review.path) is not previous
        ) or review.confirmed() != confirmed:
            raise FormError("The review changed. Open the current comparison again.")
        review.credentials.previews[review.path] = {
            "id": review_id,
            "rows": rows,
            "sources": sources,
            "confirmed": confirmed,
            "revisions": review.revisions,
        }
    return {**result, "reviewId": review_id, "rows": rows}


def _verify_row(review, row, sources):
    sources = {kind: [record.copy() for record in records] for kind, records in sources.items()}
    records = {kind: {r["id"]: r for r in items} for kind, items in sources.items()}

    def check(kind, uid):
        previous = records[kind].get(uid)
        if not previous or previous.get("deleted"):
            return
        if kind == "zotero" and not (previous.get("inScope") and previous.get("stored")):
            return
        if previous.get("sha256") and marker(kind, previous):
            current = review.read(kind, only_ids={uid}, markers=kind == "ragflow")
            if (
                len(current) == 1
                and version(kind, current[0]) == version(kind, previous)
                and current[0].get("inScope", True)
                and current[0].get("parent") == previous.get("parent")
            ):
                previous.update(
                    {**current[0], "sha256": previous["sha256"], "md5": previous["md5"]}
                )
                return
        stream = TemporaryFile()
        try:
            actual = review.read(
                kind, only_ids={uid}, originals=True, markers=kind == "ragflow", sink=stream
            )
            if len(actual) != 1 or actual[0]["id"] != uid:
                raise FormError("The selected document changed. Open a new review.")
            current = actual[0]
            if kind == "zotero" and (
                current.get("parent") != previous.get("parent") or not current.get("inScope")
            ):
                raise FormError(
                    "The attachment left the selected library or collection. Open a new review."
                )
            if current.get("sha256") and marker(kind, current):
                review.credentials.originals.keep(review.proof_scope, kind, current, stream)
                stream = None
            previous.clear()
            previous.update(current)
        finally:
            if stream is not None:
                stream.close()

    check("ragflow", row["document"])
    zotero = row["attachment"]
    if zotero:
        check("zotero", zotero)
    elif row["document"] in records["ragflow"]:
        # A RAGFlow original can locate a renamed Zotero attachment by its declared MD5.
        # Verify the candidate's actual SHA-256 before accepting a new binding.
        md5 = records["ragflow"][row["document"]].get("md5")
        candidates = [
            r
            for r in sources["zotero"]
            if md5 and r.get("md5") == md5 and r.get("inScope") and r.get("stored")
        ]
        if len(candidates) == 1:
            zotero = candidates[0]["id"]
            check("zotero", zotero)
    rag = records["ragflow"].get(row["document"], {})
    zot = records["zotero"].get(zotero, {})
    if rag.get("sha256") and rag["sha256"] == zot.get("sha256"):
        for kind, uid in (("ragflow", rag["id"]), ("zotero", zot["id"])):
            review.credentials.originals.release_bytes(review.proof_scope, kind, uid)
    return sources


def sync(server, scope, operation, fields, recheck):
    review = DocumentReview(server, scope, fields, recheck)
    result = document_sync.sync(review, operation, fields)
    if operation == "discard" or result.get("progress", {}).get("state") == "complete":
        review.credentials.originals.clear(review.proof_scope)
    return result


def action(server, scope, kind, operation, fields, recheck):
    if kind not in ("ragflow", "zotero") or operation not in (
        "test",
        "save",
        "browse",
        "disconnect",
    ):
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
        if not old["public"] and not credentials.forget(
            *_credential_args(root, scope, kind, old), native=old["remember"]
        ):
            raise FormError(
                "Unlock the operating system credential store and try Disconnect again."
            )
        with server.settings_lock:
            path, settings, _ = current()
            del settings[name][kind]
            if not settings[name]:
                del settings[name]
            replace_bytes(path, yaml.safe_dump(settings, allow_unicode=True).encode())
            credentials.invalidate(old["revision"])
        return {"message": "Source disconnected."}

    options = old if operation == "browse" else fields
    address = _address(kind, options)
    public = options.get("public", False)
    remember = options.get("remember", False)
    key = "" if operation == "browse" else fields.get("key", "")
    if (
        type(public) is not bool
        or type(remember) is not bool
        or not isinstance(key, str)
        or (key and not re.fullmatch(r"[!-~]+", key))
        or (public and (kind != "zotero" or key or remember))
    ):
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

    row = {
        "revision": uuid4().hex,
        "target": target,
        "label": choice["label"],
        "public": public,
        "remember": False,
    }
    if kind == "ragflow":
        row["server"] = address
    else:
        row.update(zip(("libraryType", "libraryId"), address.split("/")))
        row["label"] = (
            f"{'Group' if row['libraryType'] == 'groups' else 'Personal'} library {row['libraryId']} · {choice['label']}"
        )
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
                credentials.invalidate(old["revision"])
    except Exception:
        if not public:
            credentials.forget(*args, native=row["remember"])
        raise
    if (
        old
        and not old["public"]
        and not credentials.forget(
            *_credential_args(root, scope, kind, old), native=old["remember"]
        )
    ):
        message += (
            " The previous key could not be removed from the operating system credential store."
        )
    return {"message": message}
