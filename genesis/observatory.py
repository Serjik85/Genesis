"""Read-only world history plus bounded, explicitly unverified agent telemetry.

Core events stay authoritative in the existing events table. No observer query
changes an agent, its memory, or a world command.
"""

import base64
import binascii
import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query, Request
from fastapi.security import HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from genesis.app import access, bearer
from genesis.public import EVENT_VISIBLE, VISIBLE
from genesis.security import authenticate, charge_storage

SOURCE = Literal["core", "agent_telemetry", "external_social"]
LEVEL = Literal["critical", "high", "medium", "low", "routine"]
CATEGORY = Literal[
    "movement",
    "resources",
    "production",
    "knowledge",
    "trade",
    "society",
    "interaction",
    "identity",
    "tools",
    "cognition",
    "provider",
    "availability",
    "social_external",
    "other",
]
TELEMETRY_KINDS = frozenset(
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
TOOL_KINDS = {"tool_searched", "tool_loaded", "tool_called", "tool_failed"}
PROVIDER_KINDS = {"provider_request", "provider_error", "provider_latency_ms", "model_tokens"}
SOCIAL_KINDS = {kind for kind in TELEMETRY_KINDS if kind.startswith("social_")}
AGENT_ID = re.compile(r"^[0-9a-f]{32}$")
SECRET = re.compile(
    r"(?:gn_[A-Za-z0-9_-]{20,}|nvapi-[A-Za-z0-9_-]{16,}|sk-[A-Za-z0-9_-]{16,}|moltbook_[A-Za-z0-9_-]{16,})"
)


class TelemetryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1]
    event_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,80}$")
    source: Literal["agent_telemetry", "external_social"]
    kind: str = Field(max_length=40)
    occurred_at: datetime
    world_id: str | None = Field(None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    success: bool | None = None
    value: int | None = Field(None, ge=0, le=1_000_000_000)
    reference: str | None = Field(None, max_length=128, pattern=r"^[A-Za-z0-9_:-]+$")


class TelemetryBatch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    items: list[TelemetryItem] = Field(min_length=1, max_length=20)


def telemetry_class(kind):
    if kind in SOCIAL_KINDS:
        significant = {
            "social_post_published",
            "social_comment_published",
            "social_verified",
            "social_verification_pending",
        }
        return "social_external", "medium" if kind in significant else "routine"
    if kind in TOOL_KINDS:
        return "tools", "low" if kind == "tool_failed" else "routine"
    if kind in PROVIDER_KINDS:
        return "provider", "medium" if kind == "provider_error" else "routine"
    if kind in ("possible_loop", "repeated_action"):
        return "cognition", "medium"  # Diagnostic hypothesis, never established behavior.
    if kind in ("cognitive_state_updated", "context_compacted", "strc_created", "strc_read"):
        return "cognition", "low"
    if kind == "runtime_recovered":
        return "availability", "medium"
    if kind == "message_read":
        return "interaction", "low"
    return "availability", "low" if kind == "agent_offline" else "routine"


def validate_item(item):
    if any(SECRET.search(value) for value in (item.event_id, item.world_id, item.reference) if value):
        raise HTTPException(422, "Credential-like telemetry identifier rejected")
    if item.kind not in TELEMETRY_KINDS:
        raise HTTPException(422, "Unsupported telemetry kind")
    if (item.kind in SOCIAL_KINDS) != (item.source == "external_social"):
        raise HTTPException(422, "Social kind and source must agree")
    if item.occurred_at.tzinfo is None or item.occurred_at > datetime.now(UTC) + timedelta(minutes=5):
        raise HTTPException(422, "Telemetry timestamp must be timezone-aware and not in the future")
    if item.kind in ("model_tokens", "provider_latency_ms") and item.value is None:
        raise HTTPException(422, "Measured value required")
    if (
        item.kind in {"social_post_published", "social_comment_published", "social_verified"}
        and not item.reference
    ):
        raise HTTPException(422, "External receipt reference required")


def fingerprint(item):
    return hashlib.sha256(
        json.dumps(item.model_dump(mode="json"), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def filters(
    start: datetime | None = None,
    end: datetime | None = None,
    agent_id: Annotated[list[str] | None, Query()] = None,
    category: CATEGORY | None = None,
    importance: LEVEL | None = None,
    world_id: Annotated[str | None, Query(max_length=64)] = None,
    source: SOURCE | None = None,
    success: bool | None = None,
):
    if (start and start.tzinfo is None) or (end and end.tzinfo is None) or (start and end and start > end):
        raise HTTPException(422, "Use timezone-aware start/end with start <= end")
    if agent_id and (len(agent_id) > 16 or any(not AGENT_ID.fullmatch(key) for key in agent_id)):
        raise HTTPException(422, "At most 16 valid agent IDs are allowed")
    if world_id and not re.fullmatch(r"[A-Za-z0-9_-]+", world_id):
        raise HTTPException(422, "Invalid world ID")
    return {
        "start": start,
        "end": end,
        "agents": sorted(set(agent_id or [])),
        "category": category,
        "importance": importance,
        "world_id": world_id,
        "source": source,
        "success": success,
    }


def filter_hash(selection, owner):
    payload = {
        key: value.isoformat() if isinstance(value, datetime) else value for key, value in selection.items()
    }
    return hashlib.sha256(json.dumps([payload, owner], sort_keys=True).encode()).hexdigest()[:20]


def encode_cursor(core_head, telemetry_head, row, digest):
    value = [
        1,
        core_head,
        telemetry_head,
        row["sort_at"].isoformat(),
        row["source_order"],
        row["source_id"],
        digest,
    ]
    return base64.urlsafe_b64encode(json.dumps(value, separators=(",", ":")).encode()).decode().rstrip("=")


def decode_cursor(token, digest, core_head, telemetry_head):
    if not token:
        return core_head, telemetry_head, None
    if len(token) > 320:
        raise HTTPException(422, "Invalid Observatory cursor")
    try:
        value = json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4)))
        if (
            not isinstance(value, list)
            or len(value) != 7
            or value[0] != 1
            or type(value[1]) is not int
            or type(value[2]) is not int
            or type(value[4]) is not int
            or type(value[5]) is not int
            or value[6] != digest
            or value[1] > core_head
            or value[2] > telemetry_head
            or value[1] < 0
            or value[2] < 0
            or value[4] not in (0, 1)
            or value[5] < 0
        ):
            raise ValueError
        when = datetime.fromisoformat(value[3])
        if when.tzinfo is None:
            raise ValueError
        return value[1], value[2], (when, value[4], value[5])
    except (ValueError, TypeError, KeyError, UnicodeDecodeError, binascii.Error):
        raise HTTPException(422, "Invalid or mismatched Observatory cursor") from None


