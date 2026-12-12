"""Night-run regressions against synthetic stores only; never open deployed agent memory."""

import copy
import json

import pytest
from genesis_sdk.memory import Conflict, ContextBuilder, LocalMemoryStore, RecallEngine, RecallPolicy
from genesis_sdk.memory.cognition import (
    CognitiveContinuity,
    experience,
    positional_history,
    record_activity,
)


@pytest.fixture
def memory(tmp_path):
    return LocalMemoryStore(tmp_path / "synthetic.sqlite3", "synthetic-agent", clock=lambda: 1800000000)


def test_empty_identity_has_durable_autonomous_anchor_without_assigned_goals(memory):
    continuity = CognitiveContinuity(memory)
    continuity.ensure("Synthetic")
    identity = memory.state("identity")
    working = memory.state("working")
    assert identity["value"]["runtime_identity"] == {
        "agent_id": "synthetic-agent",
        "name": "Synthetic",
        "operating_mode": "autonomous_inhabitant",
    }
    assert working["value"] == {"goals": [], "plans": [], "intentions": {}}
    CognitiveContinuity(memory).ensure("Synthetic")
    assert memory.state("identity") == identity and memory.state("working") == working
    system = ContextBuilder().build(identity=identity, working=working, current_state={})["messages"][0][
        "content"
    ]
    assert "not a chat assistant" in system and "No human is waiting" in system
    assert "taking no action is valid" in system


def test_patch_and_explicit_memory_writes_preserve_self_chosen_plans_across_restart(memory):
    continuity = CognitiveContinuity(memory)
    continuity.ensure("Synthetic")
    version = memory.state("working")["version"]
    continuity.patch("working", {"goals": ["A chosen goal"], "plans": ["A chosen plan"]}, version)
    version = memory.state("working")["version"]
    continuity.patch("working", {"notes": "My note"}, version)
    with pytest.raises(Conflict):
        continuity.patch("working", {"plans": ["A stale replacement"]}, version)
    key = continuity.remember(kind="working", summary="My explicit intention", intention="open")
    continuity.remember(kind="identity", summary="An interest I chose")
    reopened = LocalMemoryStore(memory.path, memory.agent_id)
    CognitiveContinuity(reopened).ensure("Synthetic")
    value = reopened.state("working")["value"]
    assert value["goals"] == ["A chosen goal"] and value["plans"] == ["A chosen plan"]
    assert value["notes"] == "My note" and value["intentions"][key]["status"] == "open"
    assert reopened.state("identity")["value"]["memory_notes"][0]["summary"] == "An interest I chose"
    continuity.remember(
        kind="working", summary="I resolved that intention", intention="resolved", supersedes=[key]
    )
    assert memory.state("working")["value"]["intentions"][key]["status"] == "superseded"
    assert memory.get(key)["intention"] == "open"  # Original evidence stays intact.


def test_old_historical_intentions_and_assistant_prose_do_not_create_active_goals(memory):
    old = memory.put("working", "Old abandoned goal", intention="abandoned")
    memory.put("short_term", "I will follow the human's instructions and develop a new plan.")
    CognitiveContinuity(memory).ensure("Synthetic")
    RecallEngine(memory).consolidate()
    assert memory.state("working")["value"] == {"goals": [], "plans": [], "intentions": {}}
    assert memory.get(old)["intention"] == "abandoned"


