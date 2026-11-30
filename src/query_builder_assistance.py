"""Translate graph terms into reviewed Query Builder suggestions using a personal model."""

import json
import re

from rdflib.plugins.sparql.parser import parseQuery

from .authoring_model import authoring_call
from .model_form import FormError
from .profile_compiler import PREFIXES, WIDGETS, iri

SETTINGS = {"class": ("description", "icon"), "property": ("description",), "target": ("widget",),
            "datasource": ("queryString",), "profile": ("guidance",), "steps": ("steps",)}


def predicate_terms(path):
    if isinstance(path, str):
        yield path.removeprefix("<").removesuffix(">")
    elif isinstance(path, list):
        for step in path:
            yield from predicate_terms(step)
    elif isinstance(path, dict):
        for value in path.values():
            yield from predicate_terms(value)


def catalog(profile, ontology):
    prefixes = profile.get("prefixes", {})
    classes, predicates, values = {}, {}, {}
    for kind, dest in (("classes", classes), ("properties", predicates)):
        for term in ontology[kind]:
            dest[term["iri"]] = term
    def enter(group, term, label=""):
        address = iri(term, prefixes)
        group.setdefault(address, {"iri": address, "label": label or term})
    for entry in profile.get("classes", []):
        enter(classes, entry["iri"], entry.get("label", ""))
        full = iri(entry["iri"], prefixes)
        classes[full] = {**classes[full], "profileId": entry["id"]}
    for term in ("string", "integer", "decimal", "date", "dateTime", "gYear", "boolean"):
        enter(values, PREFIXES["xsd"] + term, term)
    for entry in profile.get("properties", []):
        for term in predicate_terms(entry["path"]):
            enter(predicates, term)
        if entry.get("datatype"):
            enter(values, entry["datatype"])
    for prop in predicates.values():
        target = prop.get("range")
        if target and (prop.get("kind") == "literal" or target.startswith(PREFIXES["xsd"])):
            enter(values, target)
    return {name: {prefix + str(i): row for i, row in enumerate(group.values(), 1)}
            for name, prefix, group in (("classes", "c", classes), ("predicates", "p", predicates), ("values", "v", values))}


def suggested_settings(result, kind, terms):
    values = {k: result[k] for k in SETTINGS[kind] if k in result}
    for key, value in values.items():
        if key in {"guidance", "steps"}:
            if not isinstance(value, list) or not value or not all(isinstance(v, str) and v.strip() for v in value):
                raise ValueError()
        elif not isinstance(value, str) or not value.strip():
            raise ValueError()
    if "steps" in values and set(values["steps"]) - {p["iri"] for p in terms["predicates"].values()}:
        raise ValueError()
    if "icon" in values and not re.fullmatch(r"(?:fa-solid|fa-regular|fas|far|fa) fa-[a-z0-9-]+", values["icon"]):
        raise ValueError()
    if "widget" in values and values["widget"] not in WIDGETS:
        raise ValueError()
    if "queryString" in values:
        template = values["queryString"]
        # Sparnatural substitutes the selected graph terms before querying.
        example = re.sub(r"\$(domain|property|range|type)\b", "<urn:example:term>", template)
        try:
            command = parseQuery(example)[1].name
        except Exception:
            raise ValueError() from None
        if command != "SelectQuery":
            raise ValueError()
    if not values:
        raise FormError("The model could not suggest a change for this setting.")
    return {"values": values}


def suggested_paths(result, terms, paths):
    proposals = []
    destinations = {**terms["values"], **terms["classes"]}
    known_ids = {p["id"] for p in paths}
    existing = result["existing"]
    if not isinstance(existing, list) or set(existing) - known_ids or not isinstance(result["paths"], list):
        raise ValueError()
    for row in result["paths"]:
        label, guidance = row["label"].strip(), row["guidance"].strip()
        if not label or not guidance or not isinstance(row["predicates"], list) or not row["predicates"]:
            raise ValueError()
        proposals.append({"label": label, "guidance": guidance, "from": terms["classes"][row["from"]],
                          "to": destinations[row["to"]], "literal": row["to"] in terms["values"],
                          "path": [terms["predicates"][p]["iri"] for p in row["predicates"]]})
    return {"existing": existing, "paths": proposals}


def propose(models, fields, ontology):
    profile, model = fields["profile"], fields["model"]
    terms = catalog(profile, ontology)
    paths = profile.get("properties", [])
    kind = fields.get("kind") if fields["action"] == "inspect" else None
    path_keys = ("id", "label", "source", "path", "target", "datatype", "datasource")
    payload = {**terms, "prefixes": profile.get("prefixes", {}),
               "existingPaths": [{k: row[k] for k in path_keys if k in row} for row in paths]}
    if kind:
        if kind not in SETTINGS:
            raise FormError("Choose a Query Builder setting.")
        payload.update(kind=kind, entry=fields["entry"], allowedSettings=SETTINGS[kind])
        if kind == "profile":
            payload["currentGuidance"] = profile.get("assistant", {}).get("guidance", [])
        if kind == "target":
            payload["widgets"] = list(WIDGETS)
    else:
        if not terms["classes"] or not terms["predicates"]:
            raise FormError("Link an ontology or add a class and a predicate before asking for paths.")
        payload["question"] = fields.get("question", "")
    call = authoring_call(models, model, "suggest-path-setting" if kind else "design-paths")
    raw = call(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    try:
        result = json.loads(raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip())
        if not isinstance(result, dict):
            raise ValueError()
        return suggested_settings(result, kind, terms) if kind else suggested_paths(result, terms, paths)
    except FormError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError):
        raise FormError("The model returned an unusable suggestion. Try again or edit this path by hand.") from None
