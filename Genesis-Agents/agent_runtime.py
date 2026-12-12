"""Bounded private context and resilient tool messages; no model, shell or host tools."""

import json
import uuid


def compact_result(value, max_bytes=2400):
    max_bytes = max(512, min(16384, max_bytes))

    def bounded(item, depth=0):
        if depth > 5:
            return "[nested data omitted]"
        if isinstance(item, str):
            return item[:600]
        if isinstance(item, list):
            return [bounded(v, depth + 1) for v in item[:8]]
        if isinstance(item, dict):
            result = {k: bounded(v, depth + 1) for k, v in list(item.items())[:24]}
            if "tiles" in item and isinstance(item["tiles"], list) and isinstance(item.get("position"), dict):
                p = item["position"]
                tiles = sorted(
                    (t for t in item["tiles"] if isinstance(t, dict)),
                    key=lambda t: (
                        abs(t["x"] - p["x"]) + abs(t["y"] - p["y"])
                        if all(type(v.get(k)) is int for v in (t, p) for k in ("x", "y"))
                        else float("inf")
                    ),
                )
                result["tiles"] = [bounded(t, depth + 1) for t in tiles[:5]]
            return result
        return item

    result = bounded(value)
    raw = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode()) <= max_bytes:
        return raw
    # Keep recoverable errors and essential IDs/coordinates; never cut JSON in half.
    if isinstance(result, dict):
        important = {
            k: v
            for k, v in result.items()
            if k
            in (
                "id",
                "version",
                "x",
                "y",
                "event_cursor",
                "status",
                "ready_sim",
                "error",
                "detail",
                "next_offset",
                "next_cursor",
                "has_more",
                "position",
                "tiles",
            )
        }
    else:
        important = {}
    wrapper = {"data": {}, "truncated": True, "hint": "Use bounded pages or a focused read for more detail."}
    for key in (
        "error",
        "id",
        "status",
        "version",
        "x",
        "y",
        "ready_sim",
        "position",
        "tiles",
        "next_offset",
        "next_cursor",
        "has_more",
        "event_cursor",
    ):
        if key not in important:
            continue
        item = important[key]
        if key == "error" and isinstance(item, dict):
            item = {k: v for k, v in item.items() if k in ("code", "message", "hint", "retryable")}
        wrapper["data"][key] = item
        if len(json.dumps(wrapper, ensure_ascii=False).encode()) > max_bytes:
            wrapper["data"].pop(key)
    return json.dumps(wrapper, ensure_ascii=False)


def memory_projection(state, max_bytes=6000):
    """Project legacy memory without modifying or migrating the original entries."""
    selected, used = [], 0
    source = state.get("memory", []) + state.get("recent_activity", [])
    for entry in reversed(source):
        if not isinstance(entry, dict):
            continue
        if entry.get("role") == "assistant":
            compact = {
                "kind": "statement",
                "content": str(entry.get("content") or "")[:800],
                "tools": [
                    c.get("function", {}).get("name", "unknown")
                    for c in entry.get("tool_calls", [])
                    if isinstance(c, dict)
                ][:8],
            }
        else:
            compact = {
                "kind": entry.get("kind", entry.get("role", "observation")),
                "content": str(entry.get("content", entry.get("result", "")))[:1000],
            }
        size = len(json.dumps(compact, ensure_ascii=False).encode())
        if used + size > max_bytes:
            continue
        selected.append(compact)
        used += size
        if len(selected) == 12:
            break
    return list(reversed(selected))


def normalize_calls(raw):
    """Repair the envelope only; malformed arguments remain tool errors, never actions."""
    if not isinstance(raw, list):
        return []
    result = []
    used = set()
    for item in raw[:32]:
        item = item if isinstance(item, dict) else {}
        fn = item.get("function")
        fn = fn if isinstance(fn, dict) else {}
        name = fn.get("name")
        if not isinstance(name, str) or not name:
            name = "invalid_tool_call"
        call_id = item.get("id")
        if not isinstance(call_id, str) or not call_id or call_id in used:
            call_id = "invalid_" + uuid.uuid4().hex
        used.add(call_id)
        args = fn.get("arguments", "null")
        if not isinstance(args, str):
            args = "null"
        result.append({"id": call_id, "type": "function", "function": {"name": name[:64], "arguments": args}})
    return result


def run_tool(agent, call, index):
    if index >= 8:
        return {"error": {"code": "tool_call_limit", "message": "At most eight actions per model response."}}
    try:
        args = json.loads(call["function"]["arguments"])
        return agent.execute(call["function"]["name"], args)
    except (ValueError, KeyError, TypeError, RuntimeError, OverflowError) as error:
        details = getattr(error, "details", None)
        return {
            "error": details
            or {
                "code": "invalid_tool_call",
                "message": str(error)[:600],
                "hint": "Inspect the tool schema, current position, versions and available resources.",
            }
        }


def remember(agent, entries):
    """Append summaries to a private journal; preserve every existing legacy memory entry."""
    facts = [
        {"kind": entry.get("role", "event"), "content": compact_result(entry, 1600)} for entry in entries
    ]
    path = agent.file.with_name("activity.jsonl")
    with path.open("a", encoding="utf-8") as journal:
        for fact in facts:
            journal.write(agent.clean(fact) + "\n")
    agent.state["recent_activity"] = (agent.state.get("recent_activity", []) + facts)[-40:]
    agent.save()


def response_error(agent, response):
    try:
        value = response.json()
        error = value.get("error") if isinstance(value, dict) else None
        if isinstance(error, dict):
            # Genesis returns sanitized fields, never request inputs or infrastructure errors.
            return json.loads(agent.clean(error))
        detail = value.get("detail") if isinstance(value, dict) else None
        if isinstance(detail, (str, list)):
            return {
                "code": "http_error",
                "message": agent.clean(detail)[:1200],
                "status": response.status_code,
            }
    except (ValueError, TypeError):
        pass
    return {"code": "http_error", "message": "Request rejected", "status": response.status_code}
