"""Read SPARQL results from a graph's configured endpoint."""

import json
import socket
import ssl
from collections.abc import Mapping
from functools import lru_cache
from http.client import HTTPException
from typing import TypedDict
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

import certifi
from resolver.errors import ConfigResolverError
from resolver.schema_validation import absolute_url

from .errors import FormError

PREVIEW_MAX_BYTES = 1_048_576


class BooleanResult(TypedDict):
    boolean: bool


class TableResult(TypedDict):
    variables: list[object]
    rows: list[object]


class TurtleResult(TypedDict):
    rdf: str
    mediaType: str


class EndpointHTTPError(FormError):
    def __init__(self, method: str, status: int) -> None:
        self.status = status
        super().__init__(f"The endpoint returned HTTP {status} for a {method} query.")


@lru_cache(maxsize=1)
def certificate_context() -> ssl.SSLContext:
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def endpoint_url(sparql: Mapping[str, str]) -> str:
    endpoint = sparql["endpoint"].strip()
    try:
        absolute_url()(endpoint, "endpoint")
    except (ConfigResolverError, ValueError):
        raise FormError("Enter the full HTTP or HTTPS address of the query service.") from None
    return endpoint


def read_result(
    sparql: Mapping[str, str],
    query: str,
    *,
    timeout: float = 12,
    turtle: bool = False,
    max_bytes: int | None = PREVIEW_MAX_BYTES,
) -> BooleanResult | TableResult | TurtleResult:
    endpoint = endpoint_url(sparql)
    method = sparql["method"]
    encoded = urlencode({"query": query})
    body: bytes | None
    if method == "GET":
        parts = urlsplit(endpoint)
        endpoint = urlunsplit(parts._replace(query="&".join(filter(None, (parts.query, encoded)))))
        body = None
    elif method == "POST":
        body = encoded.encode()
    else:
        raise FormError("Choose GET or POST for this connection.")
    request = Request(
        endpoint,
        data=body,
        headers={"Accept": "text/turtle" if turtle else "application/sparql-results+json"},
    )
    try:
        with urlopen(request, timeout=timeout, context=certificate_context()) as response:
            data: bytes = response.read() if max_bytes is None else response.read(max_bytes + 1)
            media_type = response.headers.get_content_type()
        if max_bytes is not None and len(data) > max_bytes:
            raise FormError("The endpoint returned more data than this preview can display.")
        if turtle:
            if media_type not in {"text/turtle", "application/x-turtle"}:
                raise FormError("The endpoint did not return RDF in Turtle format.")
            try:
                rdf = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise FormError(
                    "The endpoint returned Turtle that could not be read as UTF-8."
                ) from None
            return {"rdf": rdf, "mediaType": media_type}
        payload = json.loads(data)
        if isinstance(payload.get("boolean"), bool):
            return {"boolean": payload["boolean"]}
        variables, rows = payload["head"]["vars"], payload["results"]["bindings"]
        if not isinstance(variables, list) or not isinstance(rows, list):
            raise ValueError()
        return {"variables": variables, "rows": rows}
    except FormError:
        raise
    except HTTPError as error:
        raise EndpointHTTPError(method, error.code) from None
    except (URLError, OSError, HTTPException) as error:
        reason = getattr(error, "reason", error)
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise FormError(
                "This computer could not verify the endpoint’s HTTPS certificate."
            ) from None
        if isinstance(reason, TimeoutError):
            raise FormError(
                "The endpoint took too long to reply. Try again or save the address for later."
            ) from None
        if isinstance(reason, socket.gaierror):
            raise FormError(
                "The endpoint’s hostname could not be found. Check the address and network connection."
            ) from None
        raise FormError(
            "Could not connect to the endpoint. Check the address and network connection."
        ) from None
    except (AttributeError, KeyError, ValueError, TypeError):
        raise FormError(
            "This address did not return SPARQL results. Use the query service address, rather than its website."
        ) from None