def heads(conn):
    core = conn.execute("SELECT cursor FROM stream_head WHERE id=1").fetchone()["cursor"]
    telemetry = conn.execute("SELECT coalesce(max(id),0) AS id FROM observatory_telemetry").fetchone()["id"]
    return core, telemetry


def base_sql(public, owner, core_head, telemetry_head):
    visibility = EVENT_VISIBLE if public else "a.owner_id=%s"
    parameters = [core_head] + ([] if public else [owner])
    core = f"""SELECT oc.cursor AS source_id, 0 AS source_order, oc.occurred_at AS sort_at,
        oc.occurred_at AS event_at, 'core'::text AS source, oc.agent_id,a.name AS agent_name,oc.kind,
        oc.category, oc.importance, oc.world_id, true AS success, oc.target,
        oc.x, oc.y, null::bigint AS value, null::text AS reference,
        'core_confirmed'::text AS verification, 'core:'||oc.cursor AS source_ref
        FROM observatory_core oc JOIN events e ON e.cursor=oc.cursor
        JOIN agents a ON a.id=oc.agent_id
        WHERE oc.cursor<=%s AND {visibility}"""
    if public:
        return core, parameters
    telemetry = """SELECT t.id AS source_id, 1 AS source_order, t.received_at AS sort_at,
        t.occurred_at AS event_at, t.source, t.agent_id,ta.name AS agent_name,t.kind,
        t.category, t.importance, t.world_id, t.success,
        null::text AS target, null::integer AS x, null::integer AS y,
        t.value, t.reference, t.verification, 'telemetry:'||t.id AS source_ref
        FROM observatory_telemetry t JOIN agents ta ON ta.id=t.agent_id
        WHERE t.id<=%s AND t.owner_id=%s"""
    return core + " UNION ALL " + telemetry, parameters + [telemetry_head, owner]


def predicate(selection, *, after=None, newest=False):
    agents = selection["agents"] or None
    terms = [
        "(%s::timestamptz IS NULL OR event_at >= %s::timestamptz)",
        "(%s::timestamptz IS NULL OR event_at <= %s::timestamptz)",
        "(%s::text[] IS NULL OR agent_id=ANY(%s::text[]))",
        "(%s::text IS NULL OR category=%s)",
        "(%s::text IS NULL OR importance=%s)",
        "(%s::text IS NULL OR world_id=%s)",
        "(%s::text IS NULL OR source=%s)",
        "(%s::boolean IS NULL OR success=%s)",
    ]
    values = []
    for item in (
        selection["start"],
        selection["end"],
        agents,
        selection["category"],
        selection["importance"],
        selection["world_id"],
        selection["source"],
        selection["success"],
    ):
        values.extend((item, item))
    if after:
        comparison = "<" if newest else ">"
        terms.append(f"(sort_at,source_order,source_id){comparison}(%s::timestamptz,%s::integer,%s::bigint)")
        values.extend(after)
    return " AND ".join(terms), values


