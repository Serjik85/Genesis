"""Synthetic copies of Nova's reviewed standalone Journal schema; no external API calls."""

import json
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from genesis_sdk.runtime import Journal, LocalLimit, UncertainAction
from genesis_sdk.social import Bridge, Moltbook, Policy
from genesis_sdk.social.migration import migrate_social_journal, plan_social_journal

from tools.tkach_gcme_release import journal_fingerprint

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Genesis-Agents"))


def _journals(tmp_path):
    source = tmp_path / "social.sqlite3"
    target = tmp_path / "runtime.sqlite3"
    legacy = Journal(source, "nova-id", "owner-id", clock=lambda: 1_000_000.0)
    key = "nova-private-synthetic-key"
    sent = []

    def transport(method, url, headers, body, timeout):
        sent.append((method, url))
        if "/comments" in url:
            raise OSError("synthetic ambiguous delivery")
        return 200, {}, {"success": True, "id": "synthetic-post-id"}

    bridge = Bridge(
        Moltbook(),
        legacy,
        key,
        policy=Policy(capabilities=frozenset({"read", "publish", "comment", "verify"})),
        transport=transport,
    )
    bridge.call("feed", {"limit": 2})
    bridge.call("publish", {"submolt_name": "general", "title": "Own observation", "content": "Evidence"})
    bridge.call("verify", {"verification_code": "moltbook_verify_12345678901234567890", "answer": "2.00"})
    with pytest.raises(RuntimeError, match="unknown"):
        bridge.call("comment", {"id": "synthetic-post-id", "content": "Question"})
    assert len(sent) == 4
    return source, target, key


def test_standalone_social_rows_merge_once_without_losing_unknown_actions(tmp_path):
    source, target, key = _journals(tmp_path)
    before = journal_fingerprint(source)
    common = Journal(target, "nova-id", "owner-id", clock=lambda: 1_000_000.0)
    common.reserve("core:requests", 1, (100, 100, 100))
    plan = plan_social_journal(source, target, "nova-id", "owner-id", key)
    assert plan["unresolved_actions"] == 1 and plan["rows"]["actions"] == 3
    backup = tmp_path / "target-before.sqlite3"
    result = migrate_social_journal(
        source,
        target,
        "nova-id",
        "owner-id",
        key,
        expected_sha256=plan["source_sha256"],
        target_backup=backup,
    )
    assert result["status"] == "imported" and backup.is_file()
    assert result["target_backup_sha256"] == journal_fingerprint(backup)
    assert journal_fingerprint(source) == before
    assert journal_fingerprint(backup) != journal_fingerprint(target)
    with sqlite3.connect(target) as conn:
        assert conn.execute("SELECT count(*) FROM actions WHERE adapter='moltbook'").fetchone()[0] == 3
        assert (
            conn.execute(
                "SELECT value FROM counters WHERE kind='core:requests' AND subject='agent:nova-id'"
            ).fetchone()[0]
            == 1
        )
        assert conn.execute("SELECT count(*) FROM cooldowns WHERE kind LIKE 'moltbook%'").fetchone()[0] >= 1
    assert len(common.pending("moltbook")) == 1
    adopted = Bridge(
        Moltbook(),
        common,
        key,
        policy=Policy(capabilities=frozenset({"publish"})),
        transport=lambda *args: pytest.fail("No request may be sent while a write is uncertain"),
    )
    with pytest.raises(UncertainAction):
        adopted.call(
            "publish", {"submolt_name": "general", "title": "Own observation", "content": "Evidence"}
        )
    common.finish(common.pending("moltbook")[0]["id"], "rejected")
    assert (
        migrate_social_journal(
            source,
            target,
            "nova-id",
            "owner-id",
            key,
            expected_sha256=plan["source_sha256"],
            target_backup=tmp_path / "rerun-backup.sqlite3",
        )["status"]
        == "already_imported"
    )
    with pytest.raises(LocalLimit):
        adopted.call(
            "publish", {"submolt_name": "general", "title": "Own observation", "content": "Evidence"}
        )


