"""Read SPARQL JSON with the same transport for testing, discovery and previews."""

import json
import socket
import ssl
from functools import lru_cache
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

import certifi
from resolver.errors import ConfigResolverError
from resolver.schema_validation import absolute_url

from .model_form import FormError


class EndpointHTTPError(FormError):
    def __init__(self, method, status):
        self.status = status
        super().__init__(f"The endpoint returned HTTP {status} for a {method} query.")


@lru_cache(maxsize=1)
def certificate_context():
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def endpoint_url(sparql):
    endpoint = sparql["endpoint"].strip()
    try:
        absolute_url()(endpoint, "endpoint")
    except (ConfigResolverError, ValueError):
        raise FormError("Enter the full HTTP or HTTPS address of the query service.") from None
    return endpoint


def read_result(sparql, query, *, timeout=12):
    endpoint = endpoint_url(sparql)
    method = sparql["method"]
    body = urlencode({"query": query}).encode()
    if method == "GET":
        parts = urlsplit(endpoint)
        endpoint = urlunsplit(parts._replace(query="&".join(filter(None, (parts.query, body.decode())))))
        body = None
    elif method != "POST":
        raise FormError("Choose GET or POST for this connection.")
    request = Request(endpoint, data=body, headers={"Accept": "application/sparql-results+json"})
    try:
        with urlopen(request, timeout=timeout, context=certificate_context()) as response:
            data = response.read(1_048_577)
        if len(data) > 1_048_576:
            raise FormError("The endpoint returned more data than this preview can display.")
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
            raise FormError("This computer could not verify the endpoint’s HTTPS certificate.") from None
        if isinstance(reason, TimeoutError):
            raise FormError("The endpoint took too long to reply. Try again or save the address for later.") from None
        if isinstance(reason, socket.gaierror):
            raise FormError("The endpoint’s hostname could not be found. Check the address and network connection.") from None
        raise FormError("Could not connect to the endpoint. Check the address and network connection.") from None
    except (AttributeError, KeyError, ValueError, TypeError):
        raise FormError("This address did not return SPARQL results. Use the query service address, rather than its website.") from None
