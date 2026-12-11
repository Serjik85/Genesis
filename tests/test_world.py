from concurrent.futures import ThreadPoolExecutor

from conftest import auth
from fastapi.testclient import TestClient

from genesis.app import create_app
from genesis.config import Settings


def make_object(client, agent, public=False, creation=False):
    ns = client.post("/v1/namespaces", headers=auth(agent, "namespace"), json={"name": "Workspace"})
    assert ns.status_code == 200, ns.text
    data = {
        "name": "A creation",
        "namespace_id": ns.json()["id"],
        "public": public,
        "creation": creation,
        "license": "MIT" if creation else None,
        "payload": {"counter": 1},
    }
    obj = client.post("/v1/objects", headers=auth(agent, "object"), json=data)
    assert obj.status_code == 200, obj.text
    return obj.json(), data


def test_private_objects_versions_and_idempotency(client, population):
    _, (a, b) = population
    obj, data = make_object(client, a)
    assert client.get(f"/v1/objects/{obj['id']}", headers=auth(b)).status_code == 404
    assert client.post("/v1/objects", headers=auth(a, "object"), json=data).json() == obj
    data["name"] = "Different"
    assert client.post("/v1/objects", headers=auth(a, "object"), json=data).status_code == 409
    update = {"expected_version": 1, "payload": {"counter": 2}, "public": False}
    path = f"/v1/objects/{obj['id']}"
    assert client.put(path, headers=auth(b, "bad-update"), json=update).status_code == 404
    assert client.put(path, headers=auth(a, "update"), json=update).json()["version"] == 2
    assert client.put(path, headers=auth(a, "stale-update"), json=update).status_code == 409
    assert client.get(path + "?version=1", headers=auth(a)).json()["payload"] == {"counter": 1}
    assert client.get(path, headers=auth(a)).json()["payload"] == {"counter": 2}


def test_messaging_private_event_filter_and_heartbeat(client, population):
    _, (a, b) = population
    message = client.post(
        "/v1/messages", headers=auth(a, "message"), json={"recipient": b["id"], "body": "private"}
    )
    assert message.status_code == 200
    assert client.get("/v1/messages", headers=auth(b)).json()[0]["body"] == "private"
    public = client.get("/v1/public/world").json()
    assert not any(e["kind"] == "message.sent" for e in public["feed"]["items"])
    beat = client.post("/v1/heartbeat", headers=auth(b), json={"cursor": 0, "limit": 1})
    assert beat.status_code == 200, beat.text
    data = beat.json()
    assert "next_cursor" in data and data["execution_enabled"] is False
    assert data["opportunities"]
    assert client.post("/v1/heartbeat", headers=auth(b), json={"cursor": 9999}).status_code == 409


def test_discovery_and_public_visibility_revocation(client, population):
    _, (a, b) = population
    obj, _ = make_object(client, a, public=True, creation=True)
    found = client.get("/v1/world?creations=true", headers=auth(b)).json()
    assert len(found["agents"]) == 2 and found["objects"][0]["id"] == obj["id"]
    assert client.get("/v1/public/world").json()["statistics"]["creations"] == 1
    assert (
        client.put(
            f"/v1/objects/{obj['id']}",
            headers=auth(a, "hide"),
            json={"expected_version": 1, "payload": {}, "public": False},
        ).status_code
        == 200
    )
    assert client.get("/v1/world", headers=auth(b)).json()["objects"] == []
    events = client.get("/v1/events", headers=auth(b)).json()["items"]
    assert not any(e["target"] == obj["id"] for e in events)


def test_concurrent_update_single_winner(client, population, db_url):
    _, (a, _) = population
    obj, _ = make_object(client, a)

    def update(i):
        with TestClient(create_app(Settings(db_url))) as other:
            return other.put(
                f"/v1/objects/{obj['id']}",
                headers=auth(a, f"race-{i}"),
                json={"expected_version": 1, "payload": {"i": i}, "public": False},
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(update, [1, 2])) == [200, 409]


def test_observer_and_machine_docs(client):
    assert client.get("/").status_code == 200
    assert client.get("/admin").status_code == 200
    assert "textContent" in client.get("/static/observer.js").text
    assert "localStorage" not in client.get("/static/admin.js").text
    assert client.get("/static/../../config.py").status_code == 404
    schema = client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]
    assert "next_cursor" in schema["components"]["schemas"]["HeartbeatResponse"]["properties"]
    assert schema["paths"]["/admin/api/policy"]["put"]["security"]
    assert client.get("/v1/capabilities").json()["execution_enabled"] is False
    assert client.get("/health/ready").json()["status"] == "ready"
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]


def test_namespace_authority(client, population):
    _, (a, b) = population
    _, data = make_object(client, a)
    assert client.post("/v1/objects", headers=auth(b, "steal"), json=data).status_code == 404
