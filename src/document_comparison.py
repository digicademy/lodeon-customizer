"""Compare a complete pair of document catalogues without changing either source."""

from collections import defaultdict


PROVIDERS = {"ragflow": "RAGFlow", "zotero": "Zotero"}
FIELD_NAMES = {"abstractNote": "abstract", "publicationTitle": "publication title", "url": "URL"}
NAME_ONLY = "Only a title or filename matches. Verify the record or original file before syncing."


def _owner(record):
    return record.get("parent") or record["id"]


def _row(kind, title, detail, doc, record, field="", choices=(), default=""):
    return {"kind": kind, "title": title, "detail": detail, "document": doc,
            "item": _owner(record) if record else "",
            "attachment": record["id"] if record and record["itemType"] == "attachment" else "",
            "field": field, "choices": list(choices), "default": default}


def _choice(source, label, value=""):
    return {"source": source, "label": label, "value": value}


def _display(value):
    if isinstance(value, list):
        return "; ".join((person.get("name") or " ".join(filter(None, (person.get("firstName"), person.get("lastName")))))
                         + f" ({person['creatorType']})" for person in value) or "(empty)"
    return value or "(empty)"


def _difference(doc, record, field, baseline):
    """Only a known common value establishes which side changed an existing value."""
    original = field == "original"
    values = ({"ragflow": doc["sha256"], "zotero": record["sha256"]} if original else
              {side: row["fields"][field] for side, row in (("ragflow", doc), ("zotero", record)) if field in row["fields"]})
    if values.get("ragflow") == values.get("zotero") or not any(values.values()):
        return None
    label = FIELD_NAMES.get(field, field)
    detail = doc["filename"]
    if not original and "zotero" not in values:
        return _row("skip", f"{label.capitalize()} · {record['title']}",
                    f"The Zotero item type does not support this field. {detail}", doc["id"], record, field)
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
        detail += (f" · Current {PROVIDERS[target]} file: SHA-256 {current}" if original else
                   f" · Current {PROVIDERS[target]} value: {current}")
    if original:
        choices = [_choice(side, f"Use {PROVIDERS[side]} file", f"SHA-256 {values[side]}") for side in directions]
        return _row("file", "Different originals", detail, doc["id"], record, field, choices)
    title = "Different titles" if field == "title" else f"{label.capitalize()} · {record['title']}"
    choices = [_choice(side, f"Use {PROVIDERS[side]} {label}", _display(values[side])) for side in directions]
    return _row("field", title, detail, doc["id"], record, field, choices,
                directions[0] if len(directions) == 1 else "")


def _pair_rows(doc, record, prior):
    if not record["inScope"]:
        return [_row("skip", doc["filename"], "Already in Zotero, outside the selected collection.", doc["id"], record)]
    common = prior.get("fields", {})
    rows = [_difference(doc, record, field, common)
            for field in sorted(doc["fields"].keys() | record["fields"].keys())]
    if doc.get("sha256") and record.get("sha256"):
        rows.append(_difference(doc, record, "original", {"original": prior["sha256"]} if prior.get("sha256") else {}))
    return [row for row in rows if row]


def _can_remove(record, prior):
    # Omitted fields and empty provider templates contain no bibliographic value.
    # A newly populated field deserves the same protection as an edited one.
    surviving = {key: value for key, value in record["fields"].items() if value}
    agreed = {key: value for key, value in prior["fields"].items() if value}
    return (prior.get("attachment") and prior.get("sha256") and
            record.get("sha256") == prior["sha256"] and surviving == agreed)


def _unmatched(source, record):
    rag = source == "ragflow"
    doc, item = (record["id"], None) if rag else ("", record)
    title = record["title"]
    if not record.get("sha256"):
        return _row("skip", title, record.get("reason") or "This reference has no transferable original file.", doc, item)
    label = "Add to Zotero" if rag else "Add to RAGFlow"
    operation = "Create a Zotero item with its file attached." if rag else "Upload and index the file in RAGFlow."
    return _row("add", title, f"{record['filename']} · {operation}", doc, item,
                choices=[_choice(source, label)], default=source)


def _names(row):
    basename = row.get("filename", "").replace("\\", "/").rsplit("/", 1)[-1]
    return {name.strip().casefold() for name in (basename, row.get("title"), row.get("attachmentTitle")) if name and name.strip()}


def _index(rows, field):
    index = defaultdict(set)
    for key, row in rows.items():
        if row.get(field):
            index[row[field]].add(key)
    return index


def _matches(doc, prior, catalogues):
    refs, parents, files, outside, names = catalogues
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
                row["detail"] += " · These attachments share one Zotero item. Choose at most one value for its field."


