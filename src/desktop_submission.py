"""Read JSON form submissions from the local desktop origin."""

import json


def submission(handler):
    if handler.headers.get_all("Origin") != ["http://" + handler.headers["Host"]]:
        raise ValueError("denied")
    lengths = handler.headers.get_all("Content-Length", [])
    if (
        "Transfer-Encoding" in handler.headers
        or handler.headers.get_content_type() != "application/json"
        or len(lengths) != 1
        or not lengths[0].isascii()
        or not lengths[0].isdecimal()
        or not 0 < int(lengths[0]) <= 2_097_152
    ):
        raise ValueError("invalid_request")
    fields = json.loads(handler.rfile.read(int(lengths[0])))
    if not isinstance(fields, dict):
        raise ValueError("invalid_request")
    return fields
