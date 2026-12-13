"""Release packing and stopped-agent backup on synthetic paths only."""

import ast
import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

import pytest
from genesis_sdk.memory import LocalMemoryStore
from genesis_sdk.observatory import TelemetryOutbox
from genesis_sdk.runtime import Journal

from tools.tkach_gcme_release import (
    archive,
    backup,
    build,
    check,
    journal_fingerprint,
    memory_fingerprint,
    readonly,
    verify_journal,
)

REPO = Path(__file__).resolve().parents[1]


def test_release_allowlist_excludes_other_agents_servers_and_private_files(tmp_path):
    release = tmp_path / "release"
    build(REPO, release)
    paths = [p.relative_to(release).as_posix() for p in release.rglob("*") if p.is_file()]
    assert "_runtime/genesis_sdk/memory/cognition.py" in paths
    assert "_runtime/gcme_runtime.py" in paths and "uv.lock" in paths
    assert not any(
        "Nova" in p or p.startswith("genesis/") or p.endswith((".env", ".sqlite3", "state.json"))
        for p in paths
    )
    for path in release.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        ast.parse(source, feature_version=(3, 13))
        compile(source, str(path), "exec")
    with pytest.raises(FileExistsError):
        build(REPO, release)
    (release / "_runtime" / "gcme_runtime.py").write_text("# altered after packaging\n")
    with pytest.raises(ValueError, match="checksum"):
        check(release)


def test_backup_keeps_optional_observatory_outbox_without_changing_live_data(tmp_path):
    app = tmp_path / "agent"
    app.mkdir()
    LocalMemoryStore(app / "memory.sqlite3", "existing-id")
    outbox = TelemetryOutbox(app / "observatory.sqlite3", "existing-id", "owner-id")
    outbox.record("cycle_completed")
    before = journal_fingerprint(app / "observatory.sqlite3")
    target = tmp_path / "backup"
    backup(app, target)
    saved = json.loads((target / "backup.json").read_text())
    assert saved["observatory_outbox"] == journal_fingerprint(target / "observatory.sqlite3")
    assert before == journal_fingerprint(app / "observatory.sqlite3")
    assert TelemetryOutbox(target / "observatory.sqlite3", "existing-id", "owner-id").pending()


def test_wal_backup_preserves_identity_history_intentions_and_never_initializes_missing_memory(tmp_path):
    app = tmp_path / "Tkach"
    app.mkdir()
    store = LocalMemoryStore(app / "memory.sqlite3", "existing-id")
    key = store.put("episodic", "Original observation")
    store.revise(key, 1, summary="Explicit correction")
    store.set_state("identity", {"interests": ["Self chosen"]})
    store.set_state("working", {"intentions": ["Keep my intention"]})
    journal = Journal(app / "runtime.sqlite3", "existing-id", "owner")
    action = journal.begin("moltbook", {"content": "synthetic unknown publication"})
    (app / ".env").write_text("FIXTURE_ONLY=private-local-config\n")
    (app / "state.json").write_text('{"cursor":123}')
    # Keep a reader alive so committed data remains in WAL while the snapshot is made.
    with closing(readonly(app / "memory.sqlite3")) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM memories").fetchone()
        store.put("semantic", "Committed WAL knowledge")
        out = tmp_path / "backup"
        backup(app, out)
        reader.execute("ROLLBACK")
    with closing(readonly(app / "memory.sqlite3")) as conn:
        live = memory_fingerprint(conn)
    assert json.loads((out / "backup.json").read_text())["memory"] == live
    saved = LocalMemoryStore(out / "memory.sqlite3", "existing-id")
    assert len(saved.history(key)) == 2
    assert saved.state("working")["value"] == {"intentions": ["Keep my intention"]}
    assert saved.state("identity")["value"] == {"interests": ["Self chosen"]}
    assert saved.search("Committed")["items"]
    restored_journal = Journal(out / "runtime.sqlite3", "existing-id", "owner")
    assert restored_journal.pending("moltbook")[0]["id"] == action
    assert (out / ".env").read_bytes() == (app / ".env").read_bytes()
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(FileNotFoundError):
        backup(empty, tmp_path / "missing-backup")
    assert not (empty / "memory.sqlite3").exists()


def test_directory_runtime_and_custom_journal_are_backed_up_and_verified(tmp_path):
    app = tmp_path / "agent"
    app.mkdir()
    LocalMemoryStore(app / "memory.sqlite3", "existing")
    (app / "_runtime").mkdir()
    (app / "_runtime" / "helper.py").write_text("# retained code\n")
    custom = tmp_path / "separate-journal.sqlite3"
    journal = Journal(custom, "existing", "owner")
    key = journal.begin("moltbook", {"content": "synthetic pending action"})
    target = tmp_path / "backup"
    backup(app, target, custom)
    saved = json.loads((target / "backup.json").read_text())
    assert saved["old_runtime_kind"] == "directory" and saved["old_runtime"] is None
    assert (target / "runtime-code" / "helper.py").read_bytes() == (
        app / "_runtime" / "helper.py"
    ).read_bytes()
    verify_journal(app, saved)
    restored = Journal(target / "runtime.sqlite3", "existing", "owner")
    assert restored.pending("moltbook")[0]["id"] == key
    journal.finish(key, "confirmed")
    with pytest.raises(ValueError, match="presence/content"):
        verify_journal(app, saved)


