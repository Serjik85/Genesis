from conftest import auth
from fastapi.testclient import TestClient

from genesis.app import create_app
from genesis.config import Settings
from genesis.db import Database


def policy(client, admin, **changes):
    data = client.get("/admin/api/state", headers=admin).json()["policy"]
    data.update(changes)
    response = client.put("/admin/api/policy", headers=admin, json=data)
    assert response.status_code == 200, response.text
    return data


def test_admin_authorization(client, admin, population):
    owners, (a, _) = population
    for headers in ({}, auth(a), auth(owners[0])):
        assert client.get("/admin/api/state", headers=headers).status_code in (401, 403)
        assert client.put("/admin/api/policy", headers=headers, json={}).status_code in (401, 403, 422)
        assert client.post(
            "/admin/api/owners", headers=headers, json={"name": "unauthorized"}
        ).status_code in (401, 403)
    assert (
        client.post(
            "/admin/api/credentials/"
            + client.get("/admin/api/state", headers=admin).json()["administrator"]
            + "/revoke",
            headers=admin,
        ).status_code
        == 409
    )


def test_policy_persistence_hot_reload_and_audit(client, admin, db_url):
    data = policy(client, admin, maintenance=True)
    with TestClient(create_app(Settings(db_url))) as second:
        assert second.get("/admin/api/state", headers=admin).json()["policy"] == data
    logs = client.get("/admin/api/audit", headers=admin).json()
    record = next(x for x in logs if x["action"] == "policy.replace")
    assert record["previous"]["maintenance"] is False
    assert record["new"]["maintenance"] is True
    assert "token" not in str(logs)


def test_registration_approval_suspension_revocation(client, admin):
    owner = client.post("/admin/api/owners", headers=admin, json={"name": "Owner"}).json()
    assert client.post("/v1/onboarding", headers=auth(owner), json={"name": "A"}).status_code == 403
    policy(client, admin, registration_open=True)
    a = client.post("/v1/onboarding", headers=auth(owner), json={"name": "A"}).json()
    assert a["status"] == "pending"
    assert client.get("/v1/me", headers=auth(a)).json()["status"] == "pending"
    assert client.get("/v1/world", headers=auth(a)).status_code == 403
    assert (
        client.put(
            f"/admin/api/agents/{a['id']}/status", headers=admin, json={"status": "active"}
        ).status_code
        == 200
    )
    assert client.get("/v1/world", headers=auth(a)).status_code == 200
    assert (
        client.put(
            f"/admin/api/agents/{a['id']}/status", headers=admin, json={"status": "suspended"}
        ).status_code
        == 200
    )
    assert client.get("/v1/world", headers=auth(a)).status_code == 403
    client.put(f"/admin/api/agents/{a['id']}/status", headers=admin, json={"status": "active"})
    client.post(f"/admin/api/credentials/{a['credential_id']}/revoke", headers=admin)
    assert client.get("/v1/world", headers=auth(a)).status_code == 401


def test_scoped_tokens_and_owner_suspension(client, admin, population):
    owners, (a, _) = population
    limited = client.post(
        f"/admin/api/agents/{a['id']}/credentials", headers=admin, json={"scopes": ["discovery:read"]}
    ).json()
    assert client.get("/v1/world", headers=auth(limited)).status_code == 200
    assert client.get("/v1/messages", headers=auth(limited)).status_code == 403
    assert client.post("/v1/heartbeat", headers=auth(limited), json={}).status_code == 403
    client.put(f"/admin/api/owners/{owners[0]['id']}/status", headers=admin, json={"status": "suspended"})
    assert client.get("/v1/world", headers=auth(limited)).status_code == 403
    assert all(x["id"] != a["id"] for x in client.get("/v1/public/world").json()["agents"])


def test_maintenance_and_execution_cannot_enable(client, admin, population):
    _, (a, _) = population
    policy(client, admin, maintenance=True, emergency_execution_stop=False)
    assert client.post("/v1/namespaces", headers=auth(a, "n"), json={"name": "N"}).status_code == 503
    assert client.get("/v1/world", headers=auth(a)).status_code == 200
    assert client.post("/v1/heartbeat", headers=auth(a), json={}).status_code == 200
    assert client.post("/v1/runs", headers=auth(a)).status_code == 403
    assert client.get("/admin/api/health", headers=admin).json()["active_executions"] == 0
    assert client.get("/v1/capabilities").json()["execution_enabled"] is False


