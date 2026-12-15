"""Read original-file evidence and project the bibliographic fields used by a sync review."""

import hashlib
import json
import re
from urllib.parse import urlsplit

from urllib3.exceptions import HTTPError

from .errors import FormError


BIBLIOGRAPHIC_FIELDS = {
    "title",
    "creators",
    "date",
    "DOI",
    "ISBN",
    "ISSN",
    "url",
    "language",
    "rights",
    "abstractNote",
    "publisher",
    "institution",
    "publicationTitle",
    "edition",
    "volume",
    "issue",
    "pages",
}


def rag_parser_settings(doc):
    settings = {key: doc.get(key) for key in ("chunk_method", "pipeline_id", "parser_config")}
    if doc.get("pipeline_version_id"):
        settings["pipeline_version_id"] = doc["pipeline_version_id"]
    return settings


def rag_settings_signature(doc):
    """Fingerprint the selected document’s settings and metadata outside the bibliography."""
    settings = {
        **rag_parser_settings(doc),
        "status": doc.get("status"),
        "location": doc.get("location"),
    }
    metadata = doc.get("meta_fields") or {}
    settings["meta_fields"] = {
        key: value for key, value in metadata.items() if key not in BIBLIOGRAPHIC_FIELDS
    }
    return hashlib.sha256(
        json.dumps(settings, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def bibliography(data, service):
    fields = {}
    for field in sorted(BIBLIOGRAPHIC_FIELDS.intersection(data)):
        value = data[field]
        if field == "creators":
            if service == "RAGFlow" and isinstance(value, str):
                value = json.loads(value)
            if not isinstance(value, list) or not all(
                isinstance(person, dict)
                and isinstance(person.get("creatorType"), str)
                and ("name" in person or "lastName" in person)
                and all(
                    isinstance(person[key], str)
                    for key in ("firstName", "lastName", "name")
                    if key in person
                )
                for person in value
            ):
                raise FormError(
                    f"{service} returned an invalid list of creators. The comparison is incomplete."
                )
        elif not isinstance(value, str):
            raise FormError(
                f"{service} returned an invalid {field} field. The comparison is incomplete."
            )
        fields[field] = value
    return fields


def record_link(entry):
    """Only an item permalink supplied by Zotero can identify that catalogue record."""
    href = entry.get("links", {}).get("alternate", {}).get("href", "")
    if isinstance(href, str):
        parsed = urlsplit(href)
        if (
            parsed.scheme in {"http", "https"}
            and parsed.netloc in {"www.zotero.org", "zotero.org"}
            and parsed.path.rstrip("/").endswith("/items/" + entry["key"])
            and not parsed.query
            and not parsed.fragment
        ):
            return href
    return ""


def _storage_url(location):
    url = urlsplit(location)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username is not None
        or url.password is not None
        or url.fragment
        or "\\" in location
        or any(ord(char) <= 32 or ord(char) == 127 for char in location)
    ):
        raise ValueError()
    return location


def original(pool, url, headers, service, label, *, html_snapshot=False, sink=None):
    """Stream directly from the file endpoint. No content or signed URL is saved."""

    def request(address, auth):
        return pool.request(
            "GET",
            address,
            headers={**auth, "Accept": "*/*", "Accept-Encoding": "identity"},
            preload_content=False,
            retries=False,
            redirect=False,
            timeout=30,
        )

    try:
        response = request(url, headers)
        try:
            compression = response.headers.get("Zotero-File-Compressed", "").lower()
            compressed = service == "Zotero" and compression in {"yes", "1", "true"}
            if service == "Zotero" and response.status in {301, 302, 303, 307, 308}:
                # Only this trusted file API can delegate a GET to signed storage.
                destination = _storage_url(response.headers["Location"])
                response.close()
                response.release_conn()
                response = request(destination, {})
            if response.status != 200:
                raise FormError(
                    f"{service} could not read the original for “{label}” (HTTP {response.status}). "
                    "Check file access and preview again."
                )
            disposition = (
                response.headers.get("Content-Disposition", "").partition(";")[0].strip().lower()
            )
            if (
                response.headers.get("Content-Encoding", "identity").lower() != "identity"
                or service == "RAGFlow"
                and disposition != "attachment"
            ):
                raise ValueError()
            sha = hashlib.sha256()
            md5 = hashlib.md5(usedforsecurity=False)
            size = 0
            prefix = b""
            for block in response.stream(256 * 1024, decode_content=False):
                if len(prefix) < 4:
                    prefix += block[: 4 - len(prefix)]
                if sink is not None:
                    sink.write(block)
                sha.update(block)
                md5.update(block)
                size += len(block)
            length = response.headers.get("Content-Length")
            if not size or (length is not None and size != int(length)):
                raise ValueError()
            if compressed or (html_snapshot and prefix == b"PK\x03\x04"):
                return {
                    "sha256": "",
                    "md5": "",
                    "reason": "A multi-file snapshot cannot be indexed as one file.",
                }
            return {"sha256": sha.hexdigest(), "md5": md5.hexdigest()}
        finally:
            response.close()
            response.release_conn()
    except FormError:
        raise
    except (HTTPError, OSError, ValueError, KeyError):
        raise FormError(
            f"{service} could not verify the original for “{label}”. "
            "The comparison is incomplete. Check file access and preview again."
        ) from None


def reviewed_zotero_rows(entries, selected, get_original=None, only_ids=None):
    """A stored child and its siblings compare separately, sharing their parent's fields."""
    children = {}
    parents = {}
    for uid, entry in entries.items():
        data = entry["data"]
        if data.get("key", uid) != uid or not isinstance(data["itemType"], str):
            raise ValueError()
        if data["itemType"] == "attachment" and data.get("parentItem"):
            if not data.get("deleted"):
                children.setdefault(data["parentItem"], []).append(entry)
        elif data["itemType"] not in {"annotation", "note"}:
            parents[uid] = entry
    if children.keys() - entries.keys():
        raise ValueError()
    result = []
    for uid, parent in parents.items():
        parent_trashed = bool(parent["data"].get("deleted"))
        if parent_trashed and uid not in children:
            continue
        in_scope = selected is None or (not parent_trashed and uid in selected)
        fields = bibliography(parent["data"], "Zotero")
        for entry in children.get(uid, [parent]):
            if only_ids is not None and entry["key"] not in only_ids:
                continue
            data = entry["data"]
            attachment = data["itemType"] == "attachment"
            filename = data.get("filename", "") if attachment else ""
            mode = data["linkMode"] if attachment else ""
            stored = not parent_trashed and mode in {"imported_file", "imported_url"}
            snapshot = mode == "imported_url" and data.get("contentType") in {
                "text/html",
                "application/xhtml+xml",
            }
            title = fields.get("title") or data.get("title") or filename or uid
            checksum = data.get("md5") or ""
            if checksum and not re.fullmatch(r"[a-fA-F0-9]{32}", checksum):
                raise ValueError()
            row = {
                "id": entry["key"],
                "parent": uid if entry is not parent else "",
                "parentRef": record_link(parent) if entry is not parent else "",
                "ref": record_link(entry),
                "version": entry["version"],
                "parentVersion": parent["version"],
                "inScope": in_scope,
                "fields": fields,
                "title": title,
                "filename": filename,
                "itemType": data["itemType"],
                "parentType": parent["data"]["itemType"],
                "linkMode": mode,
                "stored": stored,
                "snapshot": snapshot,
                "attachmentTitle": data.get("title", "") if attachment else "",
                "reportedMd5": checksum.lower(),
                "md5": checksum.lower(),
                "sha256": "",
            }
            if parent_trashed:
                row["parentTrashed"] = True
            if in_scope and stored and get_original is not None:
                evidence = get_original(row["id"], filename or title, html_snapshot=snapshot)
                if evidence.get("reason"):
                    row["stored"] = False
                elif checksum and checksum.lower() != evidence["md5"]:
                    raise FormError(
                        f"The Zotero original for “{filename or title}” changed during the comparison. "
                        "Preview again."
                    )
                row.update(evidence)
            result.append(row)
    return result
