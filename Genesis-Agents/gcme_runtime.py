"""Opt-in GCME adapter. Importing this module never opens an agent's private files."""

import hashlib
import json
import os
import time
import uuid

from agent_runtime import compact_result, normalize_calls
from agent_session import (
    CycleDeferred,
    budget_readiness,
    prepare,
    record_observatory,
    social_call,
    social_tools,
)
from agent_tools import discover_tools, validate


def enabled(agent=None):
    value = os.getenv("GENESIS_MEMORY_ENGINE", getattr(agent, "memory_engine_default", "legacy"))
    if value not in ("legacy", "gcme"):
        raise ValueError("GENESIS_MEMORY_ENGINE must be legacy or gcme")
    return value == "gcme"


def activity(agent, event, **fields):
    """Only bounded structural metadata reaches host logs."""
    safe = {"event": event, **fields}
    agent.log("GCME_ACTIVITY " + json.dumps(safe, ensure_ascii=False, separators=(",", ":")))
    if event == "core_tool":
        record_observatory(
            agent,
            "tool_called" if fields.get("outcome") == "success" else "tool_failed",
            success=fields.get("outcome") == "success",
            reference=fields.get("name"),
        )
    elif event == "local_tool":
        kind = {"gcme_tools_search": "tool_searched", "gcme_tools_load": "tool_loaded"}.get(
            fields.get("name"), "tool_called"
        )
        record_observatory(agent, kind, success=True, reference=fields.get("name"))
        if fields.get("name") in ("gcme_state_patch", "gcme_state_write", "gcme_memory_write"):
            record_observatory(agent, "cognitive_state_updated")
    elif event == "provider_response":
        tokens = fields.get("tokens")
        if type(tokens) is int and tokens >= 0:
            record_observatory(agent, "model_tokens", value=tokens)
    elif event == "context_compaction":
        record_observatory(agent, "context_compacted", value=fields.get("groups_removed"))
    elif event == "strc_result":
        record_observatory(agent, "strc_created", reference=fields.get("result_id"))
    elif event == "strc_read":
        record_observatory(agent, "strc_read", reference=fields.get("result_id"))
    elif event == "runtime_recovery":
        record_observatory(agent, "runtime_recovered", reference=fields.get("error_type"))
    elif event == "cycle_duration":
        record_observatory(agent, "cycle_duration_ms", value=fields.get("duration_ms"))
    elif event in ("cycle_started", "cycle_completed", "cycle_deferred", "message_read", "possible_loop"):
        record_observatory(agent, event)
    elif event == "evidence_projection_error":
        record_observatory(agent, "tool_failed", success=False, reference="evidence_projection")


def capture_result(store, value, limit=1200):
    """Keep a bounded, restart-safe detail window in GCME state, then send a small receipt."""
    from genesis_sdk.memory.model import MemoryErrorBase

    compact = compact_result(value, limit)
    raw = json.dumps(value, ensure_ascii=False, default=str)
    if len(raw.encode("utf-8")) <= limit:
        return json.loads(compact)
    slot_state = store.state("strc_next_slot")
    slot = (slot_state["value"] or 0) % 16
    result_id = uuid.uuid4().hex
    excerpt = raw[:6000]
    try:
        with store.transaction() as conn:
            store._owner(conn)
            store._set_state(
                conn,
                f"strc_slot_{slot}",
                {
                    "id": result_id,
                    "text": excerpt,
                    "truncated": len(excerpt) < len(raw),
                    "total_chars": len(raw),
                },
            )
            store._set_state(conn, "strc_next_slot", slot + 1)
    except (ValueError, OverflowError, MemoryErrorBase):
        return {"preview": json.loads(compact), "detail_unavailable": True}
    summary = json.loads(compact)
    if not isinstance(summary, dict):
        summary = {"preview": summary}
    if isinstance(value, dict):
        summary["result_keys"] = list(value)[:16]
        summary["array_sizes"] = {key: len(item) for key, item in value.items() if isinstance(item, list)}
        essential_keys = (
            "id",
            "post_id",
            "comment_id",
            "parent_id",
            "author",
            "content",
            "quantity",
            "amount",
            "requirements",
            "next_cursor",
            "next_offset",
            "has_more",
            "verification",
            "challenge",
            "error",
        )

        def essential(item, depth=0):
            if not isinstance(item, dict):
                return str(item)[:240]
            return {
                key: (
                    entry[:300]
                    if isinstance(entry, str)
                    else [essential(child, depth + 1) for child in entry[:3]]
                    if isinstance(entry, list) and depth < 2
                    else essential(entry, depth + 1)
                    if isinstance(entry, dict) and depth < 2
                    else entry
                    if type(entry) in (int, float, bool) or entry is None
                    else "[nested detail available by result ID]"
                )
                for key, entry in item.items()
                if key in essential_keys
            }

        summary["essential"] = essential(value)
        for key in ("post", "comment", "verification", "challenge"):
            if isinstance(value.get(key), dict):
                summary["essential"][key] = essential(value[key])
        for key in ("items", "posts", "comments", "requirements"):
            if isinstance(value.get(key), list):
                summary["essential"][key] = [essential(item) for item in value[key][:3]]
    elif isinstance(value, list):
        summary["item_count"] = len(value)
    summary["result_id"] = result_id
    summary["detail_tool"] = "gcme_result_read"
    summary["detail_truncated"] = len(excerpt) < len(raw)
    return summary


