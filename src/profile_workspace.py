"""Read and save the optional editable profile within one selected local package."""

import json
from difflib import unified_diff
from hashlib import sha256
from io import StringIO
from itertools import islice
from pathlib import Path

from rdflib import Graph
from rdflib.compare import isomorphic
from rdflib.exceptions import ParserError
from ruamel.yaml import YAML

from .configuration import ConfigError, config_revision, load_configuration
from .import_source import local_path, mapping, resource_name
from .errors import FormError
from .package_write import publish_files
from .profile_compiler import compile_profile, new_source


class DivergentOutputs(FormError):
    """The saved files differ from what the current generator produces."""

    def __init__(self, files):
        super().__init__(
            "The saved output differs from the generated files. Review the changes before replacing it."
        )
        self.files = files


def profile_directory(key, refs):
    base = f"profiles/{key}"
    for ref in refs:
        if isinstance(ref, str):
            parts = Path(ref).parts
            if (
                len(parts) == 4
                and parts[0] == "profiles"
                and parts[2] == "generated"
                and parts[3] in {"assistant-schema.json", "sparnatural.ttl"}
            ):
                base = "/".join(parts[:2])
                break
    return base


def profile_files(root, key, refs):
    base = profile_directory(key, refs)
    return tuple(
        local_path(root, f"{base}/{name}")
        for name in ("profile.yml", "generated/assistant-schema.json", "generated/sparnatural.ttl")
    )


def editable_source(original, schema):
    source = mapping(original, "profile.yml")
    # Existing package generators put the shape scope in their published output.
    if (
        schema
        and isinstance(source.get("defaults", {}), dict)
        and "shapeScope" not in source.get("defaults", {})
    ):
        try:
            published = json.loads(schema)
        except (ValueError, UnicodeError):
            published = {}
        if (
            isinstance(published, dict)
            and published.get("format") == "lodeon-assistant-graph-schema"
            and "datasources" not in published
        ):
            source.setdefault("defaults", {})["shapeScope"] = "all"
    return source


def snapshot(root, key):
    config = local_path(root, "config.yml")
    raw = config.read_bytes()
    doc = mapping(raw, "config.yml")
    graph = doc.get("knowledgeGraph", {}).get("profiles", {}).get(key)
    if graph is None:
        raise FormError("This graph is no longer in the selected package.")
    schema_ref = graph.get("contextFiles", {}).get("assistantSchema")
    nodes = doc.get("nodes", {}).get("sparql", {}).get("profiles", {})
    ttl_ref = nodes.get(key, {}).get("configFile")
    paths = profile_files(root, key, (schema_ref, ttl_ref))
    content = [p.read_bytes() if p.exists() else None for p in paths]
    revision = sha256(config_revision(config, raw).encode())
    for data in content:
        revision.update(b"-" if data is None else sha256(data).digest())
    source = editable_source(*content[:2]) if content[0] is not None else new_source(key, graph)
    readonly = ""
    if content[0] is None and (
        any(data is not None for data in content[1:]) or (paths[0].parent / "model.json").exists()
    ):
        readonly = "This graph has existing generated files or its own model. Use its package generator to edit them."
    for ref, path in zip((schema_ref, ttl_ref), paths[1:]):
        if ref and (not content[0] or ref != path.relative_to(root).as_posix()):
            readonly = "This package supplies separately maintained artifacts. Its graph connection can be used directly. Create a separate graph to design a new profile."
    if any(
        (
            doc["knowledgeGraph"]["profiles"][other].get("contextFiles", {}).get("assistantSchema")
            == paths[1].relative_to(root).as_posix()
            or nodes.get(other, {}).get("configFile") == paths[2].relative_to(root).as_posix()
        )
        for other in set(doc.get("knowledgeGraph", {}).get("profiles", {})) - {key}
    ):
        readonly = (
            "Another graph shares these generated files. Edit the shared package source directly."
        )
    return dict(
        profile=source,
        graph=graph,
        revision=revision.hexdigest(),
        config_revision=config_revision(config, raw),
        original=content,
        paths=paths,
        readonly=readonly,
        visual=bool(ttl_ref) or not schema_ref,
        registered=(schema_ref, ttl_ref),
    )


def saved_files(root, state):
    """Return the persisted source and actual graph artifacts, including independent registrations."""
    files = []
    refs = (None, *state["registered"])
    for default, ref in zip(state["paths"], refs):
        name = ref or default.relative_to(root).as_posix()
        path = local_path(root, resource_name(name, (default.suffix,)))
        try:
            content = path.read_bytes().decode("utf-8") if path.exists() else None
        except UnicodeError:
            raise FormError(f"Cannot display {name} as UTF-8 text.") from None
        files.append({"path": name, "content": content})
    return files


def registration_changed(root, state):
    schema, visual = state["registered"]
    _, schema_file, visual_file = state["paths"]
    return schema != schema_file.relative_to(root).as_posix() or (
        state["visual"] and visual != visual_file.relative_to(root).as_posix()
    )


def merge_edit(original, edited):
    """Keep YAML comments, scalar style and untouched entries when cards are reordered."""
    if original == edited:
        return original
    if isinstance(original, dict) and isinstance(edited, dict):
        for key in list(original):
            if key not in edited:
                del original[key]
        for key, value in edited.items():
            original[key] = merge_edit(original.get(key), value)
        return original
    if isinstance(original, list) and isinstance(edited, list):
        indexed = {v["id"]: v for v in original if isinstance(v, dict) and "id" in v}
        original[:] = [
            merge_edit(indexed.get(v["id"]), v) if isinstance(v, dict) and "id" in v else v
            for v in edited
        ]
        return original
    return edited


