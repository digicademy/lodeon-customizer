"""A local RDF endpoint and its editable graph for the desktop browser regression."""

from collections.abc import Iterator
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from rdflib import Graph, Namespace, RDF

from test_explorer_workspace import QueryService

DATA = Namespace("https://example.test/archive/")
ONTOLOGY = """@prefix ex: <https://example.test/archive/> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
ex:Record a owl:Class ; rdfs:label "Record"@en .
ex:Place a owl:Class ; rdfs:label "Place"@en .
ex:location a owl:ObjectProperty ; rdfs:label "Recorded at"@en .
ex:preferredName rdfs:subPropertyOf rdfs:label .
"""


class FixtureEndpoint(ThreadingHTTPServer):
    rdf: Graph
    calls: list[str]


@contextmanager
def graph_fixture(package: Path) -> Iterator[None]:
    """Provide an ontology and 105 matching records. The browser authors the actual path."""
    data = Graph().parse(data=ONTOLOGY, format="turtle")
    data.parse(
        data="""@prefix ex: <https://example.test/archive/> .
        ex:p7 a ex:Place ; ex:preferredName "Glass Harbour" .
        ex:p8 a ex:Place ; ex:preferredName "Glass Harbour Annex" .
        """,
        format="turtle",
    )
    for number in range(1, 106):
        record = DATA[f"record-{number}"]
        data.add((record, RDF.type, DATA.Record))
        data.add((record, DATA.location, DATA.p7))

    with FixtureEndpoint(("127.0.0.1", 0), QueryService) as endpoint:
        endpoint.rdf = data
        endpoint.calls = []
        package.mkdir(parents=True, exist_ok=True)
        (package / "archive.ttl").write_text(ONTOLOGY, encoding="utf-8")
        (package / "config.yml").write_text(
            f"""knowledgeGraph:
  defaultProfile: archive
  profiles:
    archive:
      label: Archive
      sparql: {{endpoint: http://127.0.0.1:{endpoint.server_port}/query, method: POST}}
      contextFiles: {{ontologies: [archive.ttl]}}
""",
            encoding="utf-8",
        )
        server = Thread(target=endpoint.serve_forever)
        server.start()
        try:
            yield
        finally:
            endpoint.shutdown()
            server.join()
