"""Translate graph terms into reviewed Query Builder suggestions using a personal model."""

import json
import re

from rdflib.plugins.sparql.parser import parseQuery

from .authoring_model import AuthoringTask
from .errors import FormError
from .profile_compiler import PREFIXES, WIDGETS, iri

SETTINGS = {
    "class": ("description", "icon"),
    "property": ("description",),
    "target": ("widget",),
    "datasource": ("queryString",),
    "profile": ("guidance",),
    "steps": ("steps",),
}
PATH_KEYS = ("id", "label", "source", "path", "target", "datatype", "datasource")
SETTING_INPUT = {
    "class": ("id", "label", "iri", "description", "icon"),
    "property": (*PATH_KEYS, "description", "kind"),
    "target": (*PATH_KEYS, "description", "kind", "widget", "minInclusive", "maxInclusive"),
    "steps": (*PATH_KEYS, "description", "mode", "at", "index", "around"),
    "datasource": ("id", "type", "queryString"),
    "profile": ("title", "description"),
}


def select_fields(row, keys):
    return {key: row[key] for key in keys if key in row}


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
    return {
        name: {prefix + str(i): row for i, row in enumerate(group.values(), 1)}
        for name, prefix, group in (
            ("classes", "c", classes),
            ("predicates", "p", predicates),
            ("values", "v", values),
        )
    }


def suggested_settings(result, kind, terms):
    values = {k: result[k] for k in SETTINGS[kind] if k in result}
    for key, value in values.items():
        if key in {"guidance", "steps"}:
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(v, str) and v.strip() for v in value)
            ):
                raise ValueError()
        elif not isinstance(value, str) or not value.strip():
            raise ValueError()
    if "steps" in values and set(values["steps"]) - {
        p["iri"] for p in terms["predicates"].values()
    }:
        raise ValueError()
    if "icon" in values and not re.fullmatch(
        r"(?:fa-solid|fa-regular|fas|far|fa) fa-[a-z0-9-]+", values["icon"]
    ):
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
    if (
        not isinstance(existing, list)
        or set(existing) - known_ids
        or not isinstance(result["paths"], list)
    ):
        raise ValueError()
    for row in result["paths"]:
        label, guidance = row["label"].strip(), row["guidance"].strip()
        if (
            not label
            or not guidance
            or not isinstance(row["predicates"], list)
            or not row["predicates"]
        ):
            raise ValueError()
        proposals.append(
            {
                "label": label,
                "guidance": guidance,
                "from": terms["classes"][row["from"]],
                "to": destinations[row["to"]],
                "literal": row["to"] in terms["values"],
                "path": [terms["predicates"][p]["iri"] for p in row["predicates"]],
            }
        )
    return {"existing": existing, "paths": proposals}


def setting_input(kind, entry, profile, ontology, terms):
    if kind not in SETTINGS:
        raise FormError("Choose a Query Builder setting.")
    selected = select_fields(entry, SETTING_INPUT[kind])
    payload = {"kind": kind, "entry": selected, "allowedSettings": SETTINGS[kind]}
    prefixes = profile.get("prefixes", {})
    if kind == "class":
        if selected.get("iri"):
            address = iri(selected["iri"], prefixes)
            selected["iri"] = address
            definition = next((row for row in ontology["classes"] if row["iri"] == address), None)
            if definition and definition["label"]:
                payload["ontologyLabel"] = definition["label"]
        return payload

    if kind in {"profile", "datasource"}:
        paths = [
            p
            for p in profile.get("properties", [])
            if kind == "profile" or p.get("datasource") == selected["id"]
        ]
        payload["existingPaths"] = [select_fields(p, PATH_KEYS) for p in paths]
    else:
        paths = [selected]
    classes = set()
    for path in paths:
        source = path.get("source", [])
        classes.update(source if isinstance(source, list) else [source])
        classes.add(path.get("target"))
    payload["classes"] = [
        select_fields(c, ("id", "label", "iri", "defaultLabelProperty"))
        for c in profile.get("classes", [])
        if c["id"] in classes
    ]
    path_terms = {term for path in paths for term in predicate_terms(path.get("path")) if term}
    used_terms = path_terms | {
        c.get(key, "") for c in payload["classes"] for key in ("iri", "defaultLabelProperty")
    }
    used_terms.update(p["datatype"] for p in paths if p.get("datatype"))
    used_prefixes = {term.partition(":")[0] for term in used_terms if term and ":" in term}
    if used_prefixes.intersection(prefixes):
        payload["prefixes"] = select_fields(prefixes, sorted(used_prefixes))
    if kind == "steps":
        payload["predicates"] = list(terms["predicates"].values())
    else:
        addresses = {iri(term, prefixes) for term in path_terms}
        payload["predicates"] = [p for p in ontology["properties"] if p["iri"] in addresses]
    if kind == "target":
        payload["widgets"] = list(WIDGETS)
    if kind == "profile":
        payload["currentGuidance"] = profile.get("assistant", {}).get("guidance", [])
    return payload


def prepare_query_authoring(fields, ontology):
    profile = fields["profile"]
    paths = profile.get("properties", [])
    kind = fields.get("kind") if fields["suggestion"] == "setting" else None
    terms = catalog(profile, ontology) if kind in {None, "steps"} else {}
    if kind is None:
        if not terms["classes"] or not terms["predicates"]:
            raise FormError(
                "Link an ontology or add a class and a predicate before asking for paths."
            )
        payload = {
            **terms,
            "prefixes": profile.get("prefixes", {}),
            "question": fields.get("question", ""),
            "existingPaths": [select_fields(row, PATH_KEYS) for row in paths],
        }
    else:
        payload = setting_input(kind, fields["entry"], profile, ontology, terms)
    prompt = "suggest-path-setting" if kind else "design-paths"
    label = "Suggest a setting" if kind else "Suggest paths"
    inputs = [(label, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))]

    def decode(replies):
        return read_suggestion(replies[0], kind, terms, paths)

    return AuthoringTask(prompt, inputs, decode)


def read_suggestion(raw, kind, terms, paths):
    try:
        result = json.loads(
            raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        )
        if not isinstance(result, dict):
            raise ValueError()
        return (
            suggested_settings(result, kind, terms)
            if kind
            else suggested_paths(result, terms, paths)
        )
    except FormError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError):
        raise FormError(
            "The model returned an unusable suggestion. Try again or edit this path by hand."
        ) from None