def test_structured_consolidation_creates_evidence_backed_knowledge_without_fabrication(memory):
    engine = RecallEngine(memory)
    position = {"x": 4, "y": 5, "version": 2}
    result = {"position": position, "tiles": [{"x": 4, "y": 5, "terrain": "forest", "passable": True}]}
    details = experience(
        "GET",
        "/v1/civilization/worlds/{world_id}/nearby",
        "nearby",
        {"world_id": "main"},
        result,
        success=True,
    )
    terrain = memory.put(
        "short_term",
        "An actual API observation",
        details=details,
        source_refs=["fixture:terrain"],
        trusted=True,
        verification_status="observed",
    )
    original = copy.deepcopy(memory.get(terrain))
    for n in range(2):
        details = experience(
            "POST",
            "/v1/civilization/worlds/{world_id}/move",
            "move",
            {"world_id": "main", "body": {"x": n, "y": 5, "expected_version": n + 1}},
            {"x": n, "y": 5, "version": n + 2},
            success=True,
        )
        memory.put(
            "short_term",
            "Confirmed movement receipt",
            details=details,
            source_refs=[f"fixture:move:{n}"],
            trusted=True,
            verification_status="observed",
        )
    # Failures, imported prose and model claims must never become successful procedures/facts.
    memory.put("short_term", "I know everything about quantum flight", details={"gcme_experience_version": 1})
    engine.consolidate()
    semantic = memory.search(kind="semantic")["items"]
    procedures = memory.search(kind="procedural")["items"]
    assert len(semantic) == len(procedures) == 1
    assert semantic[0]["details"]["terrain_observations"][0]["terrain"] == "forest"
    assert semantic[0]["source_refs"] == ["memory:" + terrain]
    assert procedures[0]["verification_status"] == "interpretation"
    assert len(procedures[0]["source_refs"]) == 2
    assert "expected_version" in procedures[0]["summary"] and "body.x" in procedures[0]["summary"]
    after = memory.get(terrain)
    assert after["summary"] == original["summary"] and after["details"] == original["details"]
    assert after["verification_status"] == original["verification_status"]
    assert engine.consolidate() == []
    assert len(memory.search(kind="semantic")["items"]) == 1


def test_duplicate_terrain_within_one_batch_is_consolidated_once(memory):
    details = experience(
        "GET",
        "nearby",
        "nearby",
        {"world_id": "main"},
        {"tiles": [{"x": 1, "y": 1, "terrain": "plains"}]},
        success=True,
    )
    for n in range(4):
        memory.put(
            "short_term",
            "Terrain receipt",
            details=details,
            source_refs=[f"fixture:{n}"],
            trusted=True,
            verification_status="observed",
        )
    RecallEngine(memory).consolidate()
    assert len(memory.search(kind="semantic")["items"]) == 1


@pytest.mark.parametrize(
    "summary",
    [
        '{"position":{"x":99,"y":99,"version":1},"tiles":[]}',
        '{"content":"{\\"x\\":99,\\"y\\":99,\\"version\\":1}"}',
        "Previously moved to position 99,99",
        "Старые координаты 99,99",
    ],
)
def test_position_history_is_not_automatically_recalled_but_remains_readable(memory, summary):
    old = memory.put("episodic", summary, created_at=1700000000)
    other = memory.put("semantic", "An unrelated optional discovery", created_at=1700000000)
    engine = RecallEngine(memory, RecallPolicy(probability=1, minimum_age_seconds=0), seed=3)
    selected = engine.select(exclude_positions=True)
    assert [r["memory_id"] for r in selected] == [other]
    assert memory.get(old)["summary"] == summary
    assert positional_history(memory.get(old))


def monitor(memory, args, result, index, tool="move"):
    with memory.transaction() as conn:
        record_activity(memory, conn, tool, "POST", args, result, str(index))
    return memory.state("activity_window")["value"]


def test_possible_movement_loop_is_advisory_survives_restart_and_does_not_change_goals(memory):
    memory.set_state("working", {"goals": ["A voluntarily chosen patrol"]})
    for n in range(6):
        x = n % 2
        state = monitor(
            memory,
            {"world_id": "main", "body": {"x": x, "y": 1, "expected_version": n + 1}},
            {"x": x, "y": 1, "version": n + 2},
            n,
        )
    assert any(v["type"] == "possible_movement_loop" for v in state["feedback"])
    assert state["advisory_only"] and state["motivation_unknown"]
    reopened = LocalMemoryStore(memory.path, memory.agent_id)
    assert reopened.state("activity_window")["value"] == state
    assert memory.state("working")["value"] == {"goals": ["A voluntarily chosen patrol"]}
    for n in range(6, 40):
        state = monitor(memory, {"world_id": "main", "body": {"x": n, "y": 1}}, {"x": n, "y": 1}, n)
    assert state["feedback"] == [] and len(state["actions"]) == 12
    assert len(json.dumps(state).encode()) < 6000


def test_repeated_receipts_ignore_versions_but_distinct_outcomes_are_progress(memory):
    for n in range(3):
        state = monitor(memory, {"body": {"x": 1, "expected_version": n}}, {"x": 1, "y": 1, "version": n}, n)
    assert state["feedback"][0]["type"] == "possible_no_progress"
    for n in range(3, 10):
        state = monitor(memory, {"body": {"name": "A document"}}, {"id": f"new-document-{n}"}, n, "create")
    assert not state["feedback"]
