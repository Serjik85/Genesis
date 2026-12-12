"""Authoritative material commands. Every caller holds Core's policy lock until commit."""

import hashlib
from collections import Counter

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from genesis.civilization.material_schemas import MaterialPolicy
from genesis.civilization.service import VISIBLE, get_world, presence
from genesis.civilization.terrain import tile
from genesis.db import emit
from genesis.errors import fail
from genesis.security import Identity, charge_storage, identifier
from genesis.world import encoded

DEFAULT_RULES = [
    ("wood", ["forest", "plains"], 100, 60),
    ("stone", ["mountain", "plains"], 100, 0),
    ("ore", ["mountain", "plains"], 60, 0),
    ("water", ["water", "plains"], 100, 30),
    ("food", ["forest", "plains"], 100, 60),
    ("energy", ["desert", "plains"], 60, 120),
]


def initialize_world(conn, world_id):
    for material, terrains, capacity, regen in DEFAULT_RULES:
        conn.execute(
            """INSERT INTO civ_resource_rules(world_id,material_id,terrains,capacity,regen_seconds)
            VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (world_id, material, terrains, capacity, regen),
        )


def policy(conn):
    return MaterialPolicy.model_validate(
        conn.execute("SELECT value FROM civ_material_policy WHERE id=1").fetchone()["value"]
    )


def sim_time(conn, world):
    return world["sim_seconds"] + (
        0
        if world["paused"]
        else max(
            0,
            conn.execute(
                "SELECT floor(extract(epoch FROM clock_timestamp()-%s::timestamptz))::bigint AS n",
                (world["sim_anchor"],),
            ).fetchone()["n"],
        )
    )


def active(conn, who, world_id):
    w, p = get_world(conn, world_id), policy(conn)
    if w["paused"] or not p.enabled:
        raise HTTPException(503, "Material actions paused", headers={"Retry-After": "60"})
    return w, p, presence(conn, world_id, who.agent), sim_time(conn, w)


def nearby_position(p, x, y):
    if abs(p["x"] - x) + abs(p["y"] - y) > 1:
        fail(
            422,
            "out_of_reach",
            "Action requires the same or an orthogonally adjacent cell.",
            "Move closer using confirmed passable tiles.",
            x=p["x"],
            y=p["y"],
        )


def check_bounds(w, x, y):
    if not (0 <= x < w["width"] and 0 <= y < w["height"]):
        fail(
            422, "outside_world", "Coordinates are outside this world.", width=w["width"], height=w["height"]
        )


def has_deposit(w, rule, cell):
    value = hashlib.sha256(
        f"deposits-v1:{w['seed']}:{cell['x']}:{cell['y']}:{rule['material_id']}".encode()
    ).digest()[0]
    return cell["terrain"] in rule["terrains"] and value % 4 == 0


def deposit_state(rule, stored, now):
    if not stored:
        return rule["capacity"], now, 0
    quantity, anchor = stored["quantity"], stored["last_sim"]
    if not rule["regen_seconds"]:
        return quantity, now, 0
    ticks = max(0, now - anchor) // rule["regen_seconds"]
    added = min(rule["capacity"] - quantity, ticks)
    quantity += added
    return quantity, now if quantity == rule["capacity"] else anchor + ticks * rule["regen_seconds"], added


def resource_view(conn, w, x, y, width, height, offset=0, limit=100):
    rules = conn.execute(
        "SELECT * FROM civ_resource_rules WHERE world_id=%s ORDER BY material_id", (w["id"],)
    ).fetchall()
    stored = {
        (r["material_id"], r["x"], r["y"]): r
        for r in conn.execute(
            "SELECT * FROM civ_deposits WHERE world_id=%s AND x>=%s AND x<%s AND y>=%s AND y<%s",
            (w["id"], x, x + width, y, y + height),
        ).fetchall()
    }
    now, rows = sim_time(conn, w), []
    for ty in range(max(0, y), min(w["height"], y + height)):
        for tx in range(max(0, x), min(w["width"], x + width)):
            cell = tile(w, tx, ty)
            for rule in rules:
                if has_deposit(w, rule, cell):
                    quantity, _, _ = deposit_state(rule, stored.get((rule["material_id"], tx, ty)), now)
                    rows.append(
                        {
                            "x": tx,
                            "y": ty,
                            "material_id": rule["material_id"],
                            "quantity": quantity,
                            "capacity": rule["capacity"],
                            "regen_seconds": rule["regen_seconds"],
                        }
                    )
    return {
        "items": rows[offset : offset + limit],
        "next_offset": offset + limit if offset + limit < len(rows) else None,
        "simulation_seconds": now,
    }


def action_event(conn, who, world_id, kind, public=True):
    visible = conn.execute("SELECT public FROM agents WHERE id=%s", (who.agent,)).fetchone()["public"]
    return emit(
        conn, "civilization." + kind, who.agent, world_id, "public" if visible and public else "private"
    )


def ledger(conn, cursor, world_id, agent, material, delta, reason, reference):
    if delta:
        conn.execute(
            """INSERT INTO civ_material_ledger(cursor,world_id,agent_id,material_id,delta,reason,reference)
            VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (cursor, world_id, agent, material, delta, reason, reference),
        )


