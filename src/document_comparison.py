"""Compare a complete pair of document catalogues without changing either source."""

from collections import defaultdict

from .document_originals import marker

PROVIDERS = {"ragflow": "RAGFlow", "zotero": "Zotero"}
FIELD_NAMES = {"abstractNote": "abstract", "publicationTitle": "publication title", "url": "URL"}
NAME_ONLY = "Only a title or filename matches. Verify the record or original file before syncing."


def _owner(record):
    return record.get("parent") or record["id"]


def _row(kind, title, detail, doc, record, field="", choices=(), default=""):
    return {
        "kind": kind,
        "title": title,
        "detail": detail,
        "document": doc,
        "item": _owner(record) if record else "",
        "attachment": record["id"] if record and record["itemType"] == "attachment" else "",
        "field": field,
        "choices": list(choices),
        "default": default,
    }


def _choice(source, label, value=""):
    return {"source": source, "label": label, "value": value}


def _display(value):
    if isinstance(value, list):
        return (
            "; ".join(
                (
                    person.get("name")
                    or " ".join(filter(None, (person.get("firstName"), person.get("lastName"))))
                )
                + f" ({person['creatorType']})"
                for person in value
            )
            or "(empty)"
        )
    return value or "(empty)"


def _difference(doc, record, field, baseline):
    """Only a known common value establishes which side changed an existing value."""
    original = field == "original"
    values = (
        {"ragflow": doc["sha256"], "zotero": record["sha256"]}
        if original
        else {
            side: row["fields"][field]
            for side, row in (("ragflow", doc), ("zotero", record))
            if field in row["fields"]
        }
    )
    if values.get("ragflow") == values.get("zotero") or not any(values.values()):
        return None
    label = FIELD_NAMES.get(field, field)
    detail = doc["filename"]
    if not original and "zotero" not in values:
        return _row(
            "skip",
            f"{label.capitalize()} · {record['title']}",
            f"The Zotero item type does not support this field. {detail}",
            doc["id"],
            record,
            field,
        )
    if field in baseline:
        # An absent source field cannot clear a target. Template fields supplied
        # explicitly as empty can still represent an intentional change.
        changed = [side for side, value in values.items() if value != baseline[field]]
        if not changed:
            return None
        directions = changed if len(changed) == 1 else list(values)
    else:
        directions = [side for side, value in values.items() if value]
    if not directions:
        return None
    if len(directions) == 1:
        target = "zotero" if directions[0] == "ragflow" else "ragflow"
        current = _display(values.get(target))
        detail += (
            f" · Current {PROVIDERS[target]} file: SHA-256 {current}"
            if original
            else f" · Current {PROVIDERS[target]} value: {current}"
        )
    if original:
        choices = [
            _choice(side, f"Use {PROVIDERS[side]} file", f"SHA-256 {values[side]}")
            for side in directions
        ]
        return _row("file", "Different originals", detail, doc["id"], record, field, choices)
    title = "Different titles" if field == "title" else f"{label.capitalize()} · {record['title']}"
    choices = [
        _choice(side, f"Use {PROVIDERS[side]} {label}", _display(values[side]))
        for side in directions
    ]
    return _row(
        "field",
        title,
        detail,
        doc["id"],
        record,
        field,
        choices,
        directions[0] if len(directions) == 1 else "",
    )


def _file_change(doc, record, prior):
    if not record.get("stored"):
        return None
    before = prior.get("sha256")
    if doc.get("sha256") and record.get("sha256"):
        return _difference(doc, record, "original", {"original": before} if before else {})
    markers = (marker("ragflow", doc), marker("zotero", record))
    agreed = (prior.get("ragMarker"), prior.get("zoteroMd5"))
    comparable = (
        before
        and all(markers)
        and all(agreed)
        and not (record.get("snapshot") and not record.get("sha256"))
    )
    if comparable:
        sides = [side for side, now, old in zip(PROVIDERS, markers, agreed) if now != old]
        if not sides:
            return None
        if len(sides) == 1:
            side = sides[0]
            return _row(
                "file",
                "Changed original",
                "The file changed in " + PROVIDERS[side] + ".",
                doc["id"],
                record,
                "original",
                [_choice(side, "Use " + PROVIDERS[side] + " file")],
            )
    detail = "Check the file contents to compare the originals. You can apply metadata separately."
    if comparable:
        detail = "Both file fingerprints changed. Check whether the two originals now have identical contents."
    elif (
        before
        and prior.get("ragSize") is not None
        and doc.get("size") is not None
        and prior["ragSize"] != doc["size"]
    ):
        detail = "The size of the RAGFlow file changed. Check the originals before choosing which file to keep."
    return {
        **_row("unverified", "Original not verified", detail, doc["id"], record, "original"),
        "verify": True,
    }