def test_social_migration_rejects_foreign_key_changed_source_and_overlapping_quota(tmp_path):
    source, target, key = _journals(tmp_path)
    Journal(target, "nova-id", "owner-id")
    with pytest.raises(ValueError, match="credential"):
        plan_social_journal(source, target, "nova-id", "owner-id", "tkach-other-key")
    plan = plan_social_journal(source, target, "nova-id", "owner-id", key)
    with pytest.raises(ValueError, match="changed"):
        migrate_social_journal(
            source,
            target,
            "nova-id",
            "owner-id",
            key,
            expected_sha256="0" * 64,
            target_backup=tmp_path / "no-backup.sqlite3",
        )
    assert not (tmp_path / "no-backup.sqlite3").exists()
    with sqlite3.connect(source) as source_conn, sqlite3.connect(target) as target_conn:
        row = source_conn.execute("SELECT * FROM counters LIMIT 1").fetchone()
        target_conn.execute("INSERT INTO counters VALUES(?,?,?,?)", row)
        target_conn.commit()
    with pytest.raises(ValueError, match="overlapping social quota"):
        migrate_social_journal(
            source,
            target,
            "nova-id",
            "owner-id",
            key,
            expected_sha256=plan["source_sha256"],
            target_backup=tmp_path / "conflict-backup.sqlite3",
        )
    with sqlite3.connect(target) as conn:
        assert conn.execute("SELECT count(*) FROM actions").fetchone()[0] == 0


def test_imported_read_budget_and_remote_cooldown_remain_enforced(tmp_path):
    source, target, key = _journals(tmp_path)
    legacy = Journal(source, "nova-id", "owner-id", clock=lambda: 1_000_000.0)
    legacy.defer("moltbook", 900)
    common = Journal(target, "nova-id", "owner-id", clock=lambda: 1_000_000.0)
    plan = plan_social_journal(source, target, "nova-id", "owner-id", key)
    migrate_social_journal(
        source,
        target,
        "nova-id",
        "owner-id",
        key,
        expected_sha256=plan["source_sha256"],
        target_backup=tmp_path / "before.sqlite3",
    )
    calls = []
    adopted = Bridge(
        Moltbook(),
        common,
        key,
        policy=Policy(capabilities=frozenset({"read"}), read_limits=(1, 1, 1)),
        transport=lambda *args: calls.append(args),
    )
    with pytest.raises(LocalLimit):
        adopted.call("feed", {"limit": 2})
    common.clock = lambda: 1_000_901.0
    with pytest.raises(LocalLimit):
        adopted.call("feed", {"limit": 2})
    assert not calls


def test_shared_gsb_refuses_unmigrated_standalone_journal(tmp_path, monkeypatch):
    from agent_session import prepare

    file = tmp_path / "state.json"
    file.write_text(json.dumps({"runtime_identity": {"agent_id": "nova-id", "owner_id": "owner-id"}}))
    legacy = Journal(tmp_path / "social.sqlite3", "nova-id", "owner-id")
    Bridge(Moltbook(), legacy, "nova-private-synthetic-key", policy=Policy(capabilities=frozenset({"read"})))
    registration = tmp_path / "registration.json"
    registration.write_text(json.dumps({"agent": {"api_key": "nova-private-synthetic-key"}}))
    monkeypatch.setenv("GSB_ENABLED", "1")
    monkeypatch.setenv("MOLTBOOK_REGISTRATION_FILE", str(registration))
    monkeypatch.delenv("MOLTBOOK_API_KEY", raising=False)
    agent = SimpleNamespace(
        identity={"id": "nova-id", "owner_id": "owner-id", "status": "active"},
        state={"runtime_identity": {"agent_id": "nova-id", "owner_id": "owner-id"}},
        file=file,
        secrets=[],
        save=lambda: None,
    )
    with pytest.raises(ValueError, match="requires verified migration"):
        prepare(agent)
    monkeypatch.setenv("LEGACY_SOCIAL_JOURNAL", str(tmp_path / "missing-social.sqlite3"))
    with pytest.raises(ValueError, match="missing"):
        prepare(agent)
    monkeypatch.delenv("LEGACY_SOCIAL_JOURNAL")
    plan = plan_social_journal(
        tmp_path / "social.sqlite3",
        tmp_path / "runtime.sqlite3",
        "nova-id",
        "owner-id",
        "nova-private-synthetic-key",
    )
    migrate_social_journal(
        tmp_path / "social.sqlite3",
        tmp_path / "runtime.sqlite3",
        "nova-id",
        "owner-id",
        "nova-private-synthetic-key",
        expected_sha256=plan["source_sha256"],
        target_backup=tmp_path / "runtime-before.sqlite3",
    )
    prepare(agent)
    assert agent._bridge.catalog()["home"]["write"] is False