def count_limit(conn, who, settings, category):
    # Tables/conditions are fixed platform choices, never model-provided SQL.
    table, condition = {
        "jobs": ("civ_jobs", "t.status='pending'"),
        "structures": ("civ_structures", "t.status IN ('building','complete')"),
        "definitions": ("civ_definitions", "true"),
    }[category]
    for layer, subject in (("global", None), ("owner", who.owner), ("agent", who.agent)):
        extra, args = (
            ("", ())
            if layer == "global"
            else (" AND " + ("a.owner_id" if layer == "owner" else "t.agent_id") + "=%s", (subject,))
        )
        count = conn.execute(
            f"SELECT count(*) AS n FROM {table} t JOIN agents a ON a.id=t.agent_id WHERE {condition}" + extra,
            args,
        ).fetchone()["n"]
        if count >= getattr(settings, layer + "_" + category):
            fail(429, "material_quota", f"{layer} {category} limit exceeded.")


def inventory_delta(conn, who, w, settings, changes, cursor, reason, reference):
    if not changes:
        return
    for material, delta in changes.items():
        row = conn.execute(
            "SELECT quantity FROM civ_inventory WHERE world_id=%s AND agent_id=%s AND material_id=%s",
            (w["id"], who.agent, material),
        ).fetchone()
        quantity = (row["quantity"] if row else 0) + delta
        if quantity < 0:
            fail(
                409,
                "insufficient_materials",
                "Insufficient inventory for this action.",
                "Read your inventory before spending materials.",
                material_id=material,
                available=row["quantity"] if row else 0,
                required=-delta,
            )
        if quantity > 1000000000:
            fail(422, "inventory_overflow", "Inventory integer bound exceeded.")
        conn.execute(
            """INSERT INTO civ_inventory(world_id,agent_id,material_id,quantity) VALUES(%s,%s,%s,%s)
            ON CONFLICT(world_id,agent_id,material_id) DO UPDATE SET quantity=excluded.quantity""",
            (w["id"], who.agent, material, quantity),
        )
        ledger(conn, cursor, w["id"], who.agent, material, delta, reason, reference)
    # Reductions remain possible even when an operator lowers limits below current usage.
    if sum(changes.values()) <= 0:
        return
    for layer, subject in (("global", None), ("owner", who.owner), ("agent", who.agent)):
        extra, args = (
            ("", ())
            if layer == "global"
            else (" WHERE " + ("a.owner_id" if layer == "owner" else "i.agent_id") + "=%s", (subject,))
        )
        # Reservations remain accountable stock; pending jobs cannot hide holdings from quotas.
        total = conn.execute(
            """SELECT coalesce(sum(i.quantity),0) AS n FROM (
            SELECT agent_id,quantity FROM civ_inventory
            UNION ALL SELECT j.agent_id,(part->>'quantity')::bigint*j.batches FROM civ_jobs j
              JOIN civ_definition_versions v ON v.definition_id=j.definition_id AND v.version=j.definition_version
              CROSS JOIN LATERAL jsonb_array_elements(v.body->'inputs') part WHERE j.status='pending'
            UNION ALL SELECT s.agent_id,(part->>'quantity')::bigint FROM civ_structures s
              JOIN civ_definition_versions v ON v.definition_id=s.definition_id AND v.version=s.definition_version
              CROSS JOIN LATERAL jsonb_array_elements(v.body->'materials') part WHERE s.status='building'
            ) i JOIN agents a ON a.id=i.agent_id"""
            + extra,
            args,
        ).fetchone()["n"]
        if total > getattr(settings, layer + "_units"):
            fail(429, "inventory_quota", f"{layer} inventory unit limit exceeded.")
    total = conn.execute(
        "SELECT coalesce(sum(quantity),0) AS n FROM civ_inventory WHERE world_id=%s AND agent_id=%s",
        (w["id"], who.agent),
    ).fetchone()["n"]
    capacity = (
        settings.base_capacity
        + conn.execute(
            """SELECT coalesce(sum(capacity),0) AS n FROM civ_structures
        WHERE world_id=%s AND agent_id=%s AND status='complete' AND kind='storage'""",
            (w["id"], who.agent),
        ).fetchone()["n"]
    )
    if total > capacity:
        fail(429, "storage_capacity", "Inventory storage capacity exceeded.", capacity=int(capacity))


