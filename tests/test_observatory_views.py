"""Dashboard/report contracts on disposable PostgreSQL; public pages never receive owner data."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from conftest import auth

from genesis.db import Database, emit, locked_policy
from genesis.security import issue


def period():
    now = datetime.now(UTC)
    return {"start": (now - timedelta(hours=1)).isoformat(), "end": (now + timedelta(minutes=1)).isoformat()}


def owner_auth(owner, db_url):
    with Database(db_url).transaction() as conn:
        token = issue(conn, "owner", owner["id"], scopes=["owner:manage"])["token"]
    return {"Authorization": "Bearer " + token}


def test_dashboard_report_and_profile_sources_are_confirmed(client, population, db_url):
    owner, agents = population
    agent = agents[0]
    entered = client.post("/v1/civilization/worlds/main/enter", headers=auth(agent, "obs-ui-enter"), json={})
    assert entered.status_code == 200, entered.text
    with Database(db_url).transaction() as conn:
        locked_policy(conn)
        emit(conn, "civilization.organization_created", agent["id"], "main", "public")
        emit(conn, "civilization.discussion_created", agent["id"], "main", "public")
    dashboard = client.get("/v1/public/observatory/dashboard", params=period())
    assert dashboard.status_code == 200, dashboard.text
    cards = {row["id"]: row for row in dashboard.json()["agents"]}
    assert cards[agent["id"]]["last_kind"] == "civilization.discussion_created"
    assert cards[agent["id"]]["world_id"] == "main"
    assert dashboard.json()["events"] >= 2
    report = client.get("/v1/public/observatory/report", params={**period(), "agent_id": agent["id"]})
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["total"] >= 2
    assert body["snapshot"]["core_cursor"] >= entered.json()["event_cursor"]
    assert any(row["kind"] == "civilization.organization_created" for row in body["agent_kinds"])
    assert body["routes"][0]["positions"] == 1
    assert body["routes"][0]["source_ref"].startswith("core:")
    assert any(row["importance"] == "high" for row in body["interesting"])
    assert any(
        row["kind"] == "civilization.discussion_created" and row["importance"] == "medium"
        for row in body["interesting"]
    )
    assert body["coverage"]["agent_telemetry"] is None
    assert all(row["source"] == "core" for row in body["totals"])
    assert client.get("/v1/owner/observatory/report", params=period()).status_code == 401
    assert (
        client.get("/v1/owner/observatory/report", headers=auth(agents[1]), params=period()).status_code
        == 403
    )
    assert (
        client.get(
            "/v1/owner/observatory/report", headers=owner_auth(owner[0], db_url), params=period()
        ).status_code
        == 200
    )


def test_newest_timeline_keyset_filters_and_time_bounds(client, population):
    agent = population[1][0]
    assert (
        client.post(
            "/v1/civilization/worlds/main/enter", headers=auth(agent, "obs-ui-enter-two"), json={}
        ).status_code
        == 200
    )
    params = {**period(), "agent_id": agent["id"], "newest": "true", "limit": 1}
    page = client.get("/v1/public/observatory/events", params=params)
    assert page.status_code == 200, page.text
    assert page.json()["order"] == "ingestion_time_desc"
    assert page.json()["next_cursor"]
    older = client.get(
        "/v1/public/observatory/events", params={**params, "cursor": page.json()["next_cursor"]}
    )
    assert older.status_code == 200
    assert older.json()["items"][0]["source_id"] < page.json()["items"][0]["source_id"]
    assert (
        client.get(
            "/v1/public/observatory/events",
            params={**params, "newest": "false", "cursor": page.json()["next_cursor"]},
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/v1/public/observatory/report", params={"start": period()["end"], "end": period()["start"]}
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/v1/public/observatory/report",
            params={
                "start": (datetime.now(UTC) - timedelta(days=367)).isoformat(),
                "end": datetime.now(UTC).isoformat(),
            },
        ).status_code
        == 422
    )
    future = datetime.now(UTC) + timedelta(days=1)
    quiet = client.get(
        "/v1/public/observatory/report",
        params={
            "start": future.isoformat(),
            "end": (future + timedelta(hours=1)).isoformat(),
            "agent_id": agent["id"],
        },
    ).json()
    assert quiet["total"] == 0
    assert [row["id"] for row in quiet["agents"]] == [agent["id"]]


def test_owner_telemetry_is_reported_but_never_public(client, population, db_url):
    owner, agents = population
    item = {
        "schema_version": 1,
        "event_id": "obs-ui-token-1",
        "source": "agent_telemetry",
        "kind": "model_tokens",
        "occurred_at": datetime.now(UTC).isoformat(),
        "value": 123,
    }
    assert (
        client.post("/v1/observatory/telemetry", headers=auth(agents[0]), json={"items": [item]}).status_code
        == 202
    )
    loop = {**item, "event_id": "obs-ui-loop-1", "kind": "possible_loop"}
    loop.pop("value")
    assert (
        client.post("/v1/observatory/telemetry", headers=auth(agents[0]), json={"items": [loop]}).status_code
        == 202
    )
    own = client.get(
        "/v1/owner/observatory/report", headers=owner_auth(owner[0], db_url), params=period()
    ).json()
    assert any(
        row["kind"] == "model_tokens" and row["source"] == "agent_telemetry" for row in own["agent_kinds"]
    )
    assert next(row for row in own["agent_kinds"] if row["kind"] == "model_tokens")["measured_total"] == 123
    assert own["coverage"]["agent_telemetry"]["events"] == 2
    assert any("сообщений агентов" in row["ru"] for row in own["summaries"])
    assert all("?" not in row["ru"] for row in own["summaries"])
    assert own["analysis"]["combined"]["efficiency_coverage"] == "insufficient"
    assert own["analysis"]["combined"]["tokens_per_successful_world_mutation"] is None
    six_hours = client.get(
        "/v1/owner/observatory/report",
        headers=owner_auth(owner[0], db_url),
        params={"period": "six_hours", "agent_id": agents[0]["id"]},
    )
    assert six_hours.status_code == 200
    assert six_hours.json()["analysis"]["agents"][agents[0]["id"]]["reported_model_tokens"] == 123
    assert six_hours.json()["experiment_metadata"] == []
    assert (
        client.get(
            "/v1/owner/observatory/report",
            headers=owner_auth(owner[0], db_url),
            params={"period": "since_previous"},
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/v1/owner/observatory/report",
            headers=owner_auth(owner[0], db_url),
            params={"period": "since_previous", "since": (datetime.now(UTC) + timedelta(days=1)).isoformat()},
        ).status_code
        == 422
    )
    current = period()
    compared = client.get(
        "/v1/owner/observatory/comparison",
        headers=owner_auth(owner[0], db_url),
        params={
            "first_start": current["start"],
            "first_end": current["end"],
            "second_start": current["start"],
            "second_end": current["end"],
            "agent_id": agents[0]["id"],
        },
    )
    assert compared.status_code == 200
    assert compared.json()["delta"]["confirmed_core_events"] == 0
    assert compared.json()["efficiency_comparable"] is False
    telemetry_only = client.get(
        "/v1/owner/observatory/report",
        headers=owner_auth(owner[0], db_url),
        params={**period(), "source": "agent_telemetry"},
    ).json()
    assert telemetry_only["routes"] == []
    highlights = client.get(
        "/v1/owner/observatory/highlights",
        headers=owner_auth(owner[0], db_url),
        params={"source": "agent_telemetry"},
    ).json()["items"]
    assert any(
        row["kind"] == "possible_loop" and row["verification"] == "agent_reported" for row in highlights
    )
    public = client.get("/v1/public/observatory/report", params=period()).json()
    assert all(row["source"] == "core" for row in public["agent_kinds"])
    other = client.get(
        "/v1/owner/observatory/report", headers=owner_auth(owner[1], db_url), params=period()
    ).json()
    assert all(row["source"] != "agent_telemetry" for row in other["agent_kinds"])


def test_observer_assets_and_gateway_allowlist(client):
    assert client.get("/observatory").status_code == 200
    assert client.get("/agents/" + "a" * 32).status_code == 200  # route serves the shared page
    for path in ("/static/observatory.js", "/static/observatory.css", "/static/map.js"):
        assert client.get(path).status_code == 200
    asset = "/static/activity_report.js"
    response = client.get(asset)
    assert response.status_code == 200 and "javascript" in response.headers["content-type"]
    assert "Отчёт об активности Genesis" in response.content.decode("utf-8")
    for page, consumer in (("/observatory", "observatory.js"), ("/connect", "portal.js")):
        markup = client.get(page).content.decode("utf-8")
        assert 'value="ru">Русский</option>' in markup
        assert markup.index(asset) < markup.index("/static/" + consumer)
    html = client.get("/observatory").text
    assert "obs-report" in html and "route-play" in html and "profile-observatory" in html
    gateway = (Path(__file__).parents[1] / "deploy/coolify/nginx.conf").read_text(encoding="utf-8")
    assert r"activity_report\.js" in gateway
    assert "observatory\\.js" in gateway and "observatory\\.css" in gateway
    assert "location ~ ^/v1/(owner|onboarding|runs)" in gateway
    assert "location ~ ^/v1/(public/|capabilities$)" in gateway
