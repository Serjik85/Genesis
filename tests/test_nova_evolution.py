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
