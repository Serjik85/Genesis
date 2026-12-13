"""GCME active-session and ranked discovery regressions use synthetic private stores."""

import json

import pytest
from genesis_sdk.memory import (
    ActiveSession,
    ContextBudget,
    ContextBuilder,
    LocalMemoryStore,
    OwnershipError,
    ToolCatalog,
)


def _call(name, call_id):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": "{}"}}


def _context(groups, *, budget=8000):
    return ContextBuilder(
        ContextBudget(max_request_bytes=budget, max_input_tokens=budget, tool_result_reserve_bytes=512)
    ).build(
        identity={"name": "Nova"},
        current_state={"world": {"position": {"x": 1, "y": 2}}},
        working={"plans": ["Investigate my own question"]},
        session_groups=groups,
    )


def test_native_tool_pair_survives_restart_with_exact_ids_and_intention(tmp_path):
    path = tmp_path / "nova.sqlite3"
    session = ActiveSession(LocalMemoryStore(path, "nova-id"))
    calls = [_call("gcme_tools_search", "search-1"), _call("gcme_tools_load", "load-1")]
    session.record(
        {"content": "Continue my own research"},
        calls,
        [
            {"items": [{"name": "world_enter"}]},
            {"loaded": ["world_enter"]},
        ],
    )
    restarted = ActiveSession(LocalMemoryStore(path, "nova-id"))
    context = _context(restarted.groups())
    messages = context["messages"]
    assert [message["role"] for message in messages] == ["system", "user", "assistant", "tool", "tool"]
    assert [message["tool_call_id"] for message in messages[3:]] == ["search-1", "load-1"]
    assert [call["id"] for call in messages[2]["tool_calls"]] == ["search-1", "load-1"]
    assert json.loads(messages[1]["content"])["working_memory"]["plans"] == ["Investigate my own question"]


def test_budget_compaction_never_leaves_orphaned_tool_messages(tmp_path):
    session = ActiveSession(LocalMemoryStore(tmp_path / "tkach.sqlite3", "tkach-id"))
    for index in range(7):
        session.record(
            {"content": "Decision " + str(index)},
            [_call("world_move", str(index))],
            [{"result": "terrain " * 100}],
        )
    context = _context(session.groups(), budget=5000)
    assert context["session_compacted"] > 0
    messages = context["messages"][2:]
    for index in range(0, len(messages), 2):
        assert messages[index]["role"] == "assistant"
        assert messages[index + 1]["role"] == "tool"
        assert messages[index]["tool_calls"][0]["id"] == messages[index + 1]["tool_call_id"]
    assert session.retain(context["session_groups"]) == context["session_compacted"]


def test_ranked_catalog_recovers_from_empty_search_and_keeps_all_scoped_tools():
    names = ("world_move", "world_gather", "market_trade", "organization_create")
    operations = {
        name: (
            "POST",
            "/v1/" + name.replace("_", "/"),
            {"x-genesis-agent-tool": {"capability": name.split("_")[0]}},
        )
        for name in names
    }
    schemas = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": name.replace("_", " "),
                "parameters": {"type": "object", "properties": {}},
            },
        }
        for name in names
    ]
    catalog = ToolCatalog(operations, schemas)
    assert catalog.search("walking terrain")["items"] == []
    empty = catalog.search("unknownword")
    assert empty["match_count"] == 0 and "empty query" in empty["hint"]
    browse = catalog.search("", limit=2)
    assert browse["total_permitted"] == 4 and browse["match_count"] == 4 and browse["next_offset"] == 2
    assert catalog.search("travel")["items"][0]["name"] == "world_move"
    assert catalog.search("group")["items"][0]["name"] == "organization_create"
    assert catalog.search("trade market")["items"][0]["name"] == "market_trade"
    assert catalog.load(["world_gather"])["loaded"] == ["world_gather"]


def test_independent_active_sessions_never_cross_agent_ids(tmp_path):
    path = tmp_path / "private.sqlite3"
    session = ActiveSession(LocalMemoryStore(path, "nova-id"))
    session.record({"content": "Nova decision"}, [], [])
    with pytest.raises(OwnershipError):
        ActiveSession(LocalMemoryStore(path, "tkach-id")).groups()


def test_oversized_unicode_provider_group_is_compacted_before_store(tmp_path):
    store = LocalMemoryStore(tmp_path / "oversize.sqlite3", "nova-id")
    session = ActiveSession(store, max_bytes=15000, max_groups=16)
    calls = [_call("world_move", "a"), _call("world_gather", "b")]
    calls[0]["function"]["arguments"] = json.dumps({"note": "界" * 8000})
    result = session.record({"content": "発見" * 8000}, calls, [{"data": "🌍" * 8000}] * 2)
    assert result["kept"] == 1
    stored = ActiveSession(LocalMemoryStore(store.path, "nova-id"), max_bytes=15000).groups()
    assert [message["tool_call_id"] for message in stored[0][1:]] == ["a", "b"]
    assert len(json.dumps(stored, ensure_ascii=False).encode()) <= 15000


def test_session_contract_rejects_storage_overflow(tmp_path):
    store = LocalMemoryStore(tmp_path / "limit.sqlite3", "nova-id")
    with pytest.raises(ValueError, match="persistent state capacity"):
        ActiveSession(store, max_bytes=24000)
