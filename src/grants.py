"""Bounded in-memory Editor connections for one locally configured instance."""

import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from uuid import uuid4

from .instance_form import model_roster
from .model_form import FormError


AUTHORING_POLL_SECONDS = 15
CATALOG_POLL_SECONDS = 15
# A connected tab keeps one long poll open, including during inference.
AUTHORING_LEASE_SECONDS = AUTHORING_POLL_SECONDS * 3
AUTHORING_ERRORS = {
    "denied": "The instance no longer permits this model for graph authoring.",
    "connection_failed": "The connected Editor could not reach the instance.",
    "timeout": "The instance model timed out.",
    "model_failed": "The instance model returned no usable draft.",
}


def graph_roster(items):
    """Accept public graph metadata from the connected tab only."""
    if not isinstance(items, list):
        raise ValueError("invalid_request")
    graphs = {}
    for item in items:
        if (not isinstance(item, dict) or not {"id", "label"} <= item.keys()
                <= {"id", "label", "description", "active", "externalToolCount"}):
            raise ValueError("invalid_request")
        key = item["id"]
        if (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key) or key in graphs
                or not isinstance(item["label"], str) or not item["label"].strip()
                or not isinstance(item.get("description", ""), str)
                or not isinstance(item.get("active", False), bool)):
            raise ValueError("invalid_request")
        if "externalToolCount" in item and (type(item["externalToolCount"]) is not int or item["externalToolCount"] < 0):
            raise ValueError("invalid_request")
        graphs[key] = item
    return graphs


def story_roster(items):
    if items is None:
        return None
    if not isinstance(items, list):
        raise ValueError("invalid_request")
    seen = set()
    for item in items:
        if (not isinstance(item, dict) or item.keys() != {"id", "title"}
                or not isinstance(item["id"], str) or not item["id"] or item["id"] in seen
                or not isinstance(item["title"], str)):
            raise ValueError("invalid_request")
        seen.add(item["id"])
    return items


@dataclass
class AuthoringCall:
    request_id: str
    model_id: str
    messages: list
    cancelled: threading.Event
    id: str = field(default_factory=lambda: uuid4().hex)
    delivered: bool = False
    content: str | None = None
    error: str | None = None


@dataclass
class Grant:
    origin: str
    models_allowed: bool
    graphs_allowed: bool
    profiles: frozenset
    ends: float
    connection: str = field(default_factory=lambda: uuid4().hex)
    instance_models: dict | None = None
    instance_graphs: dict | None = None
    instance_stories: list | None = None
    stories_reported: bool = False
    authoring_until: float = 0
    authoring_call: AuthoringCall | None = None
    authoring_polling: bool = False
    catalog_polling: bool = False
    used: set = field(default_factory=set)
    cancelled: set = field(default_factory=set)


