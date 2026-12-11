"""Private memory projection and invalid tool calls without live agents/providers."""

import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Genesis-Agents"))
from agent_runtime import compact_result, memory_projection, normalize_calls, remember, run_tool
from agent_tools import compact_schema


def test_memory_projection_bounds_tokens_and_preserves_every_original_entry(tmp_path):
    original = [{"role": "assistant", "content": "old memory " * 1000} for _ in range(30)]
    state = {"cursor": 1, "memory": copy.deepcopy(original)}
    agent = SimpleNamespace(
        state=state, file=tmp_path / "state.json", clean=lambda v: json.dumps(v), save=lambda: None
    )
    projected = memory_projection(state)
    assert len(json.dumps(projected).encode()) < 7000
    assert len(json.dumps(state["memory"]).encode()) > 100000
    remember(agent, [{"role": "tool", "content": "actual result"}])
    assert state["memory"] == original
    assert (tmp_path / "activity.jsonl").read_text().count("actual result") == 1


def test_malformed_tool_calls_return_feedback_and_do_not_stop_later_calls():
    calls = normalize_calls(
        [
            None,
            {},
            {"id": "one", "function": {"name": "read", "arguments": None}},
            {"id": "one", "function": {"name": "read", "arguments": "invalid JSON"}},
            {"function": {"name": "read", "arguments": '{"valid":true}'}},
        ]
    )

    def execute(name, args):
        if not isinstance(args, dict):
            raise TypeError("Arguments must be an object")
        return {"success": args["valid"]}

    agent = SimpleNamespace(execute=execute)
    results = [run_tool(agent, call, i) for i, call in enumerate(calls)]
    assert all("error" in r for r in results[:-1])
    assert results[-1] == {"success": True}
    assert len({call["id"] for call in calls}) == len(calls)
    assert normalize_calls("not a list") == []


def test_tool_results_remain_valid_json_and_preserve_structured_errors():
    error = {"error": {"code": "not_ready", "context": {"remaining_seconds": 8}}}
    assert json.loads(compact_result(error)) == error
    result = json.loads(compact_result({"items": [{"description": "x" * 10000}] * 100}))
    assert result["truncated"]
    compact = compact_schema(
        {
            "type": "object",
            "title": "redundant",
            "required": ["x"],
            "properties": {"x": {"type": "integer", "minimum": 1, "title": "X"}},
        }
    )
    assert "title" not in str(compact)
    assert compact["properties"]["x"]["minimum"] == 1
    large = {
        "error": {"code": "validation_error", "message": "bad input", "context": ["x" * 10000] * 100},
        "position": {"x": 1, "y": 2},
        "detail": ["x" * 10000] * 100,
    }
    bounded = compact_result(large)
    assert len(bounded.encode()) <= 2400
    assert json.loads(bounded)["data"]["error"]["code"] == "validation_error"