def timeline(conn, selection, owner, cursor, limit, *, highlights=False, newest=False):
    public = owner is None
    if public and selection["source"] not in (None, "core"):
        raise HTTPException(403, "Agent and social telemetry is owner-private")
    current_core, current_telemetry = heads(conn)
    digest = filter_hash(selection, [owner, "highlights" if highlights else "events", newest])
    core_head, telemetry_head, after = decode_cursor(cursor, digest, current_core, current_telemetry)
    source, args = base_sql(public, owner, core_head, telemetry_head)
    where, selection_args = predicate(selection, after=after, newest=newest)
    extra = (
        " AND (importance IN ('critical','high') OR "
        "(importance='medium' AND category IN ('production','trade','society','interaction')) OR "
        "(source<>'core' AND kind IN ('possible_loop','repeated_action',"
        "'provider_error','social_post_published','social_comment_published','social_verified')))"
        if highlights
        else ""
    )
    direction = "DESC" if newest else "ASC"
    rows = conn.execute(
        f"SELECT * FROM ({source}) records WHERE {where}{extra} "
        f"ORDER BY sort_at {direction},source_order {direction},source_id {direction} LIMIT %s",
        (*args, *selection_args, limit + 1),
    ).fetchall()
    page = rows[:limit]
    return {
        "items": page,
        "next_cursor": encode_cursor(core_head, telemetry_head, page[-1], digest)
        if len(rows) > limit
        else None,
        "snapshot": {"core_cursor": core_head, "telemetry_id": telemetry_head},
        "order": "ingestion_time_desc" if newest else "ingestion_time",
        "telemetry_is_not_core_authority": True,
    }


def statistics(conn, selection, owner):
    public = owner is None
    if public and selection["source"] not in (None, "core"):
        raise HTTPException(403, "Agent and social telemetry is owner-private")
    core_head, telemetry_head = heads(conn)
    source, args = base_sql(public, owner, core_head, telemetry_head)
    where, selection_args = predicate(selection)
    rows = conn.execute(
        f"SELECT source,category,importance,success,count(*) AS events,coalesce(sum(value),0) AS measured_total "
        f"FROM ({source}) records WHERE {where} "
        "GROUP BY source,category,importance,success ORDER BY source,category,importance,success",
        (*args, *selection_args),
    ).fetchall()
    return {
        "groups": rows,
        "total": sum(row["events"] for row in rows),
        "routine_aggregated": True,
        "snapshot": {"core_cursor": core_head, "telemetry_id": telemetry_head},
        "coverage": coverage(conn, owner),
        "telemetry_is_not_core_authority": True,
    }


def coverage(conn, owner):
    core_condition = (
        "WHERE " + EVENT_VISIBLE
        if owner is None
        else "JOIN agents owner_agent ON owner_agent.id=e.actor WHERE owner_agent.owner_id=%s"
    )
    core = conn.execute(
        "SELECT min(e.created_at) AS earliest,max(e.created_at) AS latest,count(*) AS events "
        "FROM events e " + core_condition,
        () if owner is None else (owner,),
    ).fetchone()
    telemetry = None
    if owner is not None:
        telemetry = conn.execute(
            "SELECT min(occurred_at) AS earliest,max(occurred_at) AS latest,count(*) AS events "
            "FROM observatory_telemetry WHERE owner_id=%s",
            (owner,),
        ).fetchone()
    return {
        "core": core,
        "agent_telemetry": telemetry,
        "before_first_core_event": "unknown_not_zero",
        "before_first_telemetry": "unknown_not_zero",
        "failed_actions_without_core_events": "not_inferable_from_core_log",
    }


def route_page(conn, selection, owner, after, limit):
    if selection["source"] not in (None, "core"):
        raise HTTPException(403 if owner is None else 422, "Routes have Core provenance only")
    if selection["category"] not in (None, "movement") or selection["success"] is False:
        return {"items": [], "next_cursor": None, "source": "core"}
    public = owner is None
    visibility = EVENT_VISIBLE if public else "a.owner_id=%s"
    args = [after, *([] if public else [owner])]
    agents = selection["agents"] or None
    rows = conn.execute(
        f"""SELECT ca.cursor,ca.world_id,ca.agent_id,ca.x,ca.y,ca.version,
           e.created_at AS occurred_at,e.kind,oc.importance,'core:'||ca.cursor AS source_ref
           FROM civ_actions ca JOIN events e ON e.cursor=ca.cursor
           JOIN observatory_core oc ON oc.cursor=e.cursor JOIN agents a ON a.id=e.actor
           WHERE ca.cursor>%s AND {visibility}
           AND (%s::timestamptz IS NULL OR e.created_at >= %s::timestamptz)
           AND (%s::timestamptz IS NULL OR e.created_at <= %s::timestamptz)
           AND (%s::text[] IS NULL OR ca.agent_id=ANY(%s::text[]))
           AND (%s::text IS NULL OR ca.world_id=%s)
           AND (%s::text IS NULL OR oc.importance=%s)
           ORDER BY ca.cursor LIMIT %s""",
        (
            *args,
            selection["start"],
            selection["start"],
            selection["end"],
            selection["end"],
            agents,
            agents,
            selection["world_id"],
            selection["world_id"],
            selection["importance"],
            selection["importance"],
            limit + 1,
        ),
    ).fetchall()
    page = rows[:limit]
    return {
        "items": page,
        "next_cursor": page[-1]["cursor"] if len(rows) > limit else None,
        "source": "core",
        "historical_positions_not_current_state": True,
    }


