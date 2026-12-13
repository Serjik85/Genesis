"""Indexed local agent store, not a replacement for Genesis PostgreSQL.

Each file belongs to one identity. Atomic SQLite transactions cover records,
indexes, versions, working state and ingestion checkpoints. No models are called.
"""

import hashlib
import json
import os
import secrets
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Protocol

from .model import CapacityError, Conflict, OwnershipError, document, encoded, safe_data, terms

SCHEMA = (
    "CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)",
    "CREATE TABLE usage(id INTEGER PRIMARY KEY CHECK(id=1),bytes INTEGER NOT NULL CHECK(bytes>=0),records INTEGER NOT NULL)",
    "INSERT INTO usage VALUES(1,0,0)",
    """CREATE TABLE memories(id TEXT PRIMARY KEY,kind TEXT NOT NULL,summary TEXT NOT NULL,
      doc TEXT NOT NULL,created REAL NOT NULL,occurred TEXT,world TEXT,x INTEGER,y INTEGER,
      importance REAL NOT NULL,verification TEXT NOT NULL,intention TEXT,version INTEGER NOT NULL,
      fingerprint TEXT NOT NULL UNIQUE,sample_key INTEGER NOT NULL UNIQUE,archived INTEGER NOT NULL DEFAULT 0,
      recall_count INTEGER NOT NULL DEFAULT 0,last_recalled REAL,consolidation TEXT NOT NULL DEFAULT 'raw',
      occurrence_count INTEGER NOT NULL DEFAULT 1,last_seen REAL NOT NULL)""",
    "CREATE TABLE revisions(memory_id TEXT NOT NULL REFERENCES memories(id),version INTEGER NOT NULL,doc TEXT NOT NULL,PRIMARY KEY(memory_id,version))",
    "CREATE TABLE memory_terms(term TEXT NOT NULL,memory_id TEXT NOT NULL REFERENCES memories(id),PRIMARY KEY(term,memory_id)) WITHOUT ROWID",
    "CREATE TABLE social(agent TEXT NOT NULL,memory_id TEXT NOT NULL REFERENCES memories(id),PRIMARY KEY(agent,memory_id)) WITHOUT ROWID",
    "CREATE TABLE states(key TEXT PRIMARY KEY,value TEXT NOT NULL,version INTEGER NOT NULL)",
    "CREATE TABLE imports(hash TEXT PRIMARY KEY,path TEXT NOT NULL,records INTEGER NOT NULL)",
    "CREATE TABLE counters(kind TEXT PRIMARY KEY,n INTEGER NOT NULL)",
    "CREATE TABLE token_usage(id INTEGER PRIMARY KEY,created REAL NOT NULL,doc TEXT NOT NULL)",
    "CREATE INDEX memory_recent ON memories(archived,created DESC,id)",
    "CREATE INDEX memory_space ON memories(world,x,y,created DESC)",
    "CREATE INDEX memory_list ON memories(kind,archived,id)",
    "CREATE INDEX memory_intentions ON memories(intention,id)",
    "CREATE INDEX memory_consolidation ON memories(kind,consolidation,id)",
)

MAX_STATE_BYTES = 16384


class MemoryStorage(Protocol):
    agent_id: str

    def put(self, kind, summary, **fields): ...
    def get(self, memory_id): ...
    def search(self, query="", *, limit=10, after="", kind=None, include_archived=False): ...
    def state(self, key): ...
    def set_state(self, key, value, *, expected_version=None): ...