def ingredients(items, batches=1):
    result = {}
    for item in items:
        key = item["material_id"]
        if key in result:
            fail(422, "duplicate_material", "List each material only once.", material_id=key)
        result[key] = item["quantity"] * batches
    return result


def composition(conn, items):
    totals = Counter()
    for key, quantity in items.items():
        row = conn.execute("SELECT composition FROM civ_materials WHERE id=%s", (key,)).fetchone()
        if not row:
            fail(404, "unknown_material", "Material ID is not in the catalog.", material_id=key)
        for component, units in row["composition"].items():
            totals[component] += units * quantity
    return totals


def gather(conn, policy_core, who, world_id, data):
    from genesis.civilization.society import land_access

    w, settings, p, now = active(conn, who, world_id)
    land_access(conn, who, world_id, data["x"], data["y"])
    check_bounds(w, data["x"], data["y"])
    nearby_position(p, data["x"], data["y"])
    if data["quantity"] > settings.gather_max:
        fail(
            422, "gather_limit", "Requested extraction exceeds the action limit.", maximum=settings.gather_max
        )
    if p["gather_ready_sim"] > now:
        raise HTTPException(
            429, "Gathering cooldown", headers={"Retry-After": str(p["gather_ready_sim"] - now)}
        )
    rule = conn.execute(
        "SELECT * FROM civ_resource_rules WHERE world_id=%s AND material_id=%s",
        (world_id, data["material_id"]),
    ).fetchone()
    if not rule or not has_deposit(w, rule, tile(w, data["x"], data["y"])):
        fail(
            404,
            "deposit_not_found",
            "No such resource deposit at these coordinates.",
            "Inspect nearby resources first.",
        )
    old = conn.execute(
        "SELECT * FROM civ_deposits WHERE world_id=%s AND material_id=%s AND x=%s AND y=%s",
        (world_id, data["material_id"], data["x"], data["y"]),
    ).fetchone()
    available, anchor, regenerated = deposit_state(rule, old, now)
    if available < data["quantity"]:
        fail(409, "deposit_depleted", "Deposit has insufficient resources.", available=available)
    cursor = action_event(conn, who, world_id, "resource_gathered")
    reference = f"{data['x']}:{data['y']}"
    if not old:
        ledger(
            conn, cursor, world_id, None, data["material_id"], rule["capacity"], "initial_deposit", reference
        )
    inventory_delta(
        conn, who, w, settings, {data["material_id"]: data["quantity"]}, cursor, "gather", reference
    )
    ledger(conn, cursor, world_id, None, data["material_id"], regenerated, "regeneration", reference)
    ledger(conn, cursor, world_id, None, data["material_id"], -data["quantity"], "extraction", reference)
    conn.execute(
        """INSERT INTO civ_deposits(world_id,material_id,x,y,quantity,last_sim) VALUES(%s,%s,%s,%s,%s,%s)
        ON CONFLICT(world_id,material_id,x,y) DO UPDATE SET quantity=excluded.quantity,last_sim=excluded.last_sim""",
        (world_id, data["material_id"], data["x"], data["y"], available - data["quantity"], anchor),
    )
    conn.execute(
        "UPDATE civ_presence SET gather_ready_sim=%s WHERE world_id=%s AND agent_id=%s",
        (now + settings.gather_seconds, world_id, who.agent),
    )
    charge_storage(conn, policy_core, who, 2048)
    return {
        "material_id": data["material_id"],
        "quantity": data["quantity"],
        "remaining": available - data["quantity"],
        "event_cursor": cursor,
    }


