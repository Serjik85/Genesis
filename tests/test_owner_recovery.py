"""Owner recovery uses existing identities; no agent credential or world reset."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from conftest import auth

from genesis.db import Database


def protected_world_counts(conn):
    tables = (
        "events",
        "objects",
        "civ_inventory",
        "civ_structures",
        "civ_organizations",
        "civ_settlements",
        "observatory_telemetry",
        "quota_overrides",
    )
    return {table: conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] for table in tables}


def issue_recovery(client, admin, owner, mode):
    response = client.post(
        f"/admin/api/owners/{owner}/recovery",
        headers=admin,
        json={"mode": mode, "confirm_owner_id": owner, "confirm": True},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["owner_id"] == owner and result["mode"] == mode
    assert (
        timedelta(0)
        < datetime.fromisoformat(result["expires_at"]) - datetime.now(UTC)
        <= timedelta(minutes=15)
    )
    return result


def test_replacement_enrollment_is_admin_only_short_lived_single_use_and_preserves_agents(
    client, admin, population, db_url
):
    owners, agents = population
    target, other = owners
    before = client.get("/admin/api/state", headers=admin).json()
    with Database(db_url).transaction() as conn:
        agent_keys = conn.execute(
            "SELECT id,digest,revoked FROM credentials WHERE role='agent' ORDER BY id"
        ).fetchall()
        world_counts = protected_world_counts(conn)
    path = f"/admin/api/owners/{target['id']}/recovery"
    body = {"mode": "enrollment", "confirm_owner_id": target["id"], "confirm": True}
    for headers in ({}, auth(target), auth(agents[0])):
        assert client.post(path, headers=headers, json=body).status_code in (401, 403)
    assert client.post(path, headers=admin, json={**body, "confirm": False}).status_code == 422
    assert client.post(path, headers=admin, json={**body, "confirm_owner_id": other["id"]}).status_code == 409
    assert client.post(path, headers=admin, json={**body, "mode": "password"}).status_code == 409
    replacement = issue_recovery(client, admin, target["id"], "enrollment")
    assert client.get("/v1/owner/me", headers=auth(target)).status_code == 401
    assert (
        client.post("/v1/onboarding", headers=auth(replacement), json={"name": "unauthorized"}).status_code
        == 403
    )
    with Database(db_url).transaction() as conn:
        row = conn.execute(
            "SELECT digest,expires_at,scopes FROM credentials WHERE id=%s",
            (replacement["credential_id"],),
        ).fetchone()
        assert replacement["token"] not in str(row)
        assert row["expires_at"] is not None and row["scopes"] == ["owner:recover-enrollment"]
    claimed = client.post(
        "/v1/owner/claim",
        headers=auth(replacement),
        json={"handle": "preserved-owner", "password": "New-private-password-2026"},
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["owner_id"] == target["id"]
    assert (
        client.post(
            "/v1/owner/claim",
            headers=auth(replacement),
            json={"handle": "replay-owner", "password": "Another-private-password-2026"},
        ).status_code
        == 401
    )
    assert client.get("/v1/owner/me", headers=auth(claimed.json())).status_code == 200
    assert client.get("/v1/me", headers=auth(agents[0])).status_code == 200
    assert client.get("/v1/me", headers=auth(agents[1])).status_code == 200
    assert client.get("/v1/me", headers=auth(other)).status_code == 403
    after = client.get("/admin/api/state", headers=admin).json()
    assert next(row for row in after["owners"] if row["id"] == target["id"])["has_account"] is True
    assert {(a["id"], a["owner_id"]) for a in after["agents"]} == {
        (a["id"], a["owner_id"]) for a in before["agents"]
    }
    with Database(db_url).transaction() as conn:
        assert (
            conn.execute(
                "SELECT id,digest,revoked FROM credentials WHERE role='agent' ORDER BY id"
            ).fetchall()
            == agent_keys
        )
        assert protected_world_counts(conn) == world_counts
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM owner_accounts WHERE owner_id=%s", (target["id"],)
            ).fetchone()["n"]
            == 1
        )
    audit = client.get("/admin/api/audit", headers=admin).json()
    assert any(row["action"] == "owner.recovery_issued" and row["target"] == target["id"] for row in audit)
    assert any(row["action"] == "owner.account_claim" and row["target"] == target["id"] for row in audit)
    assert replacement["token"] not in str(audit) and "New-private-password-2026" not in str(audit)


def test_recovery_expiry_and_reissue_do_not_create_another_owner(client, admin, population, db_url):
    owners, _ = population
    target = owners[0]
    expired = issue_recovery(client, admin, target["id"], "enrollment")
    with Database(db_url).transaction() as conn:
        conn.execute(
            "UPDATE credentials SET expires_at=now()-interval '1 second' WHERE id=%s",
            (expired["credential_id"],),
        )
    assert (
        client.post(
            "/v1/owner/claim",
            headers=auth(expired),
            json={"handle": "too-late", "password": "Valid-private-password-2026"},
        ).status_code
        == 401
    )
    fresh = issue_recovery(client, admin, target["id"], "enrollment")
    assert fresh["credential_id"] != expired["credential_id"]
    newer = issue_recovery(client, admin, target["id"], "enrollment")
    assert newer["credential_id"] != fresh["credential_id"]
    assert (
        client.post(
            "/v1/owner/claim",
            headers=auth(fresh),
            json={"handle": "superseded", "password": "Valid-private-password-2026"},
        ).status_code
        == 401
    )
    with Database(db_url).transaction() as conn:
        assert (
            conn.execute("SELECT count(*) AS n FROM owners WHERE id=%s", (target["id"],)).fetchone()["n"] == 1
        )
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM owner_accounts WHERE owner_id=%s", (target["id"],)
            ).fetchone()["n"]
            == 0
        )


def test_password_recovery_revokes_owner_sessions_not_agent_credentials(client, admin, population, db_url):
    owners, agents = population
    target, other = owners
    claim = client.post(
        "/v1/owner/claim",
        headers=auth(target),
        json={"handle": "existing-owner", "password": "Original-password-2026"},
    )
    assert claim.status_code == 200, claim.text
    session = claim.json()
    second = client.post(
        "/v1/owner/login", json={"handle": "existing-owner", "password": "Original-password-2026"}
    ).json()
    with Database(db_url).transaction() as conn:
        agent_keys = conn.execute(
            "SELECT id,digest,revoked FROM credentials WHERE role='agent' ORDER BY id"
        ).fetchall()
    assert (
        next(
            row
            for row in client.get("/admin/api/state", headers=admin).json()["owners"]
            if row["id"] == target["id"]
        )["has_account"]
        is True
    )
    expired = issue_recovery(client, admin, target["id"], "password")
    with Database(db_url).transaction() as conn:
        conn.execute(
            "UPDATE credentials SET expires_at=now()-interval '1 second' WHERE id=%s",
            (expired["credential_id"],),
        )
    assert (
        client.post(
            "/v1/owner/recover-password",
            headers=auth(expired),
            json={"password": "Expired-private-password-2026"},
        ).status_code
        == 401
    )
    recovery = issue_recovery(client, admin, target["id"], "password")
    assert (
        client.post(
            "/v1/owner/recover-password",
            headers=auth(agents[0]),
            json={"password": "Wrong-role-password-2026"},
        ).status_code
        == 403
    )
    assert client.get("/v1/owner/me", headers=auth(session)).status_code == 200
    assert client.get("/v1/owner/me", headers=auth(recovery)).status_code == 403
    completed = client.post(
        "/v1/owner/recover-password",
        headers=auth(recovery),
        json={"password": "New-private-password-2026"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["owner_id"] == target["id"]
    for old in (session, second, recovery):
        assert client.get("/v1/owner/me", headers=auth(old)).status_code == 401
    assert (
        client.post(
            "/v1/owner/recover-password",
            headers=auth(recovery),
            json={"password": "Replay-private-password-2026"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/v1/owner/login", json={"handle": "existing-owner", "password": "Original-password-2026"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/v1/owner/login", json={"handle": "existing-owner", "password": "New-private-password-2026"}
        ).status_code
        == 200
    )
    assert client.get("/v1/owner/me", headers=auth(completed.json())).status_code == 200
    assert client.get("/v1/me", headers=auth(other)).status_code == 403
    assert all(client.get("/v1/me", headers=auth(agent)).status_code == 200 for agent in agents)
    with Database(db_url).transaction() as conn:
        assert (
            conn.execute(
                "SELECT id,digest,revoked FROM credentials WHERE role='agent' ORDER BY id"
            ).fetchall()
            == agent_keys
        )
        assert (
            conn.execute("SELECT count(*) AS n FROM owners WHERE id=%s", (target["id"],)).fetchone()["n"] == 1
        )
    audit = client.get("/admin/api/audit", headers=admin).json()
    assert any(row["action"] == "owner.password_recovered" and row["target"] == target["id"] for row in audit)
    assert recovery["token"] not in str(audit) and "New-private-password-2026" not in str(audit)


def test_public_gateway_blocks_owner_recovery_routes():
    config = Path("deploy/coolify/nginx.conf").read_text(encoding="utf-8")
    assert "location ~ ^/(admin|portal|connect)(/|$) { return 404; }" in config
    assert "location ~ ^/v1/(owner|onboarding|runs)(/|$) { return 404; }" in config