def equivalent_output(index, a, b):
    if a == b:
        return True
    if index == 1 or a is None or b is None:
        return False
    try:
        return isomorphic(
            Graph().parse(data=a, format="turtle"), Graph().parse(data=b, format="turtle")
        )
    except (ValueError, SyntaxError, ParserError):
        return False


def source_bytes(old_source, source):
    writer = YAML()
    writer.preserve_quotes = True
    if old_source and b"\r\n" in old_source and b"\n" not in old_source.replace(b"\r\n", b""):
        writer.line_break = "\r\n"
    encoding = "utf-8-sig" if old_source and old_source.startswith(b"\xef\xbb\xbf") else "utf-8"
    original = writer.load(old_source.decode(encoding)) if old_source is not None else None
    stream = StringIO()
    writer.dump(merge_edit(original, source), stream)
    return stream.getvalue().encode(encoding)


def prepare_outputs(state, source):
    if state["readonly"]:
        raise FormError(state["readonly"])
    if not isinstance(source, dict) or not source.get("classes"):
        raise FormError("Add at least one class before saving a curated profile.")
    old_source, old_schema, old_ttl = state["original"]
    generated = compile_profile(source)
    schema, ttl = generated
    values = [
        None,
        (json.dumps(schema, indent=2, ensure_ascii=False) + "\n").encode(),
        ttl.encode(),
    ]
    previous_source = editable_source(old_source, old_schema) if old_source else None
    same_source = previous_source == source
    values[0] = old_source if same_source else source_bytes(old_source, source)
    baseline = generated if same_source else None
    divergence = {}
    for index, (old, new) in enumerate(zip((old_schema, old_ttl), generated), 1):
        if old is None:
            continue
        try:
            existing = json.loads(old) if index == 1 else old.decode()
        except (ValueError, UnicodeError):
            existing = None
        if equivalent_output(index, existing, new):
            values[index] = old
            continue
        if previous_source is None:
            continue
        if baseline is None:
            try:
                baseline = compile_profile(previous_source)
            except FormError:
                # A corrected source can replace existing artifacts after the
                # user compares their exact contents with the corrected output.
                baseline = (None, None)
        previous = baseline[index - 1]
        if previous is None:
            divergence[index] = None
        elif not same_source and equivalent_output(index, previous, new):
            values[index] = old
        elif not equivalent_output(index, existing, previous):
            divergence[index] = (
                json.dumps(previous, indent=2, ensure_ascii=False) + "\n"
                if index == 1
                else previous
            ).encode()
    return values, divergence


def reviewed_files(root, state, values, divergence, *, conflicts_only=False):
    def diff(before, after):
        lines = unified_diff(
            (before or b"").decode(errors="replace").splitlines(),
            after.decode(errors="replace").splitlines(),
            n=1,
            lineterm="",
        )
        excerpt = list(islice(lines, 121))
        if len(excerpt) > 120:
            excerpt[120] = "… preview limited to 120 lines"
        return "\n".join(excerpt)

    files = []
    for i, (path, old, value) in enumerate(zip(state["paths"], state["original"], values)):
        if conflicts_only and i not in divergence:
            continue
        change = "Create" if old is None else "Keep" if old == value else "Update"
        baseline = divergence.get(i)
        files.append(
            dict(
                path=path.relative_to(root).as_posix(),
                change=change,
                divergent=i in divergence,
                existingDiff=diff(baseline, old) if baseline is not None else "",
                diff=diff(baseline if baseline is not None else old, value)
                if change != "Keep"
                else "",
            )
        )
        if i in divergence:
            files[-1].update(
                existingContent=old.decode(errors="replace"), generatedContent=value.decode()
            )
    return files


def preview_outputs(root, state, source):
    files = reviewed_files(root, state, *prepare_outputs(state, source))
    return dict(
        files=files, visual=state["visual"], registrationChanged=registration_changed(root, state)
    )


def save(root, key, revision, source, *, replace_divergent=False):
    state = snapshot(root, key)
    if state["revision"] != revision:
        raise ConfigError("config_changed")
    values, divergence = prepare_outputs(state, source)
    if divergence and not replace_divergent:
        raise DivergentOutputs(reviewed_files(root, state, values, divergence, conflicts_only=True))
    paths = state["paths"]

    def edit(doc):
        graph = doc["knowledgeGraph"]["profiles"][key]
        graph.setdefault("contextFiles", {})["assistantSchema"] = (
            paths[1].relative_to(root).as_posix()
        )
        if state["visual"]:
            node = (
                doc.setdefault("nodes", {})
                .setdefault("sparql", {})
                .setdefault("profiles", {})
                .setdefault(key, {})
            )
            node["configFile"] = paths[2].relative_to(root).as_posix()

    changes = {
        path.relative_to(root).as_posix(): (old, new)
        for path, old, new in zip(paths, state["original"], values)
    }
    publish_files(
        root / "config.yml",
        state["config_revision"],
        changes,
        edit if registration_changed(root, state) else None,
        load_configuration,
    )
    return snapshot(root, key)["revision"]