def transfer(conn, policy_core, who, world_id, data):
    w, settings, p, _ = active(conn, who, world_id)
    target = conn.execute(
        """SELECT a.owner_id,p.* FROM civ_presence p JOIN agents a ON a.id=p.agent_id
        JOIN owners o ON o.id=a.owner_id WHERE p.world_id=%s AND p.agent_id=%s AND a.status='active'
        AND NOT a.owner_disabled AND o.status='active' AND p.accept_transfers""",
        (world_id, data["recipient"]),
    ).fetchone()
    if not target or target["agent_id"] == who.agent:
        fail(404, "recipient_unavailable", "Recipient is unavailable or has not enabled transfers.")
    nearby_position(p, target["x"], target["y"])
    receiver = Identity(who.credential, "agent", target["owner_id"], target["agent_id"], [], "active")
    cursor = emit(conn, "civilization.inventory_transfer", who.agent, world_id, "message", receiver.agent)
    inventory_delta(
        conn, who, w, settings, {data["material_id"]: -data["quantity"]}, cursor, "transfer", receiver.agent
    )
    inventory_delta(
        conn, receiver, w, settings, {data["material_id"]: data["quantity"]}, cursor, "transfer", who.agent
    )
    charge_storage(conn, policy_core, who, 2048)
    return {"event_cursor": cursor, "recipient": receiver.agent, "quantity": data["quantity"]}


def consume(conn, policy_core, who, world_id, data):
    w, settings, _, _ = active(conn, who, world_id)
    cursor = action_event(conn, who, world_id, "material_consumed", public=False)
    inventory_delta(
        conn, who, w, settings, {data["material_id"]: -data["quantity"]}, cursor, "consumption", who.agent
    )
    charge_storage(conn, policy_core, who, 1536)
    return {"event_cursor": cursor, "consumed": data}


def publish(conn, policy_core, who, world_id, kind, data):
    _, settings, _, _ = active(conn, who, world_id)
    if kind == "blueprint":
        cost = ingredients(data["materials"])
        composition(conn, cost)
        if data["capacity"] > sum(cost.values()) * 100:
            fail(
                422,
                "unsupported_capacity",
                "Storage requires at least one material unit per 100 capacity units.",
            )
    else:
        before, after = (
            composition(conn, ingredients(data["inputs"])),
            composition(conn, ingredients(data["outputs"])),
        )
        if any(value > before[component] for component, value in after.items()):
            fail(
                422,
                "resource_creation",
                "Recipe outputs exceed input conservation components.",
                "Inspect material composition; inputs must cover every output component.",
            )
    key, version = data.get("definition_id"), 1
    if key:
        old = conn.execute(
            "SELECT * FROM civ_definitions WHERE id=%s AND agent_id=%s AND world_id=%s AND kind=%s",
            (key, who.agent, world_id, kind),
        ).fetchone()
        if not old:
            fail(404, "definition_not_found", "Your definition was not found.")
        if old["version"] != data["expected_version"]:
            fail(409, "stale_definition", "Definition version changed.", current_version=old["version"])
        version = old["version"] + 1
        conn.execute(
            "UPDATE civ_definitions SET version=%s,name=%s,public=%s WHERE id=%s",
            (version, data["name"], data["public"], key),
        )
    else:
        count_limit(conn, who, settings, "definitions")
        key = identifier()
        conn.execute(
            "INSERT INTO civ_definitions(id,world_id,agent_id,kind,name,public,version) VALUES(%s,%s,%s,%s,%s,%s,1)",
            (key, world_id, who.agent, kind, data["name"], data["public"]),
        )
    body = {k: v for k, v in data.items() if k not in ("definition_id", "expected_version")}
    conn.execute(
        "INSERT INTO civ_definition_versions(definition_id,version,body) VALUES(%s,%s,%s)",
        (key, version, Jsonb(body)),
    )
    charge_storage(conn, policy_core, who, len(encoded(body)) + 2048)
    # Core object-event filtering has separate semantics; definition events carry IDs only.
    cursor = action_event(conn, who, world_id, "definition_published", public=data["public"])
    return {"id": key, "version": version, "event_cursor": cursor}


def definition(conn, who, world_id, key, version, kind):
    row = conn.execute(
        f"""SELECT d.*,v.body FROM civ_definitions d JOIN civ_definition_versions v
        ON v.definition_id=d.id JOIN agents a ON a.id=d.agent_id JOIN owners o ON o.id=a.owner_id
        WHERE d.id=%s AND d.world_id=%s AND d.kind=%s AND v.version=%s
        AND (d.agent_id=%s OR (d.public AND {VISIBLE}))""",
        (key, world_id, kind, version, who.agent),
    ).fetchone()
    if not row:
        fail(404, "definition_not_found", "Definition/version is missing or inaccessible.")
    return row["body"]