def compare_documents(ragflow, zotero, confirmed=None, *, zotero_writable=True):
    """Return review actions scoped by the caller to one graph, dataset and Zotero selection.

    Confirmed pairs are indexed by document ID and store item, attachment,
    common fields and the last agreed original SHA-256. A preview never records a pair.
    """
    confirmed = confirmed or {}
    docs = {row["id"]: row for row in ragflow}
    records = {row["id"]: row for row in zotero if not row.get("deleted")}
    deleted = {row["id"] for row in zotero if row.get("deleted")}
    names = defaultdict(set)
    for key, row in records.items():
        for name in _names(row):
            names[name].add(key)
    indexes = (_index(records, "ref"), _index(records, "parentRef"), _index(records, "sha256"),
               _index({k: r for k, r in records.items() if not r["inScope"]}, "md5"), names)
    matches = {key: _matches(doc, confirmed.get(key), indexes) for key, doc in docs.items()}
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

    # Reserve ambiguous candidates on both sides: neither may also be offered as a new record.
    held = set(owners)
    live_candidates = set()
    bound_paths = {}
    for docid, prior in confirmed.items():
        key = prior["attachment"]
        if (key in records and docid in docs and prior["sha256"] and _owner(records[key]) == prior["item"]
                and docs[docid]["sha256"] == records[key]["sha256"] == prior["sha256"]
                and matches[docid][:2] == ({key}, {key}) and not matches[docid][2] and owners[key] == {docid}):
            bound_paths[key] = docs[docid]["filename"]
    rows = []
    for docid, doc in docs.items():
        candidates, _, problem = matches[docid]
        prior = confirmed.get(docid, {})
        if problem == NAME_ONLY:
            # A different file in a different RAGFlow folder can have the same leaf name.
            path = doc["filename"]
            candidates = {key for key in candidates if key not in bound_paths or bound_paths[key] == path
                          or bound_paths[key].rsplit("/", 1)[-1] != path.rsplit("/", 1)[-1]}
        live_candidates.update(candidates)
        held.update(candidates)
        if not candidates:
            rows.append(_unmatched("ragflow", doc))
            continue
        key = next(iter(candidates)) if len(candidates) == 1 else None
        record = records.get(key)
        if not problem and (not key or owners[key] != {docid}):
            problem = "Several records claim the same identity. Review the links and original files."
        if not problem and not record:
            if key in deleted and _can_remove(doc, prior):
                rows.append(_row("remove", doc["filename"], "Zotero confirms deletion of the bound attachment.", docid, None,
                                 choices=[_choice("zotero", "Remove the RAGFlow document")]))
                rows[-1].update(item=prior["item"], attachment=prior["attachment"])
                continue
            problem = "The previously linked Zotero record is missing or changed. Its removal cannot be confirmed."
            if prior and not prior.get("attachment"):
                held.update(children[prior["item"]])
        if not problem and prior and (_owner(record) != prior["item"] or
                (record["itemType"] == "attachment") != bool(prior["attachment"])):
            problem = "The attachment or its bibliographic parent changed. Verify the link before syncing."
        if not problem and not prior and record.get("sha256") and doc["sha256"] != record["sha256"]:
            problem = "The linked Zotero attachment contains different bytes. Verify the original before syncing."
        if problem:
            names_found = [f"{records[k]['filename'] or records[k]['title']} ({k})" for k in sorted(candidates) if k in records]
            where = " Zotero: " + ", ".join(names_found) + "." if names_found else ""
            rows.append(_row("skip", doc["filename"], problem + where, docid, record))
        else:
            rows.extend(_pair_rows(doc, record, prior))

    for docid, prior in confirmed.items():
        if docid in docs:
            continue
        target = prior["attachment"] or prior["item"]
        record = records.get(target)
        if not record:
            # A formerly metadata-only parent may have acquired children.
            if children[target]:
                held.update(children[target])
                rows.append(_row("skip", target, "The previously linked Zotero item now has attachments.", docid, None))
            continue
        if not record["inScope"]:
            rows.append(_row("skip", record["title"], "Already in Zotero, outside the selected collection.", docid, record))
        elif target not in live_candidates and owners[target] == {docid} and _owner(record) == prior["item"] and _can_remove(record, prior):
            rows.append(_row("remove", record["title"], "The bound RAGFlow document is missing. Its Zotero attachment still matches the last sync.",
                             docid, record, choices=[_choice("ragflow", "Move the Zotero attachment to trash")]))
        else:
            rows.append(_row("skip", record["title"], "The previously linked RAGFlow document is missing. Check the surviving record.", docid, record))

    rows.extend(_unmatched("zotero", record) for key, record in records.items() if key not in held and record["inScope"])
    _sibling_conflicts(rows, docs)
    if not zotero_writable:
        for row in rows:
            for choice in row["choices"]:
                if choice["source"] == "ragflow":
                    choice["disabledReason"] = "Write access to the selected Zotero library is required."
                    if row["default"] == "ragflow":
                        row["default"] = ""
    return rows
