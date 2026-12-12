"""Bounded in-memory Editor connections for one locally configured instance."""

from __future__ import annotations

import re
import secrets
import threading
import time
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, NotRequired, TypedDict, cast
from uuid import uuid4

from lodeon_model_runtime.profiles import PROVIDER_CAPABILITIES
from resolver.configuration_schema import validate_instance_model_settings
from resolver.errors import ConfigResolverError

if TYPE_CHECKING:
    from .story_batch import Batch
    from .story_sync import PullReview, PushReview
from .errors import FormError
from .story_pull_exchange import PULL_ERRORS, StoryPull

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


class ModelOffer(TypedDict):
    id: str
    label: str
    provider: str
    sampling: dict[str, float]


class GraphOffer(TypedDict):
    id: str
    label: str
    description: NotRequired[str]
    active: NotRequired[bool]
    externalToolCount: NotRequired[int]
    externalTools: NotRequired[list[dict[str, str]]]


class ModelCallIdentity(TypedDict):
    connectionId: str
    operationId: str
    callId: str


class Connection(TypedDict):
    grant: str
    connectionId: str
    expiresInSeconds: float


class StoryList(TypedDict):
    connected: bool
    status: str
    stories: list[dict[str, str]]


def model_roster(items: object) -> dict[str, ModelOffer]:
    if not isinstance(items, list):
        raise ValueError("invalid_request")
    models: dict[str, ModelOffer] = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != {"id", "label", "provider", "sampling"}:
            raise ValueError("invalid_request")
        key = item["id"]
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key)
            or key in models
            or not isinstance(item["label"], str)
            or not item["label"].strip()
            or not isinstance(item["provider"], str)
            or item["provider"] not in PROVIDER_CAPABILITIES
        ):
            raise ValueError("invalid_request")
        try:
            validate_instance_model_settings({key: item["sampling"]})
        except ConfigResolverError:
            raise ValueError("invalid_request") from None
        models[key] = cast(ModelOffer, item)
    return models


def graph_roster(items: object) -> dict[str, GraphOffer]:
    """Accept public graph metadata from the connected tab only."""
    if not isinstance(items, list):
        raise ValueError("invalid_request")
    graphs: dict[str, GraphOffer] = {}
    for item in items:
        if not isinstance(item, dict) or not {"id", "label"} <= item.keys() <= {
            "id",
            "label",
            "description",
            "active",
            "externalToolCount",
            "externalTools",
        }:
            raise ValueError("invalid_request")
        key = item["id"]
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", key)
            or key in graphs
            or not isinstance(item["label"], str)
            or not item["label"].strip()
            or not isinstance(item.get("description", ""), str)
            or not isinstance(item.get("active", False), bool)
        ):
            raise ValueError("invalid_request")
        if "externalToolCount" in item and (
            type(item["externalToolCount"]) is not int or item["externalToolCount"] < 0
        ):
            raise ValueError("invalid_request")
        assignments = item.get("externalTools", [])
        if not isinstance(assignments, list):
            raise ValueError("invalid_request")
        seen = set()
        for pair in assignments:
            if (
                not isinstance(pair, dict)
                or pair.keys() != {"server", "tool"}
                or not all(
                    isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", value)
                    for value in pair.values()
                )
            ):
                raise ValueError("invalid_request")
            identity = (pair["server"], pair["tool"])
            if identity in seen:
                raise ValueError("invalid_request")
            seen.add(identity)
        graphs[key] = cast(GraphOffer, item)
    return graphs


def story_roster(items: object) -> list[dict[str, str]] | None:
    if items is None:
        return None
    if not isinstance(items, list):
        raise ValueError("invalid_request")
    seen = set()
    for item in items:
        if (
            not isinstance(item, dict)
            or item.keys() != {"id", "title"}
            or not isinstance(item["id"], str)
            or not item["id"]
            or item["id"] in seen
            or not isinstance(item["title"], str)
        ):
            raise ValueError("invalid_request")
        seen.add(item["id"])
    return items


@dataclass
class AuthoringCall:
    request_id: str
    model_id: str
    messages: list[dict[str, str]]
    cancelled: threading.Event
    id: str = field(default_factory=lambda: uuid4().hex)
    delivered: bool = False
    content: str | None = None
    error: str | None = None