def report_data(conn, selection, owner, *, period=None, since=None):
    """One read-only PostgreSQL snapshot; all claims retain Core/telemetry references."""
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    if period:
        now = datetime.now(UTC)
        durations = {"hour": 1, "six_hours": 6, "day": 24, "week": 168}
        if period in durations:
            selection = {**selection, "start": now - timedelta(hours=durations[period]), "end": now}
        elif period == "cycle" and owner is not None:
            latest = conn.execute(
                "SELECT max(occurred_at) AS started FROM observatory_telemetry "
                "WHERE owner_id=%s AND kind='cycle_started' "
                "AND (%s::text[] IS NULL OR agent_id=ANY(%s::text[]))",
                (owner, selection["agents"] or None, selection["agents"] or None),
            ).fetchone()["started"]
            if latest is None:
                raise HTTPException(422, "No reported cycle start is available")
            selection = {**selection, "start": latest, "end": now}
        elif period == "since_previous" and owner is not None and since is not None:
            if since.tzinfo is None:
                raise HTTPException(422, "Since timestamp must include a timezone")
            selection = {**selection, "start": since, "end": now}
        else:
            raise HTTPException(422, "Unsupported period or missing owner-authorized cycle/since timestamp")
    start, end = selection["start"], selection["end"]
    if start is None or end is None or start > end or end - start > timedelta(days=366):
        raise HTTPException(422, "Report requires start/end within 366 days")
    if owner is None and selection["source"] not in (None, "core"):
        raise HTTPException(403, "Agent and social telemetry is owner-private")
    core_head, telemetry_head = heads(conn)
    source, args = base_sql(owner is None, owner, core_head, telemetry_head)
    where, params = predicate(selection)
    records = f"({source}) records WHERE {where}"
    values = (*args, *params)
    totals = conn.execute(
        f"SELECT source,category,importance,success,count(*) AS events,"
        f"coalesce(sum(value),0) AS measured_total,min(source_ref) AS evidence_ref "
        f"FROM {records} GROUP BY source,category,importance,success "
        "ORDER BY source,category,importance,success",
        values,
    ).fetchall()
    kinds = conn.execute(
        f"SELECT agent_id,source,kind,category,success,count(*) AS events,"
        f"coalesce(sum(value),0) AS measured_total,"
        f"min(source_ref) AS evidence_ref FROM {records} "
        "GROUP BY agent_id,source,kind,category,success "
        "ORDER BY events DESC,agent_id,source,kind LIMIT 501",
        values,
    ).fetchall()
    importance_order = "CASE importance WHEN 'critical' THEN 0 WHEN 'high' THEN 1 ELSE 2 END"
    interesting = conn.execute(
        f"SELECT agent_id,agent_name,source,kind,category,importance,event_at,world_id,x,y,"
        f"source_ref,verification,success,target,reference FROM {records} "
        f"AND importance IN ('critical','high','medium') "
        f"ORDER BY {importance_order},event_at DESC,source_id DESC LIMIT 50",
        values,
    ).fetchall()
    grain = "hour" if end - start <= timedelta(days=8) else "day"
    buckets = conn.execute(
        f"SELECT date_trunc(%s,event_at) AS bucket,agent_id,source,count(*) AS events "
        f"FROM {records} GROUP BY 1,agent_id,source ORDER BY 1,agent_id,source LIMIT 1201",
        (grain, *values),
    ).fetchall()
    visibility = EVENT_VISIBLE if owner is None else "a.owner_id=%s"
    route_args = [start, end]
    if owner is not None:
        route_args.append(owner)
    route_args.extend(
        (
            selection["agents"] or None,
            selection["agents"] or None,
            selection["world_id"],
            selection["world_id"],
        )
    )
    routes = []
    if (
        selection["source"] in (None, "core")
        and selection["category"] in (None, "movement")
        and selection["success"] is not False
    ):
        routes = conn.execute(
            f"""SELECT ca.agent_id,ca.world_id,count(*) AS positions,
          count(DISTINCT (ca.x,ca.y)) AS visited_coordinates,
          min(ca.cursor) AS first_cursor,max(ca.cursor) AS last_cursor
          FROM civ_actions ca JOIN events e ON e.cursor=ca.cursor
          JOIN agents a ON a.id=e.actor WHERE e.created_at BETWEEN %s AND %s
          AND {visibility} AND (%s::text[] IS NULL OR ca.agent_id=ANY(%s::text[]))
          AND (%s::text IS NULL OR ca.world_id=%s)
          GROUP BY ca.agent_id,ca.world_id ORDER BY ca.agent_id,ca.world_id LIMIT 501""",
            tuple(route_args),
        ).fetchall()
    route_cursors = [
        cursor for route in routes[:500] for cursor in (route["first_cursor"], route["last_cursor"])
    ]
    endpoints = {}
    if route_cursors:
        endpoints = {
            row["cursor"]: row
            for row in conn.execute(
                "SELECT cursor,x,y FROM civ_actions WHERE cursor=ANY(%s)", (route_cursors,)
            ).fetchall()
        }
    for route in routes:
        route["start_position"] = endpoints.get(route["first_cursor"])
        route["end_position"] = endpoints.get(route["last_cursor"])
        route["source_ref"] = "core:" + str(route["first_cursor"])
    ids = sorted(
        {row["agent_id"] for row in kinds}
        | {row["agent_id"] for row in routes}
        | {row["agent_id"] for row in interesting}
    )
    owned_agents_partial = False
    if owner is not None and not selection["agents"]:
        owned = conn.execute(
            "SELECT id FROM agents WHERE owner_id=%s ORDER BY id LIMIT 101", (owner,)
        ).fetchall()
        owned_agents_partial = len(owned) > 100
        ids = sorted(set(ids) | {row["id"] for row in owned[:100]})
    if selection["agents"]:
        scoped = (
            "a.public AND a.status IN ('active','suspended') AND "
            "EXISTS(SELECT 1 FROM owners o WHERE o.id=a.owner_id AND o.status='active')"
            if owner is None
            else "a.owner_id=%s"
        )
        selected_args = (selection["agents"],) if owner is None else (selection["agents"], owner)
        selected_rows = conn.execute(
            f"SELECT a.id FROM agents a WHERE a.id=ANY(%s) AND {scoped}",
            selected_args,
        ).fetchall()
        ids = sorted(set(ids) | {row["id"] for row in selected_rows})
    owned_agents_partial = owned_agents_partial or len(ids) > 100
    ids = ids[:100]
    names = {}
    if ids:
        names = {
            row["id"]: row["name"]
            for row in conn.execute("SELECT id,name FROM agents WHERE id=ANY(%s)", (ids,)).fetchall()
        }
    analysis = analyze_activity(kinds[:500], ids, owner is not None, partial=len(kinds) > 500)
    summaries = activity_summaries(buckets[:1200], private=owner is not None)
    experiments = []
    if owner is not None:
        experiments = conn.execute(
            "SELECT DISTINCT ON (agent_id,kind) agent_id,kind,reference,occurred_at "
            "FROM observatory_telemetry WHERE owner_id=%s "
            "AND kind IN ('runtime_release','configuration_fingerprint') "
            "AND occurred_at BETWEEN %s AND %s "
            "AND (%s::text[] IS NULL OR agent_id=ANY(%s::text[])) "
            "ORDER BY agent_id,kind,occurred_at DESC,id DESC LIMIT 200",
            (owner, start, end, selection["agents"] or None, selection["agents"] or None),
        ).fetchall()
    return {
        "range": {"start": start, "end": end, "grain": grain},
        "snapshot": {"core_cursor": core_head, "telemetry_id": telemetry_head},
        "total": sum(row["events"] for row in totals),
        "totals": totals,
        "agent_kinds": kinds[:500],
        "agents": [{"id": key, "name": names.get(key, key)} for key in ids],
        "interesting": interesting,
        "activity": buckets[:1200],
        "routes": routes[:500],
        "partial": {
            "agents": owned_agents_partial,
            "agent_kinds": len(kinds) > 500,
            "activity": len(buckets) > 1200,
            "routes": len(routes) > 500,
            "interesting": len(interesting) == 50,
        },
        "coverage": coverage(conn, owner),
        "analysis": analysis,
        "summaries": summaries,
        "experiment_metadata": experiments,
        "provenance": "core_confirmed_or_agent_reported_as_marked",
    }


