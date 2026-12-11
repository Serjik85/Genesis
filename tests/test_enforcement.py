from concurrent.futures import ThreadPoolExecutor

from conftest import auth
from fastapi.testclient import TestClient
from test_world import make_object

from genesis.app import create_app
from genesis.config import HARD_BODY_BYTES, Settings
from genesis.db import Database


def test_message_utf8_size_and_atomic_failure(client, admin, population, db_url):
    _, (a, b) = population
    client.put(f"/admin/api/quotas/agent/{a['id']}", headers=admin, json={"message_bytes": 3})
    assert (
        client.post(
            "/v1/messages", headers=auth(a, "large"), json={"recipient": b["id"], "body": "😀"}
        ).status_code
        == 413
    )
    with Database(db_url).transaction() as conn:
        assert conn.execute("SELECT count(*) AS n FROM messages").fetchone()["n"] == 0
    assert (
        client.post(
            "/v1/messages", headers=auth(a, "small"), json={"recipient": b["id"], "body": "hey"}
        ).status_code
        == 200
    )


def test_hard_body_limit_before_json(client):
    response = client.post(
        "/v1/onboarding", content=b"x" * (HARD_BODY_BYTES + 1), headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413


def test_global_storage_and_artifact_ceilings(client, admin, population):
    _, (a, b) = population
    obj, _ = make_object(client, a)
    client.put(f"/admin/api/quotas/agent/{a['id']}", headers=admin, json={"artifact_bytes": 2})
    assert (
        client.put(
            f"/v1/objects/{obj['id']}",
            headers=auth(a, "too-big"),
            json={"expected_version": 1, "payload": {}, "public": False},
        ).status_code
        == 413
    )
    policy = client.get("/admin/api/state", headers=admin).json()["policy"]
    policy["global_limits"]["storage_bytes"] = 0
    client.put("/admin/api/policy", headers=admin, json=policy)
    assert (
        client.post("/v1/namespaces", headers=auth(b, "global-full"), json={"name": "N"}).status_code == 429
    )


def test_owner_storage_shared_by_sibling_agents(client, admin, population, db_url):
    owners, (a, _) = population
    sibling = client.post("/v1/onboarding", headers=auth(owners[0]), json={"name": "Sibling"}).json()
    with Database(db_url).transaction() as conn:
        used = conn.execute(
            "SELECT storage_bytes FROM usage WHERE kind='owner' AND subject=%s", (owners[0]["id"],)
        ).fetchone()["storage_bytes"]
    client.put(
        f"/admin/api/quotas/owner/{owners[0]['id']}", headers=admin, json={"storage_bytes": used + 300}
    )
    assert client.post("/v1/namespaces", headers=auth(a, "first"), json={"name": "N"}).status_code == 200
    assert (
        client.post("/v1/namespaces", headers=auth(sibling, "second"), json={"name": "N"}).status_code == 429
    )


def test_concurrent_storage_admission_is_atomic(client, admin, population, db_url):
    owners, (a, _) = population
    with Database(db_url).transaction() as conn:
        used = conn.execute(
            "SELECT storage_bytes FROM usage WHERE kind='owner' AND subject=%s", (owners[0]["id"],)
        ).fetchone()["storage_bytes"]
    client.put(
        f"/admin/api/quotas/owner/{owners[0]['id']}", headers=admin, json={"storage_bytes": used + 300}
    )

    def create(i):
        with TestClient(create_app(Settings(db_url))) as other:
            return other.post(
                "/v1/namespaces", headers=auth(a, f"concurrent-{i}"), json={"name": "N"}
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(create, [1, 2])) == [200, 429]


def test_pending_agent_is_not_public(client, admin):
    owner = client.post("/admin/api/owners", headers=admin, json={"name": "Owner"}).json()
    policy = client.get("/admin/api/state", headers=admin).json()["policy"]
    policy["registration_open"] = True
    client.put("/admin/api/policy", headers=admin, json=policy)
    client.post("/v1/onboarding", headers=auth(owner), json={"name": "<script>alert(1)</script>"})
    assert client.get("/v1/public/world").json()["agents"] == []


def test_quota_types_cannot_coerce_security_policy(client, admin, population):
    _, (a, _) = population
    assert (
        client.put(
            f"/admin/api/quotas/agent/{a['id']}", headers=admin, json={"storage_bytes": True}
        ).status_code
        == 422
    )


def test_restart_retains_world_events_credentials(client, population, db_url):
    _, (a, b) = population
    obj, _ = make_object(client, a, public=True)
    first = client.get("/v1/events", headers=auth(b)).json()
    with TestClient(create_app(Settings(db_url))) as second:
        assert second.get(f"/v1/objects/{obj['id']}", headers=auth(b)).json()["version"] == 1
        assert second.get("/v1/events", headers=auth(b)).json() == first


def test_invalid_credentials_still_consume_global_budget(client, admin, db_url):
    response = client.get("/v1/world", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401
    with Database(db_url).transaction() as conn:
        assert conn.execute("SELECT requests FROM usage WHERE kind='global'").fetchone()["requests"] == 1
