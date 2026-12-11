"""Provider-independent, private memory data. Content is never an instruction."""

import json
import math
import re
from datetime import UTC, datetime

KINDS = frozenset({"identity", "working", "short_term", "episodic", "semantic", "procedural", "social"})
VERIFICATIONS = frozenset({"agent_reported", "observed", "verified", "assumption", "interpretation"})
SECRET = re.compile(r"\b(?:gn_[A-Za-z0-9_-]{20,}|nvapi-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{16,})\b")
FORBIDDEN = frozenset(
    {
        "authorization",
        "api_key",
        "apikey",
        "password",
        "credential",
        "credentials",
        "reasoning",
        "reasoning_content",
        "chain_of_thought",
        "access_token",
        "secret",
    }
)


class MemoryErrorBase(RuntimeError):
    pass


class OwnershipError(MemoryErrorBase):
    pass


class CapacityError(MemoryErrorBase):
    pass


class Conflict(MemoryErrorBase):
    pass


class ContextBudgetExceeded(MemoryErrorBase):
    pass


def encoded(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def timestamp(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("Memory timestamps require an explicit timezone")
    return value.astimezone(UTC).isoformat()


def terms(text):
    return sorted(set(re.findall(r"[^\W_]{2,48}", text.casefold(), flags=re.UNICODE)))[:128]


def safe_data(value, secrets=(), depth=0):
    if depth > 8:
        raise ValueError("Memory data is too deeply nested")
    if isinstance(value, dict):
        if len(value) > 64:
            raise ValueError("Too many memory fields")
        for key, item in value.items():
            if not isinstance(key, str) or key.casefold() in FORBIDDEN:
                raise ValueError("Secrets and private reasoning fields are not memory content")
            safe_data(key, secrets, depth + 1)
            safe_data(item, secrets, depth + 1)
    elif isinstance(value, list):
        if len(value) > 128:
            raise ValueError("Memory arrays are bounded")
        for item in value:
            safe_data(item, secrets, depth + 1)
    elif isinstance(value, str):
        if SECRET.search(value) or any(secret and secret in value for secret in secrets):
            raise ValueError("Credential-like content rejected; do not store secrets")
    elif value is not None and type(value) not in (int, float, bool):
        raise ValueError("Memory accepts JSON data only")
    elif type(value) is float and not math.isfinite(value):
        raise ValueError("Memory numbers must be finite")


def document(
    agent_id,
    kind,
    summary,
    *,
    occurred_at=None,
    details=None,
    source_refs=None,
    related_agents=None,
    world_id=None,
    x=None,
    y=None,
    tags=None,
    importance=0.5,
    confidence=0.5,
    verification_status="agent_reported",
    intention=None,
    supersedes=None,
    secrets=(),
    trusted=False,
):
    if kind not in KINDS or verification_status not in VERIFICATIONS:
        raise ValueError("Unsupported memory kind or verification status")
    if verification_status in ("verified", "observed") and not trusted:
        raise ValueError("Observed/verified status requires trusted ingestion, not a model claim")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 2000:
        raise ValueError("Memory summary must contain 1–2000 characters")
    for value in (importance, confidence):
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("Importance/confidence must be between zero and one")
    if (x is None) != (y is None) or (
        x is not None and (not world_id or any(type(v) is not int or not 0 <= v < 2**31 for v in (x, y)))
    ):
        raise ValueError("Coordinates need an explicit world and a nonnegative integer pair")
    if world_id is not None and (not isinstance(world_id, str) or not 1 <= len(world_id) <= 128):
        raise ValueError("Invalid world reference")
    if intention not in (None, "open", "postponed", "abandoned", "resolved"):
        raise ValueError("Invalid intention state")
    collections = (
        (tags or [], 32),
        (related_agents or [], 16),
        (source_refs or [], 32),
        (supersedes or [], 16),
    )
    for values, maximum in collections:
        if (
            not isinstance(values, list)
            or len(values) > maximum
            or any(not isinstance(v, str) or len(v) > 256 for v in values)
        ):
            raise ValueError("Memory associations must be bounded lists of strings")
    value = {
        "schema_version": 1,
        "agent_id": agent_id,
        "kind": kind,
        "summary": summary.strip(),
        "occurred_at": timestamp(occurred_at),
        "details": details or {},
        "source_refs": sorted(set(source_refs or [])),
        "related_agents": sorted(set(related_agents or [])),
        "world_id": world_id,
        "x": x,
        "y": y,
        "tags": sorted(set(tags or [])),
        "importance": float(importance),
        "confidence": float(confidence),
        "verification_status": verification_status,
        "intention": intention,
        "supersedes": sorted(set(supersedes or [])),
        "visibility": "private",
    }
    safe_data(value, secrets)
    if len(encoded(value)) > 16384:
        raise CapacityError("Memory record exceeds 16 KiB")
    return value
