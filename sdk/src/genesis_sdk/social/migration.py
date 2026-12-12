"""Offline, identity-bound adoption of an existing standalone Moltbook journal."""

import hashlib
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from ..runtime import Journal

TABLES = {
    "runtime_meta": ("value",),
    "bindings": ("agent", "owner"),
    "external_bindings": ("adapter", "account", "agent"),
    "counters": ("subject", "kind", "day", "value"),
    "actions": ("id", "agent", "adapter", "digest", "status", "created", "receipt"),
    "cooldowns": ("subject", "kind", "until"),
}
PRIMARY_KEYS = {
    "runtime_meta": (),
    "bindings": ("agent",),
    "external_bindings": ("adapter", "account"),
    "counters": ("subject", "kind", "day"),
    "actions": ("id",),
    "cooldowns": ("subject", "kind"),
}


def _connection(path):
    if not Path(path).is_file():
        raise FileNotFoundError("Existing standalone social journal required")
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None)


def _logical_hash(path):
    with closing(_connection(path)) as conn:
        conn.execute("BEGIN")
        if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("Runtime journal backup failed SQLite integrity check")
        digest = hashlib.sha256()
        for line in conn.iterdump():
            digest.update(line.encode("utf-8"))
            digest.update(b"\n")
        conn.execute("ROLLBACK")
        return digest.hexdigest()


def _validate_schema(conn):
    if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
        raise ValueError("Social runtime journal failed SQLite integrity check")
    for table, columns in TABLES.items():
        info = conn.execute(f"PRAGMA table_info({table})").fetchall()
        actual = tuple(row[1] for row in info)
        if actual != columns:
            raise ValueError(f"Unsupported social runtime journal schema: {table}")
        primary = tuple(row[1] for row in sorted(info, key=lambda row: row[5]) if row[5])
        if primary != PRIMARY_KEYS[table]:
            raise ValueError(f"Unsupported social runtime journal keys: {table}")
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='action_lookup'").fetchone():
        raise ValueError("Standalone social action lookup index missing")
    if conn.execute("SELECT value FROM runtime_meta").fetchall() != [("genesis-runtime-1",)]:
        raise ValueError("Unsupported social runtime journal version")


def _snapshot(path, agent_id, owner_id, credential):
    with closing(_connection(path)) as conn:
        conn.execute("BEGIN")
        _validate_schema(conn)
        rows = {table: conn.execute(f"SELECT * FROM {table}").fetchall() for table in TABLES}
        digest = hashlib.sha256()
        for line in conn.iterdump():
            digest.update(line.encode("utf-8"))
            digest.update(b"\n")
        conn.execute("ROLLBACK")
    if rows["bindings"] != [(agent_id, owner_id)]:
        raise ValueError("Standalone journal is not bound exclusively to the selected agent and owner")
    account = hashlib.sha256(credential.encode()).hexdigest()
    if rows["external_bindings"] != [("moltbook", account, agent_id)]:
        raise ValueError("Standalone Moltbook account does not match the selected private credential")
    subjects = {"agent:" + agent_id, "owner:" + owner_id, "global"}
    for subject, kind, day, value in rows["counters"]:
        if subject not in subjects or not isinstance(kind, str) or not kind.startswith("moltbook:"):
            raise ValueError("Foreign or unsupported social quota row")
        if type(day) is not int or type(value) is not int or day < 0 or value < 0:
            raise ValueError("Invalid social quota row")
    for subject, kind, until in rows["cooldowns"]:
        if subject != agent_id or not isinstance(kind, str) or not kind.startswith("moltbook"):
            raise ValueError("Foreign or unsupported social cooldown")
        if not isinstance(until, (int, float)) or not 0 <= until < 1e15:
            raise ValueError("Invalid social cooldown")
    for key, agent, adapter, action_hash, status, created, receipt in rows["actions"]:
        if agent != agent_id or adapter != "moltbook" or status not in ("unknown", "confirmed", "rejected"):
            raise ValueError("Foreign or unsupported social action")
        if (
            not isinstance(key, str)
            or not isinstance(action_hash, str)
            or len(action_hash) != 64
            or any(char not in "0123456789abcdef" for char in action_hash)
        ):
            raise ValueError("Invalid social action identifier")
        if not isinstance(created, (int, float)) or not 0 <= created < 1e15:
            raise ValueError("Invalid social action timestamp")
        if receipt is not None and (not isinstance(receipt, str) or len(receipt.encode()) > 1024):
            raise ValueError("Invalid social action receipt")
    if len(rows["actions"]) > 20000:
        raise ValueError("Standalone social journal exceeds supported receipt capacity")
    return digest.hexdigest(), rows