def _pair_rows(doc, record, prior):
    if not record["inScope"]:
        return [
            _row(
                "skip",
                doc["filename"],
                "Already in Zotero, outside the selected collection.",
                doc["id"],
                record,
            )
        ]
    common = prior.get("fields", {})
    rows = [
        _difference(doc, record, field, common)
        for field in sorted(doc["fields"].keys() | record["fields"].keys())
    ]
    rows.append(_file_change(doc, record, prior))
    rows = [row for row in rows if row]
    same = doc.get("sha256") and doc["sha256"] == record.get("sha256")
    new_agreement = same and (
        prior.get("sha256") != doc["sha256"]
        or doc.get("ragMarker")
        and (doc["ragMarker"], record.get("md5"))
        != (prior.get("ragMarker"), prior.get("zoteroMd5"))
    )
    common_changed = any(
        doc["fields"][f] == record["fields"][f] and common.get(f) != doc["fields"][f]
        for f in doc["fields"].keys() & record["fields"].keys()
    )
    if not any(row["choices"] for row in rows) and (
        new_agreement or common_changed or not prior and not record.get("stored")
    ):
        rows.append(
            _row(
                "pair",
                "Confirm match",
                "Remember the matching catalogue values for future comparisons.",
                doc["id"],
                record,
                choices=[_choice("both", "Remember match")],
                default="both",
            )
        )
    return rows


def _can_remove(record, prior):
    # Omitted fields and empty provider templates contain no bibliographic value.
    # A newly populated field deserves the same protection as an edited one.
    surviving = {key: value for key, value in record["fields"].items() if value}
    agreed = {key: value for key, value in prior["fields"].items() if value}
    return (
        prior.get("attachment")
        and prior.get("sha256")
        and record.get("sha256") == prior["sha256"]
        and surviving == agreed
    )


def _skip_trashed_parent(title, docid, record):
    return _row("skip", title, "The Zotero parent item is in the trash.", docid, record)


def _unmatched(source, record, *, unchecked_peer=False):
    rag = source == "ragflow"
    doc, item = (record["id"], None) if rag else ("", record)
    title = record["title"]
    if not rag and record.get("parentTrashed"):
        return _skip_trashed_parent(title, doc, item)
    transferable = rag or record.get("stored")
    if not transferable or record.get("reason"):
        return _row(
            "skip",
            title,
            record.get("reason") or "This reference has no transferable original file.",
            doc,
            item,
        )
    has_evidence = record.get("sha256") or (
        record.get("ragMarker") if rag else record.get("md5") and not record.get("snapshot")
    )
    if unchecked_peer or not has_evidence:
        if not rag and unchecked_peer and has_evidence:
            return _row(
                "skip",
                title,
                "Check the unpaired RAGFlow originals before adding this attachment.",
                doc,
                item,
            )
        if rag and unchecked_peer and record.get("sha256"):
            return _row(
                "skip",
                title,
                "A Zotero attachment has no file checksum. Check that attachment before adding this document.",
                doc,
                item,
            )
        return {
            **_row(
                "unverified",
                title,
                "Check the original before adding it or identifying its counterpart.",
                doc,
                item,
                "original",
            ),
            "verify": True,
        }
    label = "Add to Zotero" if rag else "Add to RAGFlow"
    operation = (
        "Create a Zotero item with its file attached."
        if rag
        else "Upload and index the file in RAGFlow."
    )
    return _row(
        "add",
        title,
        f"{record['filename']} · {operation}",
        doc,
        item,
        choices=[_choice(source, label)],
        default=source,
    )