def test_hard_ceilings_and_invalid_policies(client, admin, population):
    _, (a, _) = population
    path = f"/admin/api/quotas/agent/{a['id']}"
    assert client.put(path, headers=admin, json={"memory_bytes": 9999999999}).status_code == 422
    assert client.put(path, headers=admin, json={"invented": 1}).status_code == 422
    assert client.put(path, headers=admin, json={"storage_bytes": -1}).status_code == 422
    assert client.put(path, headers=admin, json={"execution_ms": 2000, "queue_size": 20}).status_code == 200
    assert client.put(path, headers=admin, json={}).status_code == 200
    assert client.put("/admin/api/policy", headers=admin, json={"execution_enabled": True}).status_code == 422


def test_quota_rollbacks_storage_and_message_size(client, admin, population, db_url):
    owners, (a, _) = population
    client.put(f"/admin/api/quotas/owner/{owners[0]['id']}", headers=admin, json={"storage_bytes": 0})
    assert client.post("/v1/namespaces", headers=auth(a, "deny"), json={"name": "N"}).status_code == 429
    with Database(db_url).transaction() as conn:
        assert conn.execute("SELECT count(*) AS n FROM namespaces").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM commands").fetchone()["n"] == 0


def test_global_and_owner_request_quotas(client, admin, population):
    owners, (a, b) = population
    # Issue sibling under the same owner so per-agent limits cannot bypass owner ceiling.
    sibling = client.post("/v1/onboarding", headers=auth(owners[0]), json={"name": "Sibling"}).json()
    client.put(f"/admin/api/quotas/owner/{owners[0]['id']}", headers=admin, json={"requests_per_minute": 0})
    assert client.get("/v1/world", headers=auth(a)).status_code == 429
    assert client.get("/v1/world", headers=auth(sibling)).status_code == 429
    assert client.get("/v1/world", headers=auth(b)).status_code == 200
    data = client.get("/admin/api/state", headers=admin).json()["policy"]
    data["global_limits"]["requests_per_minute"] = 0
    assert client.put("/admin/api/policy", headers=admin, json=data).status_code == 200
    assert client.get("/v1/world", headers=auth(b)).status_code == 429
    assert client.get("/v1/public/world").status_code == 429
    assert client.get("/admin/api/state", headers=admin).status_code == 200


def test_owner_agent_enrollment_limit(client, admin, population):
    owners, _ = population
    client.put(f"/admin/api/quotas/owner/{owners[0]['id']}", headers=admin, json={"agents": 1})
    assert client.post("/v1/onboarding", headers=auth(owners[0]), json={"name": "Extra"}).status_code == 429


def test_default_quotas_apply_live_and_to_new_agents(client, admin, population):
    owners, (a, _) = population
    data = client.get("/admin/api/state", headers=admin).json()["policy"]
    data["owner_defaults"]["message_bytes"] = 100
    data["agent_defaults"]["message_bytes"] = 50
    assert client.put("/admin/api/policy", headers=admin, json=data).status_code == 200
    sibling = client.post("/v1/onboarding", headers=auth(owners[0]), json={"name": "New"}).json()
    for agent in (a, sibling):
        quotas = client.get("/v1/me", headers=auth(agent)).json()["quotas"]
        assert quotas["owner"]["message_bytes"] == 100
        assert quotas["agent"]["message_bytes"] == 50


def test_operator_enrollment_is_audited_and_cannot_bypass_owner_limits(client, admin):
    owner = client.post("/admin/api/owners", headers=admin, json={"name": "Accountable"}).json()
    data = {"owner_id": owner["id"], "name": "Operator enrolled"}
    assert client.post("/admin/api/agents", headers=auth(owner), json=data).status_code == 403
    agent = client.post("/admin/api/agents", headers=admin, json=data)
    assert agent.status_code == 200, agent.text
    assert agent.json()["status"] == "pending"
    assert any(
        x["action"] == "agent.enroll" and x["new"]["owner_id"] == owner["id"]
        for x in client.get("/admin/api/audit", headers=admin).json()
    )
    client.put(f"/admin/api/quotas/owner/{owner['id']}", headers=admin, json={"agents": 1})
    assert client.post("/admin/api/agents", headers=admin, json=data).status_code == 429
