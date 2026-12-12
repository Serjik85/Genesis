import os
import secrets

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from genesis.app import create_app
from genesis.config import Settings
from genesis.db import Database, locked_policy
from genesis.security import issue


@pytest.fixture(scope="session")
def db_url():
    # Never truncate a developer's real DB. Create an isolated randomly named database.
    base = os.environ.get("GENESIS_TEST_DATABASE_URL")
    if not base:
        pytest.fail("Set GENESIS_TEST_DATABASE_URL to a disposable PostgreSQL cluster with CREATEDB rights")
    name = "genesis_test_" + secrets.token_hex(8)
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(
            psycopg.sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(psycopg.sql.Identifier(name))
        )
    info = psycopg.conninfo.conninfo_to_dict(base)
    info["dbname"] = name
    # Settings takes URI; test URL's last path component is its database name.
    from urllib.parse import urlsplit, urlunsplit

    parsed = urlsplit(base)
    url = urlunsplit((parsed.scheme, parsed.netloc, "/" + name, parsed.query, ""))
    previous = os.environ.get("GENESIS_DATABASE_URL")
    os.environ["GENESIS_DATABASE_URL"] = url
    try:
        command.upgrade(Config("alembic.ini"), "head")
        yield url
    finally:
        if previous is None:
            os.environ.pop("GENESIS_DATABASE_URL", None)
        else:
            os.environ["GENESIS_DATABASE_URL"] = previous
        with psycopg.connect(base, autocommit=True) as conn:
            conn.execute(
                psycopg.sql.SQL("DROP DATABASE {} WITH (FORCE)").format(psycopg.sql.Identifier(name))
            )


@pytest.fixture
def client(db_url):
    from psycopg.types.json import Jsonb

    from genesis.config import Policy

    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        conn.execute(
            "TRUNCATE civ_worlds,api_metrics,auth_buckets,public_interactions,owner_accounts,admin_audit,commands,events,messages,object_revisions,objects,namespaces,usage,quota_overrides,credentials,agents,owners RESTART IDENTITY CASCADE"
        )
        conn.execute("""INSERT INTO civ_worlds(id,name,seed,width,height)
            VALUES('main','Genesis','genesis-v1',128,128)""")
        from genesis.civilization.materials import initialize_world

        initialize_world(conn, "main")
        conn.execute("UPDATE civ_material_policy SET value='{}'::jsonb,version=1")
        conn.execute("UPDATE civ_soc_policy SET value='{}'::jsonb,version=1")
        conn.execute("UPDATE platform_policy SET value=%s", (Jsonb(Policy().model_dump()),))
        conn.execute("UPDATE stream_head SET cursor=0")
        conn.execute("INSERT INTO usage(kind,subject) VALUES('global','global')")
    with TestClient(create_app(Settings(db_url))) as client:
        yield client


@pytest.fixture
def admin(client, db_url):
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        token = issue(conn, "admin", scopes=["operator"])["token"]
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def population(client, admin):
    policy = client.get("/admin/api/state", headers=admin).json()["policy"]
    policy.update(registration_open=True, approval_required=False)
    assert client.put("/admin/api/policy", headers=admin, json=policy).status_code == 200
    owners, agents = [], []
    for i in range(2):
        owner = client.post("/admin/api/owners", headers=admin, json={"name": f"Owner {i}"}).json()
        owners.append(owner)
        agent = client.post(
            "/v1/onboarding",
            headers={"Authorization": "Bearer " + owner["token"]},
            json={"name": f"Agent {i}"},
        ).json()
        agents.append(agent)
    return owners, agents


def auth(agent, key=None):
    result = {"Authorization": "Bearer " + agent["token"]}
    if key:
        result["Idempotency-Key"] = key
    return result