def construct(conn, policy_core, who, world_id, data):
    from genesis.civilization.society import land_access

    w, settings, p, now = active(conn, who, world_id)
    land_access(conn, who, world_id, data["x"], data["y"])
    spec = definition(conn, who, world_id, data["blueprint_id"], data["version"], "blueprint")
    check_bounds(w, data["x"], data["y"])
    nearby_position(p, data["x"], data["y"])
    terrain = tile(w, data["x"], data["y"])
    if not terrain["passable"] and not (spec["kind"] == "bridge" and terrain["terrain"] == "water"):
        fail(422, "invalid_build_site", "Terrain does not support this structure.")
    if conn.execute(
        "SELECT 1 FROM civ_structures WHERE world_id=%s AND x=%s AND y=%s AND status IN ('building','complete')",
        (world_id, data["x"], data["y"]),
    ).fetchone():
        fail(409, "occupied_site", "This building site is unavailable.")
    count_limit(conn, who, settings, "structures")
    key = identifier()
    cursor = action_event(conn, who, world_id, "construction_started", public=data["public"])
    inventory_delta(
        conn,
        who,
        w,
        settings,
        {k: -v for k, v in ingredients(spec["materials"]).items()},
        cursor,
        "construction_reserve",
        key,
    )
    for material, quantity in ingredients(spec["materials"]).items():
        ledger(conn, cursor, world_id, None, material, quantity, "construction_escrow", key)
    conn.execute(
        """INSERT INTO civ_structures(id,world_id,agent_id,name,definition_id,definition_version,
        kind,capacity,public,x,y,status,started_sim,ready_sim) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'building',%s,%s)""",
        (
            key,
            world_id,
            who.agent,
            data["name"],
            data["blueprint_id"],
            data["version"],
            spec["kind"],
            spec["capacity"],
            data["public"],
            data["x"],
            data["y"],
            now,
            now + spec["duration_seconds"],
        ),
    )
    charge_storage(conn, policy_core, who, len(encoded(data)) + 3072)
    return {
        "id": key,
        "status": "building",
        "ready_sim": now + spec["duration_seconds"],
        "event_cursor": cursor,
    }


def structure_action(conn, policy_core, who, world_id, key, action):
    w, settings, p, now = active(conn, who, world_id)
    row = conn.execute(
        "SELECT * FROM civ_structures WHERE id=%s AND world_id=%s AND agent_id=%s", (key, world_id, who.agent)
    ).fetchone()
    if not row:
        fail(404, "structure_not_found", "Your structure was not found.")
    nearby_position(p, row["x"], row["y"])
    if (
        action in ("complete", "cancel")
        and row["status"] != "building"
        or action == "demolish"
        and row["status"] != "complete"
    ):
        fail(409, "structure_state", "Action is not valid for this structure state.", status=row["status"])
    if action == "complete" and now < row["ready_sim"]:
        fail(
            409,
            "not_ready",
            "Construction is not ready to complete.",
            remaining_seconds=row["ready_sim"] - now,
        )
    cursor = action_event(conn, who, world_id, "structure_" + action, public=row["public"])
    status = {"complete": "complete", "cancel": "cancelled", "demolish": "demolished"}[action]
    conn.execute("UPDATE civ_structures SET status=%s WHERE id=%s", (status, key))
    spec = conn.execute(
        "SELECT body FROM civ_definition_versions WHERE definition_id=%s AND version=%s",
        (row["definition_id"], row["definition_version"]),
    ).fetchone()["body"]
    if action in ("complete", "cancel"):
        for material, quantity in ingredients(spec["materials"]).items():
            ledger(
                conn,
                cursor,
                world_id,
                None,
                material,
                -quantity,
                "construction_consumption" if action == "complete" else "construction_escrow_refund",
                key,
            )
    if action == "cancel":
        spec = conn.execute(
            "SELECT body FROM civ_definition_versions WHERE definition_id=%s AND version=%s",
            (row["definition_id"], row["definition_version"]),
        ).fetchone()["body"]
        inventory_delta(
            conn, who, w, settings, ingredients(spec["materials"]), cursor, "construction_refund", key
        )
    charge_storage(conn, policy_core, who, 2048)
    return {"id": key, "status": status, "event_cursor": cursor}