class LocalMemoryStore:
    def __init__(
        self, path, agent_id, *, quota_bytes=134217728, max_records=1000000, known_secrets=(), clock=time.time
    ):
        if not isinstance(agent_id, str) or not 1 <= len(agent_id) <= 128:
            raise ValueError("A stable agent identity is required")
        if type(quota_bytes) is not int or not 65536 <= quota_bytes <= 1073741824:
            raise ValueError("Local memory quota must be 64 KiB–1 GiB")
        if type(max_records) is not int or not 1 <= max_records <= 1000000:
            raise ValueError("Invalid memory record limit")
        self.path, self.agent_id = Path(path).resolve(), agent_id
        self.quota_bytes, self.max_records = quota_bytes, max_records
        self.secrets, self.clock = tuple(known_secrets), clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                if conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchone():
                    raise ValueError("Refusing to initialize an unrelated SQLite file")
                for sql in SCHEMA:
                    conn.execute(sql)
                conn.execute("INSERT INTO meta VALUES('agent_id',?)", (agent_id,))
                conn.execute("PRAGMA user_version=1")
            elif version != 1:
                raise ValueError("Unsupported GCME store schema; no automatic downgrade")
            self._owner(conn)
        with self._connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
        try:
            self.path.chmod(0o600)
        except OSError:
            pass  # Windows ACLs are the host owner's responsibility, not an isolation proof.

    @contextmanager
    def _connection(self):
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA synchronous=FULL")
        try:
            yield conn
        finally:
            conn.close()

    def _owner(self, conn):
        row = conn.execute("SELECT value FROM meta WHERE key='agent_id'").fetchone()
        if not row or row[0] != self.agent_id:
            raise OwnershipError("Memory file belongs to another agent")

    @contextmanager
    def transaction(self):
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise

    def _charge(self, conn, amount, records=0):
        row = conn.execute("SELECT bytes,records FROM usage WHERE id=1").fetchone()
        if row[0] + amount > self.quota_bytes or row[1] + records > self.max_records:
            raise CapacityError("Local memory quota reached; export/retention policy needs attention")
        conn.execute("UPDATE usage SET bytes=bytes+?,records=records+? WHERE id=1", (amount, records))

    @staticmethod
    def _row(row):
        if not row:
            return None
        return {
            **json.loads(row["doc"]),
            "id": row["id"],
            "created_at": row["created"],
            "version": row["version"],
            "archived": bool(row["archived"]),
            "recall_count": row["recall_count"],
            "last_recalled_at": row["last_recalled"],
            "consolidation_status": row["consolidation"],
            "occurrence_count": row["occurrence_count"],
            "last_observed_at": row["last_seen"],
        }

    def _index(self, conn, key, doc):
        conn.execute("DELETE FROM memory_terms WHERE memory_id=?", (key,))
        conn.execute("DELETE FROM social WHERE memory_id=?", (key,))
        conn.executemany(
            "INSERT INTO memory_terms VALUES(?,?)",
            [(t, key) for t in terms(doc["summary"] + " " + " ".join(doc["tags"]))],
        )
        conn.executemany("INSERT INTO social VALUES(?,?)", [(a, key) for a in doc["related_agents"]])

    def _put(
        self,
        conn,
        kind,
        summary,
        *,
        memory_id=None,
        allow_unresolved_refs=False,
        archived=False,
        created_at=None,
        revision=1,
        **fields,
    ):
        if type(archived) is not bool or type(revision) is not int or not 1 <= revision <= 2147483647:
            raise ValueError("Invalid imported memory metadata")
        if created_at is not None and (
            type(created_at) not in (int, float) or not 0 <= created_at <= 253402300799
        ):
            raise ValueError("Invalid original memory creation time")
        doc = document(self.agent_id, kind, summary, secrets=self.secrets, **fields)
        fingerprint = hashlib.sha256(encoded(doc)).hexdigest()
        old = conn.execute("SELECT * FROM memories WHERE fingerprint=?", (fingerprint,)).fetchone()
        if old:
            if not doc["source_refs"]:
                conn.execute(
                    "UPDATE memories SET occurrence_count=occurrence_count+1,last_seen=? WHERE id=?",
                    (self.clock(), old["id"]),
                )
            return old["id"]
        for reference in doc["supersedes"]:
            if (
                not allow_unresolved_refs
                and not conn.execute("SELECT 1 FROM memories WHERE id=?", (reference,)).fetchone()
            ):
                raise ValueError("Superseded memory must belong to this store")
        raw = encoded(doc).decode()
        self._charge(conn, len(raw.encode()) * 2 + 2048 + 96 * len(terms(summary)), 1)
        key, now = memory_id or uuid.uuid4().hex, self.clock() if created_at is None else created_at
        if not isinstance(key, str) or len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError("Memory ID must be 32 hexadecimal characters")
        if conn.execute("SELECT 1 FROM memories WHERE id=?", (key,)).fetchone():
            raise Conflict("Import ID already exists with different content; no overwrite")
        sample = secrets.randbelow(2**63 - 1)
        while conn.execute("SELECT 1 FROM memories WHERE sample_key=?", (sample,)).fetchone():
            sample = secrets.randbelow(2**63 - 1)
        conn.execute(
            """INSERT INTO memories(id,kind,summary,doc,created,occurred,world,x,y,importance,
            verification,intention,version,fingerprint,sample_key,last_seen,archived) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                key,
                kind,
                doc["summary"],
                raw,
                now,
                doc["occurred_at"],
                doc["world_id"],
                doc["x"],
                doc["y"],
                doc["importance"],
                doc["verification_status"],
                doc["intention"],
                revision,
                fingerprint,
                sample,
                now,
                archived,
            ),
        )
        conn.execute("INSERT INTO revisions VALUES(?,?,?)", (key, revision, raw))
        conn.execute("INSERT INTO counters VALUES(?,1) ON CONFLICT(kind) DO UPDATE SET n=n+1", (kind,))
        self._index(conn, key, doc)
        return key

    def put(self, kind, summary, **fields):
        with self.transaction() as conn:
            self._owner(conn)
            return self._put(conn, kind, summary, **fields)

    def put_batch(self, records, *, cursor=None):
        if not isinstance(records, list) or len(records) > 100:
            raise ValueError("Ingestion batches contain at most 100 records")
        with self.transaction() as conn:
            self._owner(conn)
            ids = [self._put(conn, **record) for record in records]
            if cursor is not None:
                if type(cursor) is not int or cursor < 0:
                    raise ValueError("Invalid event cursor")
                self._set_state(conn, "event_cursor", cursor)
            return ids

    def get(self, memory_id):
        with self._connection() as conn:
            self._owner(conn)
            return self._row(conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone())

    def revise(self, memory_id, expected_version, **changes):
        allowed = {
            "summary",
            "details",
            "tags",
            "importance",
            "confidence",
            "verification_status",
            "intention",
            "supersedes",
        }
        if not changes or set(changes) - allowed:
            raise ValueError("Only memory content/preferences can be revised")
        with self.transaction() as conn:
            self._owner(conn)
            row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
            if not row:
                raise KeyError("Memory not found")
            if row["version"] != expected_version:
                raise Conflict("Stale memory revision")
            old = json.loads(row["doc"])
            candidate = {**old, **changes}
            # Corrections are explicit agent claims, not automatic replacements of verified evidence.
            if "summary" in changes or "details" in changes:
                candidate["verification_status"] = changes.get("verification_status", "agent_reported")
            fields = {
                k: v
                for k, v in candidate.items()
                if k not in ("kind", "summary", "agent_id", "schema_version", "visibility")
            }
            doc = document(
                self.agent_id,
                row["kind"],
                candidate["summary"],
                secrets=self.secrets,
                trusted=candidate["verification_status"] in ("verified", "observed")
                and not ({"summary", "details", "verification_status"} & changes.keys()),
                **fields,
            )
            raw = encoded(doc).decode()
            self._charge(conn, len(raw.encode()) * 2 + 2048)
            fingerprint = hashlib.sha256(encoded(doc)).hexdigest()
            other = conn.execute(
                "SELECT id FROM memories WHERE fingerprint=? AND id<>?", (fingerprint, memory_id)
            ).fetchone()
            if other:
                raise Conflict("An identical memory already exists")
            conn.execute(
                """UPDATE memories SET doc=?,summary=?,importance=?,verification=?,intention=?,version=version+1,
                fingerprint=? WHERE id=?""",
                (
                    raw,
                    doc["summary"],
                    doc["importance"],
                    doc["verification_status"],
                    doc["intention"],
                    fingerprint,
                    memory_id,
                ),
            )
            conn.execute("INSERT INTO revisions VALUES(?,?,?)", (memory_id, expected_version + 1, raw))
            self._index(conn, memory_id, doc)
            return expected_version + 1

    def history(self, memory_id, *, after=0, limit=20):
        limit = self._limit(limit)
        with self._connection() as conn:
            self._owner(conn)
            return [
                {"version": r[0], "memory": json.loads(r[1])}
                for r in conn.execute(
                    "SELECT version,doc FROM revisions WHERE memory_id=? AND version>? ORDER BY version LIMIT ?",
                    (memory_id, after, limit),
                )
            ]

    @staticmethod
    def _limit(value):
        if type(value) is not int or not 1 <= value <= 100:
            raise ValueError("Page size must be 1–100")
        return value

    def search(self, query="", *, limit=10, after="", kind=None, include_archived=False):
        limit = self._limit(limit)
        if not isinstance(query, str) or len(query) > 500 or not isinstance(after, str):
            raise ValueError("Invalid bounded memory query")
        with self._connection() as conn:
            self._owner(conn)
            words = terms(query)[:16]
            ids = set()
            if words:
                frontiers = []
                for word in words:
                    matches = [
                        r[0]
                        for r in conn.execute(
                            "SELECT memory_id FROM memory_terms WHERE term=? AND memory_id>? ORDER BY memory_id LIMIT ?",
                            (word, after, 100),
                        )
                    ]
                    ids.update(matches)
                    if len(matches) == 100:
                        frontiers.append(matches[-1])
                frontier = min(frontiers) if frontiers else None
                keys = [key for key in sorted(ids) if frontier is None or key <= frontier]
                rows = []
                for start in range(0, len(keys), 200):
                    chunk = keys[start : start + 200]
                    found = conn.execute(
                        "SELECT * FROM memories WHERE id IN ("
                        + ",".join("?" for _ in chunk)
                        + ") ORDER BY id",
                        chunk,
                    ).fetchall()
                    rows.extend(
                        self._row(row)
                        for row in found
                        if (include_archived or not row["archived"]) and (kind is None or row["kind"] == kind)
                    )
                    if len(rows) >= limit:
                        break
                rows = rows[:limit]
                next_cursor = rows[-1]["id"] if len(rows) == limit else frontier
            else:
                clauses, args = ["id> ?"], [after]
                if not include_archived:
                    clauses.append("archived=0")
                if kind is not None:
                    clauses.append("kind=?")
                    args.append(kind)
                rows = [
                    self._row(r)
                    for r in conn.execute(
                        "SELECT * FROM memories WHERE " + " AND ".join(clauses) + " ORDER BY id LIMIT ?",
                        (*args, limit),
                    )
                ]
                next_cursor = rows[-1]["id"] if len(rows) == limit else None
            return {"items": rows, "next_cursor": next_cursor}

    def recent(self, limit=8):
        with self._connection() as conn:
            self._owner(conn)
            return [
                self._row(r)
                for r in conn.execute(
                    "SELECT * FROM memories WHERE archived=0 ORDER BY created DESC,id LIMIT ?",
                    (self._limit(limit),),
                )
            ]

    def candidates(self, mode, *, pivot=0, world_id=None, x=None, y=None, related_agent=None, limit=64):
        limit = self._limit(limit)
        with self._connection() as conn:
            self._owner(conn)
            if mode == "random":
                rows = conn.execute(
                    "SELECT * FROM memories WHERE sample_key>=? ORDER BY sample_key LIMIT ?", (pivot, limit)
                ).fetchall()
                if len(rows) < limit:
                    rows += conn.execute(
                        "SELECT * FROM memories WHERE sample_key<? ORDER BY sample_key LIMIT ?",
                        (pivot, limit - len(rows)),
                    ).fetchall()
            elif mode == "spatial":
                rows = []
                for dx in range(-2, 3):
                    for dy in range(-2, 3):
                        rows.extend(
                            conn.execute(
                                "SELECT * FROM memories WHERE world=? AND x=? AND y=? ORDER BY created DESC LIMIT 4",
                                (world_id, x + dx, y + dy),
                            ).fetchall()
                        )
                rows = rows[:limit]
            elif mode == "social":
                rows = conn.execute(
                    "SELECT m.* FROM social s JOIN memories m ON m.id=s.memory_id WHERE s.agent=? ORDER BY s.memory_id LIMIT ?",
                    (related_agent, limit),
                ).fetchall()
            elif mode == "unfinished":
                rows = conn.execute(
                    "SELECT * FROM memories WHERE intention IN ('open','postponed','abandoned') ORDER BY intention,id LIMIT ?",
                    (limit,),
                ).fetchall()
            else:
                raise ValueError("Unknown recall mode")
            return [self._row(r) for r in rows if not r["archived"]]

    def recalled(self, memory_ids):
        if len(memory_ids) > 16:
            raise ValueError("Recall batch is bounded")
        with self.transaction() as conn:
            self._owner(conn)
            for key in set(memory_ids):
                conn.execute(
                    "UPDATE memories SET recall_count=recall_count+1,last_recalled=? WHERE id=? AND archived=0",
                    (self.clock(), key),
                )

    def archive(self, memory_id, archived=True):
        if type(archived) is not bool:
            raise ValueError("Archive flag must be boolean")
        with self.transaction() as conn:
            self._owner(conn)
            if not conn.execute("UPDATE memories SET archived=? WHERE id=?", (archived, memory_id)).rowcount:
                raise KeyError("Memory not found")

    def state(self, key):
        with self._connection() as conn:
            self._owner(conn)
            row = conn.execute("SELECT value,version FROM states WHERE key=?", (key,)).fetchone()
            return {"value": json.loads(row[0]), "version": row[1]} if row else {"value": None, "version": 0}

    def _set_state(self, conn, key, value, expected_version=None):
        if not isinstance(key, str) or len(key) > 80:
            raise ValueError("Invalid state key")
        safe_data(value, self.secrets)
        raw = encoded(value).decode()
        if len(raw.encode()) > MAX_STATE_BYTES:
            raise CapacityError("Working state exceeds 16 KiB")
        old = conn.execute("SELECT value,version FROM states WHERE key=?", (key,)).fetchone()
        version = old[1] if old else 0
        if expected_version is not None and expected_version != version:
            raise Conflict("Stale working state version")
        self._charge(
            conn, max(0, len(raw.encode()) - (len(old[0].encode()) if old else 0)) + (512 if not old else 0)
        )
        conn.execute(
            "INSERT INTO states VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,version=excluded.version",
            (key, raw, version + 1),
        )
        return version + 1

    def set_state(self, key, value, *, expected_version=None):
        with self.transaction() as conn:
            self._owner(conn)
            return self._set_state(conn, key, value, expected_version)

    def record_usage(self, value):
        safe_data(value, self.secrets)
        raw = encoded(value).decode()
        if len(raw.encode()) > 4096:
            raise CapacityError("Usage record too large")
        with self.transaction() as conn:
            self._owner(conn)
            self._charge(conn, len(raw.encode()) + 256)
            conn.execute("INSERT INTO token_usage(created,doc) VALUES(?,?)", (self.clock(), raw))

    def diagnostics(self):
        with self._connection() as conn:
            self._owner(conn)
            usage = conn.execute("SELECT bytes,records FROM usage WHERE id=1").fetchone()
            return {
                "agent_id": self.agent_id,
                "schema_version": 1,
                "logical_bytes": usage[0],
                "records": usage[1],
                "quota_bytes": self.quota_bytes,
                "categories": dict(conn.execute("SELECT kind,n FROM counters")),
                "recent_token_usage": [
                    json.loads(r[0])
                    for r in conn.execute("SELECT doc FROM token_usage ORDER BY id DESC LIMIT 10")
                ],
            }

    def backup(self, destination):
        target = Path(destination).resolve()
        if target == self.path or target.exists():
            raise FileExistsError("Backup destination must be a new file")
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".partial-" + uuid.uuid4().hex)
        try:
            with self._connection() as source:
                self._owner(source)
                dest = sqlite3.connect(temporary)
                try:
                    source.backup(dest)
                finally:
                    dest.close()
            os.link(temporary, target)  # Atomic, exclusive publication: never replace an existing backup.
        finally:
            if temporary.exists():
                temporary.unlink()
        target.chmod(0o600)
        return target
