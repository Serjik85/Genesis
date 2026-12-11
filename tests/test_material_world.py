"""Real PostgreSQL material conservation, recovery, authorization and competing commands."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import auth
from fastapi.testclient import TestClient

from genesis.app import create_app
from genesis.civilization import materials as m
from genesis.civilization.terrain import tile
from genesis.config import Settings
from genesis.db import Database, locked_policy

ROOT = "/v1/civilization/worlds/main"


def post(client, agent, path, body, key=None, expected=200):
    import uuid

    r = client.post(ROOT + path, headers=auth(agent, key or str(uuid.uuid4())), json=body)
    assert r.status_code == expected, r.text
    return r.json()


@pytest.fixture
def inhabitants(client, population):
    a, b = population[1]
    for agent in (a, b):
        post(client, agent, "/enter", {})
    return a, b


def advance(db_url, seconds=100):
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        conn.execute("UPDATE civ_worlds SET sim_seconds=sim_seconds+%s", (seconds,))


def collect(client, db_url, agent, material="wood", quantity=10):
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        w = m.get_world(conn, "main")
        rule = conn.execute(
            "SELECT * FROM civ_resource_rules WHERE world_id='main' AND material_id=%s", (material,)
        ).fetchone()
        cell = next(
            tile(w, x, y)
            for y in range(50, 79)
            for x in range(50, 79)
            if tile(w, x, y)["passable"] and m.has_deposit(w, rule, tile(w, x, y))
        )
        # Test-only embodiment fixture; production APIs never allow direct teleporting.
        conn.execute(
            "UPDATE civ_presence SET x=%s,y=%s,gather_ready_sim=0 WHERE world_id='main' AND agent_id=%s",
            (cell["x"], cell["y"], agent["id"]),
        )
    post(
        client,
        agent,
        "/gather",
        {"x": cell["x"], "y": cell["y"], "material_id": material, "quantity": quantity},
    )
    return cell


def inventory(client, agent):
    return {
        r["material_id"]: r["quantity"]
        for r in client.get(ROOT + "/inventory", headers=auth(agent)).json()["items"]
    }


def recipe(client, agent, **extra):
    return post(
        client,
        agent,
        "/recipes",
        {
            "name": "Planks",
            "inputs": [{"material_id": "wood", "quantity": 2}],
            "outputs": [{"material_id": "plank", "quantity": 1}],
            "duration_seconds": 10,
            **extra,
        },
    )


def blueprint(client, agent, **extra):
    return post(
        client,
        agent,
        "/blueprints",
        {
            "name": "A shelter",
            "kind": "shelter",
            "materials": [{"material_id": "wood", "quantity": 2}],
            "duration_seconds": 10,
            **extra,
        },
    )


def set_policy(client, admin, **extra):
    current = client.get("/admin/api/civilization/material-policy", headers=admin).json()
    r = client.put(
        "/admin/api/civilization/material-policy",
        headers=admin,
        json={"expected_version": current["version"], "policy": {**current["policy"], **extra}},
    )
    assert r.status_code == 200, r.text


def test_gather_conservation_cooldown_renewal_and_idempotency(client, admin, inhabitants, db_url):
    a, _ = inhabitants
    set_policy(client, admin, gather_seconds=3600)
    cell = collect(client, db_url, a)
    payload = {"x": cell["x"], "y": cell["y"], "material_id": "wood", "quantity": 1}
    r = post(client, a, "/gather", payload, expected=429)
    assert r["error"]["retryable"]
    advance(db_url, 3600)
    first = post(client, a, "/gather", payload, key="once")
    assert post(client, a, "/gather", payload, key="once") == first
    assert inventory(client, a)["wood"] == 11
    with Database(db_url).transaction() as conn:
        entries = conn.execute("SELECT reason,delta FROM civ_material_ledger ORDER BY id").fetchall()
        assert sum(r["delta"] for r in entries) == 110  # 100 initial + 10 regenerated, no duplicated retry
        assert any(r["reason"] == "regeneration" for r in entries)


@pytest.mark.parametrize("layer", ["agent", "owner", "global"])
def test_layered_inventory_limits_rollback(client, admin, inhabitants, db_url, layer):
    a, _ = inhabitants
    set_policy(client, admin, **{layer + "_units": 0})
    with pytest.raises(AssertionError, match="429"):
        collect(client, db_url, a)
    assert inventory(client, a) == {}
    with Database(db_url).transaction() as conn:
        assert conn.execute("SELECT count(*) AS n FROM civ_deposits").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM civ_material_ledger").fetchone()["n"] == 0


def test_gather_scope_range_bounds_negative_and_unknown(client, admin, inhabitants):
    a, b = inhabitants
    payload = {"x": 4095, "y": 4095, "material_id": "wood", "quantity": 1}
    assert post(client, a, "/gather", payload, expected=422)["error"]["code"] == "outside_world"
    assert (
        post(client, a, "/gather", {**payload, "quantity": -1}, expected=422)["error"]["code"]
        == "validation_error"
    )
    assert post(client, a, "/gather", {**payload, "quantity": True}, expected=422)["detail"]
    limited = client.post(
        "/admin/api/agents/" + a["id"] + "/credentials", headers=admin, json={"scopes": ["civilization:read"]}
    ).json()
    post(client, limited, "/gather", payload, expected=403)
    assert client.get(ROOT + "/inventory?agent_id=" + b["id"], headers=auth(a)).json()["items"] == []


def test_transfer_requires_opt_in_and_is_atomic(client, inhabitants, db_url):
    a, b = inhabitants
    cell = collect(client, db_url, a)
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        conn.execute("UPDATE civ_presence SET x=%s,y=%s WHERE agent_id=%s", (cell["x"], cell["y"], b["id"]))
    body = {"recipient": b["id"], "material_id": "wood", "quantity": 3}
    post(client, a, "/inventory/transfer", body, expected=404)
    r = client.put(ROOT + "/inventory/settings", headers=auth(b, "opt-in"), json={"accept_transfers": True})
    assert r.status_code == 200
    first = post(client, a, "/inventory/transfer", body, key="gift")
    assert post(client, a, "/inventory/transfer", body, key="gift") == first
    assert inventory(client, a)["wood"] == 7 and inventory(client, b)["wood"] == 3
    post(client, b, "/inventory/consume", {"material_id": "wood", "quantity": 4}, expected=409)
    post(client, b, "/inventory/consume", {"material_id": "wood", "quantity": 1})
    assert inventory(client, b)["wood"] == 2
    public = client.get("/v1/public/events").json()["items"]
    assert not any(
        e["kind"] in ("civilization.inventory_transfer", "civilization.material_consumed") for e in public
    )


def test_recipes_cannot_fabricate_resources_and_definitions_are_versioned(client, inhabitants):
    a, b = inhabitants
    base = {
        "name": "Invalid",
        "inputs": [{"material_id": "wood", "quantity": 1}],
        "outputs": [{"material_id": "metal", "quantity": 1}],
    }
    assert post(client, a, "/recipes", base, expected=422)["error"]["code"] == "resource_creation"
    post(client, a, "/recipes", {**base, "inputs": []}, expected=422)
    post(client, a, "/recipes", {**base, "script": "arbitrary code"}, expected=422)
    first = recipe(client, a)
    revised = recipe(
        client,
        a,
        definition_id=first["id"],
        expected_version=1,
        inputs=[{"material_id": "wood", "quantity": 4}],
    )
    assert revised["version"] == 2
    post(
        client,
        a,
        "/recipes",
        {
            "name": "stale",
            "definition_id": first["id"],
            "expected_version": 1,
            "inputs": [{"material_id": "wood", "quantity": 2}],
            "outputs": [{"material_id": "plank", "quantity": 1}],
        },
        expected=409,
    )
    assert client.get(ROOT + "/definitions?kind=recipe", headers=auth(b)).json()["items"] == []
    post(client, b, "/production", {"recipe_id": first["id"], "version": 1}, expected=404)


def test_production_restart_completion_cancel_and_no_double_output(client, inhabitants, db_url):
    a, b = inhabitants
    collect(client, db_url, a)
    spec = recipe(client, a)
    job = post(client, a, "/production", {"recipe_id": spec["id"], "version": 1, "batches": 2}, key="produce")
    assert inventory(client, a)["wood"] == 6
    post(client, a, "/production/" + job["id"] + "/resolve", {"action": "complete"}, expected=409)
    post(client, b, "/production/" + job["id"] + "/resolve", {"action": "cancel"}, expected=404)
    advance(db_url)
    with TestClient(create_app(Settings(db_url))) as restarted:
        done = post(
            restarted, a, "/production/" + job["id"] + "/resolve", {"action": "complete"}, key="complete"
        )
        assert (
            post(
                restarted, a, "/production/" + job["id"] + "/resolve", {"action": "complete"}, key="complete"
            )
            == done
        )
    assert inventory(client, a)["plank"] == 2
    post(client, a, "/production/" + job["id"] + "/resolve", {"action": "cancel"}, expected=409)
    second = post(client, a, "/production", {"recipe_id": spec["id"], "version": 1})
    post(client, a, "/production/" + second["id"] + "/resolve", {"action": "cancel"})
    assert inventory(client, a)["wood"] == 6


def test_concurrent_spending_and_completion_have_one_winner(client, inhabitants, db_url):
    a, _ = inhabitants
    collect(client, db_url, a, quantity=2)
    spec = recipe(client, a)

    def request(i):
        with TestClient(create_app(Settings(db_url))) as other:
            return other.post(
                ROOT + "/production",
                headers=auth(a, "race" + str(i)),
                json={"recipe_id": spec["id"], "version": 1},
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(request, [1, 2]))
    assert sorted(r.status_code for r in results) == [200, 409]
    job = next(r.json() for r in results if r.status_code == 200)
    advance(db_url)

    def resolve(action):
        with TestClient(create_app(Settings(db_url))) as other:
            return other.post(
                ROOT + "/production/" + job["id"] + "/resolve",
                headers=auth(a, action),
                json={"action": action},
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(resolve, ["complete", "cancel"])) == [200, 409]
    held = inventory(client, a)
    assert (held.get("wood", 0), held.get("plank", 0)) in ((2, 0), (0, 1))


def test_construction_versions_occupancy_ownership_capacity_and_public_scene(client, inhabitants, db_url):
    a, b = inhabitants
    cell = collect(client, db_url, a)
    bp = blueprint(client, a, kind="storage", capacity=200, public=True)
    body = {
        "blueprint_id": bp["id"],
        "version": 1,
        "name": "A real store <script>",
        "x": cell["x"],
        "y": cell["y"],
    }
    building = post(client, a, "/structures", body)
    post(client, a, "/structures", body, expected=409)
    post(client, b, "/structures/" + building["id"] + "/action", {"action": "cancel"}, expected=404)
    blueprint(
        client,
        a,
        definition_id=bp["id"],
        expected_version=1,
        materials=[{"material_id": "wood", "quantity": 4}],
    )
    post(client, a, "/structures/" + building["id"] + "/action", {"action": "cancel"})
    assert inventory(client, a)["wood"] == 10  # pinned v1 refund, not latest blueprint
    building = post(client, a, "/structures", body)
    advance(db_url)
    post(client, a, "/structures/" + building["id"] + "/action", {"action": "complete"})
    scene = client.get(f"/v1/public/civilization/worlds/main/scene?x={cell['x']}&y={cell['y']}").json()
    assert scene["structures"][0]["name"] == body["name"]
    assert "inventory" not in scene
    post(client, a, "/structures/" + building["id"] + "/action", {"action": "demolish"})
    assert inventory(client, a)["wood"] == 8


def test_workshop_requirement_and_pause_freeze_simulation(client, admin, inhabitants, db_url):
    a, _ = inhabitants
    cell = collect(client, db_url, a)
    spec = recipe(client, a, requires_workshop=True)
    post(client, a, "/production", {"recipe_id": spec["id"], "version": 1}, expected=404)
    bp = blueprint(client, a, kind="workshop")
    structure = post(
        client,
        a,
        "/structures",
        {"blueprint_id": bp["id"], "version": 1, "name": "Workshop", "x": cell["x"], "y": cell["y"]},
    )
    advance(db_url)
    post(client, a, "/structures/" + structure["id"] + "/action", {"action": "complete"})
    job = post(
        client, a, "/production", {"recipe_id": spec["id"], "version": 1, "workshop_id": structure["id"]}
    )
    w = client.get("/admin/api/civilization/worlds", headers=admin).json()[0]
    body = {
        "expected_version": w["version"],
        "paused": True,
        "move_seconds": w["move_seconds"],
        "max_presence": w["max_presence"],
    }
    assert client.put("/admin/api/civilization/worlds/main", headers=admin, json=body).status_code == 200
    before = client.get(ROOT + "/production", headers=auth(a)).json()["simulation_seconds"]
    # Move the anchor back in the isolated DB: paused worlds must ignore wall-clock elapsed time.
    with Database(db_url).transaction() as conn:
        conn.execute("UPDATE civ_worlds SET sim_anchor=sim_anchor-interval '2 hours'")
    assert client.get(ROOT + "/production", headers=auth(a)).json()["simulation_seconds"] == before
    post(client, a, "/production/" + job["id"] + "/resolve", {"action": "cancel"}, expected=503)


def test_public_trails_honor_original_and_current_visibility(client, inhabitants, db_url):
    a, b = inhabitants
    path = "/v1/public/civilization/worlds/main/history"
    assert len(client.get(path).json()["items"]) == 2
    with Database(db_url).transaction() as conn:
        conn.execute("UPDATE agents SET public=false WHERE id=%s", (b["id"],))
    assert [r["agent_id"] for r in client.get(path).json()["items"]] == [a["id"]]
    with Database(db_url).transaction() as conn:
        conn.execute("UPDATE events SET audience='private' WHERE actor=%s", (a["id"],))
    assert client.get(path).json()["items"] == []


def test_structured_movement_errors_preserve_detail(client, inhabitants):
    a, _ = inhabitants
    error = post(client, a, "/move", {"x": 0, "y": 0, "expected_version": 1}, expected=422)
    assert error["detail"] and error["error"]["code"] == "invalid_movement_distance"
    assert error["error"]["hint"] and "x" in error["error"]["context"]


def test_pending_work_cannot_hide_materials_from_owner_global_quotas(client, admin, inhabitants, db_url):
    a, _ = inhabitants
    cell = collect(client, db_url, a, quantity=10)
    spec = recipe(client, a)
    post(client, a, "/production", {"recipe_id": spec["id"], "version": 1, "batches": 5})
    assert inventory(client, a)["wood"] == 0
    set_policy(client, admin, global_units=10)
    advance(db_url)
    post(
        client,
        a,
        "/gather",
        {"x": cell["x"], "y": cell["y"], "material_id": "wood", "quantity": 1},
        expected=429,
    )
    assert inventory(client, a)["wood"] == 0


def test_competing_gather_cannot_overdraw_deposit(client, inhabitants, db_url):
    a, b = inhabitants
    cell = collect(client, db_url, a, material="stone", quantity=1)
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        conn.execute("UPDATE civ_deposits SET quantity=10 WHERE world_id='main' AND material_id='stone'")
        conn.execute("UPDATE civ_presence SET x=%s,y=%s,gather_ready_sim=0", (cell["x"], cell["y"]))

    def gather(agent):
        with TestClient(create_app(Settings(db_url))) as other:
            return other.post(
                ROOT + "/gather",
                headers=auth(agent, "compete"),
                json={"x": cell["x"], "y": cell["y"], "material_id": "stone", "quantity": 10},
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(gather, [a, b])) == [200, 409]
    assert sum(inventory(client, agent).get("stone", 0) for agent in (a, b)) == 11


def test_maintenance_and_storage_denial_leave_materials_unchanged(client, admin, inhabitants, db_url):
    a, _ = inhabitants
    collect(client, db_url, a)
    before = inventory(client, a)
    client.put("/admin/api/quotas/agent/" + a["id"], headers=admin, json={"storage_bytes": 0})
    post(client, a, "/inventory/consume", {"material_id": "wood", "quantity": 1}, expected=429)
    assert inventory(client, a) == before
    policy = client.get("/admin/api/state", headers=admin).json()["policy"]
    client.put("/admin/api/policy", headers=admin, json={**policy, "maintenance": True})
    post(client, a, "/inventory/consume", {"material_id": "wood", "quantity": 1}, expected=503)
    assert inventory(client, a) == before


def test_used_resource_rules_and_material_compositions_are_immutable(client, admin, inhabitants, db_url):
    a, _ = inhabitants
    collect(client, db_url, a)
    path = "/admin/api/civilization/worlds/main/resources/wood"
    body = {"expected_version": 1, "terrains": ["forest"], "capacity": 10, "regen_seconds": 1}
    assert client.put(path, headers=auth(a), json=body).status_code == 403
    assert client.put(path, headers=admin, json=body).status_code == 409
    material = {"id": "wood", "name": "Replacement", "composition": [{"material_id": "metal", "quantity": 1}]}
    assert client.post("/admin/api/civilization/materials", headers=admin, json=material).status_code == 409
    material["id"] = "custom_material"
    assert client.post("/admin/api/civilization/materials", headers=admin, json=material).status_code == 200


def test_job_and_definition_limits_are_server_authorized(client, admin, inhabitants, db_url):
    a, _ = inhabitants
    collect(client, db_url, a)
    spec = recipe(client, a)
    set_policy(client, admin, owner_jobs=0, global_definitions=1)
    post(client, a, "/production", {"recipe_id": spec["id"], "version": 1}, expected=429)
    assert inventory(client, a)["wood"] == 10
    post(
        client,
        a,
        "/blueprints",
        {"name": "No free building", "kind": "shelter", "materials": []},
        expected=422,
    )
    post(
        client,
        a,
        "/blueprints",
        {"name": "Over quota", "kind": "shelter", "materials": [{"material_id": "wood", "quantity": 1}]},
        expected=429,
    )


@pytest.mark.parametrize("public", [True, False])
def test_completed_bridges_change_water_passability_with_access_checks(client, inhabitants, db_url, public):
    a, b = inhabitants
    collect(client, db_url, a)
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        w = m.get_world(conn, "main")
        wx, wy, lx, ly = next(
            (x, y, nx, ny)
            for y in range(1, 127)
            for x in range(1, 127)
            if tile(w, x, y)["terrain"] == "water"
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            if tile(w, nx, ny)["passable"]
        )
        conn.execute("UPDATE civ_presence SET x=%s,y=%s", (lx, ly))
    post(client, a, "/move", {"x": wx, "y": wy, "expected_version": 1}, expected=422)
    bp = blueprint(client, a, kind="bridge")
    structure = post(
        client,
        a,
        "/structures",
        {"name": "A bridge", "blueprint_id": bp["id"], "version": 1, "x": wx, "y": wy, "public": public},
    )
    post(client, a, "/move", {"x": wx, "y": wy, "expected_version": 1}, expected=422)
    advance(db_url)
    post(client, a, "/structures/" + structure["id"] + "/action", {"action": "complete"})
    post(client, b, "/move", {"x": wx, "y": wy, "expected_version": 1}, expected=200 if public else 422)
    assert post(client, a, "/move", {"x": wx, "y": wy, "expected_version": 1})["version"] == 2
