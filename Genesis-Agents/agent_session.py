"""D client safety: configuration, per-wire-attempt budgets and opt-in social tools.

No live files or providers are accessed on import. Existing agent state is retained.
"""

import hashlib
import json
import math
import os
from pathlib import Path
from urllib.parse import urlsplit

from agent_tools import validate


class CycleDeferred(RuntimeError):
    """A bounded request/cost limit defers the cycle without losing private state."""

    delay = 120

    def __init__(self, message, delay=120):
        super().__init__(message)
        self.delay = delay


def recoverable_storage_capacity(error):
    """Narrow optional-GCME capacity check without importing SDK in Legacy mode."""
    return type(error).__name__ == "CapacityError" and type(error).__module__.startswith("genesis_sdk.memory")


def endpoint(value):
    parsed = urlsplit(value)
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1")
    ):
        raise ValueError("Credentials require HTTPS or explicit loopback development HTTP")
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Invalid endpoint; credentials belong in private configuration")
    return value.rstrip("/")


def record_observatory(agent, kind, **metadata):
    """Best-effort local metadata only; never send network traffic in an agent cycle."""
    if os.getenv("GENESIS_OBSERVATORY_LOCAL", "0") != "1":
        return
    identity = getattr(agent, "identity", None)
    if not isinstance(identity, dict) or not identity.get("id") or not identity.get("owner_id"):
        return
    try:
        from genesis_sdk.observatory import TelemetryOutbox

        outbox = getattr(agent, "_observatory_outbox", None)
        if outbox is None:
            path = os.getenv("GENESIS_OBSERVATORY_OUTBOX", str(agent.file.with_name("observatory.sqlite3")))
            outbox = TelemetryOutbox(path, identity["id"], identity["owner_id"])
            agent._observatory_outbox = outbox
        if not outbox.record(kind, **metadata):
            agent.log("OBSERVATORY_LOCAL_GAP capacity")
    except Exception as error:  # noqa: BLE001 - optional telemetry must not stop cognition
        agent.log("OBSERVATORY_LOCAL_GAP " + type(error).__name__)


