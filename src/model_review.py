"""Compare query drafts on RDF supplied by the author for this local check."""

from collections import Counter
from collections.abc import Mapping
import re

from pyparsing import ParseResults
from rdflib import Graph
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parser import parseQuery

from .errors import FormError


def syntax_nodes(node):
    yield getattr(node, "name", None)
    if isinstance(node, ParseResults):
        node = list(node)
    elif isinstance(node, Mapping):
        node = node.values()
    elif not isinstance(node, (list, tuple)):
        return
    for child in node:
        yield from syntax_nodes(child)


def local_rows(graph, text):
    fenced = re.search(r"```(?:sparql)?\s*\n(.*?)\n```", text, re.IGNORECASE | re.DOTALL)
    query = fenced[1] if fenced else text.strip()
    parsed = parseQuery(query)
    if parsed[1].name != "SelectQuery" or any(
        name in {"DatasetClause", "ServiceGraphPattern"} for name in syntax_nodes(parsed)
    ):
        raise ValueError(
            "Use SELECT over the supplied test records. SERVICE and FROM require external data."
        )
    result = graph.query(prepareQuery(query))
    columns = tuple(map(str, result.vars))
    return columns, Counter(
        tuple(value.n3() if value is not None else "" for value in row) for row in result
    )


def evaluate_drafts(records, reference, drafts):
    try:
        graph = Graph().parse(data=records, format="turtle")
        columns, expected = local_rows(graph, reference)
    except Exception as error:
        raise FormError(
            "Check the test records and reference SELECT. Use Turtle and query only the supplied records."
        ) from error
    report = {}
    for key, text in drafts.items():
        try:
            names, rows = local_rows(graph, text)
            if set(names) != set(columns):
                report[key] = {
                    "problem": "The projected variables differ from the reference: "
                    + ", ".join(columns)
                }
                continue
            positions = [names.index(name) for name in columns]
            ordered = Counter(
                {tuple(row[i] for i in positions): count for row, count in rows.items()}
            )

            def describe(difference):
                return [
                    dict(values=dict(zip(columns, values)), count=count)
                    for values, count in difference.items()
                ]

            report[key] = dict(
                expected=expected.total(),
                matched=(ordered & expected).total(),
                missing=describe(expected - ordered),
                extra=describe(ordered - expected),
            )
        except Exception:
            report[key] = {
                "problem": "This draft could not run as a local SELECT over the supplied records."
            }
    return report
