"""One reviewed story transfer to its original connected Editor tab."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from uuid import uuid4

PULL_ERRORS = {
    "unavailable": "The Editor could not open this story. Check the connection and reopen the preview.",
    "invalid_archive": "The Editor could not validate the story and its media. Check the files in Git.",
    "review_changed": "The story changed after the preview or has unsaved edits. Save your changes and review it again.",
    "open_elsewhere": "Save this story in the other Editor tab and switch that tab to another story or close it. Then open the preview again.",
    "lock_unavailable": "This browser cannot check whether another tab is editing the story. Open the Editor in a browser with Web Locks support.",
}


@dataclass
class StoryPull:
    key: str
    story_id: str
    archive: bytes
    include_chats: bool
    create: bool
    id: str = field(default_factory=lambda: uuid4().hex)
    phase: str = "prepare"
    delivered: bool = False
    claimed: bool = False
    counts: dict[str, int] | None = None
    error: str | None = None

    def eligible(self, stories: Sequence[Mapping[str, str]] | None) -> bool:
        if stories is None:
            return False
        # Applying a new story can publish the updated roster before its acknowledgement.
        if self.phase == "applied" or self.phase == "apply" and self.claimed:
            return True
        present = any(row["id"] == self.story_id for row in stories)
        return present != self.create

    def notice(self) -> dict[str, str | bool] | None:
        if self.delivered or self.error or self.phase not in ("prepare", "apply"):
            return None
        self.delivered = True
        if self.phase == "prepare":
            return {
                "action": "prepare",
                "requestId": self.id,
                "storyId": self.story_id,
                "create": self.create,
                "includeChats": self.include_chats,
            }
        return {"action": "apply", "requestId": self.id}

    def download(self) -> bytes:
        if self.phase != "prepare" or self.claimed:
            raise ValueError("closed")
        self.claimed = True
        archive, self.archive = self.archive, b""
        return archive

    def reply(self, body: object) -> None:
        if not isinstance(body, dict):
            raise ValueError("invalid_request")
        if (
            set(body) == {"error"}
            and isinstance(body["error"], str)
            and body["error"] in PULL_ERRORS
        ):
            self.error = body["error"]
        elif body == {"action": "claim"} and self.phase == "apply" and not self.claimed:
            # Recheck the grant and request before the Editor starts its local transaction.
            self.claimed = True
        elif (
            body.keys() == {"localChatCount", "incomingChatCount"}
            and self.phase == "prepare"
            and self.claimed
            and all(type(n) is int and n >= 0 for n in body.values())
            and (self.include_chats or body["incomingChatCount"] == 0)
        ):
            self.counts = body
            self.phase = "prepared"
        elif body == {"action": "applied"} and self.phase == "apply" and self.claimed:
            self.phase = "applied"
        else:
            raise ValueError("invalid_request")
