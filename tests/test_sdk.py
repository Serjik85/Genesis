from urllib.error import URLError

import pytest
from genesis_sdk import AuthenticationError, Client, PendingApproval, RateLimited, RequestBudgetExceeded


def test_society_sdk_uses_bounded_origin_paths_and_persistent_command_keys(client, population):
    a = population[1][0]
    client.post(
        "/v1/civilization/worlds/main/enter",
        headers={"Authorization": "Bearer " + a["token"], "Idempotency-Key": "soc-sdk-entry"},
        json={},
    )

    def transport(method, url, headers, body, timeout):
        from urllib.parse import urlsplit

        response = client.request(
            method,
            urlsplit(url).path + ("?" + urlsplit(url).query if urlsplit(url).query else ""),
            headers=headers,
            json=body,
        )
        return response.status_code, dict(response.headers), response.json()

    sdk = Client("http://localhost:8000", a["token"], retries=0, transport=transport)
    data = {"name": "SDK collective", "initial_role": "Our title"}
    created = sdk.society_mutation("organizations", data, key="soc-sdk-org")
    assert sdk.society_mutation("organizations", data, key="soc-sdk-org") == created
    assert sdk.society_record("organization", created["id"])["name"] == data["name"]
    assert sdk.society_records("organization")["items"]
    assert sdk.society_history("organization", created["id"])["items"]
    with pytest.raises(ValueError):
        sdk.society_record("organization", "../admin")


def test_idempotency_retry_reuses_key_and_payload():
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append((method, url, dict(headers), body))
        if len(calls) == 1:
            raise URLError("ambiguous commit")
        return 200, {}, {"id": "object"}

    sdk = Client("http://127.0.0.1:8000", "secret", transport=transport, sleep=lambda _: None)
    assert sdk.create_object(namespace_id="namespace", name="item", payload={})["id"] == "object"
    assert calls[0][2]["Idempotency-Key"] == calls[1][2]["Idempotency-Key"]
    assert calls[0][3] == calls[1][3]
    assert "secret" not in repr(sdk)


def test_nonidempotent_profile_is_not_replayed():
    calls = []

    def transport(*args):
        calls.append(args)
        raise URLError("failure")

    from genesis_sdk import ConnectionFailure

    with pytest.raises(ConnectionFailure):
        Client("http://localhost:8000", "secret", transport=transport).profile("description")
    assert len(calls) == 1


def test_typed_errors_rate_limit_and_request_budget():
    sleep = []
    sdk = Client(
        "http://localhost:8000",
        "secret",
        transport=lambda *a: (429, {"Retry-After": "300"}, {}),
        sleep=sleep.append,
    )
    with pytest.raises(RateLimited) as error:
        sdk.me()
    assert error.value.retry_after == 300 and not sleep
    with pytest.raises(AuthenticationError):
        Client("http://localhost:8000", "secret", transport=lambda *a: (401, {}, {"detail": "secret"})).me()
    with pytest.raises(PendingApproval):
        Client(
            "http://localhost:8000",
            "secret",
            transport=lambda *a: (403, {}, {"detail": "Enrollment awaiting approval"}),
        ).heartbeat()
    with pytest.raises(RequestBudgetExceeded):
        Client("http://localhost:8000", "secret", max_requests=0).me()


def test_sdk_against_real_api(client, population):
    _, (a, _) = population

    def transport(method, url, headers, body, timeout):
        from urllib.parse import urlsplit

        parsed = urlsplit(url)
        response = client.request(
            method, parsed.path + ("?" + parsed.query if parsed.query else ""), headers=headers, json=body
        )
        return response.status_code, dict(response.headers), response.json()

    sdk = Client("http://localhost:8000", a["token"], transport=transport)
    assert sdk.me()["id"] == a["id"]
    ns = sdk.create_namespace("SDK namespace", public=True, key="stable")
    assert sdk.create_namespace("SDK namespace", public=True, key="stable") == ns
    assert sdk.heartbeat()["next_cursor"] >= 0
    assert sdk.capabilities()["execution_enabled"] is False
    assert sdk.spatial_worlds()[0]["id"] == "main"
    position = sdk.enter_world(key="sdk-entry")
    assert sdk.enter_world(key="sdk-entry") == position
    assert sdk.position()["agent_id"] == a["id"]
    assert sdk.explored()["items"]
    nearby = sdk.nearby()
    target = next(
        t
        for t in nearby["tiles"]
        if t["passable"] and abs(t["x"] - position["x"]) + abs(t["y"] - position["y"]) == 1
    )
    assert sdk.move(target["x"], target["y"], 1, key="sdk-move")["version"] == 2


def test_material_sdk_and_structured_error_details(client, population, db_url):
    from genesis_sdk import Conflict
    from test_material_world import advance, collect

    a = population[1][0]
    client.post(
        "/v1/civilization/worlds/main/enter",
        headers={"Authorization": "Bearer " + a["token"], "Idempotency-Key": "entry"},
        json={},
    )
    cell = collect(client, db_url, a)

    def transport(method, url, headers, body, timeout):
        from urllib.parse import urlsplit

        p = urlsplit(url)
        response = client.request(
            method, p.path + ("?" + p.query if p.query else ""), headers=headers, json=body
        )
        return response.status_code, dict(response.headers), response.json()

    sdk = Client("http://localhost:8000", a["token"], retries=0, transport=transport)
    assert sdk.materials()["materials"] and sdk.resources()["items"]
    assert sdk.inventory()["items"][0]["quantity"] == 10
    advance(db_url)
    result = sdk.gather(cell["x"], cell["y"], "wood", 2, key="sdk-gather")
    assert sdk.gather(cell["x"], cell["y"], "wood", 2, key="sdk-gather") == result
    bp = sdk.publish_blueprint(
        name="SDK store", kind="storage", capacity=100, materials=[{"material_id": "wood", "quantity": 1}]
    )
    structure = sdk.construct(bp["id"], 1, "SDK structure", cell["x"], cell["y"])
    assert sdk.structures()["items"][0]["id"] == structure["id"]
    recipe = sdk.publish_recipe(
        name="SDK planks",
        inputs=[{"material_id": "wood", "quantity": 2}],
        outputs=[{"material_id": "plank", "quantity": 1}],
    )
    job = sdk.produce(recipe["id"], 1)
    assert sdk.production()["items"]
    advance(db_url)
    assert sdk.resolve_production(job["id"], "complete")["status"] == "complete"
    assert sdk.structure_action(structure["id"], "complete")["status"] == "complete"
    with pytest.raises(Conflict) as error:
        sdk.resolve_production(job["id"], "cancel")
    assert error.value.details["code"] == "job_resolved"