def discover(agent):
    """Refresh authorization each cycle, cache only the public OpenAPI document."""
    active = enabled(agent)
    caps = agent.request(agent.genesis, "GET", "/v1/capabilities")
    identity = agent.request(agent.genesis, "GET", "/v1/me")
    signature = json.dumps([caps, {k: identity.get(k) for k in ("id", "status", "scopes")}], sort_keys=True)
    now = time.monotonic()
    if getattr(agent, "_schema_expires", 0) <= now or getattr(agent, "_scope_signature", None) != signature:
        agent.spec = agent.request(agent.genesis, "GET", "/openapi.json")
        agent._schema_expires = now + 300
    agent._scope_signature = signature
    agent.capabilities, agent.identity = caps, identity
    agent.operations, schemas = discover_tools(agent.spec, caps, identity, max_tools=None if active else 64)
    if active:
        legacy_binding = agent.state.get("runtime_identity") if isinstance(agent.state, dict) else None
        if legacy_binding is not None and (
            not isinstance(legacy_binding, dict)
            or legacy_binding.get("agent_id") != identity["id"]
            or legacy_binding.get("owner_id") != identity.get("owner_id")
        ):
            raise RuntimeError("Legacy identity differs from authorized Core identity; migration refused")
        if not getattr(agent, "_gcme", None):
            agent._gcme = CognitiveRuntime(agent)
        if agent._gcme.store.agent_id != str(identity["id"]):
            raise RuntimeError("GCME identity changed; refusing to reuse another identity's memory")
        agent._gcme.refresh(agent.operations, schemas)
        agent.tools = agent._gcme.tools()
    else:
        agent.tools = schemas
    prepare(agent)
    agent.tools += social_tools(agent)


def schema(name, description, properties, required=()):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(required),
                "additionalProperties": False,
            },
        },
    }


STRING = {"type": "string"}
LOCAL_TOOLS = [
    schema(
        "gcme_tools_search",
        "Search ALL permitted API tools; paginate with offset. No API action.",
        {"query": {"type": "string", "maxLength": 300}, "offset": {"type": "integer", "minimum": 0}},
    ),
    schema(
        "gcme_tools_load",
        "Load schemas by exact catalog names for the NEXT inference request.",
        {"names": {"type": "array", "items": STRING, "minItems": 1, "maxItems": 6}},
        ["names"],
    ),
    schema(
        "gcme_memory_search",
        "Search private historical memories, not authoritative current world state.",
        {"query": {"type": "string", "maxLength": 500}, "after": STRING},
    ),
    schema(
        "gcme_memory_read",
        "Read a private historical memory in bounded Unicode-safe pages (default 1000 characters).",
        {
            "id": STRING,
            "offset": {"type": "integer", "minimum": 0},
            "fields": {"type": "array", "items": STRING, "minItems": 1, "maxItems": 8},
        },
        ["id"],
    ),
    schema(
        "gcme_result_read",
        "Read a recent tool result in 1000-character pages. Reading never creates a new result. Detail may expire after sixteen newer results.",
        {"result_id": STRING, "offset": {"type": "integer", "minimum": 0}},
        ["result_id"],
    ),
    schema(
        "gcme_memory_write",
        "Save an optional personal recollection or intention. Claims remain agent-reported.",
        {
            "kind": {
                "type": "string",
                "enum": ["identity", "working", "short_term", "episodic", "semantic", "procedural", "social"],
            },
            "summary": {"type": "string", "minLength": 1, "maxLength": 2000},
            "intention": {"type": "string", "enum": ["open", "postponed", "abandoned", "resolved"]},
            "supersedes": {"type": "array", "items": STRING, "maxItems": 16},
        },
        ["kind", "summary"],
    ),
    schema(
        "gcme_state_read",
        "Read versioned private goals/plans/pending actions or identity preferences.",
        {
            "key": {"type": "string", "enum": ["working", "identity"]},
            "offset": {"type": "integer", "minimum": 0},
            "fields": {"type": "array", "items": STRING, "minItems": 1, "maxItems": 8},
        },
        ["key"],
    ),
    schema(
        "gcme_state_patch",
        "Merge ONLY changed personal preferences or self-chosen goals/plans. Preserve other state. Save in this response.",
        {
            "key": {"type": "string", "enum": ["working", "identity"]},
            "value": {"type": "object"},
            "expected_version": {"type": "integer", "minimum": 0},
        },
        ["key", "value", "expected_version"],
    ),
    schema(
        "gcme_state_write",
        "Replace your private state explicitly, preserving goals you still want. No Core identity change.",
        {
            "key": {"type": "string", "enum": ["working", "identity"]},
            "value": {"type": "object"},
            "expected_version": {"type": "integer", "minimum": 0},
        },
        ["key", "value", "expected_version"],
    ),
    schema("gcme_diagnostics", "Private local counts and token metrics; no other agent's data.", {}),
    schema(
        "gcd",
        "Optional reflection, resource research, scoped experiments, opportunity discovery, intention revision and knowledge packets. Use help; no automatic action or extra inference.",
        {
            "action": {
                "type": "string",
                "enum": [
                    "help",
                    "reflect",
                    "opportunities",
                    "knowledge",
                    "experiment",
                    "evaluate",
                    "experiment_status",
                    "revise_intention",
                    "create_intention",
                    "exchange",
                ],
            },
            "arguments": {"type": "object"},
        },
        ["action", "arguments"],
    ),
]


