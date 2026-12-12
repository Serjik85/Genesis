"""GCD: bounded voluntary reflection and evidence-scoped learning in existing GCME.

No model, networking, scheduler, separate database, objective or execution engine.
"""

import hashlib
import json
import uuid

from .model import CapacityError, encoded

HELP = {
    "reflect": "Optional activity/error/gathering feedback and historical inventory. No goal inference or action prohibition.",
    "opportunities": "Unused permitted tools; arguments: offset (integer). All catalog tools remain independently searchable.",
    "knowledge": "Read causal evidence: arguments id (memory id), or offset for a page of learned facts.",
    "experiment": "Create a self-chosen experiment: question, hypothesis, operation (permitted exact tool), world_id (null for global APIs), metric (success/quantity/remaining/status/error_code), expected (JSON scalar); optional basis_ids (up to 4 private memory ids). No action is executed.",
    "evaluate": "Evaluate experiment: id, expected_version, evidence_ids (1–8 confirmed receipts recorded while this protocol was active). Mixed/supports/contradicts is evidence in that context, never a universal causal proof.",
    "experiment_status": "Explicitly change experiment status: id, expected_version, status (active/paused/completed/abandoned). Original hypothesis/history remains.",
    "revise_intention": "Revise a current self-chosen intention: id, expected_version (working state), status (open/postponed/resolved/abandoned), optional summary and reason. Other goals/plans are preserved.",
    "exchange": "Prepare a voluntary knowledge packet: id. No network/publication. Share through existing permitted Core or GSB tools only if chosen; external advice remains unverified.",
}


def fields(args, allowed, required=()):
    if not isinstance(args, dict) or set(args) - set(allowed) or any(k not in args for k in required):
        raise ValueError("Missing or unsupported GCD fields; use help for this action")


def text(value, maximum=600):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError("A bounded nonempty string is required")
    return value


def evidence(method, path, args, result, confirmed, protocols):
    """Only typed response fields; content of objects/messages/advice is never a fact."""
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
        refs_key = "gcd_evidence:" + key
        refs = state(refs_key) or []
        if memory_id not in refs:
            self.store._set_state(conn, refs_key, (refs + [memory_id])[-8:])
        return key

    def opportunities(self, catalog, offset=0):
        if type(offset) is not int or offset < 0:
            raise ValueError("Invalid opportunity offset")
        used = self.store.state("gcd_used_tools")["value"] or []
        entries = [
            {
                "tool": name,
                "capability": op[2].get("x-genesis-agent-tool", {}).get("capability", "core"),
                "description": catalog.schemas[name]["function"].get("description", "")[:100],
            }
            for name, op in catalog.operations.items()
            if name not in used and name in catalog.schemas
        ]
        return {
            "items": entries[offset : offset + 3],
            "next_offset": offset + 3 if offset + 3 < len(entries) else None,
            "total_unused": len(entries),
            "optional": True,
            "feasibility": "Discoverable under current grants; current stock, consent, location and policy still need checking",
        }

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

    def frame(self, catalog):
        used = self.store.state("gcd_used_tools")["value"] or []
        groups = {}
        for name, (_, _, op) in catalog.operations.items():
            if name not in used:
                category = op.get("x-genesis-agent-tool", {}).get("capability", "core")
                groups.setdefault(category, {"unused": 0, "example": name})["unused"] += 1
        return {
            "advisory_only": True,
            "feedback": self.reflection()["feedback"],
            "unused_capabilities": groups,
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
            fields(args, ("offset",))
            return self.opportunities(catalog, args.get("offset", 0))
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
        if action == "revise_intention":
            fields(
                args,
                ("id", "expected_version", "status", "summary", "reason"),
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
                item = {**intentions[args["id"]], "status": args["status"]}
                if "summary" in args:
                    item["summary"] = text(args["summary"], 500)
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
