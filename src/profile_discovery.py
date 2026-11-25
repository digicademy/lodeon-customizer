"""Explicit local suggestions from RDF declarations and bounded endpoint samples."""

import json
from http.client import HTTPException
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from rdflib import Graph, OWL, RDF, RDFS, URIRef
from rdflib.plugins.sparql.parser import parseQuery

from .graph_form import endpoint_url, package_path
from .model_form import FormError
from .profile_compiler import iri, path_values


def ontology_terms(root, graph):
    model = Graph()
    for name in graph.get("contextFiles", {}).get("ontologies", []):
        path = package_path(root, name, (".ttl", ".owl", ".rdf"))
        data = path.read_bytes()
        fmt = "xml" if path.suffix.lower() == ".rdf" or data.lstrip().startswith((b"<?xml", b"<rdf:RDF", b"<!DOCTYPE")) else "turtle"
        try:
            model.parse(data=data, format=fmt, publicID=path.as_uri())
        except Exception:
            raise FormError(f"Could not read the ontology in {name}.") from None
    def collect(types):
        ids = {item for t in types for item in model.subjects(RDF.type, t) if isinstance(item, URIRef)}
        return [dict(iri=str(item), label=str(model.value(item, RDFS.label) or item),
                     kind="literal" if (item, RDF.type, OWL.DatatypeProperty) in model else "iri")
                for item in sorted(ids)]
    return {"classes": collect((OWL.Class, RDFS.Class)), "properties": collect((RDF.Property, OWL.ObjectProperty, OWL.DatatypeProperty))}


def query_endpoint(graph, query):
    try:
        parsed = parseQuery(query)
        if parsed[1].name not in {"SelectQuery", "AskQuery"}:
            raise ValueError()
    except Exception:
        raise FormError("Enter a read-only SPARQL SELECT or ASK query.") from None
    endpoint = endpoint_url(graph["sparql"])
    args = urlencode({"query": query})
    body = None
    if graph["sparql"]["method"] == "GET":
        parts = urlsplit(endpoint)
        endpoint = urlunsplit(parts._replace(query="&".join(filter(None, (parts.query, args)))))
    else:
        body = args.encode()
    request = Request(endpoint, data=body, headers={"Accept": "application/sparql-results+json"})
    try:
        with urlopen(request, timeout=12) as response:
            data = response.read(1_048_577)
        if len(data) > 1_048_576:
            raise FormError("The result is too large for a preview. Add a smaller LIMIT.")
        payload = json.loads(data)
        if isinstance(payload.get("boolean"), bool):
            return {"boolean": payload["boolean"]}
        return {"variables": payload["head"]["vars"], "rows": payload["results"]["bindings"][:50]}
    except FormError:
        raise
    except (OSError, KeyError, ValueError, TypeError, HTTPException):
        raise FormError("The endpoint did not return a SPARQL result. Check the query and saved connection.") from None


def explore(graph, fields):
    mode = fields["action"]
    if mode == "sample":
        if fields.get("classIri"):
            cls = iri(fields["classIri"], fields.get("prefixes", {}))
            query = f"SELECT DISTINCT ?property (isLiteral(?value) AS ?literal) WHERE {{ {{ SELECT ?s WHERE {{ ?s a <{cls}> }} LIMIT 12 }} ?s ?property ?value }} LIMIT 50"
        else:
            query = "SELECT DISTINCT ?class WHERE { { SELECT ?class WHERE { ?s a ?class FILTER(isIRI(?class)) } LIMIT 200 } } LIMIT 50"
    elif mode == "preview":
        prefixes = fields.get("prefixes", {})
        cls = iri(fields["classIri"], prefixes)
        path = path_values(fields["path"], prefixes)[3]
        query = f"SELECT ?resource ?value WHERE {{ ?resource a <{cls}> . ?resource {path} ?value }} LIMIT 10"
    else:
        query = fields["query"]
    return {"query": query, **query_endpoint(graph, query)}
