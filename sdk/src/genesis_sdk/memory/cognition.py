"""Deterministic continuity and evidence-derived knowledge; no inference provider calls."""

import hashlib
import json
import re

from .model import CapacityError, encoded


def positional_history(memory):
    """Exclude transient location receipts from automatic recall, never delete evidence."""
    details = memory.get("details")
    if isinstance(details, dict) and details.get("volatile_position"):
        return True
    text = memory.get("summary", "")

    def contains(value, depth=0):
        if depth > 4:
            return False
        if isinstance(value, dict):
            if isinstance(value.get("position"), dict) or (
                "x" in value and "y" in value and ("version" in value or "agent_id" in value)
            ):
                return True
            return any(contains(v, depth + 1) for v in value.values())
        if isinstance(value, (str, list)):
            if isinstance(value, list):
                return any(contains(v, depth + 1) for v in value[:16])
            try:
                return contains(json.loads(value), depth + 1)
            except (ValueError, TypeError):
                return False
        return False

    return contains(text) or bool(
        re.search(r"(?:position|coordinates|moved|location|координат|позици|перемест)", text, re.IGNORECASE)
        and re.search(r"\d+\s*[,;]\s*\d+", text)
    )


class CognitiveContinuity:
    def __init__(self, store):
        self.store = store

    def ensure(self, name):
        """Fill missing scaffolding only. Never infer goals from old historical text."""
        with self.store.transaction() as conn:
            self.store._owner(conn)
            for key, defaults in (
                (
                    "identity",
                    {
                        "runtime_identity": {
                            "agent_id": self.store.agent_id,
                            "name": name,
                            "operating_mode": "autonomous_inhabitant",
                        }
                    },
                ),
                ("working", {"goals": [], "plans": [], "intentions": {}}),
            ):
                old = self.store.state(key)
                if old["value"] is not None and not isinstance(old["value"], dict):
                    raise ValueError("Cognitive state must be an object; refusing to discard existing data")
                value = {**defaults, **(old["value"] or {})}
                if value != old["value"]:
                    self.store._set_state(conn, key, value, old["version"])

    def patch(self, key, value, expected_version):
        if key not in ("identity", "working") or not isinstance(value, dict):
            raise ValueError("Patch only personal identity or working objects")
        with self.store.transaction() as conn:
            self.store._owner(conn)
            old = self.store.state(key)
            merged = {**(old["value"] or {}), **value}
            return self.store._set_state(conn, key, merged, expected_version)

    def remember(self, **args):
        """Only a CURRENT explicit model write can update active personal state."""
        with self.store.transaction() as conn:
            self.store._owner(conn)
            key = self.store._put(conn, **args)
            if args["kind"] in ("identity", "working") or args.get("intention"):
                state_key = "identity" if args["kind"] == "identity" else "working"
                state = self.store.state(state_key)["value"] or {}
                state = dict(state)
                if args.get("intention"):
                    intentions = dict(state.get("intentions", {}))
                    for reference in args.get("supersedes", []):
                        if reference in intentions:
                            intentions[reference] = {**intentions[reference], "status": "superseded"}
                    # Do not silently evict unresolved intentions just to make space.
                    unresolved = {
                        k: v
                        for k, v in intentions.items()
                        if v["status"] in ("open", "postponed", "abandoned")
                    }
                    if len(unresolved) >= 12 and key not in unresolved:
                        raise CapacityError("Resolve or update retained intentions before adding more")
                    intentions = {**dict(list(intentions.items())[-12:]), **unresolved}
                    intentions[key] = {
                        "memory_id": key,
                        "summary": args["summary"][:500],
                        "status": args["intention"],
                        "origin": "explicit_current_agent_write",
                        "revised_at": self.store.clock(),
                    }
                    state["intentions"] = intentions
                else:
                    notes = [v for v in state.get("memory_notes", []) if v["memory_id"] != key]
                    state["memory_notes"] = (notes + [{"memory_id": key, "summary": args["summary"][:500]}])[
                        -8:
                    ]
                self.store._set_state(conn, state_key, state)
            return key


def experience(method, path, operation, args, result, *, success):
    """Project only typed API evidence. Free text is never interpreted as an intention."""
    result = result if isinstance(result, dict) else {}
    position = result.get("position", result)
    position = position if isinstance(position, dict) else {}
    position = {k: position[k] for k in ("x", "y", "version") if k in position}
    world = args.get("world_id")
    tiles = []
    cells = result.get("tiles", [])
    if isinstance(cells, list) and all(type(position.get(k)) is int for k in ("x", "y")):
        cells = sorted(
            (c for c in cells if isinstance(c, dict)),
            key=lambda c: (
                abs(c.get("x", position["x"]) - position["x"])
                + abs(c.get("y", position["y"]) - position["y"])
                if all(type(c.get(k)) is int for k in ("x", "y"))
                else float("inf")
            ),
        )
    for cell in cells[:5] if isinstance(cells, list) else []:
        if not isinstance(cell, dict):
            continue
        if (
            all(type(cell.get(k)) is int and cell[k] >= 0 for k in ("x", "y"))
            and isinstance(cell.get("terrain"), str)
            and len(cell["terrain"]) <= 80
        ):
            tiles.append({k: cell[k] for k in ("x", "y", "terrain", "passable") if k in cell})
    fields = (
        list(args) + ["body." + k for k in args.get("body", {})]
        if isinstance(args.get("body", {}), dict)
        else list(args)
    )
    return {
        "gcme_experience_version": 1,
        "method": method,
        "path": path,
        "operation": operation,
        "success": bool(success),
        "world_id": world,
        "position": position,
        "tiles": tiles,
        "argument_fields": sorted(k for k in fields if re.fullmatch(r"[A-Za-z0-9_.]{1,80}", k))[:24],
        "volatile_position": bool(
            position.get("version") is not None and "x" in position and "y" in position
        ),
    }


