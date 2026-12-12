"""Compile the package profile vocabulary to the two existing LODEON artifacts."""

import math
import re
from urllib.parse import urlsplit

from rdflib import Graph, Literal
from rdflib.exceptions import ParserError

from .errors import FormError


PREFIXES = {
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "owl": "http://www.w3.org/2002/07/owl#",
    "sh": "http://www.w3.org/ns/shacl#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "dash": "http://datashapes.org/dash#",
    "core": "http://data.sparna.fr/ontologies/sparnatural-config-core#",
    "datasources": "http://data.sparna.fr/ontologies/sparnatural-config-datasources#",
    "volipi": "http://data.sparna.fr/ontologies/volipi#",
}
WIDGETS = {
    "search": "SearchProperty",
    "autocomplete": "AutocompleteProperty",
    "nonSelectable": "NonSelectableProperty",
    "list": "ListProperty",
    "year": "TimeProperty-Year",
    "number": "NumberProperty",
}
KINDS = {"iri": "IRI", "blankOrIRI": "BlankNodeOrIRI", "literal": "Literal"}


def new_source(key, profile):
    return {
        "schemaVersion": 1,
        "title": profile.get("label", key),
        "description": profile.get("description", ""),
        "prefixes": {**PREFIXES, "lodeon": f"urn:lodeon:profile:{key}#"},
        "defaults": {"defaultLabelProperty": "rdfs:label"},
        "assistant": {"guidance": []},
        "datasources": [],
        "classes": [],
        "properties": [],
    }


def iri(term, prefixes):
    if not isinstance(term, str) or re.search(r'[\s<>"{}|^\\`\x00-\x1f]', term):
        raise FormError("Enter a full IRI or a term using a declared prefix.")
    prefix, sep, rest = term.partition(":")
    if prefix in prefixes and not rest.startswith("//"):
        return iri(prefixes[prefix], {}) + rest
    if sep and rest and (urlsplit(term).scheme in {"http", "https", "urn"} or "://" in term):
        return term
    raise FormError(f"Unknown IRI or prefix: {term}")


def path_values(path, prefixes):
    """Return the Assistant path, its readable text, SHACL path and executable SPARQL."""
    if isinstance(path, str):
        full = f"<{iri(path, prefixes)}>"
        return path, path, full, full
    if isinstance(path, list):
        path = {"sequence": path}
    if not isinstance(path, dict) or len(path) != 1:
        raise FormError("Choose a property, a sequence, an alternative or an inverse path.")
    kind, value = next(iter(path.items()))
    if kind in {"sequence", "alternative"} and isinstance(value, list) and value:
        children = [path_values(item, prefixes) for item in value]
        join = " / " if kind == "sequence" else " | "
        collection = "( " + " ".join(item[2] for item in children) + " )"
        if len(children) == 1:
            turtle = children[0][2]
        else:
            turtle = collection if kind == "sequence" else f"[ sh:alternativePath {collection} ]"
        texts = [
            f"({text})"
            if kind == "sequence" and isinstance(sub, dict) and sub["type"] == "alternative"
            else text
            for sub, text, _, _ in children
        ]
        return (
            {"type": kind, "items": [item[0] for item in children]},
            join.join(texts),
            turtle,
            "(" + join.join(item[3] for item in children) + ")",
        )
    if kind == "raw" and isinstance(value, str) and value.startswith("<") and value.endswith(">"):
        term = "<" + iri(value[1:-1], {}) + ">"
        return {"type": "raw", "value": value}, term, term, term
    if kind == "inverse":
        sub, text, turtle, query = path_values(value, prefixes)
        if isinstance(sub, dict) and sub["type"] in ("sequence", "alternative"):
            text = f"({text})"
        return {"type": kind, "path": sub}, "^" + text, f"[ sh:inversePath {turtle} ]", "^" + query
    raise FormError("Invalid property path. Every step needs a predicate.")


def shape(identifier):
    return "".join(s[:1].upper() + s[1:] for s in re.findall("[A-Za-z0-9]+", identifier))


def index(entries):
    if not isinstance(entries, list):
        raise FormError("Profile entries must be a list.")
    result = {}
    for entry in entries:
        key = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_][\w-]*", key) or key in result:
            raise FormError(f"Missing, invalid or repeated ID: {key}")
        result[key] = entry
    return result


def labels(default, translations=None):
    if translations is not None and (
        not isinstance(translations, dict)
        or not all(isinstance(k, str) and isinstance(v, str) for k, v in translations.items())
    ):
        raise FormError("Use a language code and a text value for each translation.")
    return ", ".join(
        Literal(str(v), lang=k).n3() for k, v in (translations or {"en": default}).items()
    )


