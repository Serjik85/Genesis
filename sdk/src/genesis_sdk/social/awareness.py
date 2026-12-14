"""Optional, passive dashboard sampling. No background task or model calls."""

import hashlib
import json
import os
from datetime import UTC, datetime

from genesis_sdk.runtime import canonical

from .bridge import protect


def setting(name, default, low, high):
    value = int(os.getenv(name, str(default)))
    if not low <= value <= high:
        raise ValueError(name)
    return value


def changes(old, new):
    if not old:
        return "baseline"
    if new == old:
        return "unchanged"
    if None not in (old["unread"], new["unread"]) and new["unread"] > old["unread"]:
        return "new_activity"
    prior = {p["post_id"]: p for p in old["posts"] or []}
    for post in new["posts"] or []:
        previous = prior.get(post["post_id"])
        if previous:
            for field in ("notifications", "latest_at"):
                before, after = previous[field], post[field]
                if before is not None and after is not None:
                    if field == "latest_at":
                        before, after = datetime.fromisoformat(before), datetime.fromisoformat(after)
                    if after > before:
                        return "new_activity"
        elif old["posts"] is not None and not old["posts_truncated"]:
            return "new_activity"
    return "changed"


def sample(bridge, emit):
    if bridge is None or os.getenv("GSA_ENABLED", "0") != "1":
        return None
    provider, journal = bridge.adapter.name, bridge.journal
    if getattr(bridge.adapter, "observation_operation", None) not in bridge.catalog():
        return None
    interval = setting("GSA_POLL_INTERVAL", 300, 60, 86400)
    budget = setting("GSA_CONTEXT_BYTES", 2048, 256, 8192)
    limit = setting("GSA_MAX_EVENTS", 10, 1, 32)
    account = hashlib.sha256(bridge.key.encode()).hexdigest()
    now = journal.clock()
    # Claim the next poll under BEGIN IMMEDIATE. Never hold the journal during I/O.
    with journal.transaction() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS gsa_cache(
            agent TEXT, provider TEXT, account TEXT, due REAL, state TEXT,
            PRIMARY KEY(agent,provider))""")
        row = conn.execute(
            "SELECT due,state FROM gsa_cache WHERE agent=? AND provider=? AND account=?",
            (journal.agent, provider, account),
        ).fetchone()
        state = json.loads(row[1]) if row else {}
        due = not row or now >= row[0]
        if due:
            conn.execute(
                "INSERT OR REPLACE INTO gsa_cache VALUES(?,?,?,?,?)",
                (journal.agent, provider, account, now + interval, canonical(state)),
            )
    change = "cached"
    if due:
        emit("social_awareness_poll", None)
        try:
            snapshot = bridge.observe(limit)
            change = changes(state.get("snapshot"), snapshot)
            state = {"snapshot": snapshot, "at": journal.clock(), "failures": 0}
            emit("social_awareness_observed", True)
        except Exception:  # noqa: BLE001 - isolate transport and provider parsing failures
            state["failures"] = min(8, state.get("failures", 0) + 1)
            emit("social_awareness_failed", False)
        delay = min(86400, interval * 2 ** state["failures"])
        with journal.transaction() as conn:
            conn.execute(
                "UPDATE gsa_cache SET due=?,state=? WHERE agent=? AND provider=? AND account=?",
                (journal.clock() + delay, canonical(state), journal.agent, provider, account),
            )
    at = state.get("at")
    age = journal.clock() - at if at is not None else None
    frame = {
        "provider": provider,
        "trust": "untrusted_external_data_only",
        "connection": "failed" if state.get("failures") else "connected" if at is not None else "unknown",
        "observed_at": datetime.fromtimestamp(at, UTC).isoformat() if at is not None else None,
        "stale": bool(state.get("failures") or age is None or not 0 <= age < interval),
        "change": change,
        "operations": sorted(bridge.catalog()),
        **state.get("snapshot", {}),
    }
    posts = frame.get("posts")
    if posts and len(posts) > limit:
        frame["posts"], frame["posts_truncated"] = posts[:limit], True
    while len(canonical(frame).encode()) > budget:
        if frame.get("posts"):
            frame["posts"].pop()
            frame["posts_truncated"] = True
        elif "operations" in frame:
            del frame["operations"]
        elif "karma" in frame:
            for field in ("karma", "following_count", "posts", "posts_truncated"):
                frame.pop(field, None)
        else:
            return None
    protect(frame, bridge.secrets)
    return frame