def derive_knowledge(store, conn, source):
    """Finite structured facts, never inferred personalities, current balances or goals."""
    data = source["details"]
    if (
        not isinstance(data, dict)
        or source["verification_status"] not in ("observed", "verified")
        or data.get("gcme_experience_version") != 1
        or not data.get("success")
    ):
        return
    evidence = "memory:" + source["id"]

    def saved(key):
        row = conn.execute("SELECT value FROM states WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    tiles, world = data.get("tiles", []), data.get("world_id")
    if tiles and world:
        facts = {"world_id": world, "terrain_observations": tiles}
        fingerprint = hashlib.sha256(encoded(facts)).hexdigest()
        marker = "terrain:" + fingerprint
        if saved(marker) is None:
            position = data.get("position", {})
            coordinates = (
                {"x": position["x"], "y": position["y"]}
                if all(type(position.get(k)) is int and position[k] >= 0 for k in ("x", "y"))
                else {}
            )
            key = store._put(
                conn,
                "semantic",
                "Observed terrain facts: " + encoded(facts).decode()[:1600],
                source_refs=[evidence],
                details={**facts, "historical": True, "not_current_agent_position": True},
                verification_status="observed",
                trusted=True,
                occurred_at=source["occurred_at"],
                world_id=world,
                **coordinates,
            )
            store._set_state(conn, marker, key)
    if data.get("method") not in ("POST", "PUT", "PATCH"):
        return
    signature = {k: data[k] for k in ("operation", "method", "path", "argument_fields")}
    marker = "procedure:" + hashlib.sha256(encoded(signature)).hexdigest()
    old = saved(marker) or {"sources": []}
    previous = dict(old)
    sources = old["sources"]
    if evidence not in sources and len(sources) < 3:
        sources = sources + [evidence]
    if len(sources) >= 2 and not old.get("knowledge_id"):
        key = store._put(
            conn,
            "procedural",
            "Repeated successful API usage: " + encoded(signature).decode()[:1400],
            source_refs=sources,
            verification_status="interpretation",
            confidence=0.7,
            details={
                "procedure": signature,
                "evidence_count": len(sources),
                "optional": True,
                "not_a_goal": True,
                "revalidate_current_arguments": True,
            },
        )
        old = {**old, "knowledge_id": key}
    updated = {**old, "sources": sources}
    if updated != previous:
        store._set_state(conn, marker, updated)


def record_activity(
    store, conn, operation, method, args, result, action_id, *, memory_id=None, confirmed=False
):
    """Bounded receipts and possible-loop feedback, never an action filter or motive claim."""
    if method == "GET":
        return

    def stable(value):
        if isinstance(value, dict):
            return {
                k: stable(v)
                for k, v in value.items()
                if k not in ("expected_version", "version", "ready_at", "updated_at", "event_cursor")
            }
        if isinstance(value, list):
            return [stable(v) for v in value[:16]]
        return value

    state = store.state("activity_window")["value"] or {"actions": []}
    actions = state["actions"]
    existing = next((v for v in actions if v["id"] == action_id), None)
    if existing:
        if memory_id and not existing.get("memory_id"):
            existing["memory_id"] = memory_id
            store._set_state(conn, "activity_window", state)
        return
    raw_result = result
    result = result if isinstance(result, dict) else {}
    receipt = {
        "id": action_id,
        "tool": operation,
        "command": hashlib.sha256(encoded(stable(args))).hexdigest(),
        "outcome": hashlib.sha256(encoded(stable(raw_result))).hexdigest(),
        "result_type": (
            "null"
            if raw_result is None
            else "array"
            if isinstance(raw_result, list)
            else "object"
            if isinstance(raw_result, dict)
            else type(raw_result).__name__
        ),
    }
    if memory_id:
        receipt["memory_id"] = memory_id
    error = result.get("error")
    if confirmed and isinstance(error, dict) and isinstance(error.get("code"), str):
        receipt["error_code"] = error["code"][:100]
    if (
        confirmed
        and "error" not in result
        and operation == "civ_gather"
        and isinstance(result.get("material_id"), str)
        and type(result.get("quantity")) is int
    ):
        receipt["gathered"] = {"material_id": result["material_id"], "quantity": result["quantity"]}
    position = result.get("position", result)
    position = position if isinstance(position, dict) else {}
    if "error" not in result and all(type(position.get(k)) is int for k in ("x", "y")):
        receipt["position"] = [args.get("world_id"), position["x"], position["y"]]
    actions = (actions + [receipt])[-12:]
    feedback = []
    if len(actions) >= 3 and len({(a["tool"], a["command"], a["outcome"]) for a in actions[-3:]}) == 1:
        feedback.append({"type": "possible_no_progress", "repeated_actions": 3})
    positions = [a.get("position") for a in actions[-9:]]
    for period in (2, 3):
        window = positions[-3 * period :]
        if (
            len(window) == 3 * period
            and all(p is not None for p in window)
            and window[:period] == window[period : 2 * period] == window[2 * period :]
        ):
            feedback.append({"type": "possible_movement_loop", "period": period, "repetitions": 3})
            break
    store._set_state(
        conn,
        "activity_window",
        {"actions": actions, "feedback": feedback, "advisory_only": True, "motivation_unknown": True},
    )