@dataclass
class StorySnapshot:
    story_id: str
    include_chats: bool
    id: str = field(default_factory=lambda: uuid4().hex)
    delivered: bool = False
    receiving: bool = False
    archive: bytes | None = None
    error: str | None = None


SNAPSHOT_ERRORS = {
    "unavailable": "The selected story could not be read. Check the Editor and its saved changes, then try again.",
    "asset_missing": "A story file is missing. Restore the file or remove the asset and its uses before syncing.",
    "too_large": "This story archive exceeds the 66 MiB transfer limit. Reduce its size and open a new preview.",
}

_UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


@dataclass
class Grant:
    origin: str
    models_allowed: bool
    graphs_allowed: bool
    profiles: frozenset[str]
    ends: float
    connection: str = field(default_factory=lambda: uuid4().hex)
    instance_models: dict[str, ModelOffer] | None = None
    instance_graphs: dict[str, GraphOffer] | None = None
    instance_stories: list[dict[str, str]] | None = None
    story_workspace_id: str | None = None
    stories_reported: bool = False
    authoring_until: float = 0
    authoring_call: AuthoringCall | None = None
    authoring_polling: bool = False
    catalog_polling: bool = False
    story_receiver_until: float = 0
    snapshot: StorySnapshot | None = None
    pull: StoryPull | None = None
    discarded_pull: str | None = None
    used: set[tuple[str, str]] = field(default_factory=set)
    cancelled: set[tuple[str, str]] = field(default_factory=set)