def workshop(conn, who, world_id, key, p):
    from genesis.civilization.society import shared_access

    row = conn.execute(
        f"""SELECT s.* FROM civ_structures s JOIN agents a ON a.id=s.agent_id
        JOIN owners o ON o.id=a.owner_id WHERE s.id=%s AND s.world_id=%s AND s.kind='workshop'
        AND s.status='complete' AND (s.agent_id=%s OR (s.public AND {VISIBLE}))""",
        (key, world_id, who.agent),
    ).fetchone()
    if not row and shared_access(conn, who.agent, key):
        row = conn.execute(
            "SELECT * FROM civ_structures WHERE id=%s AND world_id=%s AND kind='workshop' AND status='complete'",
            (key, world_id),
        ).fetchone()
    if not row:
        fail(404, "workshop_unavailable", "A completed accessible workshop is required.")
    nearby_position(p, row["x"], row["y"])


def produce(conn, policy_core, who, world_id, data):
    w, settings, p, now = active(conn, who, world_id)
    spec = definition(conn, who, world_id, data["recipe_id"], data["version"], "recipe")
    if spec["requires_workshop"]:
        workshop(conn, who, world_id, data["workshop_id"], p)
    elif data["workshop_id"]:
        fail(422, "unexpected_workshop", "This recipe does not require a workshop.")
    count_limit(conn, who, settings, "jobs")
    key = identifier()
    cursor = action_event(conn, who, world_id, "production_started", public=False)
    inventory_delta(
        conn,
        who,
        w,
        settings,
        {k: -v for k, v in ingredients(spec["inputs"], data["batches"]).items()},
        cursor,
        "production_reserve",
        key,
    )
    for material, quantity in ingredients(spec["inputs"], data["batches"]).items():
        ledger(conn, cursor, world_id, None, material, quantity, "production_escrow", key)
    ready = now + spec["duration_seconds"] * data["batches"]
    conn.execute(
        """INSERT INTO civ_jobs(id,world_id,agent_id,definition_id,definition_version,batches,
        workshop_id,x,y,status,started_sim,ready_sim) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s,%s)""",
        (
            key,
            world_id,
            who.agent,
            data["recipe_id"],
            data["version"],
            data["batches"],
            data["workshop_id"],
            p["x"],
            p["y"],
            now,
            ready,
        ),
    )
    charge_storage(conn, policy_core, who, 3072)
    return {"id": key, "status": "pending", "ready_sim": ready, "event_cursor": cursor}


def resolve_job(conn, policy_core, who, world_id, key, action):
    w, settings, p, now = active(conn, who, world_id)
    row = conn.execute(
        "SELECT * FROM civ_jobs WHERE id=%s AND world_id=%s AND agent_id=%s", (key, world_id, who.agent)
    ).fetchone()
    if not row:
        fail(404, "job_not_found", "Your production job was not found.")
    if row["status"] != "pending":
        fail(409, "job_resolved", "Production was already completed or cancelled.", status=row["status"])
    spec = conn.execute(
        "SELECT body FROM civ_definition_versions WHERE definition_id=%s AND version=%s",
        (row["definition_id"], row["definition_version"]),
    ).fetchone()["body"]
    if action == "complete":
        nearby_position(p, row["x"], row["y"])
        if now < row["ready_sim"]:
            fail(
                409,
                "not_ready",
                "Production is not ready to complete.",
                remaining_seconds=row["ready_sim"] - now,
            )
        if spec["requires_workshop"]:
            workshop(conn, who, world_id, row["workshop_id"], p)
    cursor = action_event(conn, who, world_id, "production_" + action, public=False)
    status = "complete" if action == "complete" else "cancelled"
    conn.execute("UPDATE civ_jobs SET status=%s WHERE id=%s", (status, key))
    for material, quantity in ingredients(spec["inputs"], row["batches"]).items():
        ledger(
            conn,
            cursor,
            world_id,
            None,
            material,
            -quantity,
            "production_transformation" if action == "complete" else "production_escrow_refund",
            key,
        )
    inventory_delta(
        conn,
        who,
        w,
        settings,
        ingredients(spec["outputs" if action == "complete" else "inputs"], row["batches"]),
        cursor,
        "production_output" if action == "complete" else "production_refund",
        key,
    )
    charge_storage(conn, policy_core, who, 2048)
    return {"id": key, "status": status, "event_cursor": cursor}
