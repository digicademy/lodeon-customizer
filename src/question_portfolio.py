"""Edit the graph's competency portfolio in the bundled Core Markdown format."""

from copy import deepcopy
from hashlib import sha256
from io import StringIO

from competency_questions import (
    COMPETENCY_BLOCK_HEADING_RE,
    COMPETENCY_SECTION_HEADING_RE,
    COMPETENCY_SPARQL_FENCE_RE,
    COMPETENCY_YAML_FENCE_RE,
    CompetencyQuestionError,
    normalize_competency_block_name,
    parse_competency_questions,
)
from ruamel.yaml import YAML

from .configuration import ConfigError, config_revision
from .import_source import local_path, mapping, resource_name
from .errors import FormError
from .package_write import replace_bytes, save_files
from .profile_workspace import merge_edit, profile_directory


def parse(text):
    try:
        return parse_competency_questions(text)
    except CompetencyQuestionError as error:
        raise FormError(
            f"Check the question portfolio ({error.code}, {error.variables.get('questionId', error.variables.get('key', 'Markdown'))})."
        ) from None


def fields(question):
    return dict(
        title=question.title,
        metadata=question.metadata,
        wording=question.user_question,
        guidance=question.assistant_guidance,
        reference=question.reference_sparql,
    )


def portfolio(root, key):
    config = local_path(root, "config.yml")
    raw_config = config.read_bytes()
    config_stamp = config_revision(config, raw_config)
    doc = mapping(raw_config, "config.yml")
    graphs = doc["knowledgeGraph"]["profiles"]
    graph = graphs[key]
    folder = profile_directory(
        key,
        (
            graph.get("contextFiles", {}).get("assistantSchema"),
            doc.get("nodes", {})
            .get("sparql", {})
            .get("profiles", {})
            .get(key, {})
            .get("configFile"),
        ),
    )
    default = f"{folder}/competency.questions.md"
    registered = graph.get("competencyQuestionsFile")
    name = resource_name(registered or default, (".md",))
    path = local_path(root, name)
    old = path.read_bytes() if path.is_file() else None
    if registered and old is None:
        raise FormError(
            f"The registered question portfolio is missing: {name}. Import the file into the package to edit it."
        )
    if not registered and old is not None:
        raise FormError(
            f"An unregistered file already exists at {name}. Register it before editing these questions."
        )
    shared = [
        value.get("label") or other
        for other, value in graphs.items()
        if other != key and registered and value.get("competencyQuestionsFile") == registered
    ]
    target = name
    if shared:
        target = f"{folder}/{key}-questions.md" if default == name else default
    raw = old.decode("utf-8-sig") if old is not None else ""
    entries = parse(raw.replace("\r\n", "\n")) if old is not None else []
    stamp = sha256(
        (config_stamp + name).encode() + (b"1" + old if old is not None else b"0")
    ).hexdigest()
    return dict(
        graph=graph,
        path=name,
        target=target,
        revision=stamp,
        configRevision=config_stamp,
        registered=registered,
        raw=raw,
        old=old,
        sharedWith=shared,
        questions=[fields(q) for q in entries],
        targetRegistered=any(g.get("competencyQuestionsFile") == target for g in graphs.values()),
    )


def public(book):
    return {key: book[key] for key in ("path", "target", "revision", "questions", "sharedWith")}


def update_block(section, heading, text):
    headings = list(COMPETENCY_BLOCK_HEADING_RE.finditer(section))
    # The Core uses the last occurrence if the Markdown repeats a heading.
    for i in reversed(range(len(headings))):
        match = headings[i]
        if normalize_competency_block_name(match[1]) == heading.lower():
            end = headings[i + 1].start() if i + 1 < len(headings) else len(section)
            if heading == "Reference SPARQL":
                # The Core reads the fenced query. Keep notes on either side of it.
                fenced = COMPETENCY_SPARQL_FENCE_RE.search(section, match.end(), end)
                if fenced:
                    return section[: fenced.start(1)] + text + section[fenced.end(1) :]
                if text:
                    text = f"```sparql\n{text}\n```"
            return section[: match.end()] + "\n\n" + text + "\n\n" + section[end:]
    if heading == "Reference SPARQL" and text:
        text = f"```sparql\n{text}\n```"
    return section.rstrip() + f"\n\n### {heading}\n\n{text}\n\n" if text else section


