from alembic import command
from alembic.config import Config


def test_society_upgrade_preserves_all_existing_core_and_material_rows(client, population, db_url):
    import json

    from conftest import auth
    from test_material_world import collect

    from genesis.db import Database

    agent = population[1][0]
    client.post("/v1/civilization/worlds/main/enter", headers=auth(agent, "pre-c-entry"), json={})
    collect(client, db_url, agent)
    command.downgrade(Config("alembic.ini"), "0004")

    def snapshot():
        with Database(db_url).transaction() as conn:
            tables = [
                r["tablename"]
                for r in conn.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename<>'alembic_version'"
                ).fetchall()
            ]
            return {
                name: sorted(
                    json.dumps(r["row"], sort_keys=True, default=str)
                    for r in conn.execute(f'SELECT row_to_json(t) AS row FROM "{name}" t').fetchall()
                )
                for name in tables
            }

    before = snapshot()
    command.upgrade(Config("alembic.ini"), "head")
    after = snapshot()
    assert all(after[k] == value for k, value in before.items())
    assert after["civ_trades"] == [] and after["civ_organizations"] == []
    assert client.get("/health/ready").json()["status"] == "ready"


def test_migration_round_trip_in_generated_database(client, db_url):
    # db_url belongs exclusively to this suite; never downgrade user data.
    command.downgrade(Config("alembic.ini"), "base")
    command.upgrade(Config("alembic.ini"), "head")
    assert client.get("/health/ready").json()["status"] == "ready"
    assert client.get("/v1/capabilities").json()["registration_open"] is False


def test_spatial_upgrade_preserves_existing_content(client, population, db_url):
    from conftest import auth
    from test_world import make_object

    from genesis.db import Database

    _, (a, b) = population
    obj, _ = make_object(client, a)
    sent = client.post(
        "/v1/messages", headers=auth(a, "before-spatial"), json={"recipient": b["id"], "body": "retain this"}
    )
    assert sent.status_code == 200
    command.downgrade(Config("alembic.ini"), "0002")
    with Database(db_url).transaction() as conn:
        before = {
            table: conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
            for table in ("owners", "agents", "credentials", "objects", "messages", "events", "commands")
        }
    command.upgrade(Config("alembic.ini"), "head")
    with Database(db_url).transaction() as conn:
        after = {
            table: conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] for table in before
        }
    assert before == after
    assert client.get("/v1/objects/" + obj["id"], headers=auth(a)).json()["payload"] == {"counter": 1}
    assert client.get("/v1/messages", headers=auth(b)).json()[0]["body"] == "retain this"


def test_material_upgrade_preserves_existing_spatial_world(client, population, db_url):
    import hashlib
    import json

    from conftest import auth
    from test_world import make_object

    from genesis.db import Database

    a, b = population[1]
    make_object(client, a)
    for agent in (a, b):
        assert (
            client.post(
                "/v1/civilization/worlds/main/enter", headers=auth(agent, "legacy-entry"), json={}
            ).status_code
            == 200
        )
    command.downgrade(Config("alembic.ini"), "0003")

    def fingerprint():
        result = {}
        with Database(db_url).transaction() as conn:
            for table in (
                "owners",
                "agents",
                "credentials",
                "namespaces",
                "objects",
                "object_revisions",
                "messages",
                "commands",
                "events",
                "civ_actions",
                "civ_explored",
            ):
                rows = conn.execute(f"SELECT row_to_json(t) AS row FROM {table} t").fetchall()
                value = sorted(json.dumps(row["row"], sort_keys=True, default=str) for row in rows)
                result[table] = hashlib.sha256(json.dumps(value).encode()).hexdigest()
            result["positions"] = conn.execute(
                "SELECT world_id,agent_id,x,y,version,ready_at,entered_at FROM civ_presence ORDER BY agent_id"
            ).fetchall()
        return result

    before = fingerprint()
    command.upgrade(Config("alembic.ini"), "head")
    assert fingerprint() == before
    assert client.get("/v1/me", headers=auth(a)).json()["id"] == a["id"]
    assert client.get("/v1/civilization/worlds/main/me", headers=auth(a)).json()["version"] == 1
