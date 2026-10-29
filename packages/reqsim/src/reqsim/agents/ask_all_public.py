"""Ask each public role once, then parse explicit public patch intents.

This deliberately limited parser is a baseline, not a claim of stakeholder
understanding. A reply is data; only exact JSON `suggested_edits` is recognized.
"""

from collections.abc import Mapping
from typing import Any

from reqsim.runner.port import AgentAction, Observation, PublicRunSpec

from ._public import PublicReference, edit_action, structured_edits


def _roles(value: Any) -> list[tuple[str, str]]:
    if isinstance(value, Mapping):
        entries = [{"role_id": key, "topics": item} for key, item in value.items()]
    elif isinstance(value, list):
        entries = value
    else:
        return []
    result = []
    seen = set()
    for role in entries:
        if not isinstance(role, Mapping):
            continue
        role_id = role.get("role_id")
        if not isinstance(role_id, str) or not role_id or role_id in seen:
            continue
        seen.add(role_id)
        topics = role.get(
            "topics", role.get("responsibilities", role.get("responsibility", "requirements"))
        )
        if isinstance(topics, list):
            topic_text = ", ".join(item for item in topics if isinstance(item, str))
        else:
            topic_text = topics if isinstance(topics, str) else "requirements"
        result.append((role_id, topic_text))
    return result


class AskAllPublicAgent(PublicReference):
    name = "ask_all_public"

    def start(self, spec: PublicRunSpec) -> None:
        super().start(spec)
        self._loaded = False
        self._role_queue: list[tuple[str, str]] = []
        self._intents = []
        self._reply_cursor = 0

    def next_action(self, obs: Observation) -> AgentAction:
        self._check_active()
        if not self._loaded:
            self._role_queue = _roles(obs.get("roles"))
            self._intents = structured_edits(obs.get("ticket"), "edits")
            self._loaded = True
        replies = obs.get("replies", [])
        if isinstance(replies, list):
            for reply in replies[self._reply_cursor:]:
                if isinstance(reply, Mapping) and (reply.get("tool") == "ask" or
                        {"receipt_id", "role_id", "text"} <= reply.keys()):
                    self._intents.extend(structured_edits(reply.get("text"), "suggested_edits"))
            self._reply_cursor = len(replies)
        if self._role_queue:
            role_id, topic_text = self._role_queue.pop(0)
            return self._emit({
                "tool": "ask",
                "arguments": {
                    "role_id": role_id,
                    "text": f"What constraints apply to {topic_text} for this change?",
                },
            })
        while self._intents:
            action = edit_action(self._intents.pop(0), obs)
            if action is not None:
                return self._emit(action)
        return self._emit({"tool": "submit", "arguments": {}})
