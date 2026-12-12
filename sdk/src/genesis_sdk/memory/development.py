"""GCD: bounded voluntary reflection and evidence-scoped learning in existing GCME.

No model, networking, scheduler, separate database, objective or execution engine.
"""

import hashlib
import json
import uuid

from .model import CapacityError, encoded

HELP = {
    "reflect": "Optional activity/error/gathering feedback and historical inventory. No goal inference or action prohibition.",
    "opportunities": "Permitted tools; arguments: offset (integer), optional include_explored (boolean). Default lists unexplored, but explored tools remain available and searchable.",
    "knowledge": "Read causal evidence: arguments id (memory id), or offset for a page of learned facts.",
    "experiment": "Create a self-chosen experiment: question, hypothesis, operation (permitted exact tool), world_id (null for global APIs), metric (success/quantity/remaining/status/error_code), expected (JSON scalar); optional basis_ids (up to 4 private memory ids). No action is executed.",
    "evaluate": "Evaluate experiment: id, expected_version, evidence_ids (1–8 confirmed receipts recorded while this protocol was active). Mixed/supports/contradicts is evidence in that context, never a universal causal proof.",
    "experiment_status": "Explicitly change experiment status: id, expected_version, status (active/paused/completed/abandoned). Original hypothesis/history remains.",
    "revise_intention": "Revise a current self-chosen intention: id, expected_version (working state), status (open/postponed/resolved/abandoned), optional summary, reason, target and premise. Other goals/plans are preserved.",
    "create_intention": "Save a self-chosen intention: summary, expected_version (working state), optional target/premise coordinates. A target match is information, never automatic completion.",
    "exchange": "Prepare a voluntary knowledge packet: id. No network/publication. Share through existing permitted Core or GSB tools only if chosen; external advice remains unverified.",
}


def fields(args, allowed, required=()):
    if not isinstance(args, dict) or set(args) - set(allowed) or any(k not in args for k in required):
        raise ValueError("Missing or unsupported GCD fields; use help for this action")


def text(value, maximum=600):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError("A bounded nonempty string is required")
    return value


def location(value, *, require_version=False):
    """Only a typed, bounded observation/target; no subjective goal inference."""
    allowed = {"world_id", "x", "y", "version"}
    required = {"world_id", "x", "y"} | ({"version"} if require_version else set())
    if not isinstance(value, dict) or set(value) - allowed or not required <= set(value):
        raise ValueError("Structured location requires world_id, x and y")
    world = value["world_id"]
    if not isinstance(world, str) or not 1 <= len(world) <= 128:
        raise ValueError("Invalid world reference")
    if any(type(value[k]) is not int or not 0 <= value[k] < 2**31 for k in ("x", "y")):
        raise ValueError("Invalid structured coordinates")
    if "version" in value and (type(value["version"]) is not int or value["version"] < 0):
        raise ValueError("Invalid observed position version")
    return dict(value)


def evidence(method, path, args, result, confirmed, protocols):
    """Only typed response fields; content of objects/messages/advice is never a fact."""
    # API responses are JSON values, not necessarily objects. Keep the original
    # value in the receipt while extracting structured facts only from objects.
    result = result if isinstance(result, dict) else {}
    body = args.get("body", {})
    body = body if isinstance(body, dict) else {}
    conditions = {
        k: v
        for k, v in body.items()
        if k
        in (
            "material_id",
            "quantity",
            "x",
            "y",
            "recipe_id",
            "blueprint_id",
            "version",
            "batches",
            "workshop_id",
            "action",
        )
        and (v is None or type(v) in (str, int, bool))
    }
    effect = {
        k: v
        for k, v in result.items()
        if k in ("material_id", "quantity", "remaining", "status", "consumed")
        and (v is None or type(v) in (str, int, bool))
    }
    error = result.get("error")
    if path.endswith("/move"):
        position = result.get("position", result)
        if isinstance(position, dict):
            effect.update({k: position[k] for k in ("x", "y") if type(position.get(k)) is int})
    consumed = result.get("consumed")
    if (
        isinstance(consumed, dict)
        and isinstance(consumed.get("material_id"), str)
        and type(consumed.get("quantity")) is int
    ):
        effect.update(consumed_material=consumed["material_id"], consumed_quantity=consumed["quantity"])
    if isinstance(error, dict) and isinstance(error.get("code"), str):
        effect["error_code"] = error["code"][:100]
    return {
        "gcd_confirmed_core": bool(confirmed),
        "conditions": conditions,
        "effects": effect,
        "protocols": protocols,
    }


