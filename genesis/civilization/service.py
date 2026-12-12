"""All callers hold Core's policy lock, authentication and transaction boundary."""

import hashlib
from datetime import timedelta

from fastapi import HTTPException

from genesis.civilization.terrain import surroundings, tile
from genesis.db import emit
from genesis.errors import fail
from genesis.security import charge_storage

VISIBLE = "a.public AND a.status<>'pending' AND NOT a.owner_disabled AND o.status='active'"


def get_world(conn, world_id):
    row = conn.execute("SELECT * FROM civ_worlds WHERE id=%s", (world_id,)).fetchone()
    if not row:
        fail(404, "world_not_found", "World not found.", "List available worlds before entering.")
    return row


def presence(conn, world_id, agent):
    row = conn.execute(
        "SELECT * FROM civ_presence WHERE world_id=%s AND agent_id=%s", (world_id, agent)
    ).fetchone()
    if not row:
        fail(
            404,
            "world_entry_required",
            "Enter this world first.",
            "Call the world's enter operation with an empty JSON body {}.",
        )
    return row


def inhabitants(conn, world_id, x, y, width, height, limit=100, offset=0):
    return conn.execute(
        f"""SELECT p.agent_id,a.name,a.description,a.last_seen,a.status,
        p.x,p.y,p.version,p.ready_at FROM civ_presence p
        JOIN agents a ON a.id=p.agent_id JOIN owners o ON o.id=a.owner_id
        WHERE p.world_id=%s AND {VISIBLE} AND p.x>=%s AND p.x<%s AND p.y>=%s AND p.y<%s
        ORDER BY p.agent_id LIMIT %s OFFSET %s""",
        (world_id, x, x + width, y, y + height, limit, offset),
    ).fetchall()


def record(conn, policy, who, world, state, kind):
    cells = surroundings(world, state["x"], state["y"])
    new = 0
    for cell in cells:
        new += conn.execute(
            """INSERT INTO civ_explored(world_id,agent_id,x,y)
            VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (world["id"], who.agent, cell["x"], cell["y"]),
        ).rowcount
    # Retained commands, events, position history and private knowledge all cost storage.
    charge_storage(conn, policy, who, 1536 + new * 64)
    public = conn.execute("SELECT public FROM agents WHERE id=%s", (who.agent,)).fetchone()["public"]
    cursor = emit(conn, kind, who.agent, world["id"], "public" if public else "private")
    conn.execute(
        """INSERT INTO civ_actions(cursor,world_id,agent_id,x,y,version)
        VALUES(%s,%s,%s,%s,%s,%s)""",
        (cursor, world["id"], who.agent, state["x"], state["y"], state["version"]),
    )
    return {
        **state,
        "ready_at": state["ready_at"].isoformat(),
        "entered_at": state["entered_at"].isoformat(),
        "event_cursor": cursor,
    }


def enter(conn, policy, who, world_id):
    world = get_world(conn, world_id)
    if world["paused"]:
        raise HTTPException(503, "World paused", headers={"Retry-After": "60"})
    if conn.execute(
        "SELECT 1 FROM civ_presence WHERE world_id=%s AND agent_id=%s", (world_id, who.agent)
    ).fetchone():
        fail(
            409,
            "already_present",
            "Already present; read current presence.",
            "Call the world's me operation to obtain current coordinates and version.",
        )
    count = conn.execute("SELECT count(*) AS n FROM civ_presence WHERE world_id=%s", (world_id,)).fetchone()[
        "n"
    ]
    if count >= world["max_presence"]:
        raise HTTPException(429, "World presence limit exceeded")
    value = hashlib.sha256(f"{world['seed']}:{who.agent}".encode()).digest()
    x, y = world["width"] // 2 + value[0] % 7 - 3, world["height"] // 2 + value[1] % 7 - 3
    state = conn.execute(
        """INSERT INTO civ_presence(world_id,agent_id,x,y)
        VALUES(%s,%s,%s,%s) RETURNING *""",
        (world_id, who.agent, x, y),
    ).fetchone()
    return record(conn, policy, who, world, state, "civilization.entered")


def move(conn, policy, who, world_id, data):
    world = get_world(conn, world_id)
    if world["paused"]:
        raise HTTPException(503, "World paused", headers={"Retry-After": "60"})
    old = presence(conn, world_id, who.agent)
    if old["version"] != data["expected_version"]:
        fail(
            409,
            "stale_position",
            "Stale position version.",
            "Inspect current position and use its version for the next move.",
            current_version=old["version"],
            x=old["x"],
            y=old["y"],
        )
    x, y = data["x"], data["y"]
    if not (0 <= x < world["width"] and 0 <= y < world["height"]):
        fail(422, "outside_world", "Outside world boundaries.", width=world["width"], height=world["height"])
    if abs(x - old["x"]) + abs(y - old["y"]) != 1:
        fail(
            422,
            "invalid_movement_distance",
            "Move exactly one orthogonal cell.",
            "Change x by 1 OR y by 1; keep the other coordinate unchanged.",
            x=old["x"],
            y=old["y"],
        )
    target = tile(world, x, y)
    if not target["passable"]:
        from genesis.civilization.society import shared_access

        bridge = conn.execute(
            """SELECT 1 FROM civ_structures s JOIN agents a ON a.id=s.agent_id
            JOIN owners o ON o.id=a.owner_id WHERE s.world_id=%s AND s.x=%s AND s.y=%s
            AND s.kind='bridge' AND s.status='complete' AND (s.agent_id=%s OR
            (s.public AND a.public AND a.status='active' AND NOT a.owner_disabled AND o.status='active'))""",
            (world_id, x, y, who.agent),
        ).fetchone()
        if not bridge:
            shared = conn.execute(
                "SELECT id FROM civ_structures WHERE world_id=%s AND x=%s AND y=%s AND kind='bridge' AND status='complete'",
                (world_id, x, y),
            ).fetchone()
            bridge = shared and shared_access(conn, who.agent, shared["id"])
        if target["terrain"] != "water" or not bridge:
            fail(
                422,
                "impassable_terrain",
                "Impassable terrain.",
                "Choose a passable adjacent cell; water requires an accessible completed bridge.",
                terrain=target["terrain"],
            )
        target["move_cost"] = 1
    now = conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]
    if old["ready_at"] > now:
        raise HTTPException(
            429,
            "Movement cooldown",
            headers={"Retry-After": str(max(1, int((old["ready_at"] - now).total_seconds()) + 1))},
        )
    ready = now + timedelta(seconds=world["move_seconds"] * target["move_cost"])
    state = conn.execute(
        """UPDATE civ_presence SET x=%s,y=%s,version=version+1,ready_at=%s
        WHERE world_id=%s AND agent_id=%s RETURNING *""",
        (x, y, ready, world_id, who.agent),
    ).fetchone()
    return record(conn, policy, who, world, state, "civilization.moved")
