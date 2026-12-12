"""Synthetic cognition evolution checks; no Core, provider or social network calls."""

import json
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from genesis_sdk.memory import Conflict, ContextBudget, ContextBuilder, LocalMemoryStore
from genesis_sdk.memory.cognition import CognitiveContinuity, experience, record_activity
from genesis_sdk.memory.development import Development, evidence


@pytest.mark.parametrize("result", [[1, {"id": "x"}], "ok", 0, False, None, [], {}, ""])
def test_evidence_accepts_all_json_result_shapes_without_inventing_facts(result):
    projected = evidence("POST", "/v1/objects", {"body": {"quantity": 2}}, result, True, [])
    assert projected["gcd_confirmed_core"] is True
    assert projected["conditions"] == {"quantity": 2}
    assert projected["effects"] == {}


@pytest.fixture
def cognition(tmp_path):
    store = LocalMemoryStore(tmp_path / "memory.sqlite3", "synthetic-agent")
    CognitiveContinuity(store).ensure("Synthetic")
    catalog = SimpleNamespace(
        operations={
            "civ_move": (
                "POST",
                "/v1/civilization/worlds/{world_id}/move",
                {"x-genesis-agent-tool": {"capability": "world"}},
            ),
            "civ_gather": (
                "POST",
                "/v1/civilization/worlds/{world_id}/gather",
                {"x-genesis-agent-tool": {"capability": "material_world"}},
            ),
        },
        schemas={name: {"function": {"description": name}} for name in ("civ_move", "civ_gather")},
    )
    return store, Development(store), catalog


def observation(x, y, version=1, *, terrain="plain"):
    return {
        "world": {
            "world_id": "main",
            "position": {"x": x, "y": y, "version": version},
            "perception": {"tiles": [{"terrain": terrain}]},
        }
    }


def core_receipt(store, dev, *, operation="civ_gather", result=None, confirmed=True):
    result = result if result is not None else {"material_id": "wood", "quantity": 2}
    path = f"/v1/civilization/worlds/{{world_id}}/{'gather' if operation == 'civ_gather' else 'move'}"
    args = {"world_id": "main", "body": {"material_id": "wood", "quantity": 2, "x": 1, "y": 1}}
    data = experience("POST", path, operation, args, result, success="error" not in result)
    data.update(evidence("POST", path, args, result, confirmed, []))
    with store.transaction() as conn:
        key = store._put(
            conn,
            "short_term",
            "Synthetic Core receipt",
            details=data,
            source_refs=["api_call:" + uuid.uuid4().hex],
            trusted=True,
            verification_status="observed",
        )
        knowledge = dev.learn(conn, key)
        record_activity(store, conn, operation, "POST", args, result, key, memory_id=key, confirmed=confirmed)
    return key, knowledge


def test_target_match_is_evidence_not_automatic_completion(cognition):
    store, dev, catalog = cognition
    version = store.state("working")["version"]
    created = dev.execute(
        "create_intention",
        {
            "summary": "Explore east if useful",
            "expected_version": version,
            "target": {"world_id": "main", "x": 31, "y": 36},
            "premise": {"world_id": "main", "x": 30, "y": 36, "version": 2},
        },
        catalog,
    )
    current = observation(31, 36, 3)
    awareness = dev.frame(catalog, current)["intention_awareness"][0]
    assert awareness["target_match"] is True and awareness["premise_stale"] is True
    assert awareness["decision"] == "agent_only"
    assert store.state("working")["value"]["intentions"][created["id"]]["status"] == "open"
    revised = dev.execute(
        "revise_intention",
        {
            "id": created["id"],
            "expected_version": store.state("working")["version"],
            "status": "postponed",
            "reason": "I choose to pause",
        },
        catalog,
    )
    assert revised["status"] == "postponed"
    assert len(store.search("Explicit intention revision")["items"]) == 1
    assert store.get(created["id"])["intention"] == "open"
    reopened = LocalMemoryStore(store.path, store.agent_id)
    assert reopened.state("working")["value"]["intentions"][created["id"]]["status"] == "postponed"


def test_intention_create_is_atomic_versioned_and_never_merges_distinct_choices(cognition):
    store, dev, catalog = cognition
    old_version = store.state("working")["version"]
    args = {"summary": "The same words may describe a different choice", "expected_version": old_version}
    first = dev.execute("create_intention", args, catalog)
    before = len(store.search(kind="working", limit=100)["items"])
    with pytest.raises(Conflict):
        dev.execute("create_intention", args, catalog)
    assert len(store.search(kind="working", limit=100)["items"]) == before
    second = dev.execute("create_intention", {**args, "expected_version": first["working_version"]}, catalog)
    assert first["id"] != second["id"]
    assert set(store.state("working")["value"]["intentions"]) == {first["id"], second["id"]}


def test_repeated_movement_is_advisory_and_inaction_remains_possible(cognition):
    store, dev, catalog = cognition
    for n in range(6):
        core_receipt(store, dev, operation="civ_move", result={"x": n % 2, "y": 36, "version": n + 1})
    assert any(v["type"] == "possible_movement_loop" for v in dev.reflection()["feedback"])
    assert not any(v["type"] == "possible_movement_loop" for v in dev.frame(catalog)["feedback"])
    assert store.state("working")["value"]["goals"] == []
    assert core_receipt(store, dev, operation="civ_move", result={"x": 1, "y": 36, "version": 7})[0]
    built = ContextBuilder().build(
        identity={"name": "Synthetic"},
        current_state=observation(1, 36),
        working=store.state("working"),
        development=dev.frame(catalog),
    )
    assert built["messages"] and built["tools"] == []  # No forced action or model call.