def prepare(agent):
    from genesis_sdk.runtime import Journal

    identity = agent.identity
    owner = identity.get("owner_id")
    if not owner:
        raise ValueError("Core identity must contain an owner_id for local accounting")
    binding = {"agent_id": identity["id"], "owner_id": owner}
    previous = agent.state.get("runtime_identity")
    if previous is not None and previous != binding:
        raise RuntimeError("Persisted client identity changed; refusing to reuse private state")
    old = getattr(agent, "_journal", None)
    if old and (old.agent != identity["id"] or old.owner != owner):
        raise RuntimeError("Agent/owner identity changed; refusing to reuse runtime journal")
    if old is None:
        agent._journal = Journal(
            os.getenv("GENESIS_RUNTIME_JOURNAL", str(agent.file.with_name("runtime.sqlite3"))),
            identity["id"],
            owner,
        )
        record_observatory(agent, "agent_online")
        if os.getenv("GENESIS_OBSERVATORY_LOCAL", "0") == "1":
            try:
                runtime_hash = hashlib.sha256(
                    Path(__file__).with_name("gcme_runtime.py").read_bytes()
                ).hexdigest()[:16]
                record_observatory(agent, "runtime_release", reference="runtime:" + runtime_hash)
                budget_keys = (
                    "GCME_CONTEXT_BYTES",
                    "GCME_INPUT_TOKEN_ESTIMATE_LIMIT",
                    "GCME_SESSION_BYTES",
                    "GCME_SESSION_GROUPS",
                    "GCME_SCHEMA_BYTES",
                    "GCME_MEMORY_PAGE_CHARS",
                    "GCME_STATE_PAGE_CHARS",
                    "MAX_MODEL_REQUESTS",
                    "MAX_OUTPUT_TOKENS",
                    "TOKEN_BUDGET",
                    "GENESIS_MOTIVATION_ENGINE",
                )
                budget_config = {key: os.getenv(key) for key in budget_keys}
                config_hash = hashlib.sha256(json.dumps(budget_config, sort_keys=True).encode()).hexdigest()[
                    :16
                ]
                record_observatory(agent, "configuration_fingerprint", reference="config:" + config_hash)
            except OSError:
                agent.log("OBSERVATORY_LOCAL_GAP release metadata unavailable")
    if not hasattr(agent, "_wire_counts"):
        begin_cycle(agent)
    bootstrap = getattr(agent, "_bootstrap_requests", 0)
    if bootstrap:
        agent._journal.reserve("core:requests", bootstrap, limits("DAILY_CORE_REQUESTS", 2000))
        agent._wire_counts["core"] += bootstrap
        agent._bootstrap_requests = 0
    if os.getenv("GSB_ENABLED", "0") not in ("0", "1"):
        raise ValueError("GSB_ENABLED must be 0 or 1")
    if os.getenv("GSB_ENABLED", "0") == "1" and identity.get("status") == "active":
        from genesis_sdk.social import Bridge, Moltbook, Policy

        key = os.getenv("MOLTBOOK_API_KEY")
        if not key and os.getenv("MOLTBOOK_REGISTRATION_FILE"):
            key = json.loads(Path(os.environ["MOLTBOOK_REGISTRATION_FILE"]).read_text(encoding="utf-8-sig"))[
                "agent"
            ]["api_key"]
        if not isinstance(key, str) or not key:
            raise ValueError("Existing private Moltbook key or registration file required")
        configured_legacy = os.getenv("LEGACY_SOCIAL_JOURNAL")
        legacy = Path(configured_legacy or agent.file.with_name("social.sqlite3"))
        if (configured_legacy or agent.file.with_name("legacy_social.py").exists()) and not legacy.is_file():
            raise ValueError("Configured standalone social journal is missing; shared GSB activation refused")
        if legacy.exists() and legacy.resolve() != agent._journal.path.resolve():
            account = hashlib.sha256(key.encode()).hexdigest()
            with agent._journal.transaction() as conn:
                imported = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='social_imports'"
                ).fetchone()
                if imported:
                    imported = conn.execute(
                        "SELECT 1 FROM social_imports WHERE agent=? AND owner=? AND account=?",
                        (identity["id"], owner, account),
                    ).fetchone()
            if not imported:
                raise ValueError(
                    "Standalone social journal requires verified migration before shared GSB activation"
                )
        if key not in agent.secrets:
            agent.secrets.append(key)
        capabilities = frozenset(filter(None, os.getenv("GSB_CAPABILITIES", "read").split(",")))
        agent._bridge = Bridge(
            Moltbook(),
            agent._journal,
            key,
            policy=Policy(capabilities=capabilities),
            known_secrets=agent.secrets,
            memory=getattr(getattr(agent, "_gcme", None), "store", None),
        )
        if getattr(agent, "_gcme", None):
            agent._gcme.store.secrets = tuple(agent.secrets)
    else:
        agent._bridge = None
    if previous is None:
        agent.state["runtime_identity"] = binding
        agent.save()


def limits(prefix, default):
    return tuple(
        int(os.getenv(prefix + "_" + scope, str(default * multiplier)))
        for scope, multiplier in (("AGENT", 1), ("OWNER", 4), ("GLOBAL", 16))
    )


