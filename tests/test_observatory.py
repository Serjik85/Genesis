"""Observatory contracts on disposable PostgreSQL; no provider or social network calls."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import auth

from genesis.db import Database, emit, locked_policy
from genesis.security import issue


def report(kind, event_id, *, source="agent_telemetry", **extra):
    return {
        "schema_version": 1,
        "event_id": event_id,
        "source": source,
        "kind": kind,
        "occurred_at": datetime.now(UTC).isoformat(),
        **extra,
    }


def owner_auth(owner, db_url):
    with Database(db_url).transaction() as conn:
        token = issue(conn, "owner", owner["id"], scopes=["owner:manage"])["token"]
    return {"Authorization": "Bearer " + token}


def test_core_projection_uses_actual_event_names(db_url, population):
    agent = population[1][0]
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        expected = [
            ("message.send", "interaction", "low"),
            ("object.create", "knowledge", "high"),
            ("civilization.definition_published", "knowledge", "high"),
            ("civilization.trade_accept", "trade", "high"),
            ("civilization.structure_complete", "production", "high"),
            ("civilization.discussion_created", "society", "medium"),
            ("civilization.definition_published", "knowledge", "high"),
        ]
        cursors = [emit(conn, kind, agent["id"], "main", "private") for kind, _, _ in expected]
        rows = conn.execute(
            "SELECT kind,category,importance FROM observatory_core WHERE cursor=ANY(%s) ORDER BY cursor",
            (cursors,),
        ).fetchall()
        assert [(row["category"], row["importance"]) for row in rows] == [pair[1:] for pair in expected]


def test_historical_core_events_classification_routes_and_public_privacy(client, population):
    agent = population[1][0]
    entered = client.post("/v1/civilization/worlds/main/enter", headers=auth(agent, "obs-enter"), json={})
    assert entered.status_code == 200
    before = datetime.now(UTC) - timedelta(minutes=5)
    page = client.get("/v1/public/observatory/events", params={"category": "movement", "world_id": "main"})
    assert page.status_code == 200, page.text
    items = page.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["kind"] == "civilization.entered"
    assert item["importance"] == "high" and item["verification"] == "core_confirmed"
    assert item["source_ref"] == "core:" + str(entered.json()["event_cursor"])
    assert item["world_id"] == "main" and type(item["x"]) is int
    highlights = client.get("/v1/public/observatory/highlights").json()["items"]
    assert any(v["source_ref"] == item["source_ref"] for v in highlights)
    routes = client.get("/v1/public/observatory/routes", params={"agent_id": agent["id"]}).json()
    assert [(v["x"], v["y"]) for v in routes["items"]] == [(item["x"], item["y"])]
    stats = client.get(
        "/v1/public/observatory/statistics",
        params={"start": before.isoformat(), "category": "movement"},
    ).json()
    assert any(v["events"] == 1 and v["importance"] == "high" for v in stats["groups"])
    assert stats["coverage"]["before_first_telemetry"] == "unknown_not_zero"
    assert (
        client.get("/v1/public/observatory/events", params={"source": "agent_telemetry"}).status_code == 403
    )


def test_agent_telemetry_idempotence_snapshot_and_owner_isolation(client, population, db_url):
    owners, agents = population
    first, second = agents
    source = owner_auth(owners[0], db_url)
    payload = {"items": [report("provider_request", "request-one", value=500)]}
    response = client.post("/v1/observatory/telemetry", headers=auth(first), json=payload)
    assert response.status_code == 202, response.text
    assert response.json()["accepted"] == 1
    duplicate = client.post("/v1/observatory/telemetry", headers=auth(first), json=payload)
    assert duplicate.status_code == 202 and duplicate.json()["duplicates"] == 1
    changed = {"items": [{**payload["items"][0], "value": 600}]}
    assert client.post("/v1/observatory/telemetry", headers=auth(first), json=changed).status_code == 409
    assert (
        client.post(
            "/v1/observatory/telemetry",
            headers=auth(first),
            json={"items": [report("cycle_completed", "cycle-two")]},
        ).status_code
        == 202
    )
    page = client.get(
        "/v1/owner/observatory/events", headers=source, params={"source": "agent_telemetry", "limit": 1}
    ).json()
    assert len(page["items"]) == 1 and page["next_cursor"]
    assert page["items"][0]["verification"] == "agent_reported"
    assert (
        client.post(
            "/v1/observatory/telemetry",
            headers=auth(first),
            json={"items": [report("cycle_completed", "cycle-three")]},
        ).status_code
        == 202
    )
    next_page = client.get(
        "/v1/owner/observatory/events",
        headers=source,
        params={"source": "agent_telemetry", "limit": 1, "cursor": page["next_cursor"]},
    ).json()
    assert len(next_page["items"]) == 1 and next_page["items"][0]["kind"] == "cycle_completed"
    assert next_page["next_cursor"] is None
    fresh = client.get(
        "/v1/owner/observatory/statistics", headers=source, params={"source": "agent_telemetry"}
    ).json()
    assert fresh["total"] == 3
    assert all(
        group["source"] == "core"
        for group in client.get("/v1/public/observatory/statistics").json()["groups"]
    )
    assert (
        client.get(
            "/v1/owner/observatory/events",
            headers=owner_auth(owners[1], db_url),
            params={"source": "agent_telemetry"},
        ).json()["items"]
        == []
    )
    assert client.get("/v1/owner/observatory/events", headers=auth(second)).status_code == 403
    assert (
        client.get(
            "/v1/owner/observatory/events",
            headers=source,
            params={"source": "agent_telemetry", "cursor": page["next_cursor"], "category": "provider"},
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    "item",
    [
        {"kind": "social_post_published", "source": "external_social"},
        {"kind": "provider_request", "source": "external_social"},
        {"kind": "provider_request", "api_key": "forbidden"},
        {"kind": "unknown_action"},
        {"kind": "model_tokens"},
    ],
)
def test_telemetry_rejects_unproven_social_and_unbounded_fields(client, population, item):
    payload = report("cycle_completed", "invalid-test")
    payload.update(item)
    assert (
        client.post(
            "/v1/observatory/telemetry", headers=auth(population[1][0]), json={"items": [payload]}
        ).status_code
        == 422
    )


def test_social_receipt_is_distinct_from_core_and_private_to_owner(client, population, db_url):
    owners, agents = population
    event = report("social_post_published", "social-one", source="external_social", reference="post:public-1")
    assert (
        client.post("/v1/observatory/telemetry", headers=auth(agents[0]), json={"items": [event]}).status_code
        == 202
    )
    owner = client.get(
        "/v1/owner/observatory/events",
        headers=owner_auth(owners[0], db_url),
        params={"source": "external_social"},
    ).json()
    assert owner["items"][0]["verification"] == "agent_reported"
    assert owner["items"][0]["reference"] == "post:public-1"
    assert all(
        item["source"] == "core" for item in client.get("/v1/public/observatory/events").json()["items"]
    )


def test_gsa_private_report_separates_polling_and_publication(client, population, db_url):
    owners, agents = population
    kinds = [
        "social_awareness_poll",
        "social_awareness_failed",
        "social_publication_attempt",
        "social_verification_pending",
        "social_operation_failed",
    ]
    items = [
        report(
            kind, f"sample-{i}", source="external_social", success=False if kind.endswith("failed") else None
        )
        for i, kind in enumerate(kinds)
    ]
    assert (
        client.post("/v1/observatory/telemetry", headers=auth(agents[0]), json={"items": items}).status_code
        == 202
    )
    path = "/v1/owner/observatory/report"
    for index in (0, 1):
        response = client.get(path, headers=owner_auth(owners[index], db_url), params={"period": "hour"})
        counts = response.json()["analysis"]["combined"]["reported_social_operations"]
        assert counts == (dict.fromkeys(kinds, 1) if index == 0 else {})
        assert "social_post_published" not in counts
