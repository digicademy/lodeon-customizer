"""Edit a single competency question in the package's Core Markdown format."""

from copy import deepcopy
from hashlib import sha256
from io import StringIO

from competency_questions import (
    COMPETENCY_BLOCK_HEADING_RE, COMPETENCY_SECTION_HEADING_RE, COMPETENCY_YAML_FENCE_RE,
    CompetencyQuestionError, normalize_competency_block_name, parse_competency_questions,
)
from ruamel.yaml import YAML

from .configuration import ConfigError, config_revision
from .import_source import local_path, mapping, resource_name
from .model_form import FormError
from .package_write import save_files
from .profile_workspace import merge_edit, profile_directory, replace_bytes


def parse(text):
    try:
        return parse_competency_questions(text)
    except CompetencyQuestionError as error:
        raise FormError(f"Check the question portfolio ({error.code}, {error.variables.get('questionId', error.variables.get('key', 'Markdown'))}).") from None


def fields(question):
    return dict(title=question.title, metadata=question.metadata, wording=question.user_question,
                guidance=question.assistant_guidance, reference=question.reference_sparql)


def portfolio(root, key):
    config = local_path(root, "config.yml")
    raw_config = config.read_bytes()
    config_stamp = config_revision(config, raw_config)
    doc = mapping(raw_config, "config.yml")
    graphs = doc["knowledgeGraph"]["profiles"]
    graph = graphs[key]
    folder = profile_directory(key, (graph.get("contextFiles", {}).get("assistantSchema"),
                                     doc.get("nodes", {}).get("sparql", {}).get("profiles", {}).get(key, {}).get("configFile")))
    default = f"{folder}/competency.questions.md"
    registered = graph.get("competencyQuestionsFile")
    name = resource_name(registered or default, (".md",))
    path = local_path(root, name)
    old = path.read_bytes() if path.is_file() else None
    if registered and old is None:
        raise FormError(f"The registered question portfolio is missing: {name}. Import the file into the package to edit it.")
    if not registered and old is not None:
        raise FormError(f"An unregistered file already exists at {name}. Register it before editing these questions.")
    shared = any(other != key and value.get("competencyQuestionsFile") == registered
                 for other, value in graphs.items()) if registered else False
    target = name
    if shared:
        target = f"{folder}/{key}-questions.md" if default == name else default
        if local_path(root, target).exists() or any(g.get("competencyQuestionsFile") == target for g in graphs.values()):
            raise FormError(f"A separate graph portfolio would use the occupied path {target}.")
    raw = old.decode("utf-8-sig") if old is not None else ""
    entries = parse(raw.replace("\r\n", "\n")) if old is not None else []
    stamp = sha256((config_stamp + name).encode() + (b"1" + old if old is not None else b"0")).hexdigest()
    return dict(path=name, target=target, revision=stamp, configRevision=config_stamp,
                registered=registered, raw=raw, old=old, questions=[fields(q) for q in entries])


def public(book):
    return {key: book[key] for key in ("path", "target", "revision", "questions")}


def update_block(section, heading, text):
    headings = list(COMPETENCY_BLOCK_HEADING_RE.finditer(section))
    for i, match in enumerate(headings):
        if normalize_competency_block_name(match[1]) == heading.lower():
            end = headings[i + 1].start() if i + 1 < len(headings) else len(section)
            return section[:match.end()] + "\n\n" + text + "\n\n" + section[end:]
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
            section = section[:fence.start(1)] + data + section[fence.end(1):]
        else:
            section = f"## {entry['title']}\n\n```yaml\n{data}\n```\n"
    if previous and previous["title"] != entry["title"]:
        section = f"## {entry['title']}" + section[section.index("\n"):]
    for field, heading in (("wording", "User question"), ("guidance", "Assistant guidance"), ("reference", "Reference SPARQL")):
        if not previous or previous[field] != entry[field]:
            text = entry[field]
            if field == "reference" and text:
                text = f"```sparql\n{text}\n```"
            section = update_block(section, heading, text)
    return section


def save_question(root, key, revision, original, entry, identity):
    book = portfolio(root, key)
    if revision != book["revision"]:
        raise ConfigError("config_changed")
    entries = book["questions"]
    ids = [q["metadata"]["id"] for q in entries]
    ident = entry["metadata"]["id"]
    if (original and (original not in ids or ident != original)) or (not original and ident in ids):
        raise FormError("Choose a unique ID for the new question. Existing question IDs stay fixed.")
    raw = book["raw"]
    markers = list(COMPETENCY_SECTION_HEADING_RE.finditer(raw))
    newline = "\r\n" if "\r\n" in raw else "\n"
    if original:
        i = ids.index(original)
        start = markers[i].start()
        end = markers[i + 1].start() if i + 1 < len(markers) else len(raw)
        section = section_text(raw[start:end].replace("\r\n", "\n"), entries[i], entry)
        output = raw[:start] + section.replace("\n", newline) + raw[end:]
    else:
        section = section_text("", None, entry)
        output = (raw or "# Competency questions" + newline) + newline * 2 + section.replace("\n", newline)
    checked = [fields(q) for q in parse(output.replace("\r\n", "\n"))]
    expected = list(entries)
    if original:
        expected[i] = entry
    else:
        expected.append(entry)
    if checked != expected:
        raise FormError("The wording or metadata cannot round-trip in the Core question format. Check headings, quotes and line breaks.")
    data = output.encode("utf-8-sig" if (book["old"] or b"").startswith(b"\xef\xbb\xbf") else "utf-8")
    target = book["target"]
    if target == book["registered"]:
        path = local_path(root, target)
        if path.read_bytes() != book["old"] or config_revision(root / "config.yml", (root / "config.yml").read_bytes()) != book["configRevision"]:
            raise ConfigError("config_changed")
        if data != book["old"]:
            replace_bytes(path, data)
    else:
        def register(doc):
            doc["knowledgeGraph"]["profiles"][key]["competencyQuestionsFile"] = target
        save_files(root / "config.yml", book["configRevision"], {target: (None, data)}, register, identity)
    return public(portfolio(root, key))