class Development:
    def __init__(self, store):
        self.store = store

    def _memory(self, key):
        value = self.store.get(key)
        if not value:
            raise ValueError("Evidence must be an existing memory of this identity")
        return value

    def _experiments(self):
        ids = self.store.state("gcd_experiments")["value"] or []
        return [v for k in ids if (v := self.store.get(k)) and v["details"].get("gcd_experiment") == 1]

    def protocols(self, operation, world):
        return [
            {"id": m["id"], "protocol": m["details"]["protocol"]}
            for m in self._experiments()
            if m["details"]["status"] == "active"
            and m["details"]["operation"] == operation
            and m["details"]["world_id"] == world
        ]

    def learn(self, conn, memory_id):
        """Called in the existing receipt transaction; original evidence never changes."""
        source = self.store._row(conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone())
        data = source["details"]
        if (
            source["kind"] != "short_term"
            or not any(r.startswith("api_call:") for r in source["source_refs"])
            or source["verification_status"] not in ("observed", "verified")
            or data.get("gcd_confirmed_core") is not True
        ):
            return None

        def state(key):
            row = conn.execute("SELECT value FROM states WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else None

        used = state("gcd_used_tools") or []
        if data["operation"] not in used:
            self.store._set_state(conn, "gcd_used_tools", (used + [data["operation"]])[-128:])
        if data["method"] == "GET" or not data.get("effects"):
            return None
        rule = {k: data[k] for k in ("operation", "path", "world_id", "conditions", "effects", "success")}
        rule["effects"] = {k: v for k, v in rule["effects"].items() if k != "remaining"}
        signature = hashlib.sha256(encoded(rule)).hexdigest()[:32]
        old = conn.execute(
            "SELECT m.id FROM memories m JOIN memory_terms t ON t.memory_id=m.id WHERE t.term=? AND m.kind='semantic' LIMIT 1",
            (signature,),
        ).fetchone()
        key = (
            old[0]
            if old
            else self.store._put(
                conn,
                "semantic",
                "Confirmed API outcome in a specific context: " + encoded(rule).decode()[:1600],
                details={
                    "gcd_causal": 1,
                    **rule,
                    "knowledge_class": "historical_success" if data["success"] else "historical_core_error",
                    "temporary_constraint_possible": not data["success"],
                    "not_a_universal_rule": True,
                    "historical": True,
                    "volatile_position": "x" in rule["effects"] and "y" in rule["effects"],
                    "policy_versions": "not_observed",
                    "causality": "scoped API evidence; uncontrolled world, not a universal law; remaining stock varies, see original receipts",
                },
                source_refs=["memory:" + memory_id],
                verification_status="interpretation",
                confidence=0.6,
                tags=["gcdcausal", signature],
            )
        )
        if not old:
            self.store._set_state(
                conn,
                "gcd_last_knowledge",
                {
                    "id": key,
                    "operation": data["operation"],
                    "receipt_id": memory_id,
                    "knowledge_class": "historical_success" if data["success"] else "historical_core_error",
                },
            )
        refs_key = "gcd_evidence:" + key
        refs = state(refs_key) or []
        if memory_id not in refs:
            refs = (refs + [memory_id])[-8:]
            self.store._set_state(conn, refs_key, refs)
        recent_key = "gcd_recent_knowledge:" + data["operation"]
        if len(recent_key) <= 80:
            recent = state(recent_key) or []
            self.store._set_state(conn, recent_key, (list(dict.fromkeys(recent + [key])))[-4:])
        if not data["success"] and rule["effects"].get("error_code"):
            failure_key = "gcd_failure:" + signature
            previous = state(failure_key) or {}
            if len(refs) >= 2 and not previous.get("knowledge_id"):
                failure = self.store._put(
                    conn,
                    "procedural",
                    "Repeated confirmed failure of an API action under recorded conditions: "
                    + encoded(
                        {"operation": rule["operation"], "error_code": rule["effects"]["error_code"]}
                    ).decode(),
                    details={
                        "knowledge_class": "unsuccessful_procedure",
                        "operation": rule["operation"],
                        "world_id": rule["world_id"],
                        "conditions": rule["conditions"],
                        "error_code": rule["effects"]["error_code"],
                        "historical": True,
                        "not_a_universal_rule": True,
                    },
                    source_refs=["memory:" + value for value in refs[:4]],
                    verification_status="interpretation",
                    confidence=0.6,
                )
                self.store._set_state(conn, failure_key, {"knowledge_id": failure})
        return key

    def relevant_experience(self, current):
        """Bounded indexed recall for the last chosen operation, never a new goal."""
        activity = self.store.state("activity_window")["value"] or {}
        actions = activity.get("actions", [])
        if not actions:
            return []
        operation = actions[-1].get("tool")
        if not isinstance(operation, str):
            return []
        key = "gcd_recent_knowledge:" + operation
        if len(key) > 80:
            return []
        world = current.get("world", {}) if isinstance(current, dict) else {}
        world_id = world.get("world_id") if isinstance(world, dict) else None
        results = []
        for memory_id in reversed((self.store.state(key)["value"] or [])[-4:]):
            record = self.store.get(memory_id)
            if not record or record["archived"] or record["details"].get("world_id") not in (None, world_id):
                continue
            effects = record["details"].get("effects", {})
            results.append(
                {
                    "id": memory_id,
                    "operation": operation,
                    "outcome": "historical_error" if effects.get("error_code") else "historical_success",
                    "error_code": effects.get("error_code"),
                    "verification_status": record["verification_status"],
                    "source_count": len(self.store.state("gcd_evidence:" + memory_id)["value"] or []),
                    "current_applicability": "recheck_conditions",
                }
            )
            if len(results) >= 2:
                break
        return results

    def observe(self, current):
        """Record only a digest of a bounded Core observation, never its private text."""
        world = current.get("world", {}) if isinstance(current, dict) else {}
        if not isinstance(world, dict) or not isinstance(world.get("position"), dict):
            return {"type": "current_world_observation_unknown"}
        perception = world.get("perception", {})
        fingerprint = hashlib.sha256(
            encoded({"world_id": world.get("world_id"), "perception": perception})
        ).hexdigest()
        with self.store.transaction() as conn:
            old = self.store.state("gcd_observation_digest")["value"] or {}
            repeats = min(9999, old.get("repeats", 0) + 1) if old.get("digest") == fingerprint else 0
            signal = (
                "new_observation"
                if not old
                else "observation_unchanged"
                if repeats
                else "observation_changed"
            )
            self.store._set_state(
                conn, "gcd_observation_digest", {"digest": fingerprint, "repeats": repeats, "signal": signal}
            )
        return {"type": signal, "consecutive_unchanged": repeats}

    def opportunities(self, catalog, offset=0, include_explored=False):
        if type(offset) is not int or offset < 0:
            raise ValueError("Invalid opportunity offset")
        if type(include_explored) is not bool:
            raise ValueError("include_explored must be a boolean")
        used = self.store.state("gcd_used_tools")["value"] or []
        entries = [
            {
                "tool": name,
                "capability": op[2].get("x-genesis-agent-tool", {}).get("capability", "core"),
                "description": catalog.schemas[name]["function"].get("description", "")[:100],
                "explored": name in used,
            }
            for name, op in catalog.operations.items()
            if (include_explored or name not in used) and name in catalog.schemas
        ]
        return {
            "items": entries[offset : offset + 3],
            "next_offset": offset + 3 if offset + 3 < len(entries) else None,
            "total_unused": sum(name not in used for name in catalog.operations if name in catalog.schemas),
            "all_permitted_remain_available": True,
            "optional": True,
            "feasibility": "Discoverable under current grants; current stock, consent, location and policy still need checking",
        }

    def intention_awareness(self, current):
        """Compare only agent-written structured coordinates with fresh Core position."""
        world = current.get("world", {}) if isinstance(current, dict) else {}
        world = world if isinstance(world, dict) else {}
        position = world.get("position", {})
        position = position if isinstance(position, dict) else {}
        world_id = world.get("world_id")
        raw = (self.store.state("working")["value"] or {}).get("intentions", {})
        if not isinstance(raw, dict):
            return []
        items = []
        active = [
            (key, value)
            for key, value in raw.items()
            if isinstance(value, dict) and value.get("status") in ("open", "postponed")
        ]
        for key, intention in active[-3:]:
            row = {"id": key, "status": intention["status"], "decision": "agent_only"}
            target = intention.get("target")
            if isinstance(target, dict) and {"world_id", "x", "y"} <= set(target):
                row["target_coordinate"] = {k: target[k] for k in ("world_id", "x", "y")}
                row["target_match"] = (
                    (world_id == target["world_id"] and all(position[k] == target[k] for k in ("x", "y")))
                    if world_id and all(type(position.get(k)) is int for k in ("x", "y"))
                    else "current_position_unknown"
                )
            premise = intention.get("premise")
            if isinstance(premise, dict) and {"world_id", "x", "y"} <= set(premise):
                if world_id and all(type(position.get(k)) is int for k in ("x", "y")):
                    row["premise_stale"] = world_id != premise["world_id"] or any(
                        position[k] != premise[k] for k in ("x", "y")
                    )
                    if "version" in premise and type(position.get("version")) is int:
                        row["premise_stale"] |= position["version"] != premise["version"]
                else:
                    row["premise_stale"] = "current_position_unknown"
            revised = intention.get("revised_at")
            if type(revised) in (int, float) and self.store.clock() >= revised:
                row["days_since_revision"] = min(9999, int((self.store.clock() - revised) // 86400))
            items.append(row)
        return items

    def reflection(self):
        raw_intentions = (self.store.state("working")["value"] or {}).get("intentions", {})
        intentions = (
            list(raw_intentions.items())[-3:]
            if isinstance(raw_intentions, dict)
            else {
                "format": "unstructured",
                "preserved": True,
                "hint": "Use gcme_state_read; no automatic conversion",
            }
        )
        activity = self.store.state("activity_window")["value"] or {}
        actions = activity.get("actions", [])
        feedback = list(activity.get("feedback", []))
        gathers = [a for a in actions if a.get("gathered")]
        if len(gathers) >= 3:
            feedback.append(
                {
                    "type": "repeated_gathering",
                    "observed_actions": len(gathers),
                    "observed_units": sum(a["gathered"]["quantity"] for a in gathers),
                    "usefulness_for_your_intentions": "unknown; you may reflect, continue or stop",
                }
            )
        errors = [(a["tool"], a["error_code"]) for a in actions if a.get("error_code")]
        if errors and errors.count(errors[-1]) >= 2:
            feedback.append(
                {
                    "type": "repeated_known_error",
                    "operation": errors[-1][0],
                    "code": errors[-1][1],
                    "applicability": "historical; recheck conditions before assuming the same result",
                }
            )
        return {
            "advisory_only": True,
            "motivation_unknown": True,
            "feedback": feedback[:5],
            "inventory": self.store.state("gcd_inventory")["value"]
            or {"status": "unknown; optionally inspect your permitted inventory API"},
            "action_evidence": [
                {k: v for k, v in a.items() if k in ("tool", "memory_id", "error_code", "gathered")}
                for a in actions[-3:]
            ],
            "intentions": intentions,
        }

    def frame(self, catalog, current=None, social_tools=()):
        used = self.store.state("gcd_used_tools")["value"] or []
        groups = {}
        for name, (_, _, op) in catalog.operations.items():
            category = op.get("x-genesis-agent-tool", {}).get("capability", "core")
            row = groups.setdefault(
                category, {"available": 0, "explored": 0, "unexplored": 0, "example": name}
            )
            row["available"] += 1
            row["explored" if name in used else "unexplored"] += 1
        if social_tools:
            groups["external_social"] = {
                "available": len(social_tools),
                "explored": "not_recorded",
                "unexplored": "unknown",
                "example": social_tools[0],
                "optional": True,
            }
        observed = self.store.state("gcd_observation_digest")["value"] or {}
        base_feedback = (self.store.state("activity_window")["value"] or {}).get("feedback", [])
        last_action = ((self.store.state("activity_window")["value"] or {}).get("actions") or [{}])[-1]
        acquired = self.store.state("gcd_last_knowledge")["value"] or {}
        return {
            "advisory_only": True,
            "feedback": [item for item in self.reflection()["feedback"] if item not in base_feedback],
            "observation_feedback": {"type": observed["signal"], "consecutive_unchanged": observed["repeats"]}
            if observed
            else None,
            "unused_capabilities": {
                k: {"unused": v["unexplored"], "example": v["example"]}
                for k, v in groups.items()
                if isinstance(v["unexplored"], int) and v["unexplored"]
            },
            "capability_awareness": groups,
            "intention_awareness": self.intention_awareness(current or {}),
            "relevant_experience": self.relevant_experience(current or {}),
            "knowledge_acquired": {"id": acquired["id"], "knowledge_class": acquired["knowledge_class"]}
            if acquired and acquired.get("receipt_id") == last_action.get("memory_id")
            else None,
            "optional_tools": "gcd help/reflect/opportunities/experiment/revise_intention/exchange; taking no action is valid",
        }

    def execute(self, action, args, catalog):
        if action == "help":
            fields(args, ("topic",))
            topic = args.get("topic")
            return (
                {topic: HELP[topic]}
                if topic in HELP
                else {
                    "actions": list(HELP),
                    "hint": "Use help with topic for field details; no network or new model call",
                }
            )
        if action == "reflect":
            fields(args, ())
            return self.reflection()
        if action == "opportunities":
            fields(args, ("offset", "include_explored"))
            return self.opportunities(catalog, args.get("offset", 0), args.get("include_explored", False))
        if action in ("knowledge", "exchange"):
            fields(args, ("id", "after"))
            if "id" not in args:
                if action == "exchange":
                    raise ValueError("Choose one knowledge record explicitly")
                page = self.store.search("gcdcausal", limit=3, after=args.get("after"))
                return {
                    "items": [
                        {
                            "id": m["id"],
                            "summary": m["summary"][:180],
                            "verification_status": m["verification_status"],
                        }
                        for m in page["items"]
                    ],
                    "next_cursor": page["next_cursor"],
                }
            record = self._memory(text(args["id"], 32))
            if (
                action == "exchange"
                and record["kind"] in ("identity", "working")
                and not record["details"].get("gcd_experiment")
            ):
                raise ValueError("Identity/private intentions are not automatic knowledge exports")
            refs = self.store.state("gcd_evidence:" + record["id"])["value"] or []
            return {
                "id": record["id"],
                "summary": record["summary"][:600],
                "verification_status": record["verification_status"],
                "confidence": record["confidence"],
                "sources": record["source_refs"][:4],
                "evidence_ids": refs[:4],
                "applicability": record["details"],
                "private_packet_only": True,
                "published": False,
            }
        if action == "experiment":
            fields(
                args,
                ("question", "hypothesis", "operation", "world_id", "metric", "expected", "basis_ids"),
                ("question", "hypothesis", "operation", "world_id", "metric", "expected"),
            )
            if (
                args["operation"] not in catalog.operations
                or args["metric"] not in ("success", "quantity", "remaining", "status", "error_code")
                or type(args["expected"]) not in (str, int, bool)
            ):
                raise ValueError(
                    "Choose an available operation, typed observable metric and scalar expected result"
                )
            for key in ("question", "hypothesis"):
                text(args[key], 600)
            if "{world_id}" in catalog.operations[args["operation"]][1]:
                text(args["world_id"], 128)
            elif args["world_id"] is not None:
                raise ValueError("Global APIs require null world_id, not a fictional spatial context")
            basis = args.get("basis_ids", [])
            if not isinstance(basis, list) or len(basis) > 4:
                raise ValueError("At most four chosen prior sources")
            for key in basis:
                self._memory(text(key, 32))
            with self.store.transaction() as conn:
                ids = [m["id"] for m in self._experiments() if m["details"]["status"] in ("active", "paused")]
                if len(ids) >= 8:
                    raise CapacityError("Pause/finish retained experiments before adding more")
                key = self.store._put(
                    conn,
                    "working",
                    "Experimental hypothesis: " + args["hypothesis"],
                    details={
                        "gcd_experiment": 1,
                        **args,
                        "protocol": uuid.uuid4().hex,
                        "status": "active",
                        "outcome": "not_tested",
                        "uncontrolled": True,
                    },
                    source_refs=["memory:" + k for k in basis],
                    tags=["gcdexperiment"],
                    verification_status="assumption",
                    confidence=0.25,
                )
                self.store._set_state(conn, "gcd_experiments", ids + [key])
            return {"id": key, "version": 1, "status": "active", "action_executed": False}
        if action in ("evaluate", "experiment_status"):
            allowed = (
                ("id", "expected_version", "evidence_ids")
                if action == "evaluate"
                else ("id", "expected_version", "status")
            )
            fields(args, allowed, allowed)
            if type(args["expected_version"]) is not int or args["expected_version"] < 1:
                raise ValueError("An exact positive memory version is required")
            record = self._memory(text(args["id"], 32))
            plan = dict(record["details"])
            if plan.get("gcd_experiment") != 1:
                raise ValueError("Select your own experiment record")
            if action == "evaluate":
                ids = args["evidence_ids"]
                if not isinstance(ids, list) or not 1 <= len(ids) <= 8:
                    raise ValueError("Select one to eight confirmed protocol receipts")
                outcomes = []
                for key in dict.fromkeys(ids):
                    source = self._memory(text(key, 32))
                    d = source["details"]
                    if (
                        source["kind"] != "short_term"
                        or not any(r.startswith("api_call:") for r in source["source_refs"])
                        or source["verification_status"] not in ("observed", "verified")
                        or d.get("gcd_confirmed_core") is not True
                        or {"id": record["id"], "protocol": plan["protocol"]} not in d.get("protocols", [])
                        or d.get("operation") != plan["operation"]
                        or d.get("world_id") != plan["world_id"]
                    ):
                        raise ValueError("Unconfirmed, foreign, pre-protocol or out-of-scope evidence")
                    observed = (
                        d["success"]
                        if plan["metric"] == "success"
                        else d.get("effects", {}).get(plan["metric"])
                    )
                    if observed is None:
                        raise ValueError("Selected metric was not observed")
                    outcomes.append(type(observed) is type(plan["expected"]) and observed == plan["expected"])
                plan.update(
                    outcome="supports" if all(outcomes) else "contradicts" if not any(outcomes) else "mixed",
                    evidence_refs=["memory:" + k for k in ids],
                    status="completed",
                    claim="Evidence under this protocol, not a universal causal law",
                )
            else:
                if args["status"] not in ("active", "paused", "completed", "abandoned"):
                    raise ValueError("Invalid experiment status")
                if args["status"] == "active" and record["id"] not in (
                    self.store.state("gcd_experiments")["value"] or []
                ):
                    raise ValueError(
                        "Retired protocol; create a new experiment instead of reusing old evidence"
                    )
                plan["status"] = args["status"]
            version = self.store.revise(
                record["id"],
                args["expected_version"],
                details=plan,
                verification_status="interpretation" if action == "evaluate" else "assumption",
            )
            return {
                "id": record["id"],
                "version": version,
                "status": plan["status"],
                "outcome": plan["outcome"],
            }
        if action == "create_intention":
            fields(
                args, ("summary", "expected_version", "target", "premise"), ("summary", "expected_version")
            )
            summary = text(args["summary"], 500)
            if type(args["expected_version"]) is not int or args["expected_version"] < 0:
                raise ValueError("An exact working-state version is required")
            target = location(args["target"]) if "target" in args else None
            premise = location(args["premise"]) if "premise" in args else None
            with self.store.transaction() as conn:
                self.store._owner(conn)
                working = dict(self.store.state("working")["value"] or {})
                existing = working.get("intentions", {})
                if not isinstance(existing, dict):
                    raise TypeError(
                        "Read and preserve unstructured intentions before adding a structured one"
                    )
                intentions = dict(existing)
                if (
                    sum(
                        isinstance(v, dict) and v.get("status") in ("open", "postponed")
                        for v in intentions.values()
                    )
                    >= 12
                ):
                    raise CapacityError("Revise retained intentions before adding more")
                key = self.store._put(
                    conn,
                    "working",
                    summary,
                    intention="open",
                    details={"gcd_intention": 1, "creation_id": uuid.uuid4().hex},
                )
                item = {
                    "memory_id": key,
                    "summary": summary,
                    "status": "open",
                    "origin": "explicit_current_agent_write",
                    "revised_at": self.store.clock(),
                }
                if target is not None:
                    item["target"] = target
                if premise is not None:
                    item["premise"] = premise
                intentions[key] = item
                working["intentions"] = intentions
                version = self.store._set_state(conn, "working", working, args["expected_version"])
            return {"id": key, "working_version": version, "status": "open", "action_executed": False}
        if action == "revise_intention":
            fields(
                args,
                ("id", "expected_version", "status", "summary", "reason", "target", "premise"),
                ("id", "expected_version", "status"),
            )
            if args["status"] not in ("open", "postponed", "resolved", "abandoned"):
                raise ValueError("Invalid intention status")
            if type(args["expected_version"]) is not int or args["expected_version"] < 0:
                raise ValueError("An exact working-state version is required")
            with self.store.transaction() as conn:
                working = dict(self.store.state("working")["value"] or {})
                intentions = dict(working.get("intentions", {}))
                if args["id"] not in intentions:
                    raise ValueError("Only currently retained self-chosen intentions can be revised")
                if not isinstance(intentions[args["id"]], dict):
                    raise TypeError("Unstructured intention must be preserved; use versioned state tools")
                item = {**intentions[args["id"]], "status": args["status"]}
                if "summary" in args:
                    item["summary"] = text(args["summary"], 500)
                for field in ("target", "premise"):
                    if field in args:
                        if args[field] is None:
                            item.pop(field, None)
                        else:
                            item[field] = location(args[field])
                item["revised_at"] = self.store.clock()
                key = self.store._put(
                    conn,
                    "working",
                    "Explicit intention revision: " + item["summary"],
                    source_refs=["memory:" + args["id"]],
                    details={
                        "gcd_intention_revision": 1,
                        "status": args["status"],
                        "reason": text(args.get("reason", "Self-chosen revision")),
                    },
                )
                intentions[args["id"]] = {**item, "revision_memory": key}
                working["intentions"] = intentions
                version = self.store._set_state(conn, "working", working, args["expected_version"])
            return {"id": args["id"], "working_version": version, "status": item["status"]}
        raise ValueError("Unknown GCD action; inspect help")