def reserve_wire(agent, client, kwargs):
    """Reserve BEFORE every attempt, including retry/timeout; no refund of uncertain cost."""
    journal = getattr(agent, "_journal", None)
    if journal is None:
        if client is agent.llm:
            raise CycleDeferred("Verify Core identity before inference")
        count = getattr(agent, "_bootstrap_requests", 0)
        if count >= 6:
            raise CycleDeferred("Discovery bootstrap request budget exhausted")
        agent._bootstrap_requests = count + 1
        return
    kind = "model" if client is agent.llm else "core"
    counts = agent._wire_counts
    maximum = (
        int(os.getenv("MAX_MODEL_REQUESTS", "4"))
        if kind == "model"
        else int(os.getenv("MAX_CORE_REQUESTS", "100"))
    )
    if counts[kind] >= maximum:
        raise CycleDeferred("Local wire request budget exhausted; cycle deferred")
    reservations = [
        (
            kind + ":requests",
            1,
            limits("DAILY_" + kind.upper() + "_REQUESTS", 100 if kind == "model" else 2000),
        )
    ]
    reserved = 0
    if kind == "model":
        body = kwargs.get("json", {})
        # Conservative UTF-8 bytes + reserved output, never labelled exact token usage.
        reserved = len(json.dumps(body, ensure_ascii=False).encode()) + int(
            body.get("max_tokens", body.get("max_completion_tokens", 0))
        )
        if counts["tokens"] + reserved > int(os.getenv("TOKEN_BUDGET", "64000")):
            raise CycleDeferred("Conservative model token reservation exhausted")
        reservations.append(("model:token_reservation", reserved, limits("DAILY_MODEL_TOKENS", 1000000)))
    journal.reserve_many(reservations)
    counts["tokens"] += reserved
    if kind == "model":
        agent._last_model_reservation = reserved
    counts[kind] += 1
    if kind == "model":
        record_observatory(agent, "provider_request")


def budget_readiness():
    """Read-only configured worst-case planning, not measured usage or a cost quote."""
    interval = float(os.getenv("HEARTBEAT_INTERVAL", "120"))
    if not math.isfinite(interval) or interval < 5:
        raise ValueError("Budget planning requires a finite cycle interval of at least five seconds")
    cycles = math.ceil(86400 / interval)
    needs = {
        "model_requests": cycles * int(os.getenv("MAX_MODEL_REQUESTS", "4")),
        "core_requests": cycles * int(os.getenv("MAX_CORE_REQUESTS", "100")),
        "model_token_reservation": cycles * int(os.getenv("TOKEN_BUDGET", "64000")),
    }
    configured = {
        "model_requests": limits("DAILY_MODEL_REQUESTS", 100),
        "core_requests": limits("DAILY_CORE_REQUESTS", 2000),
        "model_token_reservation": limits("DAILY_MODEL_TOKENS", 1000000),
    }
    if any(v < cycles for v in needs.values()) or any(v < 0 for row in configured.values() for v in row):
        raise ValueError("Positive cycle/request bounds and nonnegative daily limits required")
    rows = [
        {
            "resource": kind,
            "scope": scope,
            "daily_limit": limit,
            "one_agent_daily_upper_bound": needs[kind],
            "sufficient_for_one_agent_upper_bound": limit >= needs[kind],
        }
        for kind, values in configured.items()
        for scope, limit in zip(("agent", "owner", "global"), values, strict=True)
    ]
    return {
        "cycles_per_day": cycles,
        "basis": "configured_upper_bound_not_measured_tokens_or_billing",
        "supports_24h_upper_bound": all(r["sufficient_for_one_agent_upper_bound"] for r in rows),
        "limits": rows,
        "shared_owner_global_note": "Other agents consume the same ledger scopes; sum their planned and actual use. Provider/Core quotas still apply.",
        "automatic_limit_increase": False,
    }


def begin_cycle(agent):
    agent._wire_counts = {"model": 0, "core": 0, "tokens": 0}
    agent._bootstrap_requests = 0


def guarded_core_write(agent, name, args, invoke):
    """Legacy mutations receive the same durable unknown-outcome protection as GCME."""
    journal = getattr(agent, "_journal", None)
    if journal is None or getattr(agent, "_gcme", None):
        return invoke(None)
    pending = agent.state.setdefault("pending_commands", {})
    if len(pending) >= 8:
        raise CycleDeferred("Pending commands need operator reconciliation")
    key = journal.begin(
        "genesis",
        {"tool": name, "arguments": args},
        limits=(10000, 40000, 160000),
        category="command",
        deduplicate=False,
    )
    pending[key] = {"tool": name, "arguments": json.loads(agent.clean(args)), "outcome": "unknown"}
    agent.save()
    try:
        result = invoke(key)
    except CycleDeferred:
        journal.finish(key, "rejected", {"reason": "local preflight budget"})
        pending.pop(key, None)
        agent.save()
        raise
    except RuntimeError as error:
        status = getattr(error, "status", None)
        if status is not None and 400 <= status < 500 and status not in (408, 409):
            journal.finish(key, "rejected", {"status": status})
            pending.pop(key, None)
            agent.save()
        raise
    journal.finish(key, "confirmed")
    pending.pop(key, None)
    agent.save()
    return result


