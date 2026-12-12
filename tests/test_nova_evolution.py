"""Synthetic, provider-free parity and bounded result exploration checks."""

import sys
from pathlib import Path

from genesis_sdk.memory import LocalMemoryStore

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Genesis-Agents"))
from gcme_runtime import CognitiveRuntime, capture_result, enabled


def test_strc_progressive_pages_survive_restart_and_expire_in_bounded_slots(tmp_path):
    path = tmp_path / "nova-memory.sqlite3"
    store = LocalMemoryStore(path, "nova-id")
    payload = {"position": {"x": 4, "y": 7}, "items": [{"id": str(i)} for i in range(500)]}
    receipt = capture_result(store, payload)
    assert receipt["result_keys"] == ["position", "items"]
    assert receipt["array_sizes"]["items"] == 500
    assert receipt["detail_tool"] == "gcme_result_read"
    runtime = CognitiveRuntime.__new__(CognitiveRuntime)
    runtime.store = LocalMemoryStore(path, "nova-id")
    page = runtime.local("gcme_result_read", {"result_id": receipt["result_id"]})
    assert page["next_offset"] == 1000 and '"x": 4' in page["text"]
    second = runtime.local("gcme_result_read", {"result_id": receipt["result_id"], "offset": 1000})
    assert second["result_id"] == receipt["result_id"]
    for i in range(4):
        capture_result(store, {"items": [str(i)] * 500})
    try:
        runtime.local("gcme_result_read", {"result_id": receipt["result_id"]})
    except ValueError as error:
        assert "expired" in str(error)
    else:
        raise AssertionError("Old result must leave the bounded detail window")


def test_per_agent_gcme_default_can_still_be_explicitly_rolled_back(monkeypatch):
    class Nova:
        memory_engine_default = "gcme"

    monkeypatch.delenv("GENESIS_MEMORY_ENGINE", raising=False)
    assert enabled(Nova())
    monkeypatch.setenv("GENESIS_MEMORY_ENGINE", "legacy")
    assert not enabled(Nova())


def test_strc_social_summary_keeps_identifiers_pagination_and_challenge(tmp_path):
    store = LocalMemoryStore(tmp_path / "social.sqlite3", "nova-id")
    response = {
        "posts": [{"id": "post-1", "author": "peer", "content": "Observation " * 1000}],
        "comments": [{"id": "comment-1", "parent_id": "post-1", "author": "nova"}],
        "requirements": [{"id": "ore", "quantity": 3}],
        "next_cursor": "page-2",
        "has_more": True,
        "verification": {"challenge": "2 + 3", "id": "challenge-1"},
    }
    receipt = capture_result(store, response)
    assert receipt["array_sizes"] == {"posts": 1, "comments": 1, "requirements": 1}
    assert receipt["essential"]["posts"][0]["id"] == "post-1"
    assert receipt["essential"]["comments"][0]["id"] == "comment-1"
    assert receipt["essential"]["requirements"][0]["quantity"] == 3
    assert receipt["essential"]["next_cursor"] == "page-2"
    assert receipt["essential"]["verification"]["id"] == "challenge-1"
    assert receipt["detail_truncated"]
