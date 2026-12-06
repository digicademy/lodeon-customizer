"""Loopback listener for local settings and the origin-bound model capability."""

import json
import os
import socket
from io import BytesIO
from threading import RLock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic

import yaml
from lodeon_model_runtime.wire import validate_payload
from .files_page import handle as files_page
from .stories_page import stories_page
from .story_settings_page import STORY_ACTIONS, handle_story_settings
from .story_git_access import GitCredentials
from .document_connections import DocumentCredentials
from . import graph_execution
from .desktop import local_action, model_get, page
from .query_builder_page import handle as handle_query_builder
from .prompt_page import handle as handle_prompts
from .questions_page import handle as handle_questions
from .scenarios_page import handle as handle_scenarios
from .search_page import handle as handle_search
from .explorer_page import handle as handle_explorer
from .sparnatural_preview import handle as handle_sparnatural
from .connection_page import graph_get, graph_post
from .external_tools_page import handle as handle_external_tools
from .ontology_page import handle as handle_ontologies
from .graph_resource_page import handle as handle_graph_resources
from .import_page import handle_import
from .import_source import ZIP_READ_LIMIT
from .profile_page import handle as handle_profile_designer
from .execution import execute_model
from .grants import Grants
from .graph_offers import deployment, graph_offers


ROUTES = {
    "connect": "POST",
    "update": "POST",
    "stories/snapshot": "POST",
    "stories/pull": "GET, POST",
    "graph-authoring/next": "POST",
    "graph-authoring/result": "POST",
    "catalog": "GET",
    "targets": "GET",
    "changes": "POST",
    "graphs": "GET",
    "graph": "POST",
    "broker": "POST",
    "invoke": "POST",
    "cancel": "POST",
    "disconnect": "POST",
}
BODY = {"connect", "changes", "graph", "update", "stories/snapshot", "stories/pull", "graph-authoring/next", "graph-authoring/result", "broker", "invoke", "cancel"}
JSON_BODY_LIMIT = 2_097_152
SNAPSHOT_BODY_LIMIT = ZIP_READ_LIMIT + JSON_BODY_LIMIT
STATUS = {
    "denied": 403,
    "invalid_request": 400,
    "conflict": 409,
    "graph_resource_unavailable": 409,
    "routing_prompt_unavailable": 409,
    "closed": 410,
    "busy": 429,
    "unsupported_version": 404,
}
IDS = {"operationId", "connectionId", "callId"}
TASKS = {"plan", "query", "retry", "propose", "answer", "probe", "suggest", "route"}


def _closed(value, required, optional=()):
    if not isinstance(value, dict) or not required <= value.keys() <= required.union(optional):
        raise ValueError("invalid_request")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _messages(messages, tools):
    if not isinstance(messages, list) or not messages or not isinstance(tools, list):
        raise ValueError("invalid_request")
    for msg in messages:
        _closed(msg, {"role", "content"}, {"name", "tool_calls", "tool_call_id"})
        if msg["role"] not in ("system", "assistant", "user", "tool"):
            raise ValueError("invalid_request")
        if not isinstance(msg["content"], str):
            # A hosted page cannot ask the local adapter to resolve files or URLs.
            if not isinstance(msg["content"], list):
                raise ValueError("invalid_request")
            for block in msg["content"]:
                _closed(block, {"type", "text"})
                if block["type"] != "text" or not isinstance(block["text"], str):
                    raise ValueError("invalid_request")
        for key in ("name", "tool_call_id"):
            if key in msg and not _text(msg[key]):
                raise ValueError("invalid_request")
        if "tool_calls" in msg and not isinstance(msg["tool_calls"], list):
            raise ValueError("invalid_request")
        for call in msg.get("tool_calls", []):
            _closed(call, {"type", "id", "function"})
            _closed(call["function"], {"name", "arguments"})
            if (
                call["type"] != "function"
                or not _text(call["id"])
                or not _text(call["function"]["name"])
                or not isinstance(call["function"]["arguments"], str)
            ):
                raise ValueError("invalid_request")
    for tool in tools:
        _closed(tool, {"type", "function"})
        _closed(tool["function"], {"name", "parameters"}, {"description", "strict"})
        if (
            tool["type"] != "function"
            or not _text(tool["function"]["name"])
            or not isinstance(tool["function"]["parameters"], dict)
            or not isinstance(tool["function"].get("description", ""), str)
            or not isinstance(tool["function"].get("strict", False), bool)
        ):
            raise ValueError("invalid_request")