def _names(row):
    basename = row.get("filename", "").replace("\\", "/").rsplit("/", 1)[-1]
    return {
        name.strip().casefold()
        for name in (basename, row.get("title"), row.get("attachmentTitle"))
        if name and name.strip()
    }


def _index(rows, field):
    index = defaultdict(set)
    for key, row in rows.items():
        if row.get(field):
            index[row[field]].add(key)
    return index


def _matches(doc, prior, catalogues):
    refs, parents, files, md5s, outside, names = catalogues
    strong = set(files.get(doc["sha256"], ()))
    constraints = []
    for ref in doc["refs"]:
        strong.update(refs.get(ref, ()))
        if ref in parents:
            constraints.append(parents[ref])
    if prior:
        strong.add(prior["attachment"] or prior["item"])
    possible = strong.copy()
    problem = ""
    if constraints and not (strong and all(strong <= children for children in constraints)):
        possible.update(*constraints)
        problem = "A link to a Zotero parent does not identify which attachment belongs here."
    if not prior and doc.get("md5") in outside:
        possible.update(outside[doc["md5"]])
        problem = "A possible file match is outside the selected Zotero collection."
    # A provider MD5 locates candidates for SHA-256 verification. It cannot bind an item.
    by_md5 = md5s.get(doc.get("md5"), set())
    if by_md5 - strong:
        possible.update(by_md5)
        problem = "Check the matching originals to establish the attachment identity."
    if not possible:
        possible.update(*(names.get(name, ()) for name in _names(doc)))
        if possible:
            problem = NAME_ONLY
    return possible, strong, problem


def _sibling_conflicts(rows, docs):
    edits = defaultdict(list)
    for row in rows:
        if row["kind"] == "field":
            for choice in row["choices"]:
                if choice["source"] == "ragflow":
                    value = docs[row["document"]]["fields"][row["field"]]
                    edits[row["item"], row["field"]].append((row, value))
    for (item, field), group in edits.items():
        if any(value != group[0][1] for _, value in group[1:]):
            for row, _ in group:
                row["default"] = ""
                row["sharedField"] = f"{item}/{field}"
                row["detail"] += (
                    " · These attachments share one Zotero item. Choose at most one value for its field."
                )


def _verified_reuploads(docs, records, confirmed, matches, owners):
    """Find a single live successor to an absent, previously verified document."""
    contenders = defaultdict(set)
    for docid, (possible, strong, _) in matches.items():
        digest = docs[docid].get("sha256")
        for key in possible:
            if key in strong or not digest or digest == records.get(key, {}).get("sha256"):
                contenders[key].add(docid)

    replacements = {}
    for old_id, prior in confirmed.items():
        key = prior["attachment"]
        record = records.get(key)
        if (
            old_id in docs
            or not record
            or not record["inScope"]
            or not record.get("stored")
            or _owner(record) != prior["item"]
            or not prior["sha256"]
            or record["sha256"] != prior["sha256"]
            or len(contenders[key]) != 1
        ):
            continue
        (new_id,) = contenders[key]
        if (
            new_id not in confirmed
            and owners[key] == {old_id, new_id}
            and matches[new_id] == ({key}, {key}, "")
            and docs[new_id]["sha256"] == prior["sha256"]
        ):
            replacements[new_id] = old_id
    return replacements