def test_confirmed_errors_form_scoped_relevant_knowledge_without_universal_rule(cognition):
    store, dev, _catalog = cognition
    failure = {"error": {"code": "deposit_depleted", "context": {"available": 0}}}
    first, learned = core_receipt(store, dev, result=failure)
    assert dev.relevant_experience(observation(1, 1))[-1]["error_code"] == "deposit_depleted"
    second, same = core_receipt(store, dev, result=failure)
    assert same == learned and first != second
    fact = store.get(learned)
    assert fact["details"]["knowledge_class"] == "historical_core_error"
    assert fact["details"]["not_a_universal_rule"] is True
    assert store.state("gcd_evidence:" + learned)["value"] == [first, second]
    procedures = store.search(kind="procedural")["items"]
    assert any(p["details"].get("knowledge_class") == "unsuccessful_procedure" for p in procedures)
    assert any(v["type"] == "repeated_known_error" for v in dev.reflection()["feedback"])
    assert core_receipt(store, dev, result=failure, confirmed=False)[1] is None


def test_questions_observations_capabilities_and_social_abstention(cognition):
    store, dev, catalog = cognition
    continuity = CognitiveContinuity(store)
    version = store.state("working")["version"]
    continuity.patch(
        "working",
        {
            "questions": [{"id": "q1", "text": "What can wood do?"}],
            "hypotheses": [],
            "unresolved": [],
            "reflections": [],
        },
        version,
    )
    assert (
        LocalMemoryStore(store.path, store.agent_id).state("working")["value"]["questions"][0]["id"] == "q1"
    )
    assert dev.observe(observation(1, 1))["type"] == "new_observation"
    assert dev.observe(observation(1, 1))["type"] == "observation_unchanged"
    assert dev.observe(observation(1, 1, terrain="forest"))["type"] == "observation_changed"
    core_receipt(store, dev)
    all_tools = dev.opportunities(catalog, include_explored=True)["items"]
    assert {v["tool"] for v in all_tools} == {"civ_move", "civ_gather"}
    assert any(v["explored"] for v in all_tools)
    frame = dev.frame(catalog, observation(1, 1), ["gsb_catalog", "gsb_call"])
    assert frame["capability_awareness"]["external_social"]["optional"]
    assert len(json.dumps(frame, ensure_ascii=False).encode()) < 4000
    assert frame["knowledge_acquired"]["knowledge_class"] == "historical_success"
    assert store.search(kind="social")["items"] == []
    assert frame["relevant_experience"]  # Existing evidence, no new API request.


def test_context_budget_keeps_essential_state_and_omits_large_optional_frame(cognition):
    store, _dev, _catalog = cognition
    current = observation(1, 1)
    essential = {"personal": store.state("working"), "activity_feedback": []}
    budget = ContextBudget(max_request_bytes=4096, tool_result_reserve_bytes=512)
    built = ContextBuilder(budget).build(
        identity={"name": "Synthetic"},
        current_state=current,
        working=essential,
        development={"large": "x" * 10000},
    )
    payload = json.loads(built["messages"][1]["content"])
    assert "cognitive_development" not in payload
    assert payload["current_observations"]["state"]["world"]["position"]["x"] == 1
    assert payload["working_memory"]["personal"]["value"]["goals"] == []


def test_actual_gcme_cycle_keeps_gsb_tools_and_allows_no_action(tmp_path, monkeypatch):
    """The final mock inference receives GSB names without any social operation."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "Genesis-Agents"))
    from gcme_runtime import CognitiveRuntime

    monkeypatch.setenv("MAX_MODEL_REQUESTS", "1")
    agent = SimpleNamespace(
        name="Synthetic",
        identity={"id": "synthetic-agent", "status": "active", "scopes": []},
        file=Path(tmp_path) / "state.json",
        secrets=[],
        state={"cursor": 0},
        capabilities={"available": []},
        operations={"nearby": ("GET", "/v1/civilization/worlds/{world_id}/nearby", {})},
        log=lambda _message: None,
        save=lambda: None,
    )
    agent._bridge = SimpleNamespace(
        catalog=lambda: {"read_feed": {"fields": [], "required": [], "write": False}}
    )
    captured = []

    def request(_client, _method, path, **_kwargs):
        if path == "/v1/events":
            return {"items": [], "next_cursor": 0}
        if path.endswith("/nearby"):
            return {"position": {"x": 31, "y": 36, "version": 4}, "tiles": []}
        return {}

    def think(messages, _output):
        captured.append((messages, list(agent.tools)))
        return {"content": "", "tool_calls": []}

    agent.request, agent.think, agent.genesis = request, think, object()
    runtime = CognitiveRuntime(agent)
    runtime.refresh(agent.operations, [])
    created = runtime.development.execute(
        "create_intention",
        {
            "summary": "My optional exploration",
            "expected_version": runtime.store.state("working")["version"],
            "target": {"world_id": "main", "x": 31, "y": 36},
        },
        runtime.catalog,
    )
    runtime.cycle(agent)
    messages, schemas = captured[0]
    payload = json.loads(messages[1]["content"])
    assert payload["current_observations"]["state"]["world"]["position"]["x"] == 31
    assert payload["cognitive_development"]["intention_awareness"][0]["target_match"] is True
    assert {v["function"]["name"] for v in schemas} >= {"gcd", "gsb_catalog", "gsb_call"}
    assert runtime.store.state("working")["value"]["intentions"][created["id"]]["status"] == "open"
    assert runtime.store.search(kind="social")["items"] == []
