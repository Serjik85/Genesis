"""Offline regressions for bounded cognition; no provider or Core requests."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from genesis_sdk.memory import ContextBuilder, LocalMemoryStore, ToolCatalog

from genesis.observatory import activity_summaries, analyze_activity, compare_activity

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Genesis-Agents"))
from gcme_runtime import CognitiveRuntime, capture_result


def test_strc_pages_keep_original_id_and_do_not_create_slots(tmp_path):
    store = LocalMemoryStore(tmp_path / "nova.sqlite3", "nova-id")
    value = {"items": ["🌍" * 1800], "next_cursor": "last"}
    receipt = capture_result(store, value)
    result_id = receipt["result_id"]
    runtime = CognitiveRuntime.__new__(CognitiveRuntime)
    runtime.store = store
    pages = []
    offset = 0
    while True:
        page = runtime.local("gcme_result_read", {"result_id": result_id, "offset": offset})
        assert page["result_id"] == result_id
        pages.append(page["text"])
        if page["next_offset"] is None:
            break
        offset = page["next_offset"]
    assert "".join(pages) == json.dumps(value, ensure_ascii=False)
    assert store.state("strc_next_slot")["value"] == 1
    assert runtime.local("gcme_result_read", {"result_id": "missing"})["error"]["code"] == "result_expired"


def test_memory_and_working_pages_default_to_1000_unicode_characters(tmp_path):
    store = LocalMemoryStore(tmp_path / "tkach.sqlite3", "tkach-id")
    key = store.put("episodic", "history", details={"text": "界" * 2400})
    store.set_state("working", {"plans": ["探索" * 700]})
    runtime = CognitiveRuntime.__new__(CognitiveRuntime)
    runtime.store = store
    for tool, args in (("gcme_memory_read", {"id": key}), ("gcme_state_read", {"key": "working"})):
        page = runtime.local(tool, args)
        assert len(page["text"]) == 1000
        assert page["next_offset"] == 1000
        assert page["total_chars"] > 1000
    assert runtime.local("gcme_memory_read", {"id": key, "fields": ["summary"]})["selected"] == {
        "summary": "history"
    }
    store.set_state("working", {"goals": ["explore"], "notes": "界" * 2000})
    assert runtime.local("gcme_state_read", {"key": "working", "fields": ["goals"]})["selected"] == {
        "goals": ["explore"]
    }


def test_motivation_is_optional_and_does_not_change_personal_state(tmp_path):
    store = LocalMemoryStore(tmp_path / "orion.sqlite3", "orion-id")
    store.set_state("working", {"goals": []})
    arguments = {"identity": {"name": "Orion"}, "current_state": {}, "working": {"goals": []}}
    plain = ContextBuilder().build(**arguments)
    inspired = ContextBuilder(motivation=True).build(**arguments)
    assert "Curiosity" not in plain["messages"][0]["content"]
    assert "Curiosity" in inspired["messages"][0]["content"]
    assert store.state("working")["value"] == {"goals": []}


def test_catalog_evicts_old_schemas_to_fit_byte_budget():
    operations = {name: ("GET", "/v1/" + name, {}) for name in ("one", "two", "three")}
    tools = [
        {"function": {"name": name, "description": "x" * 1200, "parameters": {"type": "object"}}}
        for name in operations
    ]
    catalog = ToolCatalog(operations, tools, max_schema_bytes=3000)
    catalog.load(["one"])
    catalog.load(["two"])
    catalog.load(["three"])
    assert catalog.active == ["three", "two"]


def test_catalog_activation_survives_restart_but_revocation_wins(tmp_path):
    store = LocalMemoryStore(tmp_path / "nova.sqlite3", "nova-id")
    names = ("world_move", "world_gather")
    operations = {name: ("POST", "/v1/" + name, {}) for name in names}
    tools = [
        {"function": {"name": name, "description": name, "parameters": {"type": "object"}}} for name in names
    ]
    first = CognitiveRuntime.__new__(CognitiveRuntime)
    first.store, first.catalog = store, None
    first.refresh(operations, tools)
    first.catalog.load(["world_move"])
    store.set_state("active_tool_names", first.catalog.active)
    restarted = CognitiveRuntime.__new__(CognitiveRuntime)
    restarted.store, restarted.catalog = LocalMemoryStore(store.path, "nova-id"), None
    restarted.refresh(operations, tools)
    assert restarted.catalog.active == ["world_move"]
    restarted.refresh({"world_gather": operations["world_gather"]}, tools)
    assert restarted.catalog.active == []
    assert restarted.store.state("active_tool_names")["value"] == []


def test_activity_analyzer_separates_confirmed_events_from_private_telemetry():
    agent = "a" * 32
    rows = [
        {"agent_id": agent, "kind": "civilization.moved", "source": "core", "events": 2, "measured_total": 0},
        {
            "agent_id": agent,
            "kind": "model_tokens",
            "source": "agent_telemetry",
            "events": 1,
            "measured_total": 500,
        },
        {
            "agent_id": agent,
            "kind": "possible_loop",
            "source": "agent_telemetry",
            "events": 1,
            "measured_total": 0,
        },
        {
            "agent_id": agent,
            "kind": "cycle_started",
            "source": "agent_telemetry",
            "events": 1,
            "measured_total": 0,
        },
        {
            "agent_id": agent,
            "kind": "cycle_completed",
            "source": "agent_telemetry",
            "events": 1,
            "measured_total": 0,
        },
    ]
    private = analyze_activity(rows, [agent], True)["agents"][agent]
    assert private["confirmed_core_events"] == 2
    assert private["tokens_per_confirmed_core_event"] == 250
    assert private["tokens_per_successful_world_mutation"] == 250
    assert private["efficiency_coverage"] == "comparable"
    incomplete = analyze_activity(rows[:3], [agent], True)["agents"][agent]
    assert incomplete["efficiency_coverage"] == "insufficient"
    assert incomplete["tokens_per_successful_world_mutation"] is None
    split = [
        {
            "agent_id": "b" * 32,
            "kind": "civilization.moved",
            "source": "core",
            "events": 1,
            "measured_total": 0,
        },
        {
            "agent_id": agent,
            "kind": "model_tokens",
            "source": "agent_telemetry",
            "events": 1,
            "measured_total": 500,
        },
        {
            "agent_id": agent,
            "kind": "cycle_started",
            "source": "agent_telemetry",
            "events": 1,
            "measured_total": 0,
        },
        {
            "agent_id": agent,
            "kind": "cycle_completed",
            "source": "agent_telemetry",
            "events": 1,
            "measured_total": 0,
        },
    ]
    combined = analyze_activity(split, [agent, "b" * 32], True)["combined"]
    assert combined["efficiency_coverage"] == "insufficient"
    assert combined["tokens_per_successful_world_mutation"] is None
    assert private["diagnostics"] == [{"code": "possible_repetition", "status": "hypothesis"}]
    public = analyze_activity(rows[:1], [agent], False)["agents"][agent]
    assert public["reported_model_tokens"] is None
    assert public["diagnostics"] == []


def test_provider_actual_usage_reconciles_only_cycle_estimate(tmp_path):
    runtime = CognitiveRuntime.__new__(CognitiveRuntime)
    runtime.store = LocalMemoryStore(tmp_path / "usage.sqlite3", "nova-id")
    runtime.agent = SimpleNamespace(_wire_counts={"tokens": 4000}, _last_model_reservation=4000)
    runtime.usage({"prompt_tokens": 500, "completion_tokens": 100, "total_tokens": 600})
    assert runtime.agent._wire_counts["tokens"] == 600
    assert runtime.last_usage["source"] == "provider_reported"


def test_hourly_summary_preserves_core_and_telemetry_provenance():
    rows = [
        {"bucket": "2026-01-01T10:00:00Z", "source": "core", "events": 3},
        {"bucket": "2026-01-01T10:00:00Z", "source": "agent_telemetry", "events": 2},
    ]
    summary = activity_summaries(rows)[0]
    assert summary["counts"]["core"] == 3
    assert "3 confirmed Core events" in summary["en"]
    assert "2 сообщений агентов" in summary["ru"]
    public = activity_summaries(rows, private=False)[0]
    assert public["counts"]["agent_telemetry"] is None
    assert "unavailable" in public["en"]


def test_period_comparison_keeps_missing_private_metrics_unknown():
    before = {
        "analysis": {"combined": {"confirmed_core_events": 2, "reported_model_tokens": None}, "agents": {}}
    }
    after = {
        "analysis": {"combined": {"confirmed_core_events": 5, "reported_model_tokens": None}, "agents": {}}
    }
    compared = compare_activity(before, after)
    assert compared["delta"]["confirmed_core_events"] == 3
    assert compared["delta"]["reported_model_tokens"] is None
    assert compared["efficiency_comparable"] is False


def test_efficiency_comparison_requires_equal_periods_and_matching_coverage():
    from datetime import UTC, datetime, timedelta

    start = datetime(2026, 1, 1, tzinfo=UTC)

    def sample(begin, end, coverage="comparable"):
        metrics = {
            "confirmed_core_events": 2,
            "reported_model_tokens": 500,
            "efficiency_coverage": coverage,
            "tokens_per_successful_world_mutation": 250,
        }
        return {
            "range": {"start": begin, "end": end},
            "agents": [{"id": "a"}],
            "analysis": {"combined": metrics, "agents": {"a": metrics}},
            "partial": {"agent_kinds": False},
        }

    first = sample(start, start + timedelta(hours=1))
    second = sample(start + timedelta(hours=1), start + timedelta(hours=2))
    assert compare_activity(first, second)["efficiency_comparable"] is True
    second["range"]["end"] += timedelta(minutes=1)
    assert compare_activity(first, second)["efficiency_comparable"] is False
    second["range"]["end"] -= timedelta(minutes=1)
    second["analysis"]["combined"]["efficiency_coverage"] = "insufficient"
    assert compare_activity(first, second)["efficiency_comparable"] is False