def autocomplete_query(target, target_fields, default_label, prefixes):
    """Value names from the authored label path, class setting or graph default."""
    for field, info, _ in target_fields:
        if info["role"] == "label" and not field.get("deactivated"):
            names = "?uri " + path_values(field["path"], prefixes)[3] + " ?name ."
            break
    else:
        label = iri(target.get("defaultLabelProperty", default_label), prefixes)
        names = f"?uri <{label}> ?name ."
        if "defaultLabelProperty" not in target and label == PREFIXES["rdfs"] + "label":
            names = """{ SELECT DISTINCT ?namePredicate WHERE {
      VALUES ?standard { <http://www.w3.org/2000/01/rdf-schema#label> <http://www.w3.org/2004/02/skos/core#prefLabel> }
      ?namePredicate <http://www.w3.org/2000/01/rdf-schema#subPropertyOf>* ?standard .
    } }
    ?uri ?namePredicate ?name . FILTER(isLiteral(?name))"""
    target_iri = iri(target["iri"], prefixes)
    return f"""SELECT DISTINCT ?uri ?label WHERE {{
  {{ SELECT DISTINCT ?uri WHERE {{
    ?domain $type $domain ; $property ?uri .
    ?uri a/<http://www.w3.org/2000/01/rdf-schema#subClassOf>* <{target_iri}> .
  }} }}
  FILTER(isIRI(?uri))
  OPTIONAL {{ {names} }}
  BIND(COALESCE(STR(?name), STR(?uri)) AS ?label)
  FILTER(CONTAINS(LCASE(?label), LCASE("$key")) || CONTAINS(LCASE(STR(?uri)), LCASE("$key")))
}}
ORDER BY DESC(LCASE(?label) = LCASE("$key")) STRLEN(?label) LCASE(?label) STR(?uri)
LIMIT 15"""


def check_keys(entry, allowed, owner):
    if not isinstance(entry, dict):
        raise FormError(f"{owner} must be a mapping.")
    unknown = set(entry) - set(allowed.split())
    if unknown:
        raise FormError(
            f"{owner} includes unsupported settings: {', '.join(sorted(unknown))}. The original files are preserved."
        )


def compile_profile(source):
    """Validate an authored draft and produce both artifacts, or a displayable edit error."""
    try:
        return _compile_profile(source)
    except FormError:
        raise
    except KeyError as error:
        raise FormError(f"The profile is missing a required setting: {error.args[0]}.") from None
    except (TypeError, AttributeError, ValueError, SyntaxError, ParserError) as error:
        raise FormError(f"Check the profile settings. {error}") from None


