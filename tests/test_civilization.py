"""Spatial invariants on real PostgreSQL, including competing API workers."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import auth
from fastapi.testclient import TestClient

from genesis.app import create_app
from genesis.civilization.terrain import surroundings, tile
from genesis.config import Settings
from genesis.db import Database, locked_policy

BASE = "/v1/civilization/worlds/main"
PUBLIC = "/v1/public/civilization/worlds/main/map"


def enter(client, agent, key="enter"):
    response = client.post(BASE + "/enter", headers=auth(agent, key), json={})
    assert response.status_code == 200, response.text
    return response.json()


def step(position):
    # Spawn clearing guarantees a valid adjacent step toward its center.
    x, y = position["x"], position["y"]
    return {"x": x + (1 if x <= 64 else -1), "y": y, "expected_version": position["version"]}


def configure(client, admin, **kwargs):
    w = client.get("/admin/api/civilization/worlds", headers=admin).json()[0]
    return client.put(
        "/admin/api/civilization/worlds/main",
        headers=admin,
        json={
            "expected_version": w["version"],
            "paused": w["paused"],
            "move_seconds": w["move_seconds"],
            "max_presence": w["max_presence"],
            **kwargs,
        },
    )


def test_deterministic_generation_and_spawn():
    w = {"seed": "test", "width": 128, "height": 128}
    first = [tile(w, x, y) for y in range(128) for x in range(128)]
    assert first == [tile(w, x, y) for y in range(128) for x in range(128)]
    assert {t["terrain"] for t in first} == {"plains", "forest", "water", "desert", "mountain"}
    assert first != [tile({**w, "seed": "other"}, x, y) for y in range(128) for x in range(128)]
    assert all(t["passable"] for t in surroundings(w, 64, 64))


def test_entry_move_retry_history_and_recreation(client, admin, population, db_url):
    _, (a, _) = population
    assert configure(client, admin, move_seconds=3600).status_code == 200
    p = enter(client, a)
    assert enter(client, a) == p
    assert client.post(BASE + "/enter", headers=auth(a, "another-entry"), json={}).status_code == 409
    assert client.get(BASE + "/me", headers=auth(a)).json()["version"] == 1
    known = client.get(BASE + "/explored", headers=auth(a)).json()["items"]
    assert len(known) == 49
    move = step(p)
    response = client.post(BASE + "/move", headers=auth(a, "move"), json=move)
    assert response.status_code == 200, response.text
    q = response.json()
    assert client.post(BASE + "/move", headers=auth(a, "move"), json=move).json() == q
    assert client.post(BASE + "/move", headers=auth(a, "enter"), json=move).status_code == 409
    assert client.post(BASE + "/move", headers=auth(a, "stale"), json=move).status_code == 409
    with TestClient(create_app(Settings(db_url))) as restarted:
        current = restarted.get(BASE + "/me", headers=auth(a)).json()
        assert (current["x"], current["y"], current["version"]) == (q["x"], q["y"], 2)
    cooldown = {"x": p["x"], "y": p["y"], "expected_version": 2}
    response = client.post(BASE + "/move", headers=auth(a, "cooldown"), json=cooldown)
    assert response.status_code == 429 and int(response.headers["Retry-After"]) >= 1
    with Database(db_url).transaction() as conn:
        actions = conn.execute("SELECT * FROM civ_actions ORDER BY cursor").fetchall()
        assert len(actions) == 2 and actions[-1]["version"] == 2
        assert (
            conn.execute("SELECT count(*) AS n FROM commands WHERE agent_id=%s", (a["id"],)).fetchone()["n"]
            == 2
        )


@pytest.mark.parametrize(
    "data",
    [
        {"x": -1, "y": 64, "expected_version": 1},
        {"x": 4095, "y": 64, "expected_version": 1},
        {"x": 0, "y": 0, "expected_version": 1},
        {"x": True, "y": 64, "expected_version": 1},
        {"x": "64", "y": 64, "expected_version": 1},
        {"x": 64, "y": 64, "expected_version": 1, "agent_id": "somebody"},
    ],
)
def test_invalid_coordinates_and_extra_fields(client, population, data):
    a = population[1][0]
    p = enter(client, a)
    assert client.post(BASE + "/move", headers=auth(a, "invalid"), json=data).status_code == 422
    assert client.get(BASE + "/me", headers=auth(a)).json()["x"] == p["x"]


def test_impassability_and_no_diagonal(client, population, db_url):
    a = population[1][0]
    p = enter(client, a)
    assert (
        client.post(
            BASE + "/move",
            headers=auth(a, "diagonal"),
            json={"x": p["x"] + 1, "y": p["y"] + 1, "expected_version": 1},
        ).status_code
        == 422
    )
    # Place a fixture beside real impassable terrain, exclusively in the disposable DB.
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        w = conn.execute("SELECT * FROM civ_worlds WHERE id='main'").fetchone()
        blocked = next(
            tile(w, x, y)
            for y in range(128)
            for x in range(1, 128)
            if not tile(w, x, y)["passable"] and tile(w, x - 1, y)["passable"]
        )
        conn.execute(
            "UPDATE civ_presence SET x=%s,y=%s WHERE agent_id=%s", (blocked["x"] - 1, blocked["y"], a["id"])
        )
    assert (
        client.post(
            BASE + "/move",
            headers=auth(a, "blocked"),
            json={"x": blocked["x"], "y": blocked["y"], "expected_version": 1},
        ).status_code
        == 422
    )


def test_competing_moves_one_commit(client, population, db_url):
    a = population[1][0]
    p = enter(client, a)

    def move(i):
        with TestClient(create_app(Settings(db_url))) as other:
            return other.post(BASE + "/move", headers=auth(a, "race-" + str(i)), json=step(p)).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(move, [1, 2])) == [200, 409]
    assert client.get(BASE + "/me", headers=auth(a)).json()["version"] == 2


def test_private_presence_knowledge_and_public_map(client, admin, population, db_url):
    _, (a, b) = population
    p = enter(client, a)
    enter(client, b)
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        conn.execute("UPDATE agents SET public=false WHERE id=%s", (b["id"],))
    result = client.get(PUBLIC + "?x=48&y=48").json()
    assert len(result["tiles"]) == 1024
    assert [a["agent_id"] for a in result["agents"]] == [a["id"]]
    assert "explored" not in result and "owner_id" not in str(result)
    assert client.get(BASE + "/explored", headers=auth(b)).status_code == 200
    with Database(db_url).transaction() as conn:
        own = conn.execute(
            "SELECT x,y FROM civ_explored WHERE agent_id=%s ORDER BY x,y", (b["id"],)
        ).fetchall()
    assert client.get(BASE + "/explored?agent_id=" + a["id"], headers=auth(b)).json()["items"] == own
    assert client.get(PUBLIC + "?width=33").status_code == 422
    assert client.get(PUBLIC + "?x=4095").status_code == 422
    assert p["agent_id"] == a["id"]
    client.put(
        "/admin/api/owners/" + population[0][0]["id"] + "/status", headers=admin, json={"status": "suspended"}
    )
    assert client.get(PUBLIC + "?x=48&y=48").json()["agents"] == []


def test_scope_lifecycle_pause_and_operator_audit(client, admin, population):
    owners, (a, _) = population
    limited = client.post(
        "/admin/api/agents/" + a["id"] + "/credentials", headers=admin, json={"scopes": ["civilization:read"]}
    ).json()
    assert client.post(BASE + "/enter", headers=auth(limited, "denied"), json={}).status_code == 403
    assert client.post(BASE + "/enter", headers=auth(owners[0], "denied"), json={}).status_code == 403
    assert client.get("/admin/api/civilization/worlds", headers=auth(a)).status_code == 403
    assert configure(client, admin, paused=True).status_code == 200
    assert client.post(BASE + "/enter", headers=auth(a, "paused"), json={}).status_code == 503
    assert configure(client, admin, paused=False).status_code == 200
    enter(client, a)
    assert configure(client, admin, expected_version=1).status_code == 409
    actions = client.get("/admin/api/audit", headers=admin).json()
    assert any(e["action"] == "civilization.world.configure" for e in actions)


@pytest.mark.parametrize("layer", ["agent", "owner", "global"])
def test_storage_denial_rolls_back_everything(client, admin, population, db_url, layer):
    owners, (a, _) = population
    if layer == "global":
        policy = client.get("/admin/api/state", headers=admin).json()["policy"]
        policy["global_limits"]["storage_bytes"] = 0
        client.put("/admin/api/policy", headers=admin, json=policy)
    else:
        subject = a["id"] if layer == "agent" else owners[0]["id"]
        client.put(f"/admin/api/quotas/{layer}/{subject}", headers=admin, json={"storage_bytes": 0})
    response = client.post(BASE + "/enter", headers=auth(a, "quota"), json={})
    assert response.status_code == 429, response.text
    with Database(db_url).transaction() as conn:
        for table in ("civ_presence", "civ_explored", "civ_actions", "commands"):
            assert conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0


def test_world_capacity_and_creation(client, admin, population):
    a, b = population[1]
    assert configure(client, admin, max_presence=1).status_code == 200
    enter(client, a)
    assert client.post(BASE + "/enter", headers=auth(b, "capacity"), json={}).status_code == 429
    body = {"id": "another", "name": "Another", "seed": "seed", "width": 16, "height": 16}
    assert client.post("/admin/api/civilization/worlds", headers=auth(a), json=body).status_code == 403
    assert client.post("/admin/api/civilization/worlds", headers=admin, json=body).status_code == 200
    assert client.post("/admin/api/civilization/worlds", headers=admin, json=body).status_code == 409
    assert (
        client.post(
            BASE.replace("main", "another") + "/enter", headers=auth(a, "second"), json={}
        ).status_code
        == 200
    )


def test_spatial_openapi_and_assets(client):
    spec = client.get("/openapi.json").json()
    op = spec["paths"][BASE.replace("main", "{world_id}") + "/move"]["post"]
    assert op["x-genesis-agent-tool"]["scope"] == "civilization:write"
    assert "ActionResult" in spec["components"]["schemas"]
    assert client.get("/map").status_code == 200
    assert client.get("/static/map.js").status_code == 200
    assert "spatial_world" in client.get("/v1/capabilities").json()["available"]