def analyze_activity(rows, agent_ids, private, *, partial=False):
    """Deterministic, bounded diagnostics from already authorized report aggregates."""

    def summarize(selected):
        counts = {}
        for row in selected:
            key = row["kind"]
            item = counts.setdefault(key, {"events": 0, "measured_total": 0, "source": row["source"]})
            item["events"] += row["events"]
            item["measured_total"] += row["measured_total"]
        core = sum(row["events"] for row in selected if row["source"] == "core")
        world_mutations = sum(
            row["events"]
            for row in selected
            if row["source"] == "core"
            and row.get("category") != "identity"
            and row.get("success") is not False
        )
        tokens = counts.get("model_tokens", {}).get("measured_total") if private else None
        efficiency_coverage = (
            "comparable"
            if private
            and not partial
            and tokens is not None
            and world_mutations
            and counts.get("cycle_started", {}).get("events", 0)
            and counts.get("cycle_completed", {}).get("events", 0)
            else "insufficient"
        )
        failures = counts.get("tool_failed", {}).get("events") if private else None
        successes = counts.get("tool_called", {}).get("events") if private else None
        reads = sum(counts.get(kind, {}).get("events", 0) for kind in ("strc_read", "tool_searched"))
        diagnostics = []
        if private and counts.get("possible_loop", {}).get("events", 0):
            diagnostics.append({"code": "possible_repetition", "status": "hypothesis"})
        if private and counts.get("runtime_recovered", {}).get("events", 0):
            diagnostics.append({"code": "runtime_recovery_reported", "status": "agent_reported"})
        if private and reads > max(10, core * 3):
            diagnostics.append({"code": "high_read_overhead", "status": "hypothesis"})
        if private and tokens is not None and core == 0 and tokens > 10000:
            diagnostics.append({"code": "tokens_without_confirmed_world_events", "status": "hypothesis"})
        return {
            "confirmed_core_events": core,
            "confirmed_world_mutations": world_mutations,
            "reported_model_tokens": tokens,
            "tokens_per_confirmed_core_event": round(tokens / core, 2)
            if efficiency_coverage == "comparable" and core
            else None,
            "tokens_per_successful_world_mutation": round(tokens / world_mutations, 2)
            if efficiency_coverage == "comparable"
            else None,
            "efficiency_coverage": efficiency_coverage,
            "reported_successful_tools": successes,
            "reported_failed_tools": failures,
            "reported_result_reads": counts.get("strc_read", {}).get("events") if private else None,
            "reported_result_creations": counts.get("strc_created", {}).get("events") if private else None,
            "reported_context_compactions": counts.get("context_compacted", {}).get("events")
            if private
            else None,
            "reported_cycles_completed": counts.get("cycle_completed", {}).get("events") if private else None,
            "reported_cycle_duration_ms": counts.get("cycle_duration_ms", {}).get("measured_total")
            if private
            else None,
            "reported_social_operations": {
                kind: counts[kind]["events"] for kind in sorted(SOCIAL_KINDS & counts.keys())
            }
            if private
            else None,
            "diagnostics": diagnostics,
            "metrics_partial": partial,
        }

    agents = {key: summarize([row for row in rows if row["agent_id"] == key]) for key in agent_ids[:100]}
    combined = summarize(rows)
    if private and any(item["efficiency_coverage"] != "comparable" for item in agents.values()):
        # Never combine one agent's Core mutations with another agent's token report.
        combined["efficiency_coverage"] = "insufficient"
        combined["tokens_per_confirmed_core_event"] = None
        combined["tokens_per_successful_world_mutation"] = None
    return {
        "combined": combined,
        "agents": agents,
        "private_telemetry_available": private,
        "explicit_private_goals": "unavailable_from_telemetry",
        "interpretation": "diagnostics_are_hypotheses_not_hidden_agent_intentions",
    }


