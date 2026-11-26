"""Generate an editable graph from a bounded sample of actual endpoint records."""

import re
from urllib.parse import unquote, urlsplit

from .graph_request import EndpointHTTPError, read_result
from .model_form import FormError
from .profile_compiler import iri, new_source


SAMPLE_TYPES = """SELECT ?type (SAMPLE(?s) AS ?example) WHERE {
  { SELECT ?s ?type WHERE { ?s a ?type FILTER(isIRI(?s) && isIRI(?type)) } LIMIT 400 }
} GROUP BY ?type ORDER BY DESC(COUNT(*)) LIMIT 8"""
LABEL = "<http://www.w3.org/2000/01/rdf-schema#label>"


def term_name(term):
    local = re.split(r"[/#:]", unquote(term).rstrip("/#"))[-1]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", local.replace("_", " ").replace("-", " ")).strip() or term


def graph_name(address):
    parts = urlsplit(address)
    last = parts.path.rstrip("/").rsplit("/", 1)[-1]
    return last.upper() if last.isascii() and 1 < len(last) <= 6 and last.isalnum() and last.lower() not in {"api", "query", "sparql"} else parts.hostname


def unique_id(name, used):
    stem = re.sub("[^a-zA-Z0-9]+", "-", name).strip("-").lower() or "item"
    if not stem[0].isalpha():
        stem = "item-" + stem
    key = stem
    n = 1
    while key in used:
        n += 1
        key = f"{stem}-{n}"
    used.add(key)
    return key


def bounded_iri(binding):
    if binding.get("type") != "uri":
        return None
    try:
        return iri(binding["value"], {})
    except FormError:
        return None


def sample_profile(key, graph, *, detect_method=False):
    sparql = dict(graph["sparql"])
    try:
        result = read_result(sparql, SAMPLE_TYPES)
    except EndpointHTTPError as error:
        if not detect_method or error.status not in (405, 414, 415, 501):
            raise
        sparql["method"] = "GET" if sparql["method"] == "POST" else "POST"
        result = read_result(sparql, SAMPLE_TYPES)

    source = new_source(key, graph)
    samples = {}
    for row in result.get("rows", []):
        kind, record = (bounded_iri(row.get(k, {})) for k in ("type", "example"))
        if kind and record:
            samples[kind] = record
    examples = {}
    if not samples:
        return dict(profile=source, examples=examples, method=sparql["method"], partial=False)
    # Limit each record before looking up labels or following its links. A record with
    # many statements cannot crowd the others out of the sample.
    branches = []
    for kind, record in samples.items():
        branches.append(f"""{{ {{ SELECT DISTINCT ?p ?v WHERE {{
          <{record}> ?p ?v . FILTER(?p != <http://www.w3.org/1999/02/22-rdf-syntax-ns#type>)
        }} LIMIT 32 }} BIND(<{kind}> AS ?type) }}""")
    query = """SELECT ?type ?p ?objectKind ?display WHERE {
      { """ + " UNION ".join(branches) + """ }
      BIND(IF(isLiteral(?v),"literal",IF(isIRI(?v),"iri","blank")) AS ?objectKind)
      BIND(IF(isIRI(?v), ?v, SUBSTR(STR(?v),1,120)) AS ?display)
    }"""
    rows = read_result(sparql, query)["rows"]
    links = {}
    for kind, record in samples.items():
        links.setdefault(record, set()).add(kind)
    objects = {value for row in rows if (value := bounded_iri(row.get("display", {})))}
    terms = set(samples) | {value for row in rows if (value := bounded_iri(row.get("p", {})))}
    labels = {}
    partial = False
    if objects:
        values = " ".join(f"<{term}>" for term in sorted(objects)[:96])
        related = f"SELECT DISTINCT ?term ?target WHERE {{ VALUES ?term {{ {values} }} ?term a ?target }} LIMIT 600"
        try:
            for row in read_result(sparql, related, timeout=8)["rows"]:
                term = bounded_iri(row.get("term", {}))
                target = bounded_iri(row.get("target", {}))
                if term and target:
                    links.setdefault(term, set()).add(target)
        except FormError:
            partial = True
    values = " ".join(f"<{term}>" for term in sorted(terms))
    lookup = f"SELECT ?term ?name WHERE {{ VALUES ?term {{ {values} }} ?term {LABEL} ?name FILTER (LANG(?name) IN (\"en\",\"\")) }} LIMIT 400"
    try:
        for row in read_result(sparql, lookup, timeout=5)["rows"]:
            term = bounded_iri(row.get("term", {}))
            if name := row.get("name", {}).get("value"):
                labels.setdefault(term, name)
    except FormError:
        partial = True
    groups = {kind: {} for kind in samples}
    names = {}
    for row in rows:
        kind = bounded_iri(row.get("type", {}))
        prop = bounded_iri(row.get("p", {}))
        value_type = row.get("objectKind", {}).get("value")
        if kind not in groups or not prop or value_type not in {"literal", "iri", "blank"}:
            continue
        names[kind] = labels.get(kind) or term_name(kind)
        field = groups[kind].setdefault(prop, {"types": set(), "targets": set(), "label": "", "example": ""})
        field["types"].add(value_type)
        field["targets"].update(links.get(bounded_iri(row.get("display", {})), ()))
        field["label"] = labels.get(prop) or term_name(prop)
        example = row.get("display", {}).get("value", "")
        if example and not field["example"]:
            field["example"] = labels.get(example, example)
    used, field_ids, ids = set(), set(), {}
    # Include a few observed destination types, e.g. a birthplace, even when
    # they were absent from the first page of sampled records.
    destinations = []
    for fields in groups.values():
        for hit in fields.values():
            if len(hit["targets"]) == 1:
                target = next(iter(hit["targets"]))
                if target not in groups and target not in destinations:
                    destinations.append(target)
    for kind in destinations[:4]:
        groups[kind] = {}
    for kind in groups:
        label = names.get(kind, term_name(kind))
        ids[kind] = unique_id(label, used)
        source["classes"].append(dict(id=ids[kind], label=label, iri=kind, role="start"))
    for card, (kind, fields) in zip(source["classes"], groups.items()):
        literal_fields = {p: hit for p, hit in fields.items() if hit["types"] == {"literal"}}
        standards = ("http://www.w3.org/2004/02/skos/core#prefLabel", "http://www.w3.org/2000/01/rdf-schema#label",
                     "https://schema.org/name", "http://schema.org/name", "http://purl.org/dc/terms/title")
        preferred = next((p for p in standards if p in literal_fields), None)
        if preferred is None:
            names = [p for p in literal_fields if term_name(p).lower().startswith("preferred name")]
            preferred = names[0] if len(names) == 1 else None
        if preferred:
            card["defaultLabelProperty"] = preferred
        for predicate, hit in fields.items():
            types = hit["types"]
            # A mixture of literals and links has no single supported value kind.
            if "literal" in types and len(types) > 1:
                continue
            source_id = ids[kind]
            field = dict(id=unique_id(source_id + "-" + hit["label"], field_ids), source=source_id,
                         label=hit["label"], path=predicate,
                         kind="literal" if types == {"literal"} else "blankOrIRI" if "blank" in types else "iri")
            if predicate == preferred:
                field["role"] = "label"
            if len(hit["targets"]) == 1 and next(iter(hit["targets"])) in ids:
                field["target"] = ids[next(iter(hit["targets"]))]
            source["properties"].append(field)
            examples[field["id"]] = hit["example"]
    return dict(profile=source, examples=examples, method=sparql["method"], partial=partial)
