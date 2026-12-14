"""Optional durable, metadata-only telemetry outbox for independent agents.

Recording never calls Core or a model. A separate sender can drain confirmed
receipts; retries reuse event IDs and Core deduplicates them.
"""

import json
import re
import sqlite3
import uuid
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

KINDS = frozenset(
    {
        "agent_online",
        "agent_offline",
        "cycle_completed",
        "cycle_started",
        "cycle_duration_ms",
        "cycle_deferred",
        "tool_searched",
        "tool_loaded",
        "tool_called",
        "tool_failed",
        "message_read",
        "cognitive_state_updated",
        "context_compacted",
        "strc_created",
        "strc_read",
        "runtime_recovered",
        "runtime_release",
        "configuration_fingerprint",
        "possible_loop",
        "repeated_action",
        "provider_request",
        "provider_error",
        "provider_latency_ms",
        "model_tokens",
        "social_awareness_poll",
        "social_awareness_observed",
        "social_awareness_failed",
        "social_publication_attempt",
        "social_verification_pending",
        "social_operation_failed",
        "social_unconfirmed",
        "social_feed_read",
        "social_post_published",
        "social_comment_published",
        "social_verified",
    }
)
REFERENCE = re.compile(r"^[A-Za-z0-9_:-]{1,128}$")
SECRET = re.compile(
    r"(?:gn_[A-Za-z0-9_-]{20,}|nvapi-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{16,}|moltbook_[A-Za-z0-9_-]{16,})"
)


class TelemetryOutbox:
    def __init__(self, path, agent_id, owner_id):
        if not all(isinstance(value, str) and 1 <= len(value) <= 128 for value in (agent_id, owner_id)):
            raise ValueError("Explicit agent and owner identities required")
        self.path = Path(path)
        self.agent_id, self.owner_id = agent_id, owner_id
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables and not {"meta", "outbox"} <= tables:
                raise ValueError("Observatory outbox path contains another database")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS meta(agent_id TEXT NOT NULL, owner_id TEXT NOT NULL, version INTEGER NOT NULL)"
            )
            conn.execute(
                "CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, payload TEXT NOT NULL, created_at TEXT NOT NULL)"
            )
            bindings = conn.execute("SELECT agent_id,owner_id,version FROM meta").fetchall()
            if not bindings:
                conn.execute("INSERT INTO meta VALUES(?,?,1)", (agent_id, owner_id))
            elif bindings != [(agent_id, owner_id, 1)]:
                raise ValueError("Observatory outbox identity or version changed")
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path, timeout=0.1)) as conn, conn:
            yield conn

    def record(
        self, kind, *, source="agent_telemetry", world_id=None, success=None, value=None, reference=None
    ):
        if kind not in KINDS or (kind.startswith("social_")) != (source == "external_social"):
            raise ValueError("Unsupported telemetry kind/source")
        if world_id is not None and not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", world_id):
            raise ValueError("Invalid world ID")
        if success is not None and type(success) is not bool:
            raise ValueError("Success must be a boolean")
        if value is not None and (type(value) is not int or not 0 <= value <= 1_000_000_000):
            raise ValueError("Value must be a bounded nonnegative integer")
        if reference is not None and (not isinstance(reference, str) or not REFERENCE.fullmatch(reference)):
            raise ValueError("Reference must be a bounded identifier, never content")
        if any(SECRET.search(item) for item in (world_id, reference) if item):
            raise ValueError("Credential-like telemetry identifier rejected")
        if kind in ("model_tokens", "provider_latency_ms") and value is None:
            raise ValueError("Measured value required")
        if kind in {"social_post_published", "social_comment_published", "social_verified"} and not reference:
            raise ValueError("External receipt reference required")
        event_id = uuid.uuid4().hex
        payload = {
            "schema_version": 1,
            "event_id": event_id,
            "source": source,
            "kind": kind,
            "occurred_at": datetime.now(UTC).isoformat(),
            "world_id": world_id,
            "success": success,
            "value": value,
            "reference": reference,
        }
        with self._connect() as conn:
            if conn.execute("SELECT count(*) FROM outbox").fetchone()[0] >= 10000:
                return False  # Local gap, never stall an autonomous cycle.
            conn.execute(
                "INSERT INTO outbox(id,payload,created_at) VALUES(?,?,?)",
                (event_id, json.dumps(payload, separators=(",", ":")), payload["occurred_at"]),
            )
        return True

    def pending(self, limit=20):
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("Telemetry batches contain 1–20 records")
        with self._connect() as conn:
            return [
                json.loads(row[0])
                for row in conn.execute("SELECT payload FROM outbox ORDER BY created_at,id LIMIT ?", (limit,))
            ]

    def acknowledge(self, ids):
        if not 1 <= len(ids) <= 20 or any(not re.fullmatch(r"[0-9a-f]{32}", key) for key in ids):
            raise ValueError("Bounded acknowledged event IDs required")
        with self._connect() as conn:
            conn.executemany("DELETE FROM outbox WHERE id=?", ((key,) for key in ids))

    def flush(self, sender):
        batch = self.pending()
        if not batch:
            return {"sent": 0, "remaining": 0}
        response = sender({"items": batch})
        if (
            not isinstance(response, dict)
            or type(response.get("accepted")) is not int
            or type(response.get("duplicates")) is not int
            or response["accepted"] < 0
            or response["duplicates"] < 0
            or response["accepted"] + response["duplicates"] != len(batch)
        ):
            raise RuntimeError("Telemetry receipt incomplete; keep the local outbox")
        self.acknowledge([item["event_id"] for item in batch])
        with self._connect() as conn:
            remaining = conn.execute("SELECT count(*) FROM outbox").fetchone()[0]
        return {"sent": len(batch), "remaining": remaining}