def _compile_profile(source):
    if (
        not isinstance(source, dict)
        or type(source.get("schemaVersion")) is not int
        or source["schemaVersion"] != 1
    ):
        raise FormError("This profile needs schemaVersion 1.")
    check_keys(
        source,
        "schemaVersion title description prefixes defaults assistant datasources classes properties",
        "Profile",
    )
    if not isinstance(source.get("title"), str) or not source["title"].strip():
        raise FormError("Enter a title in Designer settings.")
    check_keys(source.get("defaults", {}), "defaultLabelProperty shapeScope", "Defaults")
    scope = source.get("defaults", {}).get("shapeScope", "start")
    if scope not in {"start", "all"}:
        raise FormError("Choose start classes or all classes as the shape scope.")
    all_shapes = scope == "all"
    check_keys(source.get("assistant", {}), "guidance", "Assistant")
    guidance = source.get("assistant", {}).get("guidance", [])
    if not isinstance(guidance, list) or not all(isinstance(note, str) for note in guidance):
        raise FormError("Write each Assistant guidance note as a separate line of text.")
    prefixes = source["prefixes"]
    if not isinstance(prefixes, dict) or not prefixes.get("lodeon"):
        raise FormError(
            "Declare the lodeon namespace for the generated shapes in Designer settings."
        )
    classes = index(source["classes"])
    fields = index(source["properties"])
    datasources = index(source.get("datasources", []))
    for key, entry in (*classes.items(), *fields.items()):
        for name in ("order", "minCount", "minInclusive", "maxInclusive"):
            if name in entry and (
                type(entry[name]) not in (int, float)
                or isinstance(entry[name], float)
                and not math.isfinite(entry[name])
            ):
                raise FormError(f"Enter a number for {name} in {key}.")
        if "minCount" in entry and (type(entry["minCount"]) is not int or entry["minCount"] < 0):
            raise FormError(f"Enter a non-negative whole number for minCount in {key}.")
        if (
            "minInclusive" in entry
            and "maxInclusive" in entry
            and entry["minInclusive"] > entry["maxInclusive"]
        ):
            raise FormError(f"The maximum must be at least the minimum for {key}.")
        for name in ("visible", "deactivated", "optional", "negation"):
            if name in entry and type(entry[name]) is not bool:
                raise FormError(f"Choose true or false for {name} in {key}.")
    for entries in (classes, datasources, fields if all_shapes else {}):
        if len({shape(key) for key in entries}) != len(entries):
            raise FormError("Two IDs generate the same shape name. Give each a distinct ID.")
    default_label = source.get("defaults", {}).get("defaultLabelProperty", "rdfs:label")

    def term(value):
        return f"<{iri(value, prefixes)}>"

    lines = []
    for prefix, namespace in {**PREFIXES, **prefixes}.items():
        if not re.fullmatch(r"[\w-]*", prefix):
            raise FormError(f"Invalid prefix: {prefix}")
        lines.append(f"@prefix {prefix}: <{iri(namespace, {})}> .")

    def statement(subject, pairs):
        lines.append(
            subject + " " + " ;\n  ".join(f"{p} {v}" for p, v in pairs if v is not None) + " ."
        )

    statement(
        "lodeon:config",
        [
            ("a", "owl:Ontology"),
            ("rdfs:label", labels(source["title"])),
            ("sh:description", labels(source.get("description", ""))),
        ],
    )
    for key, ds in datasources.items():
        check_keys(ds, "id type queryString", key)
        if ds.get("type", "sparql") != "sparql":
            raise FormError(f"Unsupported datasource type in {key}.")
        query = ds["queryString"]
        if not isinstance(query, str) or not query.strip():
            raise FormError(f"Enter a SPARQL lookup query for {key}.")
        if all_shapes:
            query = query.rstrip() + "\n"
        statement(
            f"lodeon:{shape(key)}Datasource",
            [
                ("a", "datasources:SparqlDatasource"),
                ("datasources:queryString", Literal(query).n3()),
            ],
        )
    class_rows, prop_rows = [], []
    links = {key: [] for key in classes}
    for i, (key, c) in enumerate(classes.items(), 1):
        check_keys(
            c,
            "id label labels description descriptions iri role visible deactivated order icon defaultLabelProperty",
            key,
        )
        if c.get("role", "start") not in ("start", "target", "facet", "technical"):
            raise FormError(f"Choose a valid class role for {key}.")
        term(c["iri"])
        class_rows.append(
            dict(
                id=key,
                label=c.get("label", key),
                description=c.get("description", ""),
                iri=c["iri"],
                role=c.get("role", "start"),
                visible=c.get("visible", True),
                order=c.get("order", i),
                nodeKind="iri" if all_shapes else None,
                defaultLabelProperty=c.get("defaultLabelProperty", default_label),
            )
        )
    for key, p in fields.items():
        check_keys(
            p,
            "id label labels description descriptions path source kind target role widget datatype datasource class order optional negation deactivated minCount minInclusive maxInclusive",
            key,
        )
        origins = p["source"]
        origins = (
            list(classes) if origins == "*" else origins if isinstance(origins, list) else [origins]
        )
        if not origins or set(origins) - classes.keys():
            raise FormError(f"Choose an existing source class for {key}.")
        if not all_shapes:
            origins = [c for c in classes if c in origins]
        target = p.get("target")
        if target is not None and target not in classes:
            raise FormError(f"Unknown target class in {key}.")
        target_class = classes.get(target, {})
        kind = p["kind"]
        if kind not in KINDS or p.get("datasource") and p["datasource"] not in datasources:
            raise FormError(f"Check the value kind and datasource for {key}.")
        widget = p.get(
            "widget", None if all_shapes else "search" if kind == "literal" else "autocomplete"
        )
        if widget and widget not in WIDGETS:
            raise FormError(f"Unknown search widget for {key}.")
        path, text, turtle, _ = path_values(p["path"], prefixes)
        row = dict(
            id=key,
            label=p.get("label", key),
            description=p.get("description", ""),
            source=p["source"],
            sourceIds=origins,
            path=path,
            pathText=text,
            target=target,
            targetLabel=target_class.get("label"),
            targetIri=target_class.get("iri"),
            kind=kind,
            datatype=p.get("datatype"),
            widget=widget,
            datasource=p.get("datasource"),
            role=p.get("role"),
            optional=p.get("optional"),
            negation=p.get("negation"),
            service=None,
            values=None,
        )
        prop_rows.append(row)
        for origin in origins:
            links[origin].append((p, row, turtle))
    # Sparnatural's SHACL autocomplete falls back to searching the URI when
    # the target has no label shape. Give it a portable lookup for this target.
    lookups = {}
    visible_index = 0
    for c in class_rows:
        key = c["id"]
        entry = classes[key]
        if not all_shapes and not c["visible"]:
            continue
        visible_index += 1
        start = all_shapes or c["role"] == "start"
        pairs = [
            ("a", "sh:NodeShape"),
            ("sh:order", str(entry.get("order", visible_index))),
            ("sh:targetClass", term(c["iri"])),
            ("rdfs:label", labels(c["label"], entry.get("labels"))),
            (
                "sh:description",
                labels(
                    entry.get("description", "" if all_shapes else c["label"]),
                    entry.get("descriptions"),
                ),
            ),
            ("volipi:iconName", Literal(entry["icon"]).n3() if entry.get("icon") else None),
            ("core:defaultLabelProperty", term(c["defaultLabelProperty"])),
        ]
        if "deactivated" in entry:
            pairs.append(("sh:deactivated", Literal(entry["deactivated"]).n3()))
        for order, (prop, row, ttl_path) in enumerate(links[key] if start else [], 1):
            local = shape(prop["id"]) if all_shapes else prop["id"]
            ref = f"lodeon:{shape(key)}_{local}"
            pairs.append(("sh:property", ref))
            attr = [
                ("sh:path", ttl_path),
                ("sh:order", str(prop.get("order", order))),
                ("sh:name", labels(row["label"], prop.get("labels"))),
                ("sh:nodeKind", "sh:" + KINDS[row["kind"]]),
            ]
            if row["description"] or prop.get("descriptions"):
                attr.append(
                    ("sh:description", labels(row["description"], prop.get("descriptions")))
                )
            for name, predicate in (("datatype", "sh:datatype"), ("class", "sh:class")):
                if prop.get(name):
                    attr.append((predicate, term(prop[name])))
            if row["target"]:
                attr.append(("sh:node", "lodeon:" + shape(row["target"])))
            if row["widget"]:
                attr.append(("dash:searchWidget", "core:" + WIDGETS[row["widget"]]))
            if prop.get("datasource"):
                attr.append(
                    ("datasources:datasource", "lodeon:" + shape(prop["datasource"]) + "Datasource")
                )
            elif row["widget"] == "autocomplete" and row["target"] and row["kind"] != "literal":
                target_key = row["target"]
                ref_lookup = "lodeon:_autocomplete_" + shape(target_key)
                if target_key not in lookups:
                    lookups[target_key] = autocomplete_query(
                        classes[target_key], links[target_key], default_label, prefixes
                    )
                attr.append(("datasources:datasource", ref_lookup))
            if row["role"] == "label":
                attr.append(("dash:propertyRole", "dash:LabelRole"))
            for name, pred in (
                ("deactivated", "sh:deactivated"),
                ("minCount", "sh:minCount"),
                ("minInclusive", "sh:minInclusive"),
                ("maxInclusive", "sh:maxInclusive"),
                ("negation", "core:enableNegation"),
                ("optional", "core:enableOptional"),
            ):
                if name in prop:
                    attr.append((pred, Literal(prop[name]).n3()))
            statement(ref, attr)
        statement("lodeon:" + shape(key), pairs)
    for key, query in lookups.items():
        statement(
            "lodeon:_autocomplete_" + shape(key),
            [
                ("a", "datasources:SparqlDatasource"),
                ("datasources:queryString", Literal(query).n3()),
            ],
        )
    starts = [c for c in class_rows if c["role"] == "start" and (all_shapes or c["visible"])]
    result = dict(
        format="lodeon-assistant-graph-schema",
        version=1,
        generatedFrom={"profile": "profile.yml", "sparnatural": "generated/sparnatural.ttl"},
        title=source["title"],
        description=source.get("description", ""),
        prefixes=prefixes,
        defaults={"defaultLabelProperty": default_label},
        classes=class_rows,
        startClasses=starts if all_shapes else sorted(starts, key=lambda c: c["order"]),
        properties=prop_rows,
        propertiesBySource={k: [r for _, r, _ in v] for k, v in links.items()},
        guidance=guidance,
    )
    if not all_shapes:
        result.update(
            services=[],
            datasources=[
                dict(
                    id=k,
                    type=v.get("type", "sparql"),
                    hasQueryString=bool(v["queryString"]),
                    hasQueryTemplate=False,
                    labelProperty=None,
                    labelPath=None,
                )
                for k, v in datasources.items()
            ],
        )
    ttl = "\n\n".join(lines) + "\n"
    Graph().parse(data=ttl, format="turtle")
    return result, ttl