class Grants:
    def __init__(
        self,
        origin: str | None,
        profiles: Collection[str],
        *,
        calls: int = 1024,
        tokens: int = 2**31,
        lifetime: float = 86400,
    ) -> None:
        self.lock = threading.Condition()
        self.origin = origin
        self.profiles = frozenset(profiles)
        self.calls = calls
        self.tokens = tokens
        self.lifetime = lifetime
        self.active: dict[str, Grant] = {}
        self.story_reviews: dict[str, PushReview | PullReview] = {}
        self.story_batch: Batch | None = None
        self.model_cursor = uuid4().hex
        self.graph_cursor = uuid4().hex

    def catalog_changed(
        self, *, models: bool = False, graphs: bool = False, profiles: Collection[str] | None = None
    ) -> None:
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

    def next_change(self, origin: str, token: str, revision: str) -> dict[str, object]:
        if not isinstance(revision, str) or len(revision) > 128:
            raise ValueError("invalid_request")
        with self.lock:
            grant = self.get(origin, token)
            if grant.catalog_polling:
                raise ValueError("busy")
            grant.catalog_polling = True
            grant.story_receiver_until = time.monotonic() + 3 * CATALOG_POLL_SECONDS
            deadline = min(grant.ends, time.monotonic() + CATALOG_POLL_SECONDS)
            try:
                while True:
                    self.get(origin, token)
                    cursor = (self.model_cursor if grant.models_allowed else "") + (
                        self.graph_cursor if grant.graphs_allowed else ""
                    )
                    cursor = cursor or grant.connection
                    if grant.discarded_pull:
                        key, grant.discarded_pull = grant.discarded_pull, None
                        return {
                            "revision": cursor,
                            "storyPull": {"action": "discard", "requestId": key},
                        }
                    if grant.pull and (notice := grant.pull.notice()):
                        return {"revision": cursor, "storyPull": notice}
                    call = grant.snapshot
                    if call and not call.delivered and not call.error:
                        call.delivered = True
                        return {
                            "revision": cursor,
                            "storySnapshot": {
                                "requestId": call.id,
                                "storyId": call.story_id,
                                "includeChats": call.include_chats,
                            },
                        }
                    remaining = deadline - time.monotonic()
                    if revision != cursor or remaining <= 0:
                        return {"revision": cursor}
                    self.lock.wait(remaining)
            finally:
                grant.catalog_polling = False

    def permits_origin(self, origin: str | None) -> bool:
        return self.origin is not None and self.origin == origin

    def connect(self, origin: str, *, models: bool, graphs: bool) -> Connection:
        with self.lock:
            if not self.permits_origin(origin):
                raise ValueError("denied")
            now = time.monotonic()
            self.active = {k: v for k, v in self.active.items() if v.ends > now}
            if len(self.active) >= 32 or (models and (self.calls <= 0 or self.tokens <= 0)):
                raise ValueError("busy")
            token = secrets.token_urlsafe(32)
            grant = Grant(
                origin,
                models,
                graphs,
                self.profiles if models else frozenset(),
                now + self.lifetime,
            )
            self.active[token] = grant
            return {
                "grant": token,
                "connectionId": grant.connection,
                "expiresInSeconds": self.lifetime,
            }

    def get(self, origin: str, token: str) -> Grant:
        with self.lock:
            grant = self.active.get(token)
            if not grant or grant.ends <= time.monotonic() or grant.origin != origin:
                raise ValueError("denied")
            return grant

    def update(
        self, origin: str, token: str, sections: object, settings: Mapping[str, dict[str, float]]
    ) -> dict[str, dict[str, dict[str, float]]]:
        with self.lock:
            grant = self.get(origin, token)
            if (
                not isinstance(sections, dict)
                or not sections
                or not sections.keys()
                <= {"models", "knowledgeGraphs", "stories", "storyWorkspaceId"}
            ):
                raise ValueError("invalid_request")
            if (
                "models" in sections
                and not grant.models_allowed
                or "knowledgeGraphs" in sections
                and not grant.graphs_allowed
            ):
                raise ValueError("denied")
            models = model_roster(sections["models"]) if "models" in sections else None
            graphs = (
                graph_roster(sections["knowledgeGraphs"]) if "knowledgeGraphs" in sections else None
            )
            stories = story_roster(sections.get("stories"))
            if ("storyWorkspaceId" in sections) != (stories is not None):
                raise ValueError("invalid_request")
            if stories is not None:
                workspace = sections["storyWorkspaceId"]
                if (
                    not isinstance(workspace, str)
                    or not _UUID4.fullmatch(workspace)
                    or grant.story_workspace_id not in (None, workspace)
                ):
                    raise ValueError("invalid_request")
                grant.story_workspace_id = workspace
            if "stories" in sections:
                grant.stories_reported = True
                grant.instance_stories = stories
                self.prune_story_reviews()
                owner = self._story_owner()
                for other in self.active.values():
                    if other.snapshot and (
                        other is not owner or not self._has_story(other, other.snapshot.story_id)
                    ):
                        other.snapshot.error = "unavailable"
                    if other.pull and (
                        other is not owner or not other.pull.eligible(other.instance_stories)
                    ):
                        self.cancel_story_pull(other.pull.key)
                self.lock.notify_all()
            if graphs is not None:
                grant.instance_graphs = graphs
            if models is None:
                return {}
            if grant.authoring_call and grant.authoring_call.model_id not in models:
                grant.authoring_call.error = "denied"
            grant.instance_models = models
            self.lock.notify_all()
            return {
                "modelSettings": {
                    key: value for key, value in settings.items() if key in models and value
                }
            }

    def authoring_models(
        self, preferred_connection: str | None = None
    ) -> tuple[str | None, dict[str, ModelOffer]]:
        """Keep the graph's chosen tab while it receives calls, otherwise show the newest receiver."""
        with self.lock:
            now = time.monotonic()
            receivers = {
                g.connection: g.instance_models
                for g in self.active.values()
                if g.models_allowed
                and g.graphs_allowed
                and g.instance_models is not None
                and min(g.authoring_until, g.ends) > now
            }
            connection = (
                preferred_connection
                if preferred_connection in receivers
                else next(reversed(receivers), None)
            )
            return connection, receivers[connection] if connection is not None else {}

    def invoke_authoring(
        self,
        connection_id: str,
        profile_id: str,
        messages: list[dict[str, str]],
        request_id: str,
        cancelled: threading.Event,
    ) -> str:
        with self.lock:
            grant = next((g for g in self.active.values() if g.connection == connection_id), None)
            if grant is None or not grant.models_allowed or not grant.graphs_allowed:
                raise FormError("Open the connected Editor to use this instance model.")
            if grant.authoring_call is not None:
                raise FormError(
                    "The connected Editor is handling another suggestion. Try again when it finishes."
                )
            call = AuthoringCall(request_id, profile_id, messages, cancelled)
            grant.authoring_call = call
            self.lock.notify_all()
            try:
                while True:
                    if cancelled.is_set() or grant.authoring_call is not call:
                        raise FormError("The authoring request was cancelled.")
                    remaining = min(grant.ends, grant.authoring_until) - time.monotonic()
                    if (
                        remaining <= 0
                        or not self.origin
                        or profile_id not in (grant.instance_models or {})
                    ):
                        raise FormError(
                            "The instance model is no longer available. Open the connected Editor or choose another model."
                        )
                    if call.error:
                        raise FormError(AUTHORING_ERRORS[call.error])
                    if call.content is not None:
                        return call.content
                    self.lock.wait(remaining)
            finally:
                if grant.authoring_call is call:
                    grant.authoring_call = None
                self.lock.notify_all()

    def cancel_authoring(self, request_id: str) -> None:
        with self.lock:
            for grant in self.active.values():
                call = grant.authoring_call
                if call and call.request_id == request_id:
                    call.cancelled.set()
                    grant.authoring_call = None
            self.lock.notify_all()

    def next_authoring(self, origin: str, token: str) -> dict[str, object] | None:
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
                    if (
                        call
                        and not call.delivered
                        and not call.error
                        and not call.cancelled.is_set()
                        and call.model_id in (grant.instance_models or {})
                    ):
                        call.delivered = True
                        return {
                            "callId": call.id,
                            "modelProfileId": call.model_id,
                            "messages": call.messages,
                        }
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return None
                    self.lock.wait(remaining)
            finally:
                grant.authoring_polling = False

    def finish_authoring(self, origin: str, token: str, body: object) -> None:
        with self.lock:
            grant = self.get(origin, token)
            if not grant.models_allowed or not grant.graphs_allowed:
                raise ValueError("denied")
            if (
                not isinstance(body, dict)
                or set(body) not in ({"callId", "content"}, {"callId", "error"})
                or not isinstance(body["callId"], str)
                or (
                    "content" in body
                    and (not isinstance(body["content"], str) or not body["content"].strip())
                )
                or (
                    "error" in body
                    and (
                        not isinstance(body["error"], str) or body["error"] not in AUTHORING_ERRORS
                    )
                )
            ):
                raise ValueError("invalid_request")
            call = grant.authoring_call
            if (
                not call
                or call.id != body["callId"]
                or not call.delivered
                or call.cancelled.is_set()
                or call.content is not None
                or call.error
                or call.model_id not in (grant.instance_models or {})
                or grant.authoring_until <= time.monotonic()
            ):
                raise ValueError("closed")
            call.content, call.error = body.get("content"), body.get("error")
            self.lock.notify_all()

    def connected(self) -> bool:
        with self.lock:
            now = time.monotonic()
            return any(grant.ends > now for grant in self.active.values())

    def visible_models(self) -> dict[str, ModelOffer]:
        with self.lock:
            for grant in reversed(self.active.values()):
                if grant.ends > time.monotonic() and grant.instance_models is not None:
                    return grant.instance_models
        return {}

    def visible_graphs(self) -> dict[str, GraphOffer] | None:
        """An empty roster is a granted connection with no accessible graphs."""
        with self.lock:
            for grant in reversed(self.active.values()):
                if grant.ends > time.monotonic() and grant.instance_graphs is not None:
                    return grant.instance_graphs
        return None

    def _story_owner(self) -> Grant | None:
        now = time.monotonic()
        return next(
            (g for g in reversed(self.active.values()) if g.ends > now and g.stories_reported), None
        )

    @staticmethod
    def _has_story(grant: Grant | None, story_id: str) -> bool:
        return grant is not None and any(
            row["id"] == story_id for row in grant.instance_stories or []
        )

    def _require_absent_story(self, grant: Grant | None, story_id: str) -> None:
        if self._has_story(grant, story_id):
            raise FormError(
                "This story is already in your Editor. Use its sync settings to choose a destination, then select Sync in the story list."
            )

    def visible_stories(self) -> StoryList:
        with self.lock:
            grant = self._story_owner()
            if grant:
                status = "unavailable" if grant.instance_stories is None else "ready"
                return {
                    "connected": True,
                    "status": status,
                    "stories": grant.instance_stories or [],
                }
            connected = self.connected()
            return {
                "connected": connected,
                "status": "unavailable" if connected else "disconnected",
                "stories": [],
            }

    def story_connection(self, story_id: str | None = None) -> str:
        """Bind a desktop review to the Editor whose story list is visible."""
        with self.lock:
            owner = self._story_owner()
            if (
                owner is None
                or owner.instance_stories is None
                or story_id is not None
                and not self._has_story(owner, story_id)
            ):
                raise FormError("Reconnect the Editor and select a story from its current list.")
            return owner.connection

    def story_workspace(self, connection: str) -> str:
        """Resolve the current tab's persistent story store within its live connection."""
        with self.lock:
            owner = self._story_owner()
            if (
                owner is None
                or owner.connection != connection
                or owner.instance_stories is None
                or owner.story_workspace_id is None
            ):
                raise FormError("Reconnect the Editor and review the story again.")
            return owner.story_workspace_id

    def prune_story_reviews(self, *, revision: str | None = None, blocking: bool = True) -> None:
        """Release preview bytes when the supplying tab, story or destination is no longer available."""
        if (not self.story_reviews and self.story_batch is None) or not self.lock.acquire(blocking):
            return
        try:
            owner = self._story_owner()
            batch = self.story_batch
            if batch and (
                not owner
                or owner.instance_stories is None
                or batch.connection != owner.connection
                or batch.ready
                and revision is not None
                and batch.revision != revision
            ):
                self.story_batch = None
            visible = {row["id"] for row in (owner.instance_stories or [])} if owner else set()
            for key, review in list(self.story_reviews.items()):
                if (
                    not owner
                    or owner.instance_stories is None
                    or review.connection != owner.connection
                    or (review.story in visible) == getattr(review, "create", False)
                    or revision is not None
                    and review.revision != revision
                ):
                    del self.story_reviews[key]
                    self.cancel_story_pull(key)
        finally:
            self.lock.release()

    def retain_story_review(
        self, key: str, story: str, connection: str, review: PullReview | PushReview | None
    ) -> None:
        with self.lock:
            create = getattr(review, "create", False)
            if self.story_connection(None if create else story) != connection:
                raise FormError("The connected Editor changed. Open the sync preview again.")
            if create:
                self._require_absent_story(self._story_owner(), story)
            for previous, saved in list(self.story_reviews.items()):
                if saved.story == story:
                    del self.story_reviews[previous]
                    if previous != key:
                        self.cancel_story_pull(previous)
            if review is not None:
                self.story_reviews[key] = review

    def take_story_review(self, key: str) -> PullReview | PushReview | None:
        with self.lock:
            self.prune_story_reviews()
            return self.story_reviews.pop(key, None)

    def cancel_story_pull(self, key: str) -> None:
        with self.lock:
            for grant in self.active.values():
                if grant.pull and grant.pull.key == key:
                    grant.discarded_pull = grant.pull.id
                    grant.pull = None
            self.lock.notify_all()

    def _wait_story_pull(self, grant: Grant, call: StoryPull, complete: str) -> None:
        deadline = time.monotonic() + 3 * CATALOG_POLL_SECONDS
        while True:
            if call.error:
                raise FormError(PULL_ERRORS[call.error])
            if call.phase == "applied":
                # The live grant already acknowledged the transaction. Closing the
                # tab immediately afterwards cannot undo the stored story.
                return
            remaining = (
                min(grant.ends, max(deadline, grant.story_receiver_until)) - time.monotonic()
            )
            if (
                grant.pull is not call
                or grant is not self._story_owner()
                or not call.eligible(grant.instance_stories)
                or remaining <= 0
            ):
                if call.phase == "apply" and call.claimed:
                    raise FormError(
                        "The Editor did not confirm the transfer. Check the saved story before trying again."
                    )
                raise FormError(
                    "The Editor or its story list is no longer available. Reopen the preview."
                )
            if call.phase == complete:
                return
            self.lock.wait(remaining)

    def prepare_story_pull(
        self,
        key: str,
        story_id: str,
        archive: bytes,
        *,
        include_chats: bool,
        create: bool,
        connection: str,
    ) -> dict[str, int] | None:
        with self.lock:
            grant = self._story_owner()
            call = StoryPull(key, story_id, archive, include_chats, create)
            if not grant or grant.connection != connection or grant.instance_stories is None:
                raise FormError(
                    "The connected Editor or its story list changed. Reopen the preview."
                )
            if create:
                self._require_absent_story(grant, story_id)
            elif not self._has_story(grant, story_id):
                raise FormError("The story is no longer in this Editor. Reopen the story list.")
            if grant.pull:
                if grant.pull.phase != "prepared":
                    raise FormError(
                        "The Editor is already processing a story. Try again when it finishes."
                    )
                self.story_reviews.pop(grant.pull.key, None)
                self.cancel_story_pull(grant.pull.key)
            grant.pull = call
            self.lock.notify_all()
            try:
                self._wait_story_pull(grant, call, "prepared")
                return call.counts
            except BaseException:
                if grant.pull is call:
                    self.cancel_story_pull(key)
                raise

    def apply_story_pull(self, key: str, *, connection: str) -> None:
        with self.lock:
            grant = self._story_owner()
            call = grant.pull if grant else None
            if (
                not grant
                or not call
                or grant.connection != connection
                or call.key != key
                or call.phase != "prepared"
                or not call.eligible(grant.instance_stories)
            ):
                raise FormError("This sync preview is closed. Review the story again.")
            call.phase, call.delivered, call.claimed = "apply", False, False
            self.lock.notify_all()
            try:
                self._wait_story_pull(grant, call, "applied")
            finally:
                if grant.pull is call:
                    self.cancel_story_pull(key)

    def story_pull_reply(
        self,
        origin: str,
        token: str,
        request_id: str,
        *,
        body: object = None,
        download: bool = False,
    ) -> bytes | None:
        with self.lock:
            grant = self.get(origin, token)
            call = grant.pull
            if (
                not call
                or call.id != request_id
                or call.phase not in ("prepare", "apply")
                or not call.delivered
                or call.error
                or grant is not self._story_owner()
                or not call.eligible(grant.instance_stories)
            ):
                raise ValueError("closed")
            if download:
                return call.download()
            call.reply(body)
            self.lock.notify_all()
            return None

    def capture_story(
        self, story_id: str, include_chats: bool, *, connection: str | None = None
    ) -> bytes:
        """Request one ordinary archive from the selected story's original grant."""
        with self.lock:
            source = self.story_connection(story_id)
            if connection is not None and source != connection:
                raise FormError(
                    "The connected Editor changed. Open the story’s sync preview again."
                )
            grant = self._story_owner()
            if grant is None:
                raise FormError("Reconnect the Editor and select a story from its current list.")
            if grant.snapshot is not None:
                raise FormError(
                    "The Editor is already preparing a story. Try again when it finishes."
                )
            call = StorySnapshot(story_id, include_chats is True)
            grant.snapshot = call
            self.lock.notify_all()
            initial = time.monotonic() + 3 * CATALOG_POLL_SECONDS
            try:
                while True:
                    if call.error:
                        raise FormError(SNAPSHOT_ERRORS[call.error])
                    if self.story_connection(story_id) != source:
                        raise FormError(
                            "The connected Editor changed. Open the story’s sync preview again."
                        )
                    if call.archive is not None:
                        return call.archive
                    remaining = (
                        min(grant.ends, max(initial, grant.story_receiver_until)) - time.monotonic()
                    )
                    if remaining <= 0:
                        raise FormError(
                            "The Editor stopped responding. Open the connected Editor and try again."
                        )
                    self.lock.wait(remaining)
            finally:
                grant.snapshot = None
                self.lock.notify_all()

    def story_reply(
        self,
        origin: str,
        token: str,
        request_id: str,
        *,
        claim: bool = False,
        archive: bytes | None = None,
        error: str | None = None,
    ) -> None:
        """Claim before reading bytes, then recheck the grant and request before accepting them."""
        with self.lock:
            grant = self.get(origin, token)
            call = grant.snapshot
            if (
                not call
                or call.id != request_id
                or not call.delivered
                or call.error
                or call.archive is not None
                or grant is not self._story_owner()
                or not self._has_story(grant, call.story_id)
            ):
                raise ValueError("closed")
            if claim:
                if call.receiving:
                    raise ValueError("closed")
                call.receiving = True
                return
            if not call.receiving:
                raise ValueError("closed")
            call.archive, call.error = archive, error
            self.lock.notify_all()

    def revoke(self, connection: str) -> None:
        with self.lock:
            for token, grant in self.active.items():
                if grant.connection == connection:
                    grant.authoring_until = 0
                    del self.active[token]
                    self.prune_story_reviews()
                    self.lock.notify_all()
                    return
            raise ValueError("denied")

    def close(self) -> None:
        with self.lock:
            self.origin = None
            self.active.clear()
            self.story_reviews.clear()
            self.story_batch = None
            self.lock.notify_all()

    def claim(
        self, origin: str, token: str, payload: ModelCallIdentity, max_tokens: int | None = None
    ) -> Grant:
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