class ModelService(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    allow_reuse_port = False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, address, models, *, data=None, identity=None):
        self.data = data
        self.folder_preference = None
        self.folder_warning = ""
        self.identity = identity
        self.settings_lock = RLock()
        self.story_settings_lock = RLock()
        self.authoring_choices = {}
        self.set_models(models)
        super().__init__(address, ModelHandler)
        self.hosts = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}

    def service_actions(self):
        super().service_actions()
        self.grants.prune_story_reviews(blocking=False)

    def set_models(self, models, *, new_package=False, graphs_changed=False):
        if not hasattr(self, "graph_revisions") or new_package:
            self.graph_revisions = {}
            self.git_credentials = GitCredentials()
            self.document_credentials = DocumentCredentials()
        profiles = set(models.profile_ids) | set(models.brokers)
        if hasattr(self, "grants") and not new_package and self.models.instance == models.instance:
            self.grants.catalog_changed(models=True, graphs=graphs_changed, profiles=profiles)
        else:
            if hasattr(self, "grants"):
                self.grants.close()
            self.grants = Grants(models.origin, profiles)
        self.authoring_requests = {}
        self.models = models


class ModelHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, format, *args):
        pass

    def _reply(self, status, value=None, *, origin=None, extra=()):
        binary = isinstance(value, bytes)
        body = value if binary else (b"" if value is None else json.dumps(value, allow_nan=False).encode())
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Origin")
        self.send_header("Content-Type", "application/zip" if binary else "application/json")
        self.send_header("Content-Length", str(len(body)))
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)
        if (status >= 400 and self.close_connection and self.command == "POST"
                and self.headers.get("Content-Length", "0") != "0"):
            self._finish_rejected_upload()

    def _finish_rejected_upload(self):
        # Closing with incoming data still on the socket can reset the connection
        # and discard the HTTP error on Windows. Send EOF before draining it.
        try:
            self.connection.shutdown(socket.SHUT_WR)
            deadline = monotonic() + 1
            remaining = JSON_BODY_LIMIT
            while remaining and (wait := deadline - monotonic()) > 0:
                self.connection.settimeout(wait)
                chunk = self.connection.recv(min(64 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass  # The peer disconnected or the drain timed out after our reply.

    def _body(self, route):
        sizes = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(sizes) > 1:
            raise ValueError("invalid_request")
        length = sizes[0] if sizes else "0"
        if not length.isascii() or not length.isdecimal() or len(length) > 8:
            raise ValueError("invalid_request")
        size = int(length)
        if route not in BODY or self.command != "POST":
            if size:
                raise ValueError("invalid_request")
            return None
        if not 0 < size <= JSON_BODY_LIMIT or self.headers.get_content_type() != "application/json":
            raise ValueError("invalid_request")
        return json.loads(self.rfile.read(size).decode("utf-8"))

    def _handle(self):
        origin = None
        try:
            if (
                len(self.headers.get_all("Host", [])) != 1
                or self.headers["Host"] not in self.server.hosts
            ):
                raise ValueError("denied")
            desktop_request = self.command == "POST" or self.command == "GET" and "Origin" not in self.headers
            if ((self.command == "POST" and self.path in STORY_ACTIONS)
                    or (self.command == "GET" and self.path == "/stories/settings" and "Origin" not in self.headers)):
                return handle_story_settings(self)
            if self.path.startswith("/graphs/query-builder/") and desktop_request:
                return handle_query_builder(self)
            if self.path.startswith("/graphs/prompts/") and desktop_request:
                return handle_prompts(self)
            if self.path.startswith("/graphs/questions/") and desktop_request:
                return handle_questions(self)
            if self.path.startswith("/graphs/scenarios/") and desktop_request:
                return handle_scenarios(self)
            if self.path.startswith("/graphs/search/") and desktop_request:
                return handle_search(self)
            if self.path.startswith("/graphs/explorer/") and desktop_request:
                return handle_explorer(self)
            if self.path.startswith(("/graphs/tools/", "/instance-graphs/tools/")) and desktop_request:
                return handle_external_tools(self)
            if desktop_request and (self.path.startswith("/graphs/sparnatural/")
                                    or self.command == "GET" and self.path == "/assets/query-builder/icons.css"):
                return handle_sparnatural(self)
            if self.path.startswith("/graphs/resources/") and (
                self.command == "POST" or self.command == "GET" and "Origin" not in self.headers
            ):
                return handle_graph_resources(self)
            if self.path in ("/import/graphs", "/import/models", "/import/brokers") and (
                self.command == "POST" or self.command == "GET" and "Origin" not in self.headers
            ):
                return handle_import(self)
            if self.path.startswith("/graphs/ontologies/") and (
                self.command == "POST" or self.command == "GET" and "Origin" not in self.headers
            ):
                return handle_ontologies(self)
            if self.path.startswith(("/graphs/design/", "/graphs/details/")) and (
                self.command == "POST" or self.command == "GET" and "Origin" not in self.headers
            ):
                return handle_profile_designer(self)
            if self.path.partition("?")[0] == "/files" and (
                self.command == "POST" or self.command == "GET" and "Origin" not in self.headers
            ):
                return files_page(self)
            if self.command == "GET" and "Origin" not in self.headers:
                with self.server.settings_lock:
                    route, _, result = self.path.partition("?")
                    updates = {
                        ("/models", "saved"): "Model saved.",
                        ("/models", "saved=key"): "API key saved locally.",
                        ("/models", "saved=settings"): "Instance model settings saved.",
                        ("/models", "reset"): "Instance settings restored.",
                        ("/brokers", "saved"): "Broker saved.",
                    }
                    if route in ("/models", "/brokers", "/graphs") and (result in ("", "removed", "imported") or (route, result) in updates):
                        area = route[1:]
                        note = updates.get((route, result), "")
                        if result == "imported":
                            note = "Imported into the open package."
                        elif result == "removed":
                            note = ("Graph removed from the package." if area == "graphs" else
                                    f"Personal {area[:-1]} removed.")
                        return page(self, note, area=area)
                    if self.path == "/connection-status":
                        return self._reply(200, {"connected": self.server.grants.connected(), "instance": self.server.models.instance})
                    if self.path == "/stories/status":
                        return self._reply(200, {**self.server.grants.visible_stories(), "instance": self.server.models.instance})
                    if self.path.startswith(("/graphs/edit/", "/instance-graphs/edit/")):
                        return page(self, status=409) if self.server.folder_warning else graph_get(self)
                    if self.path == "/":
                        return page(self)
                    if self.path in ("/stories", "/stories/git-sync"):
                        return stories_page(self)
                    if self.path.startswith(("/models/", "/brokers/", "/instance-models/")):
                        try:
                            return model_get(self)
                        except (AttributeError, OSError, TypeError, ValueError, yaml.YAMLError):
                            return page(self, "Check the model and broker definitions in the package’s config.yml.", 400)
            if self.command == "POST" and self.path in {"/graphs/add", "/graphs/save", "/graphs/test", "/graphs/remove"}:
                if self.headers.get_all("Origin") != ["http://" + self.headers["Host"]]:
                    raise ValueError("denied")
                return page(self, status=409) if self.server.folder_warning else graph_post(self)
            if self.command == "POST" and self.path in ("/instance", "/package", "/model", "/model-key", "/folder", "/quit", "/broker", "/instance-model", "/models/remove", "/brokers/remove"):
                return local_action(self)
            with self.server.settings_lock:
                grants, models = self.server.grants, self.server.models
            origin_header = self.headers.get("Origin")
            if len(
                self.headers.get_all("Origin", [])
            ) != 1 or not grants.permits_origin(origin_header):
                raise ValueError("denied")
            origin = origin_header
            route = self.path.removeprefix("/v1/")
            if not self.path.startswith("/v1/") or route not in ROUTES:
                raise ValueError("unsupported_version")
            if self.command == "OPTIONS":
                allowed_headers = (
                    {"authorization", "content-type"} if route in BODY else {"authorization"}
                )
                if route in {"stories/snapshot", "stories/pull"}:
                    allowed_headers.add("x-lodeon-request-id")
                requested = {
                    v.strip().lower()
                    for v in self.headers.get("Access-Control-Request-Headers", "").split(",")
                    if v.strip()
                }
                if (
                    self.headers.get("Access-Control-Request-Method") not in ROUTES[route].split(", ")
                    or requested - allowed_headers
                ):
                    raise ValueError("denied")
                self._body(route)
                return self._reply(
                    204,
                    origin=origin,
                    extra=[
                        ("Access-Control-Allow-Methods", ROUTES[route]),
                        ("Access-Control-Allow-Headers", ", ".join(sorted(allowed_headers))),
                    ],
                )
            if self.command not in ROUTES[route].split(", "):
                raise ValueError("invalid_request")
            if route == "connect":
                body = self._body(route)
                _closed(body, {"instance", "models", "knowledgeGraphs"})
                if not isinstance(body["models"], bool) or not isinstance(body["knowledgeGraphs"], bool):
                    raise ValueError("invalid_request")
                if deployment(body["instance"]) != deployment(models.instance):
                    raise ValueError("denied")
                return self._reply(200, grants.connect(origin, models=body["models"], graphs=body["knowledgeGraphs"]), origin=origin)
            auth = self.headers.get("Authorization", "")
            if len(self.headers.get_all("Authorization", [])) != 1 or not auth.startswith("Bearer "):
                raise ValueError("denied")
            token = auth[7:]
            grant = grants.get(origin, token)
            if route == "stories/snapshot":
                return self._story_snapshot(grants, origin, token)
            if route == "stories/pull":
                ids = self.headers.get_all("X-LODEON-Request-ID", [])
                if len(ids) != 1:
                    raise ValueError("invalid_request")
                body = self._body(route)
                archive = grants.story_pull_reply(origin, token, ids[0], body=body, download=self.command == "GET")
                return self._reply(204 if archive is None else 200, archive, origin=origin)
            if route in {"graphs", "graph"} and not grant.graphs_allowed:
                raise ValueError("denied")
            if route not in {"disconnect", "changes", "graphs", "graph", "update"} and not grant.models_allowed:
                raise ValueError("denied")
            body = self._body(route)
            if route == "changes":
                _closed(body, {"revision"})
                result = grants.next_change(origin, token, body["revision"])
            elif route == "graph":
                result = graph_execution.run(self.server, grants, origin, token, body)
            elif route in {"graphs", "targets", "catalog", "broker", "update"}:
                with self.server.settings_lock:
                    current = self.server.models
                    grant = grants.get(origin, token)
                    if route == "graphs":
                        try:
                            result = graph_offers(self.server.data, current, grant.instance_graphs or {},
                                                  cache=self.server.graph_revisions)
                        except (OSError, ValueError, AttributeError, yaml.YAMLError):
                            raise ValueError("conflict") from None
                    elif route == "targets":
                        result = current.targets(grant.profiles)
                    elif route == "catalog":
                        result = current.catalog(grant.profiles.intersection(current.profile_ids))
                    elif route == "broker":
                        _closed(body, {"revision", "target"})
                        if body["revision"] != current.revision:
                            raise ValueError("conflict")
                        result = current.selected_broker(body["target"], grant.profiles)
                    else:
                        result = grants.update(origin, token, body, current.instance_settings)
            elif route == "graph-authoring/next":
                _closed(body, set())
                result = grants.next_authoring(origin, token)
            elif route == "graph-authoring/result":
                grants.finish_authoring(origin, token, body)
                result = None
            elif route == "disconnect":
                grants.revoke(grant.connection)
                return self._reply(204, origin=origin)
            else:
                result = self._call(route, body, origin, token, grant, grants, models)
            return self._reply(204 if result is None else 200, result, origin=origin)
        except (BrokenPipeError, ConnectionResetError):
            return
        except (ValueError, TypeError, RecursionError) as error:
            code = str(error) if str(error) in STATUS else "invalid_request"
            try:
                self._reply(STATUS[code], {"error": {"code": code}}, origin=origin)
            except (BrokenPipeError, ConnectionResetError):
                return

    def _story_snapshot(self, grants, origin, token):
        ids = self.headers.get_all("X-LODEON-Request-ID", [])
        if len(ids) != 1:
            raise ValueError("invalid_request")
        request_id = ids[0]
        grants.story_reply(origin, token, request_id, claim=True)
        try:
            if len(self.headers.get_all("Content-Type", [])) != 1:
                raise ValueError("invalid_request")
            if self.headers.get_content_type() == "application/json":
                body = self._body("stories/snapshot")
                _closed(body, {"error"})
                if body["error"] not in ("asset_missing", "unavailable"):
                    raise ValueError("invalid_request")
                grants.story_reply(origin, token, request_id, error=body["error"])
                return self._reply(204, origin=origin)
            lengths = self.headers.get_all("Content-Length", [])
            if ("Transfer-Encoding" in self.headers or self.headers.get_content_type() != "application/zip"
                    or len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal()):
                raise ValueError("invalid_request")
            remaining = int(lengths[0])
            if remaining <= 0:
                raise ValueError("invalid_request")
            if remaining > SNAPSHOT_BODY_LIMIT:
                grants.story_reply(origin, token, request_id, error="too_large")
                self.close_connection = True
                return self._reply(413, {"error": {"code": "closed"}}, origin=origin)
            # Allocate only for bytes received. A media archive does not use the JSON form limit.
            with BytesIO() as data:
                while remaining:
                    chunk = self.rfile.read1(min(remaining, 64 * 1024))
                    if not chunk:
                        raise ValueError("invalid_request")
                    data.write(chunk)
                    remaining -= len(chunk)
                grants.story_reply(origin, token, request_id, archive=data.getvalue())
        except (ValueError, KeyError, TypeError, RecursionError, OSError):
            grants.story_reply(origin, token, request_id, error="unavailable")
            raise ValueError("invalid_request") from None
        return self._reply(204, origin=origin)

    def _call(self, route, body, origin, token, grant, grants, models):
        fields = (
            set()
            if route == "cancel"
            else {"revision", "target", "generation", "bounds", "messages", "tools", "task"}
        )
        _closed(body, IDS | fields)
        if not all(_text(body[k]) and len(body[k]) <= 256 for k in IDS):
            raise ValueError("invalid_request")
        if route == "cancel":
            grants.claim(origin, token, body)
            return None
        validate_payload("target", body["target"])
        profile = body["target"]["profileId"]
        if (
            profile not in models.profile_ids
            or profile not in grant.profiles
            or body["target"] != models.target(profile)
        ):
            raise ValueError("denied")
        if models.revision != body["revision"]:
            raise ValueError("conflict")
        validate_payload("bounds", body["bounds"])
        validate_payload("generation", body["generation"])
        _messages(body["messages"], body["tools"])
        if body["task"] not in TASKS:
            raise ValueError("invalid_request")
        grants.claim(origin, token, body, body["bounds"]["maxOutputTokens"])
        result = execute_model(
            models,
            profile,
            operation_id=body["operationId"],
            connection_id=grant.connection,
            call_id=body["callId"],
            **{k: body[k] for k in ("messages", "tools", "bounds", "generation")},
        )
        with grants.lock:
            grants.get(origin, token)
            if (body["operationId"], body["callId"]) in grant.cancelled:
                raise ValueError("closed")
        return result

    do_GET = do_POST = do_OPTIONS = _handle