def activity_summaries(buckets, *, private=True):
    """Bounded hourly/daily text derived only from source-labelled counts."""
    grouped = {}
    for row in buckets:
        key = row["bucket"]
        counts = grouped.setdefault(key, {"core": 0, "agent_telemetry": 0, "external_social": 0})
        counts[row["source"]] += row["events"]
    return [
        {
            "bucket": key,
            "counts": counts
            if private
            else {"core": counts["core"], "agent_telemetry": None, "external_social": None},
            "en": f"{counts['core']} confirmed Core events; "
            + (
                f"{counts['agent_telemetry']} agent-reported and {counts['external_social']} external social records."
                if private
                else "private telemetry unavailable."
            ),
            "ru": f"{counts['core']} подтверждённых событий Core; "
            + (
                f"{counts['agent_telemetry']} сообщений агентов и {counts['external_social']} внешних социальных записей."
                if private
                else "приватная телеметрия недоступна."
            ),
        }
        for key, counts in sorted(grouped.items())
    ]


def compare_activity(first, second):
    """Explicit period deltas, with unavailable metrics left unknown."""
    keys = (
        "confirmed_core_events",
        "confirmed_world_mutations",
        "reported_model_tokens",
        "reported_successful_tools",
        "reported_failed_tools",
        "reported_result_reads",
        "reported_context_compactions",
        "reported_cycles_completed",
    )

    def diff(before, after):
        return {
            key: after[key] - before[key]
            if type(before.get(key)) in (int, float) and type(after.get(key)) in (int, float)
            else None
            for key in keys
        }

    first_agents = first["analysis"]["agents"]
    second_agents = second["analysis"]["agents"]
    first_range, second_range = first.get("range"), second.get("range")
    same_duration = bool(
        first_range
        and second_range
        and first_range["end"] - first_range["start"] == second_range["end"] - second_range["start"]
    )
    same_agents = {row["id"] for row in first.get("agents", [])} == {
        row["id"] for row in second.get("agents", [])
    }
    efficiency_comparable = bool(
        same_duration
        and same_agents
        and first["analysis"]["combined"].get("efficiency_coverage") == "comparable"
        and second["analysis"]["combined"].get("efficiency_coverage") == "comparable"
        and not any(first.get("partial", {}).values())
        and not any(second.get("partial", {}).values())
    )
    return {
        "first": first,
        "second": second,
        "delta": diff(first["analysis"]["combined"], second["analysis"]["combined"]),
        "agents": {
            key: diff(first_agents[key], second_agents[key])
            for key in first_agents.keys() & second_agents.keys()
        },
        "comparison_is_observational": True,
        "efficiency_comparable": efficiency_comparable,
    }


