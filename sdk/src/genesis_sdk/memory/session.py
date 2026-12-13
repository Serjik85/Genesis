"""Bounded provider-compatible active context in the agent's existing GCME store."""

import json

from .migration import sanitize
from .model import encoded
from .store import MAX_STATE_BYTES


class ActiveSession:
    def __init__(self, store, *, max_bytes=12000, max_groups=8):
        if not 1024 <= max_bytes <= MAX_STATE_BYTES or not 1 <= max_groups <= 64:
            raise ValueError("Active session limits must fit the persistent state capacity")
        self.store = store
        self.max_bytes = max_bytes
        self.max_groups = max_groups

    def groups(self):
        value = self.store.state("active_session")["value"]
        if value is None:
            return []
        if not isinstance(value, list) or any(not self.valid(group) for group in value):
            raise ValueError("Invalid active session; preserving it for operator reconciliation")
        return value

    @staticmethod
    def valid(group):
        if (
            not isinstance(group, list)
            or not group
            or not isinstance(group[0], dict)
            or group[0].get("role") != "assistant"
        ):
            return False
        calls = group[0].get("tool_calls") or []
        if not calls:
            return len(group) == 1
        ids = [call.get("id") for call in calls if isinstance(call, dict)]
        return (
            len(ids) == len(calls)
            and all(isinstance(item, str) and item for item in ids)
            and len(ids) == len(set(ids))
            and len(group) == len(ids) + 1
            and all(
                isinstance(message, dict)
                and message.get("role") == "tool"
                and message.get("tool_call_id") == call_id
                and isinstance(message.get("content"), str)
                for message, call_id in zip(group[1:], ids)
            )
        )

    def record(self, reply, calls, receipts):
        if len(calls) != len(receipts):
            raise ValueError("Every advertised tool call needs exactly one result")
        content = reply.get("content")
        assistant = {
            "role": "assistant",
            "content": sanitize(content, self.store.secrets) if isinstance(content, str) else None,
        }
        if calls:
            assistant["tool_calls"] = sanitize(calls, self.store.secrets)
        group = [assistant]
        for call, receipt in zip(calls, receipts):
            group.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(
                        sanitize(receipt, self.store.secrets), ensure_ascii=False, separators=(",", ":")
                    ),
                }
            )
        if not self.valid(group):
            raise ValueError("Unmatched provider tool-call group")
        if len(encoded([group])) > self.max_bytes:
            # Keep every tool-call ID and adjacency while reducing historical output bodies.
            for message in group[1:]:
                receipt = json.loads(message["content"])
                result = receipt.get("result", {}) if isinstance(receipt, dict) else {}
                message["content"] = json.dumps(
                    {
                        "historical_result_compacted": True,
                        "result_id": result.get("result_id") if isinstance(result, dict) else None,
                        "error": result.get("error") if isinstance(result, dict) else None,
                    },
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
        if len(encoded([group])) > self.max_bytes:
            # Keep provider adjacency and IDs even when one response alone is huge.
            # Historical arguments are not replayed; mutation receipts live separately.
            assistant["content"] = "[historical assistant content compacted]"
            for call in assistant.get("tool_calls", []):
                function = call.get("function")
                if isinstance(function, dict):
                    function["arguments"] = "{}"
            for message in group[1:]:
                message["content"] = '{"historical_result_compacted":true}'
        if len(encoded([group])) > self.max_bytes:
            # An unusually large provider batch cannot be represented safely.
            # The completed action receipts remain in the durable memory/journal.
            return {"kept": len(self.groups()), "compacted": 0, "oversized_group_omitted": True}
        groups = self.groups()
        groups.append(group)
        removed = 0
        while groups and (len(groups) > self.max_groups or len(encoded(groups)) > self.max_bytes):
            groups.pop(0)
            removed += 1
        self.store.set_state("active_session", groups)
        return {"kept": len(groups), "compacted": removed}

    def retain(self, groups):
        current = self.groups()
        if current == groups:
            return 0
        if groups and current[-len(groups) :] != groups:
            raise ValueError("Active session changed while context was prepared")
        self.store.set_state("active_session", groups)
        return len(current) - len(groups)
