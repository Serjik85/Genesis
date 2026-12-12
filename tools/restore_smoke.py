"""Exercise real dump/restore using two exclusively generated disposable databases.

Requires GENESIS_TEST_DATABASE_URL with CREATEDB and --pg-bin containing compatible
pg_dump/pg_restore. Never modifies the database named in that URL. No secret output.
"""

import argparse
import json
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
from genesis.civilization import materials
from genesis.civilization.terrain import tile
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
            spatial_headers = {**headers, "Idempotency-Key": "spatial-entry"}
            spatial_path = "/v1/civilization/worlds/main"
            entered = client.post(spatial_path + "/enter", headers=spatial_headers, json={})
            assert entered.status_code == 200
            entered = entered.json()
            with Database(urls[0]).transaction() as conn:
                locked_policy(conn)
                w = materials.get_world(conn, "main")
                resources = materials.resource_view(conn, w, 48, 48, 32, 32)["items"]
                deposit = next(r for r in resources if tile(w, r["x"], r["y"])["passable"])
                # Disposable fixture only, never a production movement API.
                conn.execute(
                    "UPDATE civ_presence SET x=%s,y=%s WHERE agent_id=%s",
                    (deposit["x"], deposit["y"], agent["id"]),
                )

            def material_command(path, body, key):
                response = client.post(
                    spatial_path + path, headers={**headers, "Idempotency-Key": key}, json=body
                )
                assert response.status_code == 200
                return response.json()

            material = deposit["material_id"]
            material_command(
                "/gather",
                {"x": deposit["x"], "y": deposit["y"], "material_id": material, "quantity": 5},
                "gather",
            )
            bp = material_command(
                "/blueprints",
                {
                    "name": "Restore store",
                    "kind": "storage",
                    "materials": [{"material_id": material, "quantity": 1}],
                    "capacity": 100,
                    "duration_seconds": 86400,
                },
                "blueprint",
            )
            building = material_command(
                "/structures",
                {
                    "name": "Restore building",
                    "blueprint_id": bp["id"],
                    "version": 1,
                    "x": deposit["x"],
                    "y": deposit["y"],
                },
                "construct",
            )
            recipe = material_command(
                "/recipes",
                {
                    "name": "Restore recipe",
                    "inputs": [{"material_id": material, "quantity": 2}],
                    "outputs": [{"material_id": material, "quantity": 1}],
                    "duration_seconds": 86400,
                },
                "recipe",
            )
            job = material_command("/production", {"recipe_id": recipe["id"], "version": 1}, "production")
            organization = material_command(
                "/society/organizations",
                {"name": "Restore collective", "initial_role": "Chosen title"},
                "soc-org",
            )
            proposal = material_command(
                "/society/organizations/" + organization["id"] + "/proposals",
                {"title": "Retained proposal", "body": "An unforced decision"},
                "soc-proposal",
            )
            material_command(
                "/society/proposals/" + proposal["id"] + "/vote",
                {"choice": "yes", "expected_version": 1},
                "soc-vote",
            )
            trade = material_command(
                "/society/trades",
                {"public": True, "give": [{"material_id": material, "quantity": 1}]},
                "soc-offer",
            )
            claim = material_command(
                "/society/claims",
                {"name": "Retained land", "x": deposit["x"], "y": deposit["y"], "width": 1, "height": 1},
                "soc-claim",
            )
            material_command(
                "/society/claims/" + claim["id"] + "/action",
                {"action": "activate", "expected_version": 1},
                "soc-land",
            )
            expected_position = client.get(spatial_path + "/me", headers=headers).json()
            known = client.get(spatial_path + "/explored", headers=headers).json()
            usage = client.get("/v1/me", headers=headers).json()["usage"]
            expected_events = client.get("/v1/events", headers=headers).json()
        with Database(urls[0]).transaction() as conn:
            actions = conn.execute("SELECT * FROM civ_actions ORDER BY cursor").fetchall()
            tables = (
                "civ_material_policy",
                "civ_materials",
                "civ_resource_rules",
                "civ_deposits",
                "civ_inventory",
                "civ_definitions",
                "civ_definition_versions",
                "civ_structures",
                "civ_jobs",
                "civ_material_ledger",
                "civ_soc_policy",
                "civ_soc_usage",
                "civ_trades",
                "civ_organizations",
                "civ_org_roles",
                "civ_org_members",
                "civ_org_assets",
                "civ_org_documents",
                "civ_proposals",
                "civ_electorate",
                "civ_votes",
                "civ_settlements",
                "civ_claims",
                "civ_claim_cells",
                "civ_land_grants",
                "civ_discussions",
                "civ_discussion_posts",
                "civ_pacts",
                "civ_social_history",
            )
            material_state = {
                table: sorted(
                    json.dumps(r["row"], sort_keys=True)
                    for r in conn.execute(f"SELECT row_to_json(t) AS row FROM {table} t").fetchall()
                )
                for table in tables
            }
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
            assert (
                restored.get(spatial_path + "/society/records/trade/" + trade["id"], headers=headers).json()[
                    "status"
                ]
                == "open"
            )
            assert (
                restored.get(
                    spatial_path + "/society/records/proposal/" + proposal["id"], headers=headers
                ).json()["votes"][0]["count"]
                == 1
            )
            position = restored.get(spatial_path + "/me", headers=headers).json()
            assert position == expected_position
            assert restored.post(spatial_path + "/enter", headers=spatial_headers, json={}).json() == entered
            assert restored.get(spatial_path + "/explored", headers=headers).json() == known
            # Requests themselves change rate counters; retained storage must be identical.
            restored_usage = restored.get("/v1/me", headers=headers).json()["usage"]
            assert [(r["kind"], r["subject"], r["storage_bytes"]) for r in restored_usage] == [
                (r["kind"], r["subject"], r["storage_bytes"]) for r in usage
            ]
        with Database(urls[1]).transaction() as conn:
            assert conn.execute("SELECT * FROM civ_actions ORDER BY cursor").fetchall() == actions
            restored_materials = {
                table: sorted(
                    json.dumps(r["row"], sort_keys=True)
                    for r in conn.execute(f"SELECT row_to_json(t) AS row FROM {table} t").fetchall()
                )
                for table in tables
            }
            assert restored_materials == material_state
            locked_policy(conn)
            conn.execute("UPDATE civ_worlds SET sim_seconds=sim_seconds+172800")
        with TestClient(create_app(Settings(urls[1]))) as restored:
            for path, key in (
                ("/production/" + job["id"] + "/resolve", "finish-production"),
                ("/structures/" + building["id"] + "/action", "finish-building"),
            ):
                first = restored.post(
                    spatial_path + path,
                    headers={**headers, "Idempotency-Key": key},
                    json={"action": "complete"},
                )
                assert first.status_code == 200
                assert (
                    restored.post(
                        spatial_path + path,
                        headers={**headers, "Idempotency-Key": key},
                        json={"action": "complete"},
                    ).json()
                    == first.json()
                )
        with TestClient(create_app(Settings(urls[1]))) as restored:
            cancel = {"action": "cancel", "expected_version": 1}
            target = spatial_path + "/society/trades/" + trade["id"] + "/decision"
            saved_headers = {**headers, "Idempotency-Key": "restored-offer-cancel"}
            first = restored.post(target, headers=saved_headers, json=cancel)
            assert first.status_code == 200 and first.json()["status"] == "cancelled"
            assert restored.post(target, headers=saved_headers, json=cancel).json() == first.json()
        print(
            "PASS: native PostgreSQL dump/restore retained policy, credentials, objects, events, "
            "idempotency, audit, presence, exploration, history, material ledger, inventory, definitions, "
            "pending production/construction, society offers, organizations, pinned governance/votes, claims, "
            "social history and storage accounting; restored work completes once"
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