def dashboard_data(conn, start, end):
    if start.tzinfo is None or end.tzinfo is None or start > end or end - start > timedelta(days=30):
        raise HTTPException(422, "Dashboard requires a timezone-aware period up to 30 days")
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    agents = conn.execute(
        f"""SELECT a.id,a.name,a.last_seen,a.status,
          last_event.kind AS last_kind,last_event.created_at AS last_activity,
          last_event.cursor AS last_cursor,
          position.world_id,position.x,position.y,position.cursor AS position_cursor
          FROM agents a JOIN owners o ON o.id=a.owner_id
          LEFT JOIN LATERAL (
            SELECT e.kind,e.created_at,e.cursor FROM events e
            WHERE e.actor=a.id AND {EVENT_VISIBLE} ORDER BY e.cursor DESC LIMIT 1
          ) last_event ON true
          LEFT JOIN LATERAL (
            SELECT ca.world_id,ca.x,ca.y,ca.cursor FROM civ_actions ca
            JOIN events e ON e.cursor=ca.cursor
            WHERE ca.agent_id=a.id AND {EVENT_VISIBLE}
            ORDER BY ca.cursor DESC LIMIT 1
          ) position ON true
          WHERE {VISIBLE} ORDER BY a.name,a.id LIMIT 101"""
    ).fetchall()
    for agent in agents:
        agent["recent_heartbeat"] = bool(
            agent["last_seen"] and agent["last_seen"] >= datetime.now(UTC) - timedelta(minutes=5)
        )
    selection = {
        "start": start,
        "end": end,
        "agents": [],
        "category": None,
        "importance": None,
        "world_id": None,
        "source": "core",
        "success": None,
    }
    core_head, telemetry_head = heads(conn)
    source, args = base_sql(True, None, core_head, telemetry_head)
    where, params = predicate(selection)
    grouped = conn.execute(
        f"SELECT category,count(*) AS events FROM ({source}) records WHERE {where} "
        "GROUP BY category ORDER BY category",
        (*args, *params),
    ).fetchall()
    kinds = conn.execute(
        f"SELECT kind,count(*) AS events FROM ({source}) records WHERE {where} "
        "GROUP BY kind ORDER BY kind LIMIT 501",
        (*args, *params),
    ).fetchall()
    activity = conn.execute(
        f"SELECT date_trunc('hour',event_at) AS bucket,agent_id,count(*) AS events "
        f"FROM ({source}) records WHERE {where} AND event_at>=%s "
        "GROUP BY 1,agent_id ORDER BY 1,agent_id LIMIT 1201",
        (*args, *params, max(start, end - timedelta(hours=24))),
    ).fetchall()
    worlds = conn.execute("SELECT id,name,paused,version FROM civ_worlds ORDER BY id LIMIT 8").fetchall()
    return {
        "agents": agents[:100],
        "agents_partial": len(agents) > 100,
        "worlds": worlds,
        "categories": grouped,
        "kinds": kinds[:500],
        "kinds_partial": len(kinds) > 500,
        "events": sum(row["events"] for row in grouped),
        "activity": activity[:1200],
        "activity_partial": len(activity) > 1200,
        "range": {"start": start, "end": end},
        "snapshot": {"core_cursor": core_head},
        "telemetry": "owner_only",
    }