class Grants:
    def __init__(self, origin, profiles, *, calls=1024, tokens=2**31, lifetime=86400):
        self.lock = threading.Condition()
        self.origin = origin
        self.profiles = frozenset(profiles)
        self.calls = calls
        self.tokens = tokens
        self.lifetime = lifetime
        self.active = {}
        self.model_cursor = uuid4().hex
        self.graph_cursor = uuid4().hex

    def catalog_changed(self, *, models=False, graphs=False, profiles=None):
        """Publish only a cursor. Catalogs remain behind their respective grant."""
        with self.lock:
            if models:
                self.model_cursor = uuid4().hex
            if graphs:
                self.graph_cursor = uuid4().hex
            if profiles is not None:
                self.profiles = frozenset(profiles)
                for grant in self.active.values():
                    if grant.models_allowed:
                        grant.profiles = self.profiles
            self.lock.notify_all()

    def next_change(self, origin, token, revision):
        if not isinstance(revision, str) or len(revision) > 128:
            raise ValueError("invalid_request")
        with self.lock:
            grant = self.get(origin, token)
            if grant.catalog_polling:
                raise ValueError("busy")
            grant.catalog_polling = True
            deadline = min(grant.ends, time.monotonic() + CATALOG_POLL_SECONDS)
            try:
                while True:
                    self.get(origin, token)
                    cursor = (self.model_cursor if grant.models_allowed else "") + (
                        self.graph_cursor if grant.graphs_allowed else "")
                    cursor = cursor or grant.connection
                    remaining = deadline - time.monotonic()
                    if revision != cursor or remaining <= 0:
                        return {"revision": cursor}
                    self.lock.wait(remaining)
            finally:
                grant.catalog_polling = False

    def permits_origin(self, origin):
        return self.origin is not None and self.origin == origin

    def connect(self, origin, *, models, graphs):
        with self.lock:
            if not self.permits_origin(origin):
                raise ValueError("denied")
            now = time.monotonic()
            self.active = {k: v for k, v in self.active.items() if v.ends > now}
            if len(self.active) >= 32 or (models and (self.calls <= 0 or self.tokens <= 0)):
                raise ValueError("busy")
            token = secrets.token_urlsafe(32)
            grant = Grant(origin, models, graphs, self.profiles if models else frozenset(), now + self.lifetime)
            self.active[token] = grant
            return {"grant": token, "connectionId": grant.connection, "expiresInSeconds": self.lifetime}

    def get(self, origin, token):
        with self.lock:
            grant = self.active.get(token)
            if not grant or grant.ends <= time.monotonic() or grant.origin != origin:
                raise ValueError("denied")
            return grant

    def update(self, origin, token, sections, settings):
        with self.lock:
            grant = self.get(origin, token)
            if not isinstance(sections, dict) or not sections or not sections.keys() <= {"models", "knowledgeGraphs", "stories"}:
                raise ValueError("invalid_request")
            if ("models" in sections and not grant.models_allowed
                    or "knowledgeGraphs" in sections and not grant.graphs_allowed):
                raise ValueError("denied")
            models = model_roster(sections["models"]) if "models" in sections else None
            graphs = graph_roster(sections["knowledgeGraphs"]) if "knowledgeGraphs" in sections else None
            stories = story_roster(sections.get("stories"))
            if "stories" in sections:
                grant.stories_reported = True
                grant.instance_stories = stories
            if graphs is not None:
                grant.instance_graphs = graphs
            if models is None:
                return {}
            if grant.authoring_call and grant.authoring_call.model_id not in models:
                grant.authoring_call.error = "denied"
            grant.instance_models = models
            self.lock.notify_all()
            return {"modelSettings": {key: value for key, value in settings.items() if key in models and value}}

    def authoring_models(self, preferred_connection=None):
        """Keep the graph's chosen tab while it receives calls, otherwise show the newest receiver."""
        with self.lock:
            now = time.monotonic()
            receivers = {g.connection: g.instance_models for g in self.active.values()
                         if g.models_allowed and g.graphs_allowed and g.instance_models is not None
                         and min(g.authoring_until, g.ends) > now}
            connection = preferred_connection if preferred_connection in receivers else next(reversed(receivers), None)
            return connection, receivers.get(connection, {})

    def invoke_authoring(self, connection_id, profile_id, messages, request_id, cancelled):
        with self.lock:
            grant = next((g for g in self.active.values() if g.connection == connection_id), None)
            if grant is None or not grant.models_allowed or not grant.graphs_allowed:
                raise FormError("Open the connected Editor to use this instance model.")
            if grant.authoring_call is not None:
                raise FormError("The connected Editor is handling another suggestion. Try again when it finishes.")
            call = AuthoringCall(request_id, profile_id, messages, cancelled)
            grant.authoring_call = call
            self.lock.notify_all()
            try:
                while True:
                    if cancelled.is_set() or grant.authoring_call is not call:
                        raise FormError("The authoring request was cancelled.")
                    remaining = min(grant.ends, grant.authoring_until) - time.monotonic()
                    if remaining <= 0 or not self.origin or profile_id not in (grant.instance_models or {}):
                        raise FormError("The instance model is no longer available. Open the connected Editor or choose another model.")
                    if call.error:
                        raise FormError(AUTHORING_ERRORS[call.error])
                    if call.content is not None:
                        return call.content
                    self.lock.wait(remaining)
            finally:
                if grant.authoring_call is call:
                    grant.authoring_call = None
                self.lock.notify_all()

    def cancel_authoring(self, request_id):
        with self.lock:
            for grant in self.active.values():
                call = grant.authoring_call
                if call and call.request_id == request_id:
                    call.cancelled.set()
                    grant.authoring_call = None
            self.lock.notify_all()

    def next_authoring(self, origin, token):
        with self.lock:
            grant = self.get(origin, token)
            if not grant.models_allowed or not grant.graphs_allowed:
                raise ValueError("denied")
            if grant.authoring_polling:
                raise ValueError("busy")
            now = time.monotonic()
            if grant.authoring_call and grant.authoring_until <= now:
                grant.authoring_call.error = "connection_failed"
                self.lock.notify_all()
            grant.authoring_until = now + AUTHORING_LEASE_SECONDS
            deadline = min(grant.ends, now + AUTHORING_POLL_SECONDS)
            grant.authoring_polling = True
            try:
                while True:
                    self.get(origin, token)
                    call = grant.authoring_call
                    if (call and not call.delivered and not call.error and not call.cancelled.is_set()
                            and call.model_id in (grant.instance_models or {})):
                        call.delivered = True
                        return {"callId": call.id, "modelProfileId": call.model_id, "messages": call.messages}
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return None
                    self.lock.wait(remaining)
            finally:
                grant.authoring_polling = False

    def finish_authoring(self, origin, token, body):
        with self.lock:
            grant = self.get(origin, token)
            if not grant.models_allowed or not grant.graphs_allowed:
                raise ValueError("denied")
            if (not isinstance(body, dict) or set(body) not in ({"callId", "content"}, {"callId", "error"})
                    or not isinstance(body["callId"], str)
                    or ("content" in body and (not isinstance(body["content"], str) or not body["content"].strip()))
                    or ("error" in body and body["error"] not in AUTHORING_ERRORS)):
                raise ValueError("invalid_request")
            call = grant.authoring_call
            if (not call or call.id != body["callId"] or not call.delivered or call.cancelled.is_set()
                    or call.content is not None or call.error or call.model_id not in (grant.instance_models or {})
                    or grant.authoring_until <= time.monotonic()):
                raise ValueError("closed")
            call.content, call.error = body.get("content"), body.get("error")
            self.lock.notify_all()

    def connected(self):
        with self.lock:
            now = time.monotonic()
            return any(grant.ends > now for grant in self.active.values())

    def visible_models(self):
        with self.lock:
            for grant in reversed(self.active.values()):
                if grant.ends > time.monotonic() and grant.instance_models is not None:
                    return grant.instance_models
        return {}

    def visible_graphs(self):
        """An empty roster is a granted connection with no accessible graphs."""
        with self.lock:
            for grant in reversed(self.active.values()):
                if grant.ends > time.monotonic() and grant.instance_graphs is not None:
                    return grant.instance_graphs
        return None

    def visible_stories(self):
        with self.lock:
            connected = False
            now = time.monotonic()
            for grant in reversed(self.active.values()):
                if grant.ends > now:
                    connected = True
                    if grant.stories_reported:
                        status = "unavailable" if grant.instance_stories is None else "ready"
                        return {"connected": True, "status": status, "stories": grant.instance_stories or []}
            return {"connected": connected, "status": "unavailable" if connected else "disconnected", "stories": []}

    def revoke(self, connection):
        with self.lock:
            for token, grant in self.active.items():
                if grant.connection == connection:
                    grant.authoring_until = 0
                    del self.active[token]
                    self.lock.notify_all()
                    return
            raise ValueError("denied")

    def close(self):
        with self.lock:
            self.origin = None
            self.active.clear()
            self.lock.notify_all()

    def claim(self, origin, token, payload, max_tokens=None):
        with self.lock:
            grant = self.get(origin, token)
            if grant.connection != payload["connectionId"]:
                raise ValueError("denied")
            key = (payload["operationId"], payload["callId"])
            if max_tokens is None:
                if key not in grant.used and key not in grant.cancelled:
                    if not self.calls:
                        raise ValueError("busy")
                    self.calls -= 1
                grant.cancelled.add(key)
            else:
                if key in grant.used or key in grant.cancelled:
                    raise ValueError("conflict")
                if not self.calls or max_tokens > self.tokens:
                    raise ValueError("busy")
                self.calls -= 1
                self.tokens -= max_tokens
                grant.used.add(key)
            return grant
