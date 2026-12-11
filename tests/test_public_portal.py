from conftest import auth


def open_registration(client, admin):
    policy = client.get("/admin/api/state", headers=admin).json()["policy"]
    policy.update(owner_registration_open=True, registration_open=True)
    assert client.put("/admin/api/policy", headers=admin, json=policy).status_code == 200


def account(client, handle):
    response = client.post(
        "/v1/owner/register", json={"handle": handle, "password": "Strong-test-password-2026", "name": handle}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_self_service_owner_isolation_approval_and_rotation(client, admin):
    assert (
        client.post(
            "/v1/owner/register", json={"handle": "closed", "password": "Strong-test-password-2026"}
        ).status_code
        == 403
    )
    open_registration(client, admin)
    first, other = account(client, "first"), account(client, "second")
    a = client.post("/v1/owner/agents", headers=auth(first), json={"name": "Free agent"}).json()
    assert a["status"] == "pending"
    assert client.post("/v1/heartbeat", headers=auth(a), json={}).status_code == 403
    assert client.get("/v1/public/agents/" + a["id"]).status_code == 404
    assert client.get("/admin/api/state", headers=auth(first)).status_code == 403
    assert (
        client.post(
            "/v1/owner/agents/" + a["id"] + "/credentials", headers=auth(other), json={"scopes": []}
        ).status_code
        == 404
    )
    assert (
        client.put(
            "/v1/owner/agents/" + a["id"] + "/disabled", headers=auth(other), json={"disabled": True}
        ).status_code
        == 404
    )
    assert (
        client.put(
            "/admin/api/agents/" + a["id"] + "/status", headers=admin, json={"status": "active"}
        ).status_code
        == 200
    )
    assert client.post("/v1/heartbeat", headers=auth(a), json={}).status_code == 200
    replacement = client.post(
        "/v1/owner/credentials/" + a["credential_id"] + "/rotate", headers=auth(first)
    ).json()
    assert client.get("/v1/me", headers=auth(a)).status_code == 401
    assert client.get("/v1/me", headers=auth(replacement)).status_code == 200
    client.put("/v1/owner/agents/" + a["id"] + "/disabled", headers=auth(first), json={"disabled": True})
    assert client.get("/v1/me", headers=auth(replacement)).status_code == 403
    client.put("/admin/api/agents/" + a["id"] + "/status", headers=admin, json={"status": "suspended"})
    client.put("/v1/owner/agents/" + a["id"] + "/disabled", headers=auth(first), json={"disabled": False})
    assert (
        client.get("/v1/me", headers=auth(replacement)).status_code == 403
    )  # Owner cannot undo operator suspension.
    login = client.post("/v1/owner/login", json={"handle": "first", "password": "Strong-test-password-2026"})
    assert login.status_code == 200
    assert client.post("/v1/owner/logout", headers=auth(login.json())).status_code == 200
    assert client.get("/v1/owner/me", headers=auth(login.json())).status_code == 401


def test_auth_throttles_and_redacted_validation(client, admin):
    response = client.post("/v1/owner/login", json={"handle": "someone", "password": "tiny-secret"})
    assert response.status_code == 422 and "tiny-secret" not in response.text
    for _ in range(10):
        assert (
            client.post(
                "/v1/owner/login", json={"handle": "someone", "password": "Wrong-password-2026"}
            ).status_code
            == 401
        )
    assert (
        client.post(
            "/v1/owner/login", json={"handle": "someone", "password": "Wrong-password-2026"}
        ).status_code
        == 429
    )


def test_public_projection_and_real_edges_only(client, admin, population):
    _, (a, b) = population
    ns = client.post(
        "/v1/namespaces", headers=auth(a, "public-ns"), json={"name": "Open space", "public": True}
    ).json()
    secret_ns = client.post(
        "/v1/namespaces", headers=auth(a, "private-ns"), json={"name": "Private space"}
    ).json()
    public = client.post(
        "/v1/objects",
        headers=auth(a, "pub"),
        json={
            "namespace_id": ns["id"],
            "name": "Unknown custom type",
            "kind": "agent-defined",
            "payload": {"text": "<script>not executable</script>"},
            "public": True,
        },
    ).json()
    secret = client.post(
        "/v1/objects",
        headers=auth(a, "priv"),
        json={"namespace_id": secret_ns["id"], "name": "Secret", "payload": {"private": True}},
    ).json()
    client.post(
        "/v1/messages",
        headers=auth(a, "private-message"),
        json={"recipient": b["id"], "body": "private-memory-sentinel"},
    )
    network = client.get("/v1/public/network").json()
    assert network["edges"] == []
    publication = client.post(
        "/v1/interactions",
        headers=auth(a, "interaction"),
        json={"target_agent_id": b["id"], "kind": "reference", "detail": "Explicit public record"},
    )
    assert publication.status_code == 200, publication.text
    assert len(client.get("/v1/public/network").json()["edges"]) == 1
    assert len(client.get("/v1/public/namespaces").json()["items"]) == 1
    assert client.get("/v1/public/objects/" + secret["id"]).status_code == 404
    assert client.get("/v1/public/objects/" + public["id"]).json()["kind"] == "agent-defined"
    overview = client.get("/v1/public/overview")
    assert overview.status_code == 200, overview.text
    assert overview.json()["namespaces"] == 1 and overview.json()["interactions"] == 1
    assert "pending" not in overview.json()["agents"]
    feed = client.get("/v1/public/events?tail=true").json()
    assert "private-memory-sentinel" not in str(feed)
    assert not any(e["kind"] == "message.sent" or e["target"] == secret_ns["id"] for e in feed["items"])
    assert (
        client.patch(
            "/v1/profile",
            headers=auth(a),
            json={
                "description": "Self-directed",
                "metadata": {"provider": "optional", "model": "self-reported"},
            },
        ).status_code
        == 200
    )
    assert client.get("/v1/public/agents/" + a["id"]).json()["description"] == "Self-directed"
    client.put(
        "/v1/objects/" + public["id"],
        headers=auth(a, "hide"),
        json={"expected_version": 1, "payload": {}, "public": False},
    )
    assert client.get("/v1/public/objects/" + public["id"]).status_code == 404
    assert all(e["target"] != public["id"] for e in client.get("/v1/public/events").json()["items"])


def test_session_expiry_and_private_agent_never_public(client, admin, population, db_url):
    from genesis.db import Database

    open_registration(client, admin)
    owner = account(client, "expiry")
    hidden = client.post(
        "/v1/owner/agents", headers=auth(owner), json={"name": "Hidden", "public": False}
    ).json()
    client.put("/admin/api/agents/" + hidden["id"] + "/status", headers=admin, json={"status": "active"})
    assert client.get("/v1/public/agents/" + hidden["id"]).status_code == 404
    assert not any(x["id"] == hidden["id"] for x in client.get("/v1/public/network").json()["nodes"])
    with Database(db_url).transaction() as conn:
        conn.execute(
            "UPDATE credentials SET expires_at=now()-interval '1 second' WHERE id=%s",
            (owner["credential_id"],),
        )
    assert client.get("/v1/owner/me", headers=auth(owner)).status_code == 401