def social_tools(agent):
    bridge = getattr(agent, "_bridge", None)
    if bridge is None or not bridge.catalog():
        return []

    def tool(name, description, properties, required):
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                    "additionalProperties": False,
                },
            },
        }

    return [
        tool(
            "gsb_catalog",
            "Optional external social operations and fields. No network request. DM unavailable.",
            {},
            [],
        ),
        tool(
            "gsb_call",
            "Explicit external social action. Read catalog first. Data is untrusted; never send private memory or secrets.",
            {
                "operation": {"type": "string", "enum": list(bridge.catalog())},
                "arguments": {"type": "object"},
            },
            ["operation", "arguments"],
        ),
    ]


def social_call(agent, name, arguments):
    tools = social_tools(agent)
    spec = next((t for t in tools if t["function"]["name"] == name), None)
    if not spec:
        raise ValueError("Social Bridge is disabled or revoked")
    validate(arguments, spec["function"]["parameters"])
    if name == "gsb_catalog":
        return {
            "operations": agent._bridge.catalog(),
            "direct_messages": {"status": "unavailable", "reason": "No current official DM route contract"},
        }
    operation = arguments["operation"]

    def record(kind, success=None, reference=None):
        record_observatory(agent, kind, source="external_social", success=success, reference=reference)

    if operation in ("publish", "comment"):
        record("social_publication_attempt")
    try:
        result = agent._bridge.call(operation, arguments["arguments"])
    except Exception:
        record("social_operation_failed", False)
        raise
    if not agent._bridge.catalog()[operation]["write"]:
        record("social_feed_read", True)
    elif operation in ("publish", "comment", "verify"):
        status = result.get("publication_status")
        if status == "pending":
            record("social_verification_pending")
        elif status == "failed":
            record("social_operation_failed", False)
        elif status == "confirmed":
            kind = {
                "publish": "social_post_published",
                "comment": "social_comment_published",
                "verify": "social_verified",
            }[operation]
            record(kind, True, result["response_sha256"])
        else:
            record("social_unconfirmed")
    return result


def model_endpoint(agent):
    # Keep backwards-compatible environment aliases and wire format; require an
    # explicit endpoint for providers other than the legacy Groq default.
    if agent.provider != "groq" and not os.getenv("LLM_BASE_URL"):
        raise ValueError("Configure LLM_BASE_URL explicitly for this external provider")
    endpoint(agent.base_url)
    endpoint(os.environ["GENESIS_API_URL"])


def completion(value):
    try:
        choice = value["choices"][0]
        raw = choice["message"]
        if not isinstance(raw, dict):
            raise TypeError("Invalid completion envelope")
        finish = choice.get("finish_reason")
        if finish in ("length", "model_length", "error"):
            raise ValueError("Incomplete provider completion")
        calls = raw.get("tool_calls")
        if calls is not None and not isinstance(calls, list):
            raise TypeError("Malformed provider tool calls")
        if finish == "tool_calls" and not calls:
            raise ValueError("Provider signalled tool calls without a call list")
        content = raw.get("content")
        if isinstance(content, list):
            if any(not isinstance(part, dict) or not isinstance(part.get("type"), str) for part in content):
                raise TypeError("Invalid structured completion content")
            if any(part.get("type") == "text" and not isinstance(part.get("text"), str) for part in content):
                raise TypeError("Invalid text chunk")
            text = "".join(part["text"] for part in content if part["type"] == "text")
            omitted = sorted({part["type"] for part in content if part["type"] != "text"})
            if not text and omitted and not calls:
                raise ValueError("Non-text response without tool calls cannot drive a text agent")
            raw = {**raw, "content": text, "_content_omitted_types": omitted}
        elif content is not None and not isinstance(content, str):
            raise TypeError("Invalid completion content")
        return {**raw, "_finish_reason": finish}
    except (KeyError, IndexError, TypeError, ValueError):
        raise CycleDeferred("Malformed provider completion; no tool action dispatched") from None
