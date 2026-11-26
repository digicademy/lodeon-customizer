"""Read and save the optional editable profile within one selected local package."""

import json
import os
from difflib import unified_diff
from hashlib import sha256
from io import StringIO
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile

import yaml
from rdflib import Graph
from rdflib.compare import isomorphic
from rdflib.exceptions import ParserError
from ruamel.yaml import YAML

from .configuration import ConfigError, config_revision, load_configuration, update_settings
from .graph_form import package_path
from .model_form import FormError
from .profile_compiler import compile_profile, new_source


def profile_directory(key, refs):
    base = f"profiles/{key}"
    for ref in refs:
        if isinstance(ref, str):
            parts = Path(ref).parts
            if (len(parts) == 4 and parts[0] == "profiles" and parts[2] == "generated"
                    and parts[3] in {"assistant-schema.json", "sparnatural.ttl"}):
                base = "/".join(parts[:2])
                break
    return base


def profile_files(root, key, refs):
    base = profile_directory(key, refs)
    return tuple(package_path(root, f"{base}/{name}", (Path(name).suffix,)) for name in
                 ("profile.yml", "generated/assistant-schema.json", "generated/sparnatural.ttl"))


def snapshot(root, key):
    config = root / "config.yml"
    raw = config.read_bytes()
    doc = yaml.safe_load(raw) or {}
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
    source = yaml.safe_load(content[0]) if content[0] is not None else new_source(key, graph)
    # Older package generators selected shape coverage in code. Carry the published
    # convention into the editable source once, so subsequent rebuilds need only YAML.
    if content[0] and content[1] and "shapeScope" not in source.get("defaults", {}):
        try:
            published = json.loads(content[1])
        except (ValueError, UnicodeError):
            published = {}
        if isinstance(published, dict) and published.get("format") == "lodeon-assistant-graph-schema" and "datasources" not in published:
            source.setdefault("defaults", {})["shapeScope"] = "all"
    readonly = ""
    if content[0] is None and (any(data is not None for data in content[1:]) or (paths[0].parent / "model.json").exists()):
        readonly = "This graph has existing generated files or its own model. Use its package generator to edit them."
    for ref, path in zip((schema_ref, ttl_ref), paths[1:]):
        if ref and (not content[0] or ref != path.relative_to(root).as_posix()):
            readonly = "This package supplies separately maintained artifacts. Its graph connection can be used directly. Create a separate graph to design a new profile."
    if any((doc["knowledgeGraph"]["profiles"][other].get("contextFiles", {}).get("assistantSchema") == paths[1].relative_to(root).as_posix()
            or nodes.get(other, {}).get("configFile") == paths[2].relative_to(root).as_posix())
           for other in set(doc.get("knowledgeGraph", {}).get("profiles", {})) - {key}):
        readonly = "Another graph shares these generated files. Edit the shared package source directly."
    return dict(profile=source, graph=graph, revision=revision.hexdigest(), config_revision=config_revision(config, raw),
                original=content, paths=paths, readonly=readonly, visual=bool(ttl_ref) or not schema_ref,
                registered=(schema_ref, ttl_ref))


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
        original[:] = [merge_edit(indexed.get(v["id"]), v) if isinstance(v, dict) and "id" in v else v for v in edited]
        return original
    return edited


def replace_bytes(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as pending:
        temp = Path(pending.name)
        try:
            pending.write(content)
        except BaseException:
            pending.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def equivalent_output(index, a, b):
    if a == b:
        return True
    if index == 1 or a is None or b is None:
        return False
    try:
        return isomorphic(Graph().parse(data=a, format="turtle"), Graph().parse(data=b, format="turtle"))
    except (ValueError, SyntaxError, ParserError):
        return False


def prepare_outputs(state, source):
    if state["readonly"]:
        raise FormError(state["readonly"])
    if not source.get("classes"):
        raise FormError("Add at least one class before saving a curated profile.")
    old_source, old_schema, old_ttl = state["original"]
    schema, ttl = compile_profile(source)
    writer = YAML()
    writer.preserve_quotes = True
    edited = merge_edit(writer.load(old_source.decode()) if old_source is not None else None, source)
    stream = StringIO()
    writer.dump(edited, stream)
    values = [stream.getvalue().encode(), (json.dumps(schema, indent=2, ensure_ascii=False) + "\n").encode(), ttl.encode()]
    if old_source and source == yaml.safe_load(old_source):
        values[0] = old_source
    baseline = compile_profile(state["profile"]) if old_source else (None, None)
    divergence = {}
    for index, (old, generated, previous) in enumerate(zip((old_schema, old_ttl), (schema, ttl), baseline), 1):
        if old is None:
            continue
        try:
            existing = json.loads(old) if index == 1 else old.decode()
        except (ValueError, UnicodeError):
            existing = None
        if equivalent_output(index, existing, generated) or equivalent_output(index, previous, generated):
            values[index] = old
        elif old_source and not equivalent_output(index, existing, previous):
            divergence[index] = (json.dumps(previous, indent=2, ensure_ascii=False) + "\n" if index == 1 else previous).encode()
    return values, divergence


def preview_outputs(root, state, source):
    values, divergence = prepare_outputs(state, source)
    def diff(before, after):
        lines = unified_diff((before or b"").decode(errors="replace").splitlines(),
                             after.decode(errors="replace").splitlines(), n=1, lineterm="")
        excerpt = list(islice(lines, 121))
        if len(excerpt) > 120:
            excerpt[120] = "… preview limited to 120 lines"
        return "\n".join(excerpt)

    files = []
    for i, (path, old, value) in enumerate(zip(state["paths"], state["original"], values)):
        change = "Create" if old is None else "Keep" if old == value else "Update"
        baseline = divergence.get(i)
        files.append(dict(path=path.relative_to(root).as_posix(), change=change, divergent=i in divergence,
                          existingDiff=diff(baseline, old) if i in divergence else "",
                          diff=diff(baseline if i in divergence else old, value) if change != "Keep" else ""))
    schema, visual = state["registered"]
    registration_changed = schema != files[1]["path"] or (state["visual"] and visual != files[2]["path"])
    return dict(files=files, visual=state["visual"], registrationChanged=registration_changed)


def save(root, key, revision, source, *, replace_divergent=False):
    state = snapshot(root, key)
    if state["revision"] != revision:
        raise ConfigError("config_changed")
    values, divergence = prepare_outputs(state, source)
    if divergence and not replace_divergent:
        raise FormError("Review the independently edited output before replacing it from the connection editor.")
    changed = []
    paths = state["paths"]
    def edit(doc):
        graph = doc["knowledgeGraph"]["profiles"][key]
        graph.setdefault("contextFiles", {})["assistantSchema"] = paths[1].relative_to(root).as_posix()
        if state["visual"]:
            node = doc.setdefault("nodes", {}).setdefault("sparql", {}).setdefault("profiles", {}).setdefault(key, {})
            node["configFile"] = paths[2].relative_to(root).as_posix()
    def publish(candidate):
        load_configuration(candidate)
        for path, previous, content in zip(paths, state["original"], values):
            if (path.read_bytes() if path.exists() else None) != previous:
                raise ConfigError("config_changed")
            if previous != content:
                replace_bytes(path, content)
                changed.append((path, previous))
    try:
        update_settings(root / "config.yml", state["config_revision"], publish, edit)
    except BaseException:
        for path, previous in reversed(changed):
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                replace_bytes(path, previous)
        raise
    return snapshot(root, key)["revision"]