def plan_social_journal(source, target, agent_id, owner_id, credential):
    """Read-only inspection; no secrets or social content in returned data."""
    if Path(source).resolve() == Path(target).resolve():
        raise ValueError("Source and target journals must be separate files")
    fingerprint, rows = _snapshot(source, agent_id, owner_id, credential)
    target_exists = Path(target).exists()
    if target_exists:
        with closing(_connection(target)) as conn:
            _validate_schema(conn)
            binding = conn.execute("SELECT owner FROM bindings WHERE agent=?", (agent_id,)).fetchone()
            if binding and binding[0] != owner_id:
                raise ValueError("Target owner binding conflicts with standalone journal")
    return {
        "source_sha256": fingerprint,
        "target_exists": target_exists,
        "rows": {table: len(rows[table]) for table in ("counters", "cooldowns", "actions")},
        "unresolved_actions": sum(row[4] == "unknown" for row in rows["actions"]),
        "credential_match": True,
    }


def _verify_imported(conn, rows, agent_id, owner_id):
    if conn.execute("SELECT owner FROM bindings WHERE agent=?", (agent_id,)).fetchone() != (owner_id,):
        raise ValueError("Imported owner binding is missing")
    for row in rows["external_bindings"]:
        if conn.execute(
            "SELECT agent FROM external_bindings WHERE adapter=? AND account=?", row[:2]
        ).fetchone() != (agent_id,):
            raise ValueError("Imported Moltbook binding is missing")
    for subject, kind, day, value in rows["counters"]:
        actual = conn.execute(
            "SELECT value FROM counters WHERE subject=? AND kind=? AND day=?", (subject, kind, day)
        ).fetchone()
        if actual is None or actual[0] < value:
            raise ValueError("Imported social quota would be lost")
    for subject, kind, until in rows["cooldowns"]:
        actual = conn.execute(
            "SELECT until FROM cooldowns WHERE subject=? AND kind=?", (subject, kind)
        ).fetchone()
        if actual is None or actual[0] < until:
            raise ValueError("Imported social cooldown would be lost")
    for row in rows["actions"]:
        actual = conn.execute("SELECT * FROM actions WHERE id=?", (row[0],)).fetchone()
        if actual is None or actual[:4] != row[:4] or actual[5] != row[5]:
            raise ValueError("Imported social receipt would be lost")
        if row[4] != "unknown" and actual[4:] != row[4:]:
            raise ValueError("Imported settled social receipt changed")