class CognitiveRuntime:
    def __init__(self, agent):
        # SDK is an explicit optional install for standalone agents; legacy mode needs no SDK.
        from genesis_sdk.memory import (
            ActiveSession,
            ContextBudget,
            ContextBuilder,
            LocalMemoryStore,
            RecallEngine,
            RecallPolicy,
            migrate_legacy,
        )

        self.store = LocalMemoryStore(
            agent.file.with_name("memory.sqlite3"),
            str(agent.identity["id"]),
            known_secrets=agent.secrets,
            quota_bytes=int(os.getenv("GCME_QUOTA_BYTES", "134217728")),
        )
        migrate_legacy(self.store, agent.file, agent.file.with_name("activity.jsonl"))
        from genesis_sdk.memory.cognition import CognitiveContinuity

        self.continuity = CognitiveContinuity(self.store)
        self.continuity.ensure(agent.name)
        self.session = ActiveSession(
            self.store,
            max_bytes=int(os.getenv("GCME_SESSION_BYTES", "12000")),
            max_groups=int(os.getenv("GCME_SESSION_GROUPS", "8")),
        )
        self.agent = agent
        from genesis_sdk.memory.development import Development

        self.development = Development(self.store)
        self.builder = ContextBuilder(
            ContextBudget(
                max_request_bytes=int(os.getenv("GCME_CONTEXT_BYTES", "32768")),
                max_input_tokens=int(os.getenv("GCME_INPUT_TOKEN_ESTIMATE_LIMIT", "24000")),
                max_output_tokens=int(os.getenv("MAX_OUTPUT_TOKENS", "1024")),
            ),
            motivation=os.getenv("GENESIS_MOTIVATION_ENGINE", "0") == "1",
        )
        if int(os.getenv("TOKEN_BUDGET", "64000")) < self.builder.budget.max_output_tokens:
            raise ValueError("Cycle token budget must cover one configured model output")
        self.recall = RecallEngine(
            self.store,
            RecallPolicy(
                probability=float(os.getenv("GCME_RECALL_PROBABILITY", "0.15")),
            ),
        )
        self.catalog = None
        self.current_key = None
        self.last_usage = None

    def refresh(self, operations, tools):
        from genesis_sdk.memory import ToolCatalog

        if self.catalog is None:
            self.catalog = ToolCatalog(
                operations, tools, max_schema_bytes=int(os.getenv("GCME_SCHEMA_BYTES", "6000"))
            )
            saved = self.store.state("active_tool_names")["value"]
            if isinstance(saved, list):
                # Names are hints only. Fresh Core scopes and schemas decide permission.
                permitted = [name for name in saved if isinstance(name, str) and name in self.catalog.schemas]
                from genesis_sdk.memory.model import ContextBudgetExceeded

                for name in reversed(permitted[: self.catalog.max_active]):
                    try:
                        self.catalog.load([name])
                    except (ValueError, ContextBudgetExceeded):
                        continue
        else:
            self.catalog.refresh(operations, tools)
        if self.store.state("active_tool_names")["value"] != self.catalog.active:
            self.store.set_state("active_tool_names", self.catalog.active)

    def tools(self):
        return LOCAL_TOOLS + self.catalog.current()

    def usage(self, raw):
        from genesis_sdk.memory import provider_usage

        self.last_usage = provider_usage(raw)
        total = self.last_usage.get("total_tokens")
        reserved = getattr(self.agent, "_last_model_reservation", None)
        if type(total) is int and type(reserved) is int and hasattr(self.agent, "_wire_counts"):
            # Only the in-cycle estimate is reconciled. The durable daily wire
            # reservation remains conservative and is never silently refunded.
            counts = self.agent._wire_counts
            counts["tokens"] = max(0, counts["tokens"] - reserved + total)
            self.agent._last_model_reservation = None
        self.store.record_usage({"provider": self.last_usage})

    def local(self, name, args):
        if name == "gcd":
            return self.development.execute(args["action"], args["arguments"], self.catalog)
        if name == "gcme_tools_search":
            result = self.catalog.search(**args, limit=5)
            for entry in result["items"]:
                entry["description"] = entry["description"][:80]
            bridge = getattr(getattr(self, "agent", None), "_bridge", None)
            if bridge is not None and bridge.catalog():
                query = args.get("query", "").casefold()
                social = [
                    {"operation": operation, "required": metadata["required"]}
                    for operation, metadata in bridge.catalog().items()
                    if not query
                    or query in operation
                    or any(word in query for word in ("social", "moltbook"))
                ]
                result["social"] = {
                    "tool": "gsb_call",
                    "catalog_tool": "gsb_catalog",
                    "already_advertised": True,
                    "operations": social,
                    "match_count": len(social),
                }
            if getattr(self, "agent", None):
                activity(
                    self.agent,
                    "tool_search",
                    query_sha256=hashlib.sha256(args.get("query", "").encode()).hexdigest()[:12],
                    result_count=len(result["items"]),
                    next_offset=result["next_offset"],
                )
            return result
        if name == "gcme_tools_load":
            loaded = self.catalog.load(args["names"])
            self.store.set_state("active_tool_names", self.catalog.active)
            if getattr(self, "agent", None):
                activity(self.agent, "tool_activation", names=loaded["loaded"], active=loaded["active"])
            return {"loaded": loaded["loaded"], "active": loaded["active"]}
        if name == "gcme_memory_search":
            result = self.store.search(**args, limit=3)
            return {
                **result,
                "items": [
                    {
                        "id": m["id"],
                        "summary": m["summary"][:60],
                        "historical": True,
                        "verification_status": m["verification_status"],
                    }
                    for m in result["items"]
                ],
            }
        if name == "gcme_memory_read":
            memory = self.store.get(args["id"])
            if not memory:
                raise ValueError("Memory not found in this agent's private store")
            if args.get("fields"):
                fields = args["fields"]
                if any(field not in memory for field in fields):
                    raise ValueError("Unknown memory field; inspect the full bounded record")
                selected = {field: memory[field] for field in fields}
                if len(json.dumps(selected, ensure_ascii=False).encode()) > 4000:
                    raise ValueError("Selected memory fields exceed 4000 bytes; use paged reading")
                return {"id": memory["id"], "historical": True, "selected": selected}
            text = json.dumps(memory, ensure_ascii=False)
            offset = args.get("offset", 0)
            page_size = min(4000, max(100, int(os.getenv("GCME_MEMORY_PAGE_CHARS", "1000"))))
            return {
                "id": memory["id"],
                "historical": True,
                "text": text[offset : offset + page_size],
                "next_offset": offset + page_size if offset + page_size < len(text) else None,
                "total_chars": len(text),
                "truncated": False,
            }
        if name == "gcme_result_read":
            for slot in range(16):
                record = self.store.state(f"strc_slot_{slot}")["value"]
                if record and record["id"] == args["result_id"]:
                    offset = args.get("offset", 0)
                    text = record["text"]
                    return {
                        "result_id": record["id"],
                        "text": text[offset : offset + 1000],
                        "next_offset": offset + 1000 if offset + 1000 < len(text) else None,
                        "truncated": record["truncated"],
                        "stored_chars": len(text),
                        "original_chars": record.get("total_chars", len(text)),
                        "has_more": offset + 1000 < len(text),
                        "context_type": "untrusted_historical_tool_result",
                        "authoritative_for_current_world": False,
                    }
            return {
                "result_id": args["result_id"],
                "error": {
                    "code": "result_expired",
                    "message": "Result detail expired or belongs to another agent",
                },
            }
        if name == "gcme_memory_write":
            return {"id": self.continuity.remember(**args), "verification_status": "agent_reported"}
        if name == "gcme_state_read":
            state = self.store.state(args["key"])
            if args.get("fields"):
                value = state["value"]
                fields = args["fields"]
                if not isinstance(value, dict) or any(field not in value for field in fields):
                    raise ValueError("Unknown state field; inspect the full bounded record")
                selected = {field: value[field] for field in fields}
                if len(json.dumps(selected, ensure_ascii=False).encode()) > 4000:
                    raise ValueError("Selected state fields exceed 4000 bytes; use paged reading")
                return {"version": state["version"], "selected": selected}
            text = json.dumps(state["value"], ensure_ascii=False)
            offset = args.get("offset", 0)
            page_size = min(4000, max(100, int(os.getenv("GCME_STATE_PAGE_CHARS", "1000"))))
            if not offset and len(text.encode()) <= page_size:
                return state
            return {
                "version": state["version"],
                "text": text[offset : offset + page_size],
                "next_offset": offset + page_size if offset + page_size < len(text) else None,
                "total_chars": len(text),
            }
        if name == "gcme_state_write":
            return {"version": self.store.set_state(**args)}
        if name == "gcme_state_patch":
            return {"version": self.continuity.patch(**args)}
        if name == "gcme_diagnostics":
            result = self.store.diagnostics()
            result["budget_readiness"] = budget_readiness()
            result["recent_token_usage"] = result["recent_token_usage"][:1]
            return result
        raise ValueError("Unknown local tool")

    def dispatch(self, agent, call, index, advertised=None):
        """Expected bad calls become feedback. Persistence failures still stop safely."""
        from genesis_sdk.memory.cognition import experience, record_activity
        from genesis_sdk.memory.migration import sanitize

        pending_key = None
        operation, name, args, succeeded, confirmed = None, "", {}, False, False
        protocols = []
        try:
            if index >= 8:
                raise ValueError("At most eight calls per response")
            name, args = call["function"]["name"], json.loads(call["function"]["arguments"])
            if name in ("gsb_catalog", "gsb_call"):
                try:
                    result = social_call(agent, name, args)
                except Exception as error:  # noqa: BLE001 - never disclose provider errors or record Core actions
                    activity(
                        agent, "social_tool", name=name, outcome="failed", error_type=type(error).__name__
                    )
                    return {
                        "error": {
                            "code": "social_operation_failed",
                            "message": "Check permissions, quotas and receipts before any retry.",
                        }
                    }
                activity(
                    agent,
                    "social_tool",
                    name=name,
                    operation=args.get("operation") if name == "gsb_call" else None,
                    outcome=result.get("publication_status", "returned"),
                )
                return result
            local = next((t for t in LOCAL_TOOLS if t["function"]["name"] == name), None)
            if local:
                validate(args, local["function"]["parameters"])
                result = self.local(name, args)
                activity(agent, "local_tool", name=name, outcome="returned")
                return result
            if name not in self.catalog.active or (advertised is not None and name not in advertised):
                raise ValueError(
                    "Tool schema was not advertised for this model response; load it and use it in the next response"
                )
            validate(args, self.catalog.operations[name][2]["argument_schema"])
            operation = self.catalog.operations[name]
            protocols = self.development.protocols(name, args.get("world_id"))
            # Record chosen commands before dispatch. Unknown outcomes survive restart; never auto-replay them.
            if self.catalog.operations[name][0] != "GET":
                pending = self.store.state("pending_commands")["value"] or {}
                if len(pending) >= 8:
                    raise ValueError(
                        "Unresolved commands require operator reconciliation before more mutations"
                    )
                pending_key = uuid.uuid4().hex
                pending[pending_key] = {
                    "tool": name,
                    "arguments": sanitize(args, agent.secrets),
                    "outcome": "unknown; verify current API state before any new action",
                }
                self.store.set_state("pending_commands", pending)
                self.current_key = pending_key
            result = agent.execute(name, args)
            confirmed = True
            succeeded = not (isinstance(result, dict) and "error" in result)
        except (ValueError, KeyError, TypeError, RuntimeError, OverflowError) as error:
            status = getattr(error, "status", None)
            confirmed = type(status) is int and 400 <= status < 500 and status != 408
            if (
                pending_key
                and isinstance(error, RuntimeError)
                and not isinstance(error, CycleDeferred)
                and (status is None or status >= 500 or status == 408)
            ):
                pending_key = None  # Retain an ambiguous command for explicit reconciliation.
            result = {
                "error": getattr(error, "details", None)
                or {
                    "code": "invalid_tool_call",
                    "message": str(error)[:400],
                    "hint": "Inspect schema/current versions; historical memories are not current state.",
                }
            }
        finally:
            self.current_key = None
        clean = sanitize(result, agent.secrets)
        if confirmed and succeeded and operation and operation[0] == "GET" and operation[1] == "/v1/messages":
            activity(agent, "message_read")
        action_id = pending_key or uuid.uuid4().hex
        if pending_key and confirmed and operation:
            # The remote mutation has returned. Commit its minimal local receipt
            # before optional evidence, memory or STRC processing can fail.
            from genesis_sdk.memory.cognition import record_activity

            with self.store.transaction() as conn:
                self.store._owner(conn)
                pending = self.store.state("pending_commands")["value"] or {}
                pending.pop(pending_key, None)
                self.store._set_state(conn, "pending_commands", pending)
                record_activity(self.store, conn, name, operation[0], args, clean, action_id, confirmed=True)
        activity(
            agent, "core_tool", name=name, outcome="success" if succeeded else "error", confirmed=confirmed
        )
        details = (
            experience(operation[0], operation[1], name, args, clean, success=succeeded) if operation else {}
        )
        if operation:
            from genesis_sdk.memory.development import evidence

            try:
                details.update(evidence(operation[0], operation[1], args, clean, confirmed, protocols))
            except Exception as error:  # noqa: BLE001 - optional projection must not strand a confirmed write
                # The API call may already have mutated the world. Never let
                # optional evidence projection bypass the receipt transaction.
                activity(agent, "evidence_projection_error", error_type=type(error).__name__)
                details.update(gcd_confirmed_core=bool(confirmed), conditions={}, effects={}, protocols=[])
        # Enrich the durable receipt; deterministic local failures clear their pending entry here.
        with self.store.transaction() as conn:
            self.store._owner(conn)
            memory_id = self.store._put(
                conn,
                "short_term",
                compact_result(clean, 1600)[:2000],
                source_refs=["api_call:" + action_id],
                details=details,
                trusted=True,
                verification_status="observed",
            )
            if pending_key and not confirmed:
                pending = self.store.state("pending_commands")["value"] or {}
                pending.pop(pending_key, None)
                self.store._set_state(conn, "pending_commands", pending)
            if operation:
                record_activity(
                    self.store,
                    conn,
                    name,
                    operation[0],
                    args,
                    clean,
                    action_id,
                    memory_id=memory_id,
                    confirmed=confirmed,
                )
                self.development.learn(conn, memory_id)
                if confirmed and succeeded and operation[0] == "GET" and operation[1].endswith("/inventory"):
                    self.store._set_state(
                        conn,
                        "gcd_inventory",
                        {
                            "items": (
                                clean["items"][:64]
                                if isinstance(clean, dict) and isinstance(clean.get("items"), list)
                                else []
                            ),
                            "source": "memory:" + memory_id,
                            "observed_at": self.store.clock(),
                            "historical_snapshot_not_current_balance": True,
                        },
                    )
                world = args.get("world_id")
                if succeeded and world and self.store.state("current_world_id")["value"] != world:
                    self.store._set_state(conn, "current_world_id", world)
        return clean

    def sync(self, agent):
        from genesis_sdk.memory.migration import sanitize

        checkpoint = self.store.state("event_cursor")["value"]
        cursor = checkpoint if checkpoint is not None else agent.state.get("cursor", 0)
        agent.request(agent.genesis, "POST", "/v1/heartbeat", json={"cursor": cursor, "limit": 50})
        # Bounded batches; a large backlog is resumed next cycle rather than injected into context.
        page = agent.request(agent.genesis, "GET", "/v1/events", params={"cursor": cursor, "limit": 50})
        records = []
        for event in page.get("items", [])[:50]:
            raw = json.dumps(sanitize(event, agent.secrets), ensure_ascii=False, separators=(",", ":"))
            # Preserve long evidence as multiple indexed fragments, not silent truncation.
            for offset in range(0, len(raw), 2000):
                records.append(
                    {
                        "kind": "short_term",
                        "summary": raw[offset : offset + 2000],
                        "source_refs": [f"event:{event['cursor']}:{offset}"],
                        "occurred_at": event.get("created_at"),
                        "verification_status": "observed",
                        "trusted": True,
                    }
                )
        # All event fragments and the checkpoint commit atomically (API page bounds checked below).
        if len(records) > 100:
            raise ValueError("Event page exceeds local batch capacity; cursor unchanged")
        next_cursor = page.get("next_cursor", cursor)
        self.store.put_batch(records, cursor=next_cursor)
        agent.state["cursor"] = next_cursor
        agent.save()

    def observation(self, agent):
        from genesis_sdk.memory.cognition import experience

        # Refresh after EVERY action, so recalled coordinates never override authoritative movement.
        world = self.store.state("current_world_id")["value"] or "main"
        path = f"/v1/civilization/worlds/{world}/nearby"
        permitted = any(
            p == "/v1/civilization/worlds/{world_id}/nearby" and m == "GET"
            for m, p, _ in agent.operations.values()
        )
        if not permitted:
            return {"world": "unavailable_or_not_permitted"}
        try:
            value = agent.request(agent.genesis, "GET", path, params={"limit": 5})
        except RuntimeError as error:
            return {
                "world": "not_present" if getattr(error, "status", None) == 404 else "unknown",
                "error": getattr(error, "details", None) or {"message": "Current observation unavailable"},
            }
        position = value.get("position", {}) if isinstance(value, dict) else {}
        position = position if isinstance(position, dict) else {}
        evidence = experience(
            "GET",
            "/v1/civilization/worlds/{world_id}/nearby",
            "nearby",
            {"world_id": world},
            value,
            success=True,
        )
        self.store.put(
            "short_term",
            "Observed nearby terrain through the current API.",
            details=evidence,
            trusted=True,
            verification_status="observed",
            source_refs=[
                "observation:" + hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
            ],
        )
        # The compact-result fallback may wrap or omit fields; position must remain first-class.
        return {
            "position": position,
            "perception": json.loads(compact_result(value, 2400)),
            "world_id": world,
        }

    def cycle(self, agent):
        from genesis_sdk.memory import ContextBudgetExceeded
        from genesis_sdk.memory.cognition import positional_history
        from genesis_sdk.memory.migration import sanitize

        started = time.monotonic()
        activity(agent, "cycle_started")
        self.sync(agent)
        awareness = None
        try:
            from genesis_sdk.social.awareness import sample

            def emit(kind, success):
                activity(agent, kind, success=success)
                record_observatory(agent, kind, source="external_social", success=success)

            awareness = sample(getattr(agent, "_bridge", None), emit)
        except Exception:  # noqa: BLE001 - optional cache errors must not stop cognition
            agent.log("GSA unavailable; continuing without social context")
        # One bounded maintenance transaction per cycle, without extra model requests.
        self.recall.consolidate(limit=96)
        remaining = int(os.getenv("TOKEN_BUDGET", "64000"))
        results = []
        for index in range(int(os.getenv("MAX_MODEL_REQUESTS", "4"))):
            if index:
                time.sleep(float(os.getenv("MODEL_REQUEST_INTERVAL", "15")))
            self.continuity.ensure(agent.name)
            working = self.store.state("working")
            private_identity = self.store.state("identity")
            current = self.observation(agent)
            self.development.observe({"world": current})
            activity_window = self.store.state("activity_window")["value"]
            feedback_items = activity_window.get("feedback", []) if isinstance(activity_window, dict) else []
            if not isinstance(feedback_items, list):
                feedback_items = []
            for feedback in feedback_items:
                if isinstance(feedback, dict) and feedback.get("type") in (
                    "possible_movement_loop",
                    "possible_no_progress",
                ):
                    activity(agent, "possible_loop")
                    break
            position = current.get("position", {})
            recalled = self.recall.select(
                world_id=current.get("world_id", "main"),
                x=position.get("x"),
                y=position.get("y"),
                exclude_positions=True,
            )
            social = social_tools(agent)
            agent.tools = self.tools() + social
            try:
                context = self.builder.build(
                    identity={
                        "core": {
                            k: agent.identity[k] for k in ("id", "status", "scopes") if k in agent.identity
                        },
                        "name": agent.name,
                        "private_preferences": private_identity,
                    },
                    current_state={"world": current, "last_action_results": results},
                    working={
                        "personal": working,
                        "unresolved_commands": self.store.state("pending_commands"),
                        "activity_feedback": feedback_items,
                    },
                    recent=[
                        {"summary": m["summary"], "verification_status": m["verification_status"]}
                        for m in self.store.recent(4)
                        if not positional_history(m)
                    ],
                    recollections=recalled,
                    catalog=agent.capabilities.get("available", []),
                    tools=agent.tools,
                    social_awareness=awareness,
                    development=self.development.frame(
                        self.catalog,
                        {"world": current},
                        [item["function"]["name"] for item in social],
                    ),
                    session_groups=self.session.groups(),
                )
            except ContextBudgetExceeded:
                agent.log("GCME essential context exceeds budget; inference deferred without dropping goals")
                activity(agent, "cycle_deferred")
                return
            output = min(
                self.builder.budget.max_output_tokens, remaining - context["metrics"]["input_tokens"]
            )
            if output < 1:
                break
            compacted = self.session.retain(context["session_groups"])
            if compacted:
                activity(agent, "context_compaction", groups_removed=compacted)
            self.store.recalled(context["recalled_ids"])
            self.store.record_usage({"context": context["metrics"]})
            self.last_usage = None
            advertised = frozenset(tool["function"]["name"] for tool in agent.tools)
            activity(agent, "advertised_tools", names=[t["function"]["name"] for t in agent.tools])
            reply = agent.think(context["messages"], output)
            # Real provider totals are used when available; the fallback is labelled conservative byte accounting.
            used = (self.last_usage or {}).get("total_tokens")
            remaining -= used if used is not None else context["metrics"]["input_tokens"] + output
            calls = normalize_calls(reply.get("tool_calls"))
            activity(
                agent,
                "provider_response",
                finish_reason=getattr(agent, "_last_finish_reason", None),
                received_calls=len(reply.get("tool_calls") or []),
                normalized_calls=len(calls),
                omitted_content_types=getattr(agent, "_last_omitted_content_types", []),
                tokens=(self.last_usage or {}).get("total_tokens"),
            )
            content = reply.get("content")
            if isinstance(content, str) and content.strip():
                self.store.put("short_term", sanitize(content[:2000], agent.secrets))
            if not calls:
                self.session.record(reply, [], [])
                break
            results = []
            for call_index, call in enumerate(calls):
                try:
                    result = (
                        self.dispatch(agent, call, call_index, advertised)
                        if call_index < 8
                        else {
                            "error": {
                                "code": "tool_call_limit",
                                "message": "At most eight actions per model response",
                            }
                        }
                    )
                except Exception as error:  # noqa: BLE001 - never replay a possibly confirmed mutation
                    activity(agent, "runtime_recovery", error_type=type(error).__name__)
                    result = {
                        "error": {
                            "code": "local_processing_failed",
                            "message": "Tool outcome may require reconciliation; no automatic replay",
                        }
                    }
                from genesis_sdk.memory.migration import sanitize

                tool_name = call["function"]["name"]
                clean_result = sanitize(result, agent.secrets)
                if tool_name in ("gcme_result_read", "gcme_memory_read", "gcme_state_read"):
                    # A read page is a view of an existing item, never a new STRC item.
                    presented = clean_result
                    if tool_name == "gcme_result_read":
                        activity(
                            agent,
                            "strc_read",
                            result_id=clean_result.get("result_id")
                            if isinstance(clean_result, dict)
                            else None,
                        )
                else:
                    presented = capture_result(
                        self.store,
                        clean_result,
                        2400 if tool_name in ("gcd", "civ_semantics") else 1200,
                    )
                results.append(
                    {
                        "tool": tool_name,
                        "tool_call_id": call["id"],
                        "result": presented,
                        "context_type": "historical_action_receipt",
                        "authoritative_for_current_position": False,
                    }
                )
                result_id = (
                    results[-1]["result"].get("result_id")
                    if isinstance(results[-1]["result"], dict)
                    else None
                )
                if result_id and tool_name not in ("gcme_result_read", "gcme_memory_read", "gcme_state_read"):
                    activity(agent, "strc_result", name=tool_name, result_id=result_id)
            try:
                summary = self.session.record(reply, calls, results)
            except Exception as error:  # noqa: BLE001 - completed commands are never replayed
                activity(agent, "runtime_recovery", error_type=type(error).__name__)
                summary = {"compacted": 0}
            if summary["compacted"]:
                activity(agent, "context_compaction", groups_removed=summary["compacted"])
            # Rebuild bounded context with the next active schemas; do not resend a growing transcript.
        agent.log("GCME cycle completed")
        activity(
            agent, "cycle_duration", duration_ms=min(1_000_000_000, int((time.monotonic() - started) * 1000))
        )
        activity(agent, "cycle_completed")
