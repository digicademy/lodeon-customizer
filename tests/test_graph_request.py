"""Surface usable graph connection errors and validate endpoint responses before preview."""

import io
import socket
import ssl
from email.message import Message
from unittest import TestCase
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from lodeon_customizer.errors import FormError
from lodeon_customizer.graph_request import EndpointHTTPError, read_result


class GraphRequestTest(TestCase):
    connection = {"endpoint": "https://graph.example/query", "method": "POST"}

    def test_graph_connection_explains_transport_failures(self):
        for reason, message in (
            (ssl.SSLCertVerificationError(), "HTTPS certificate"),
            (TimeoutError(), "too long"),
            (socket.gaierror(), "hostname"),
            (ConnectionError(), "Could not connect"),
        ):
            with (
                self.subTest(reason=reason),
                patch("lodeon_customizer.graph_request.urlopen", side_effect=URLError(reason)),
                self.assertRaisesRegex(FormError, message),
            ):
                read_result(self.connection, "ASK {}")
        error = HTTPError(self.connection["endpoint"], 503, "unavailable", {}, None)
        with patch("lodeon_customizer.graph_request.urlopen", side_effect=error):
            with self.assertRaises(EndpointHTTPError) as failed:
                read_result(self.connection, "ASK {}")
            self.assertEqual(failed.exception.status, 503)

    def test_preview_checks_the_representation_returned_by_the_endpoint(self):
        for body, media, turtle, expected in (
            (b"<html>not RDF</html>", "text/html", True, "Turtle format"),
            (b"\xff", "text/turtle", True, "UTF-8"),
            (b"{}", "application/json", False, "SPARQL results"),
            (
                b'{"head":{"vars":"x"},"results":{"bindings":[]}}',
                "application/json",
                False,
                "SPARQL results",
            ),
        ):
            with self.subTest(media=media, body=body):
                stream = io.BytesIO(body)
                stream.headers = Message()
                stream.headers["Content-Type"] = media
                with patch("lodeon_customizer.graph_request.urlopen", return_value=stream):
                    with self.assertRaisesRegex(FormError, expected):
                        read_result(
                            self.connection,
                            "CONSTRUCT {} WHERE {}" if turtle else "SELECT * {}",
                            turtle=turtle,
                        )
