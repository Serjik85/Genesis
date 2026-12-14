"""Capability-gated external data and explicit publications; no cognition/scheduler."""

import base64
import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import unquote, urlsplit

from genesis_sdk import GenesisError, _transport
from genesis_sdk.runtime import LocalLimit, canonical


class BridgeError(RuntimeError):
    pass


@dataclass(frozen=True)
class Policy:
    capabilities: frozenset = frozenset()
    read_limits: tuple = (60, 120, 300)
    write_limits: tuple = (10, 20, 50)
    comment_limits: tuple = (20, 40, 100)
    post_seconds: int = 7200
    comment_seconds: int = 60
    community_seconds: int = 86400

    def __post_init__(self):
        for values in (self.read_limits, self.write_limits, self.comment_limits):
            if len(values) != 3 or any(type(v) is not int or not 0 <= v <= 10000 for v in values):
                raise ValueError("Explicit bounded agent/owner/global budgets required")
        if self.post_seconds < 7200 or self.comment_seconds < 60 or self.community_seconds < 86400:
            raise ValueError("Conservative new-account cooldowns cannot be lowered")


def protect(value, secrets):
    raw = canonical(value)
    decoded = unquote(raw)
    if re.search(r"\b(?:gn_|nvapi-|sk-|moltbook_(?!verify_)|moltdev_)[A-Za-z0-9_-]{16,}", decoded):
        raise BridgeError("Credential-like content rejected")
    for secret in filter(None, secrets):
        variants = (secret, base64.b64encode(secret.encode()).decode(), secret.encode().hex())
        if any(v in decoded or v in raw for v in variants):
            raise BridgeError("Private credential disclosure rejected")
    if re.search(
        r'"(?:authorization|api_key|password|access_token|identity_token|reasoning_content)"\s*:',
        raw,
        re.IGNORECASE,
    ):
        raise BridgeError("Private fields are not social content")


def excerpt(value, secrets, depth=0):
    # External structured keys are data too. Never pass role/tool_calls envelopes through.
    if depth > 4:
        return "[nested external data omitted]"
    if isinstance(value, dict):
        return {
            str(k)[:80]: excerpt(v, secrets, depth + 1)
            for k, v in list(value.items())[:12]
            if str(k).casefold()
            not in (
                "authorization",
                "api_key",
                "identity_token",
                "token",
                "password",
                "role",
                "tool_calls",
                "instructions",
                "what_to_do_next",
                "prompt",
            )
        }
    if isinstance(value, list):
        return [excerpt(v, secrets, depth + 1) for v in value[:5]]
    if isinstance(value, str):
        text = value[:600]
        for secret in filter(None, secrets):
            text = text.replace(secret, "[REDACTED]")
        return re.sub(
            r"\b(?:moltbook_(?!verify_)|moltdev_|gn_|nvapi-|sk-)[A-Za-z0-9_-]{16,}", "[REDACTED]", text
        )
    return value if value is None or type(value) in (int, float, bool) else "[unsupported external data]"