def section_text(section, previous, entry):
    if not entry["title"].strip() or "\n" in entry["title"] or "\r" in entry["title"]:
        raise FormError("Give the question a single-line title.")
    fence = COMPETENCY_YAML_FENCE_RE.search(section)
    if not previous or previous["metadata"] != entry["metadata"]:
        writer = YAML()
        writer.preserve_quotes = True
        writer.width = 100000
        writer.indent(mapping=2, sequence=4, offset=2)
        registry = writer.load(fence[1]) if fence else {}
        stream = StringIO()
        writer.dump(merge_edit(registry, deepcopy(entry["metadata"])), stream)
        data = stream.getvalue().rstrip()
        if fence:
            section = section[: fence.start(1)] + data + section[fence.end(1) :]
        else:
            section = f"## {entry['title']}\n\n```yaml\n{data}\n```\n"
    if previous and previous["title"] != entry["title"]:
        section = f"## {entry['title']}" + section[section.index("\n") :]
    for field, heading in (
        ("wording", "User question"),
        ("guidance", "Assistant guidance"),
        ("reference", "Reference SPARQL"),
    ):
        if not previous or previous[field] != entry[field]:
            section = update_block(section, heading, entry[field])
    return section


def save_question(root, key, revision, original, entry, identity):
    return save_questions(root, key, revision, [{"original": original, "entry": entry}], identity)


def save_questions(root, key, revision, changes, identity):
    book = portfolio(root, key)
    if revision != book["revision"]:
        raise ConfigError("config_changed")
    if not isinstance(changes, list) or not changes:
        raise FormError("Choose a question to save.")
    entries = {q["metadata"]["id"]: q for q in book["questions"]}
    expected = dict(entries)
    edited = {}
    for change in changes:
        if not isinstance(change, dict) or set(change) != {"original", "entry"}:
            raise FormError("Choose the question to edit or add a new one.")
        original, entry = change["original"], change["entry"]
        if (
            not isinstance(original, str)
            or not isinstance(entry, dict)
            or set(entry) != {"metadata", "title", "wording", "guidance", "reference"}
            or not isinstance(entry["metadata"], dict)
            or not all(
                isinstance(entry[name], str)
                for name in ("title", "wording", "guidance", "reference")
            )
        ):
            raise FormError("Check the question wording and settings.")
        ident = entry["metadata"].get("id")
        if (
            not isinstance(ident, str)
            or not ident
            or ident in edited
            or (original and (original not in entries or ident != original))
            or (not original and ident in entries)
        ):
            raise FormError(
                "Choose a unique ID for the new question. Existing question IDs stay fixed."
            )
        expected[ident] = entry
        edited[ident] = entry

    if expected == entries:
        return public(book)
    if book["sharedWith"] and (
        book["targetRegistered"] or local_path(root, book["target"]).exists()
    ):
        raise FormError(f"A separate graph portfolio would use the occupied path {book['target']}.")

    raw = book["raw"]
    markers = list(COMPETENCY_SECTION_HEADING_RE.finditer(raw))
    newline = "\r\n" if "\r\n" in raw else "\n"
    chunks = [raw[: markers[0].start()] if markers else "# Competency questions" + newline]
    for i, (ident, previous) in enumerate(entries.items()):
        start = markers[i].start()
        end = markers[i + 1].start() if i + 1 < len(markers) else len(raw)
        section = raw[start:end]
        if ident in edited and previous != edited[ident]:
            section = section_text(section.replace("\r\n", "\n"), previous, edited[ident]).replace(
                "\n", newline
            )
        chunks.append(section)
    for ident, entry in edited.items():
        if ident not in entries:
            chunks.append(newline * 2 + section_text("", None, entry).replace("\n", newline))
    output = "".join(chunks)
    checked = [fields(q) for q in parse(output.replace("\r\n", "\n"))]
    if checked != list(expected.values()):
        raise FormError(
            "The wording or metadata cannot round-trip in the Core question format. Check headings, quotes and line breaks."
        )
    data = output.encode(
        "utf-8-sig" if (book["old"] or b"").startswith(b"\xef\xbb\xbf") else "utf-8"
    )
    target = book["target"]
    if target == book["registered"]:
        path = local_path(root, target)
        if (
            path.read_bytes() != book["old"]
            or config_revision(root / "config.yml", (root / "config.yml").read_bytes())
            != book["configRevision"]
        ):
            raise ConfigError("config_changed")
        if data != book["old"]:
            replace_bytes(path, data)
    else:

        def register(doc):
            doc["knowledgeGraph"]["profiles"][key]["competencyQuestionsFile"] = target

        files = {target: (None, data)}
        if book["registered"]:
            files[book["path"]] = (book["old"], book["old"])
        save_files(root / "config.yml", book["configRevision"], files, register, identity)
    return public(portfolio(root, key))