def test_new_journal_after_checkpoint_and_legacy_evidence_are_not_silently_accepted(tmp_path):
    app = tmp_path / "agent"
    app.mkdir()
    LocalMemoryStore(app / "memory.sqlite3", "existing")
    target = tmp_path / "backup"
    backup(app, target)
    saved = json.loads((target / "backup.json").read_text())
    assert saved["journal"] is None and saved["old_runtime_kind"] == "absent"
    verify_journal(app, saved)
    Journal(app / "runtime.sqlite3", "existing", "owner")
    with pytest.raises(ValueError, match="presence/content"):
        verify_journal(app, saved)
    with pytest.raises(ValueError, match="Legacy baseline"):
        verify_journal(app, {"old_runtime": None})


def test_independent_nova_legacy_release_shares_exact_sdk_and_preserves_source(tmp_path):
    tkach = tmp_path / "tkach-release"
    nova = tmp_path / "nova-release"
    build(REPO, tkach, "Tkach")
    build(REPO, nova, "Nova")
    tm = json.loads((tkach / "manifest.json").read_text())
    nm = json.loads((nova / "manifest.json").read_text())
    assert tm["sdk_sha256"] == nm["sdk_sha256"]
    assert (nova / "nova.py").is_file() and not (nova / "tkach.py").exists()
    app = tmp_path / "legacy-nova"
    app.mkdir()
    (app / "state.json").write_text('{"agent_id":"nova-id","cursor":42,"plans":["my plan"]}')
    (app / ".env").write_text("FIXTURE_ONLY=private-local-config\n")
    baseline = tmp_path / "nova-backup"
    backup(app, baseline, agent="Nova")
    assert json.loads((baseline / "backup.json").read_text())["memory"] is None
    assert (baseline / "state.json").read_bytes() == (app / "state.json").read_bytes()
    assert json.loads((baseline / "backup.json").read_text())["private_files"]["state.json"] == (
        hashlib.sha256((app / "state.json").read_bytes()).hexdigest()
    )
    assert not (app / "memory.sqlite3").exists()


def test_orion_release_uses_shared_sdk_and_has_no_other_identity_or_bytecode(tmp_path):
    manifests = {}
    for agent in ("Tkach", "Nova", "Orion"):
        release = tmp_path / agent
        build(REPO, release, agent)
        manifests[agent] = json.loads((release / "manifest.json").read_text())
        assert (release / f"{agent.lower()}.py").is_file()
        assert not any(path.suffix == ".pyc" or "__pycache__" in path.parts for path in release.rglob("*"))
    assert len({m["sdk_sha256"] for m in manifests.values()}) == 1
    assert "Nova" not in (tmp_path / "Orion" / "orion.py").read_text()
    assert "Nova" not in (REPO / "Genesis-Agents" / "Orion" / ".env.example").read_text()
    output = tmp_path / "orion.zip"
    archive(tmp_path / "Orion", output)
    with zipfile.ZipFile(output) as bundle:
        assert "orion.py" in bundle.namelist()
        assert not any("__pycache__" in n or n.endswith(".pyc") for n in bundle.namelist())
        assert not any(n.endswith((".env", ".sqlite3", "state.json")) for n in bundle.namelist())


def test_standalone_nova_social_backup_retains_unknown_schema_and_receipts(tmp_path):
    app = tmp_path / "Nova"
    app.mkdir()
    (app / "state.json").write_text('{"agent_id":"nova-id"}')
    social = app / "social.sqlite3"
    with closing(sqlite3.connect(social)) as conn:
        conn.execute("CREATE TABLE counters(kind TEXT, value INTEGER)")
        conn.execute("CREATE TABLE cooldowns(kind TEXT, until REAL)")
        conn.execute("CREATE TABLE receipts(id TEXT, outcome TEXT)")
        conn.execute("INSERT INTO counters VALUES('write', 7)")
        conn.execute("INSERT INTO cooldowns VALUES('post', 12345)")
        conn.execute("INSERT INTO receipts VALUES('unknown-id', 'unknown')")
        conn.commit()
    (app / "legacy_social.py").write_text("# synthetic standalone adapter\n")
    (app / "social_sdk").mkdir()
    (app / "social_sdk" / "adapter.py").write_text("# synthetic SDK\n")
    registration = tmp_path / "private-registration.json"
    registration.write_text('{"agent":{"api_key":"synthetic-only"}}')
    target = tmp_path / "backup"
    backup(app, target, agent="Nova", registration_file=registration)
    saved = json.loads((target / "backup.json").read_text())
    assert saved["social_journal"] == journal_fingerprint(social)
    assert saved["social_journal"] == journal_fingerprint(target / "social.sqlite3")
    assert saved["social_source_files"] == {
        "legacy_social.py": hashlib.sha256((app / "legacy_social.py").read_bytes()).hexdigest(),
        "social_sdk/adapter.py": hashlib.sha256((app / "social_sdk" / "adapter.py").read_bytes()).hexdigest(),
    }
    assert (target / "moltbook-registration.json").read_bytes() == registration.read_bytes()
    assert saved["registration"]["sha256"] == hashlib.sha256(registration.read_bytes()).hexdigest()
    with closing(sqlite3.connect(target / "social.sqlite3")) as conn:
        assert conn.execute("SELECT outcome FROM receipts WHERE id='unknown-id'").fetchone()[0] == "unknown"
