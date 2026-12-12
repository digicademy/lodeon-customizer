"""Read vocabulary declarations and run explicitly requested endpoint queries."""

from rdflib import Graph, OWL, RDF, RDFS, URIRef
from rdflib.namespace import DC, DCTERMS
from rdflib.plugins.sparql.parser import parseQuery

from .import_source import local_path, resource_name
from .graph_request import PREVIEW_MAX_BYTES, read_result
from .errors import FormError
from .profile_compiler import iri, path_values


ONTOLOGY_SUFFIXES = (".ttl", ".rdf", ".owl")


def parse_ontology(path, data):
    if not data.strip():
        raise FormError(f"The ontology {path.name} is empty.")
    # Both syntaxes are commonly distributed with an .owl extension.
    prefix = data.removeprefix(b"\xef\xbb\xbf").lstrip()
    xml = path.suffix.lower() == ".rdf" or prefix.startswith((b"<?xml", b"<rdf:RDF", b"<!"))
    for fmt in ("xml", "turtle") if xml else ("turtle", "xml"):
        try:
            return Graph().parse(data=data, format=fmt, publicID=path.as_uri())
        except Exception:
            continue
    raise FormError(f"Could not read {path.name}. Choose a Turtle or RDF/XML ontology.")


def ontology_terms(root, graph):
    model = Graph()
    for name in graph.get("contextFiles", {}).get("ontologies", []):
        path = local_path(root, resource_name(name, ONTOLOGY_SUFFIXES))
        model += parse_ontology(path, path.read_bytes())
    return declared_terms(model)


def declared_terms(model):
    def collect(types, subjects=()):
        ids = {
            item for t in types for item in model.subjects(RDF.type, t) if isinstance(item, URIRef)
        }
        ids.update(item for item in subjects if isinstance(item, URIRef))
        entries = []
        for item in sorted(ids):
            labels = sorted(
                model.objects(item, RDFS.label),
                key=lambda label: (
                    0
                    if (getattr(label, "language", "") or "").lower().split("-")[0] == "en"
                    else 1
                    if not getattr(label, "language", None)
                    else 2,
                    str(label),
                ),
            )
            entry = dict(
                iri=str(item),
                label=str(labels[0]) if labels else "",
                kind="literal" if (item, RDF.type, OWL.DatatypeProperty) in model else "iri",
            )
            for name, predicate in (("domain", RDFS.domain), ("range", RDFS.range)):
                declarations = set(model.objects(item, predicate))
                if len(declarations) == 1:
                    value = declarations.pop()
                    if isinstance(value, URIRef):
                        entry[name] = str(value)
            entries.append(entry)
        return entries

    titles = []
    for ontology in sorted(model.subjects(RDF.type, OWL.Ontology), key=str):
        for predicate in (DCTERMS.title, DC.title, RDFS.label):
            names = sorted(
                model.objects(ontology, predicate),
                key=lambda n: (
                    (getattr(n, "language", "") or "").lower().split("-")[0] != "en",
                    str(n),
                ),
            )
            if names:
                titles.append(str(names[0]))
                break
    properties = set(model.subjects(RDFS.domain)) | set(model.subjects(RDFS.range))
    return {
        "classes": collect((OWL.Class, RDFS.Class)),
        "properties": collect(
            (RDF.Property, OWL.ObjectProperty, OWL.DatatypeProperty, OWL.AnnotationProperty),
            properties,
        ),
        "titles": titles,
    }


def query_endpoint(graph, query, *, row_limit=50, allow_graph=False, max_bytes=PREVIEW_MAX_BYTES):
    try:
        form = parseQuery(query)[1].name
        turtle = allow_graph and form in {"ConstructQuery", "DescribeQuery"}
        if not turtle and form not in {"SelectQuery", "AskQuery"}:
            raise ValueError()
    except Exception:
        if allow_graph:
            raise FormError("Enter a read-only SELECT, ASK, CONSTRUCT or DESCRIBE query.") from None
        raise FormError("Enter a read-only SPARQL SELECT or ASK query.") from None
    result = read_result(graph["sparql"], query, turtle=turtle, max_bytes=max_bytes)
    if row_limit is not None and "rows" in result:
        result["rows"] = result["rows"][:row_limit]
    return result


def explore(graph, fields):
    mode = fields["action"]
    if mode == "preview":
        prefixes = fields.get("prefixes", {})
        cls = iri(fields["classIri"], prefixes)
        path = path_values(fields["path"], prefixes)[3]
        query = f"SELECT ?resource ?value WHERE {{ ?resource a <{cls}> . ?resource {path} ?value }} LIMIT 10"
    else:
        query = fields["query"]
    return {"query": query, **query_endpoint(graph, query)}