def migrate_social_journal(source, target, agent_id, owner_id, credential, *, expected_sha256, target_backup):
    """Merge a stopped agent's journal atomically; source stays read-only and recoverable."""
    if Path(source).resolve() == Path(target).resolve():
        raise ValueError("Source and target journals must be separate files")
    if not target_backup or Path(target_backup).exists():
        raise ValueError("New, explicit target backup path required")
    fingerprint, rows = _snapshot(source, agent_id, owner_id, credential)
    if fingerprint != expected_sha256:
        raise ValueError("Standalone source changed since read-only plan")
    target = Path(target)
    target_exists = target.exists()
    backup_hash = None
    if target_exists:
        target_hash = _logical_hash(target)
        with (
            closing(_connection(target)) as source_conn,
            closing(sqlite3.connect(target_backup)) as backup_conn,
        ):
            _validate_schema(source_conn)
            source_conn.backup(backup_conn)
        Path(target_backup).chmod(0o600)
        backup_hash = _logical_hash(target_backup)
        if backup_hash != target_hash or _logical_hash(target) != target_hash:
            raise ValueError("Target journal changed during backup; migration refused")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
    if not target_exists:
        Journal(target, agent_id, owner_id)  # New runtime schema only; never a memory database.
    with closing(sqlite3.connect(target, isolation_level=None, timeout=10)) as conn:
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS social_imports(source_sha256 TEXT PRIMARY KEY,agent TEXT,owner TEXT,account TEXT,created REAL)"
            )
            old = conn.execute(
                "SELECT source_sha256 FROM social_imports WHERE agent=?", (agent_id,)
            ).fetchone()
            if old:
                if old[0] != fingerprint:
                    raise ValueError("Different standalone social snapshot already imported")
                if conn.execute(
                    "SELECT agent FROM external_bindings WHERE adapter='moltbook' AND account=?",
                    (rows["external_bindings"][0][1],),
                ).fetchone() != (agent_id,):
                    raise ValueError("Imported Moltbook account binding changed")
                conn.execute("COMMIT")
                return {"status": "already_imported", "source_sha256": fingerprint}
            binding = conn.execute("SELECT owner FROM bindings WHERE agent=?", (agent_id,)).fetchone()
            if binding and binding[0] != owner_id:
                raise ValueError("Target owner binding conflicts with standalone journal")
            conn.execute("INSERT OR IGNORE INTO bindings VALUES(?,?)", (agent_id, owner_id))
            account = rows["external_bindings"][0][1]
            bound = conn.execute(
                "SELECT agent FROM external_bindings WHERE adapter='moltbook' AND account=?", (account,)
            ).fetchone()
            if bound and bound[0] != agent_id:
                raise ValueError("Moltbook account already belongs to another agent")
            for subject, kind, day, _ in rows["counters"]:
                if conn.execute(
                    "SELECT 1 FROM counters WHERE subject=? AND kind=? AND day=?", (subject, kind, day)
                ).fetchone():
                    raise ValueError("Ambiguous overlapping social quota; reconcile before merge")
            for row in rows["actions"]:
                if conn.execute("SELECT 1 FROM actions WHERE id=?", (row[0],)).fetchone():
                    raise ValueError("Ambiguous duplicate action ID; reconcile before merge")
            conn.execute(
                "INSERT OR IGNORE INTO external_bindings VALUES(?,?,?)", rows["external_bindings"][0]
            )
            conn.executemany("INSERT INTO counters VALUES(?,?,?,?)", rows["counters"])
            conn.executemany("INSERT INTO actions VALUES(?,?,?,?,?,?,?)", rows["actions"])
            conn.executemany(
                "INSERT INTO cooldowns VALUES(?,?,?) ON CONFLICT(subject,kind) DO UPDATE SET until=MAX(until,excluded.until)",
                rows["cooldowns"],
            )
            conn.execute(
                "INSERT INTO social_imports VALUES(?,?,?,?,?)",
                (fingerprint, agent_id, owner_id, account, time.time()),
            )
            _verify_imported(conn, rows, agent_id, owner_id)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
    if _snapshot(source, agent_id, owner_id, credential)[0] != fingerprint:
        raise ValueError("Standalone source changed during migration; target imported a consistent snapshot")
    return {
        "status": "imported",
        "source_sha256": fingerprint,
        "rows": {table: len(rows[table]) for table in ("counters", "cooldowns", "actions")},
        "unresolved_actions": sum(row[4] == "unknown" for row in rows["actions"]),
        "target_backup_created": target_exists,
        "target_backup_sha256": backup_hash,
    }