def compare_documents(ragflow, zotero, confirmed=None, *, zotero_writable=True):
    """Return review actions scoped by the caller to one graph, dataset and Zotero selection.

    Confirmed pairs are indexed by document ID and store item, attachment,
    common fields and the last agreed original SHA-256. A preview never records a pair.
    """
    confirmed = confirmed or {}
    docs = {row["id"]: row for row in ragflow}
    records = {row["id"]: row for row in zotero if not row.get("deleted")}
    deleted = {row["id"] for row in zotero if row.get("deleted")}
    # Reserve both IDs so an earlier match to the bibliographic parent stays protected too.
    trashed = set()
    names = defaultdict(set)
    for key, row in records.items():
        if row.get("parentTrashed"):
            trashed.update((key, row["parent"]))
        for name in _names(row):
            names[name].add(key)
    indexes = (
        _index(records, "ref"),
        _index(records, "parentRef"),
        _index(records, "sha256"),
        _index(
            {
                k: r
                for k, r in records.items()
                if r["inScope"] and (r.get("stored") or k in trashed)
            },
            "md5",
        ),
        _index({k: r for k, r in records.items() if not r["inScope"]}, "md5"),
        names,
    )
    # A renamed/recreated RAGFlow document can have the same provider fingerprint
    # as a previously bound document. Reserve the candidate until its bytes are checked.
    by_marker = defaultdict(set)
    for pair in confirmed.values():
        if pair.get("ragMarker") and pair["attachment"]:
            by_marker[pair["ragMarker"]].add(pair["attachment"])
    matches = {}
    for key, doc in docs.items():
        possible, strong, problem = _matches(doc, confirmed.get(key), indexes)
        if key not in confirmed and not doc.get("sha256"):
            possible_duplicates = by_marker.get(doc.get("ragMarker"), set())
            if possible_duplicates - strong:
                possible.update(possible_duplicates)
                problem = "This RAGFlow file has the fingerprint of a previously matched document. Check the original."
        matches[key] = possible, strong, problem
    children = _index(records, "parent")
    owners = defaultdict(set)
    for key, (_, strong, _) in matches.items():
        for target in strong:
            owners[target].add(key)
    for doc, prior in confirmed.items():
        owners[prior["attachment"] or prior["item"]].add(doc)
        if not prior["attachment"]:
            for child in children[prior["item"]]:
                owners[child].add(doc)

    reuploads = _verified_reuploads(docs, records, confirmed, matches, owners)
    superseded = set(reuploads.values())
    # Reserve ambiguous candidates on both sides: neither may also be offered as a new record.
    held = set(owners)
    live_candidates = set()
    bound_paths = {}
    for docid, prior in confirmed.items():
        key = prior["attachment"]
        if (
            key in records
            and docid in docs
            and prior["sha256"]
            and _owner(records[key]) == prior["item"]
            and docs[docid]["sha256"] == records[key]["sha256"] == prior["sha256"]
            and matches[docid][:2] == ({key}, {key})
            and not matches[docid][2]
            and owners[key] == {docid}
        ):
            bound_paths[key] = docs[docid]["filename"]
    rows = []
    unchecked_docs = any(
        not d.get("sha256") and k not in confirmed and not matches[k][1] for k, d in docs.items()
    )
    unknown_items = [r for k, r in records.items() if r.get("stored") and k not in owners]
    missing_checksum = any(not (r.get("md5") or r.get("sha256")) for r in unknown_items)
    for docid, doc in docs.items():
        candidates, _, problem = matches[docid]
        prior = confirmed.get(docid, {})
        if problem == NAME_ONLY:
            # A different file in a different RAGFlow folder can have the same leaf name.
            path = doc["filename"]
            candidates = {
                key
                for key in candidates
                if key not in bound_paths
                or bound_paths[key] == path
                or bound_paths[key].rsplit("/", 1)[-1] != path.rsplit("/", 1)[-1]
            }
        live_candidates.update(candidates)
        held.update(candidates)
        if not candidates:
            needs_check = missing_checksum or bool(unknown_items and not doc.get("md5"))
            rows.append(_unmatched("ragflow", doc, unchecked_peer=needs_check))
            continue
        key = next(iter(candidates)) if len(candidates) == 1 else None
        record = records.get(key)
        if not trashed.isdisjoint(candidates):
            rows.append(_skip_trashed_parent(doc["filename"], docid, record))
            continue
        if not problem and docid not in reuploads and (not key or owners[key] != {docid}):
            problem = (
                "Several records claim the same identity. Review the links and original files."
            )
        if not problem and not record:
            if key in deleted and _can_remove(doc, prior):
                rows.append(
                    _row(
                        "remove",
                        doc["filename"],
                        "Zotero confirms deletion of the bound attachment.",
                        docid,
                        None,
                        choices=[_choice("zotero", "Remove the RAGFlow document")],
                    )
                )
                rows[-1].update(item=prior["item"], attachment=prior["attachment"])
                continue
            problem = "The previously linked Zotero record is missing or changed. Its removal cannot be confirmed."
            if prior and not prior.get("attachment"):
                held.update(children[prior["item"]])
        if (
            not problem
            and prior
            and (
                _owner(record) != prior["item"]
                or (record["itemType"] == "attachment") != bool(prior["attachment"])
            )
        ):
            problem = "The attachment or its bibliographic parent changed. Verify the link before syncing."
        if (
            not problem
            and not prior
            and record.get("sha256")
            and doc["sha256"]
            and doc["sha256"] != record["sha256"]
        ):
            problem = "The linked Zotero attachment contains different bytes. Verify the original before syncing."
        if problem:
            names_found = [
                f"{records[k]['filename'] or records[k]['title']} ({k})"
                for k in sorted(candidates)
                if k in records
            ]
            where = " Zotero: " + ", ".join(names_found) + "." if names_found else ""
            rows.append(_row("skip", doc["filename"], problem + where, docid, record))
            if not doc.get("sha256") or (
                record
                and record.get("inScope")
                and record.get("stored")
                and not record.get("sha256")
            ):
                # Check this document only. Conflicting identities still require unique evidence afterwards.
                rows[-1]["verify"] = bool(not record or record["inScope"])
        else:
            changes = _pair_rows(doc, record, prior)
            if docid in reuploads:
                # The new document has its own metadata. Compare it as a fresh pair.
                for change in changes:
                    change["previousDocument"] = reuploads[docid]
            rows.extend(changes)

    for docid, prior in confirmed.items():
        if docid in docs or docid in superseded:
            continue
        target = prior["attachment"] or prior["item"]
        record = records.get(target)
        if not record:
            # A formerly metadata-only parent may have acquired children.
            if children[target]:
                held.update(children[target])
                rows.append(
                    _row(
                        "skip",
                        target,
                        "The previously linked Zotero item now has attachments.",
                        docid,
                        None,
                    )
                )
            continue
        if target in trashed:
            rows.append(_skip_trashed_parent(record["title"], docid, record))
        elif not record["inScope"]:
            rows.append(
                _row(
                    "skip",
                    record["title"],
                    "Already in Zotero, outside the selected collection.",
                    docid,
                    record,
                )
            )
        elif (
            target not in live_candidates
            and owners[target] == {docid}
            and _owner(record) == prior["item"]
            and _can_remove(record, prior)
            and not any(
                k not in confirmed
                and not d.get("sha256")
                and (
                    not prior.get("ragMarker")
                    or not d.get("ragMarker")
                    or prior["ragMarker"] == d["ragMarker"]
                )
                and (prior.get("ragSize") is None or d.get("size") in (None, prior["ragSize"]))
                for k, d in docs.items()
            )
        ):
            rows.append(
                _row(
                    "remove",
                    record["title"],
                    "The bound RAGFlow document is missing. Its Zotero attachment still matches the last sync.",
                    docid,
                    record,
                    choices=[_choice("ragflow", "Move the Zotero attachment to trash")],
                )
            )
        else:
            rows.append(
                _row(
                    "skip",
                    record["title"],
                    "The previously linked RAGFlow document is missing. Check the surviving record.",
                    docid,
                    record,
                )
            )
            if (
                target not in live_candidates
                and _owner(record) == prior["item"]
                and record.get("stored")
                and not record.get("sha256")
            ):
                rows[-1]["verify"] = True

    rows.extend(
        _unmatched("zotero", record, unchecked_peer=unchecked_docs)
        for key, record in records.items()
        if key not in held and record["inScope"]
    )
    _sibling_conflicts(rows, docs)
    if not zotero_writable:
        for row in rows:
            for choice in row["choices"]:
                if choice["source"] == "ragflow":
                    choice["disabledReason"] = (
                        "Write access to the selected Zotero library is required."
                    )
                    if row["default"] == "ragflow":
                        row["default"] = ""
    for row in rows:
        doc = docs.get(row["document"], {})
        record = records.get(row["attachment"] or row["item"], {})
        row["recordTitle"] = record.get("title") or doc.get("title") or row["title"]
        row["filename"] = doc.get("filename") or record.get("filename", "")
    return rows
