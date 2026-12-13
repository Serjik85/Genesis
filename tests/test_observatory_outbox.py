"""Local telemetry is private, durable and never a dependency of cognition."""

import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Genesis-Agents"))

from agent_session import record_observatory
from genesis_sdk.observatory import KINDS, TelemetryOutbox

from genesis.observatory import TELEMETRY_KINDS


def test_contract_and_restart_safe_idempotent_delivery(tmp_path):
    assert KINDS == TELEMETRY_KINDS
    path = tmp_path / "observatory.sqlite3"
    outbox = TelemetryOutbox(path, "a" * 32, "b" * 32)
    assert outbox.record("model_tokens", value=404)
    item = outbox.pending()[0]
    assert set(item) == {
        "schema_version",
        "event_id",
        "source",
        "kind",
        "occurred_at",
        "world_id",
        "success",
        "value",
        "reference",
    }
    assert "404" in str(item) and "api_key" not in str(item)
    reopened = TelemetryOutbox(path, "a" * 32, "b" * 32)
    assert reopened.pending()[0]["event_id"] == item["event_id"]
    with pytest.raises(RuntimeError, match="incomplete"):
        reopened.flush(lambda payload: {"accepted": 0, "duplicates": 0})
    with pytest.raises(RuntimeError, match="incomplete"):
        reopened.flush(lambda payload: {"accepted": "1", "duplicates": 0})
    assert reopened.pending()[0]["event_id"] == item["event_id"]
    sent = []
    assert reopened.flush(lambda payload: sent.append(payload) or {"accepted": 1, "duplicates": 0}) == {
        "sent": 1,
        "remaining": 0,
    }
    assert sent[0]["items"][0]["event_id"] == item["event_id"]
    assert reopened.pending() == []


def test_outbox_rejects_foreign_identity_secrets_and_other_databases(tmp_path):
    path = tmp_path / "observatory.sqlite3"
    outbox = TelemetryOutbox(path, "a" * 32, "b" * 32)
    with pytest.raises(ValueError, match="identity"):
        TelemetryOutbox(path, "c" * 32, "b" * 32)
    with pytest.raises(ValueError, match="Credential-like"):
        outbox.record("tool_called", reference="gn_" + "x" * 30)
    with pytest.raises(ValueError, match="External receipt"):
        outbox.record("social_post_published", source="external_social")
    other = tmp_path / "memory.sqlite3"
    with sqlite3.connect(other) as conn:
        conn.execute("CREATE TABLE memories(id TEXT)")
    with pytest.raises(ValueError, match="another database"):
        TelemetryOutbox(other, "a" * 32, "b" * 32)


def test_opt_in_local_recording_never_requires_network_or_interrupts_agent(tmp_path, monkeypatch):
    file = Path(tmp_path / "state.json")
    logged = []
    agent = SimpleNamespace(
        file=file,
        identity={"id": "a" * 32, "owner_id": "b" * 32},
        log=logged.append,
    )
    record_observatory(agent, "cycle_completed")
    assert not file.with_name("observatory.sqlite3").exists()
    monkeypatch.setenv("GENESIS_OBSERVATORY_LOCAL", "1")
    record_observatory(agent, "cycle_completed")
    assert (
        TelemetryOutbox(file.with_name("observatory.sqlite3"), "a" * 32, "b" * 32).pending()[0]["kind"]
        == "cycle_completed"
    )
    record_observatory(agent, "tool_called", reference="gn_" + "x" * 30)
    assert logged == ["OBSERVATORY_LOCAL_GAP ValueError"]
    file.with_name("observatory.sqlite3").write_bytes(b"corrupt")
    record_observatory(agent, "cycle_completed")
    assert logged[-1] == "OBSERVATORY_LOCAL_GAP DatabaseError"
