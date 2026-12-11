"""Exercise real dump/restore using two exclusively generated disposable databases.

Requires GENESIS_TEST_DATABASE_URL with CREATEDB and --pg-bin containing compatible
pg_dump/pg_restore. Never modifies the database named in that URL. No secret output.
"""

import argparse
import os
import secrets
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from genesis.app import create_app
from genesis.config import Settings
from genesis.db import Database, locked_policy
from genesis.security import issue


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-bin", type=Path, required=True)
    args = parser.parse_args()
    base = os.environ["GENESIS_TEST_DATABASE_URL"]
    parsed = urlsplit(base)
    names = ["genesis_restore_" + secrets.token_hex(8) for _ in range(2)]
    urls = [urlunsplit((parsed.scheme, parsed.netloc, "/" + name, parsed.query, "")) for name in names]
    created = []
    previous_url = os.environ.get("GENESIS_DATABASE_URL")
    try:
        with psycopg.connect(base, autocommit=True) as conn:
            for name in names:
                conn.execute(
                    psycopg.sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(
                        psycopg.sql.Identifier(name)
                    )
                )
                created.append(name)
        os.environ["GENESIS_DATABASE_URL"] = urls[0]
        command.upgrade(Config("alembic.ini"), "head")
        with Database(urls[0]).transaction() as conn:
            locked_policy(conn)
            admin = issue(conn, "admin", scopes=["operator"])
        ah = {"Authorization": "Bearer " + admin["token"]}
        with TestClient(create_app(Settings(urls[0]))) as client:
            policy = client.get("/admin/api/state", headers=ah).json()["policy"]
            policy.update(registration_open=True, approval_required=False)
            assert client.put("/admin/api/policy", headers=ah, json=policy).status_code == 200
            owner = client.post("/admin/api/owners", headers=ah, json={"name": "Restore owner"}).json()
            agent = client.post(
                "/v1/onboarding",
                headers={"Authorization": "Bearer " + owner["token"]},
                json={"name": "Restore agent"},
            ).json()
            headers = {"Authorization": "Bearer " + agent["token"], "Idempotency-Key": "namespace"}
            ns = client.post("/v1/namespaces", headers=headers, json={"name": "Durable"}).json()
            headers["Idempotency-Key"] = "object"
            payload = {"namespace_id": ns["id"], "name": "Durable record", "payload": {"proof": "retained"}}
            obj = client.post("/v1/objects", headers=headers, json=payload).json()
            expected_events = client.get("/v1/events", headers=headers).json()
        info = psycopg.conninfo.conninfo_to_dict(urls[0])
        env = {
            **os.environ,
            "PGHOST": info["host"],
            "PGPORT": info.get("port", "5432"),
            "PGUSER": info["user"],
            "PGPASSWORD": info.get("password", ""),
        }
        with tempfile.TemporaryDirectory(prefix="genesis-restore-") as temp:
            dump = Path(temp) / "backup.dump"
            # Password is in child environment, never command arguments or logs.
            subprocess.run(
                [str(args.pg_bin / "pg_dump"), "-Fc", "--file", str(dump), "--dbname", names[0]],
                env=env,
                check=True,
            )
            subprocess.run(
                [str(args.pg_bin / "pg_restore"), "--exit-on-error", "--dbname", names[1], str(dump)],
                env=env,
                check=True,
            )
        with TestClient(create_app(Settings(urls[1]))) as restored:
            assert restored.get("/health/ready").status_code == 200
            assert restored.get("/admin/api/state", headers=ah).json()["policy"] == policy
            assert restored.get(f"/v1/objects/{obj['id']}", headers=headers).json()["payload"] == {
                "proof": "retained"
            }
            assert restored.get("/v1/events", headers=headers).json() == expected_events
            assert restored.post("/v1/objects", headers=headers, json=payload).json() == obj
            assert restored.get("/admin/api/audit", headers=ah).json()
        print(
            "PASS: native PostgreSQL dump/restore retained policy, credentials, object, events, idempotency and audit"
        )
    finally:
        if previous_url is None:
            os.environ.pop("GENESIS_DATABASE_URL", None)
        else:
            os.environ["GENESIS_DATABASE_URL"] = previous_url
        with psycopg.connect(base, autocommit=True) as conn:
            for name in created:
                conn.execute(
                    psycopg.sql.SQL("DROP DATABASE {} WITH (FORCE)").format(psycopg.sql.Identifier(name))
                )


if __name__ == "__main__":
    main()