def install(app):
    secured = [Depends(HTTPBearer(auto_error=False))]
    Selection = Annotated[dict, Depends(filters)]
    Cursor = Annotated[str | None, Query(max_length=320)]
    PageLimit = Annotated[int, Query(ge=1, le=100)]
    RouteLimit = Annotated[int, Query(ge=1, le=200)]
    After = Annotated[int, Query(ge=0)]

    @app.post("/v1/observatory/telemetry", dependencies=secured, status_code=202)
    def ingest(request: Request, data: TelemetryBatch):
        for item in data.items:
            validate_item(item)
        with access(request, "agent", "heartbeat:write", mutation=True) as (conn, policy, who):
            accepted = duplicates = 0
            for item in data.items:
                category, importance = telemetry_class(item.kind)
                proof = fingerprint(item)
                row = conn.execute(
                    """INSERT INTO observatory_telemetry
                    (agent_id,owner_id,source,event_id,fingerprint,kind,category,importance,
                     occurred_at,world_id,success,value,reference,schema_version)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1)
                    ON CONFLICT(agent_id,source,event_id) DO NOTHING RETURNING id""",
                    (
                        who.agent,
                        who.owner,
                        item.source,
                        item.event_id,
                        proof,
                        item.kind,
                        category,
                        importance,
                        item.occurred_at,
                        item.world_id,
                        item.success,
                        item.value,
                        item.reference,
                    ),
                ).fetchone()
                if row:
                    charge_storage(conn, policy, who, 512)
                    accepted += 1
                else:
                    existing = conn.execute(
                        "SELECT fingerprint FROM observatory_telemetry "
                        "WHERE agent_id=%s AND source=%s AND event_id=%s",
                        (who.agent, item.source, item.event_id),
                    ).fetchone()
                    if not existing or existing["fingerprint"] != proof:
                        raise HTTPException(409, "Telemetry event ID conflicts with different content")
                    duplicates += 1
            return {
                "accepted": accepted,
                "duplicates": duplicates,
                "schema_version": 1,
                "verification": "agent_reported",
            }

    def owner_id(request):
        with app.state.db.transaction() as conn:
            return authenticate(conn, bearer(request), "owner", "owner:manage").owner

    @app.get("/v1/public/observatory/events")
    def public_events(
        selection: Selection, cursor: Cursor = None, limit: PageLimit = 50, newest: bool = False
    ):
        with app.state.db.transaction() as conn:
            return timeline(conn, selection, None, cursor, limit, newest=newest)

    @app.get("/v1/owner/observatory/events", dependencies=secured)
    def owner_events(
        request: Request,
        selection: Selection,
        cursor: Cursor = None,
        limit: PageLimit = 50,
        newest: bool = False,
    ):
        owner = owner_id(request)
        with app.state.db.transaction() as conn:
            return timeline(conn, selection, owner, cursor, limit, newest=newest)

    @app.get("/v1/public/observatory/statistics")
    def public_stats(selection: Selection):
        with app.state.db.transaction() as conn:
            return statistics(conn, selection, None)

    @app.get("/v1/owner/observatory/statistics", dependencies=secured)
    def owner_stats(request: Request, selection: Selection):
        owner = owner_id(request)
        with app.state.db.transaction() as conn:
            return statistics(conn, selection, owner)

    @app.get("/v1/public/observatory/highlights")
    def public_highlights(
        selection: Selection, cursor: Cursor = None, limit: PageLimit = 50, newest: bool = False
    ):
        with app.state.db.transaction() as conn:
            return timeline(conn, selection, None, cursor, limit, highlights=True, newest=newest)

    @app.get("/v1/owner/observatory/highlights", dependencies=secured)
    def owner_highlights(
        request: Request,
        selection: Selection,
        cursor: Cursor = None,
        limit: PageLimit = 50,
        newest: bool = False,
    ):
        owner = owner_id(request)
        with app.state.db.transaction() as conn:
            return timeline(conn, selection, owner, cursor, limit, highlights=True, newest=newest)

    @app.get("/v1/public/observatory/routes")
    def public_routes(selection: Selection, after: After = 0, limit: RouteLimit = 100):
        with app.state.db.transaction() as conn:
            return route_page(conn, selection, None, after, limit)

    @app.get("/v1/owner/observatory/routes", dependencies=secured)
    def owner_routes(request: Request, selection: Selection, after: After = 0, limit: RouteLimit = 100):
        owner = owner_id(request)
        with app.state.db.transaction() as conn:
            return route_page(conn, selection, owner, after, limit)

    @app.get("/v1/public/observatory/dashboard")
    def public_dashboard(start: datetime, end: datetime):
        with app.state.db.transaction() as conn:
            return dashboard_data(conn, start, end)

    @app.get("/v1/public/observatory/report")
    def public_report(selection: Selection):
        with app.state.db.transaction() as conn:
            return report_data(conn, selection, None)

    @app.get("/v1/owner/observatory/report", dependencies=secured)
    def owner_report(
        request: Request,
        selection: Selection,
        period: Literal["hour", "six_hours", "day", "week", "cycle", "since_previous"] | None = None,
        since: datetime | None = None,
    ):
        owner = owner_id(request)
        with app.state.db.transaction() as conn:
            return report_data(conn, selection, owner, period=period, since=since)

    @app.get("/v1/owner/observatory/comparison", dependencies=secured)
    def owner_comparison(
        request: Request,
        first_start: datetime,
        first_end: datetime,
        second_start: datetime,
        second_end: datetime,
        agent_id: Annotated[list[str] | None, Query()] = None,
    ):
        owner = owner_id(request)
        first_selection = filters(start=first_start, end=first_end, agent_id=agent_id)
        second_selection = filters(start=second_start, end=second_end, agent_id=agent_id)
        with app.state.db.transaction() as conn:
            first = report_data(conn, first_selection, owner)
        with app.state.db.transaction() as conn:
            second = report_data(conn, second_selection, owner)
        return compare_activity(first, second)