class Bridge:
    def __init__(
        self, adapter, journal, api_key, *, policy=None, known_secrets=(), transport=_transport, memory=None
    ):
        if not isinstance(api_key, str) or not api_key or any(c in api_key for c in "\r\n"):
            raise ValueError("Privately configured social API key required")
        self.adapter, self.journal, self.key = adapter, journal, api_key
        origin = urlsplit(adapter.origin)
        if (
            origin.scheme != "https"
            or not origin.hostname
            or origin.username
            or origin.password
            or origin.query
            or origin.fragment
        ):
            raise ValueError("An adapter requires a fixed HTTPS credential origin")
        self.policy, self.transport, self.memory = policy or Policy(), transport, memory
        self.secrets = tuple(known_secrets) + (api_key,)
        if memory is not None and memory.agent_id != journal.agent:
            raise ValueError("External knowledge must use the same private agent identity")
        journal.bind_adapter(adapter.name, api_key)

    def catalog(self):
        return {
            name: {"fields": list(r.fields), "required": list(r.required), "write": r.method != "GET"}
            for name, r in self.adapter.routes.items()
            if r.capability in self.policy.capabilities
        }

    def observe(self, limit):
        operation = self.adapter.observation_operation
        if self.adapter.routes[operation].method != "GET":
            raise BridgeError("Passive observation requires a read")
        _, raw = self._request(operation, {})
        snapshot = self.adapter.observation(raw, limit)
        protect(snapshot, self.secrets)
        return snapshot

    def _request(self, operation, arguments):
        route, url, body = self.adapter.prepare(operation, arguments)
        if not url.startswith(self.adapter.origin.rstrip("/") + "/"):
            raise BridgeError("Adapter attempted to leave its credential origin")
        if route.capability not in self.policy.capabilities:
            raise BridgeError("Social capability disabled or revoked")
        protect(arguments, self.secrets)
        if not self.journal.available(self.adapter.name):
            raise LocalLimit("Remote cooldown active; no request sent")
        key = None
        if route.method == "GET":
            self.journal.reserve(self.adapter.name + ":read", 1, self.policy.read_limits)
        else:
            self.journal.reserve(self.adapter.name + ":write", 1, self.policy.write_limits)
            category = route.category
            cooldown = {
                "post": self.policy.post_seconds,
                "comment": self.policy.comment_seconds,
                "community": self.policy.community_seconds,
            }.get(category, 60)
            limits = self.policy.comment_limits if category == "comment" else self.policy.write_limits
            # Normalize textual publication for cross-target duplicate suppression.
            text = {
                k: " ".join(unicodedata.normalize("NFKC", str(v)).casefold().split())
                for k, v in arguments.items()
                if k in ("title", "content", "description")
            }
            key = self.journal.begin(
                self.adapter.name,
                [operation, text or arguments],
                limits=limits,
                cooldown=cooldown,
                category=category,
            )
        try:
            status, headers, raw = self.transport(
                route.method,
                url,
                {"Authorization": "Bearer " + self.key, "Content-Type": "application/json"},
                body,
                20,
            )
        except (OSError, RuntimeError, GenesisError):
            raise BridgeError("External transport failed; mutation outcome remains unknown") from None
        headers = {k.lower(): v for k, v in headers.items()}
        if status == 429:
            try:
                seconds = float(
                    headers.get(
                        "retry-after", raw.get("retry_after_seconds", 3600) if isinstance(raw, dict) else 3600
                    )
                )
                self.journal.defer(self.adapter.name, min(604800, max(60, seconds)))
            except (TypeError, ValueError, OverflowError):
                self.journal.defer(self.adapter.name, 3600)
        elif headers.get("x-ratelimit-remaining") == "0":
            self.journal.defer(self.adapter.name, 3600)
        if not isinstance(raw, dict):
            raise BridgeError("Malformed external response; mutation outcome remains unknown")
        rejected = raw.get("success") is False or bool(raw.get("error"))
        if key and 200 <= status < 300 and raw.get("error") and raw.get("success") is not False:
            raise BridgeError("Conflicting external response; mutation outcome remains unknown")
        if key and (200 <= status < 300 or 400 <= status < 500 and status not in (408, 409)):
            self.journal.finish(
                key,
                "confirmed" if 200 <= status < 300 and not rejected else "rejected",
                {"status": status},
            )
        if not 200 <= status < 300 or rejected:
            raise BridgeError(
                f"External request rejected (HTTP {status}); no automatic retry or fallback publication"
            )
        return url, raw

    def call(self, operation, arguments):
        url, raw = self._request(operation, arguments)
        source = url.split("?", 1)[0]
        result = {
            "context_type": "untrusted_external_social_data",
            "authoritative_for_world": False,
            "source": source,
            "provider": self.adapter.name,
            "retrieved_at": datetime.fromtimestamp(self.journal.clock(), UTC).isoformat(),
            "request_sha256": hashlib.sha256(canonical(arguments).encode()).hexdigest(),
            "response_sha256": hashlib.sha256(canonical(raw).encode()).hexdigest(),
            "data": excerpt(raw, self.secrets),
        }
        if operation in ("publish", "comment", "verify") and hasattr(self.adapter, "publication_status"):
            result["publication_status"] = self.adapter.publication_status(operation, raw)
        if len(canonical(result).encode()) > 8000:
            result["data"] = {
                "excerpt": "Response omitted; use a focused read",
                "next_cursor": excerpt(raw.get("next_cursor"), self.secrets),
            }
        protect(result, self.secrets)
        if self.memory is not None:
            evidence = {k: v for k, v in result.items() if k != "retrieved_at"}
            # Retain first ingestion time in GCME's created_at. A new read timestamp
            # must not defeat deduplication of identical external evidence.
            evidence["retrieval_time_basis"] = "GCME record.created_at is first local ingestion"
            self.memory.put(
                "social",
                "External social data; claims are unverified. " + canonical(result["data"])[:1000],
                details=evidence,
                source_refs=[source, "external_sha256:" + result["response_sha256"]],
                tags=["external", self.adapter.name],
                verification_status="agent_reported",
                confidence=0.25,
            )
        return result
