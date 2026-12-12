"""Private portable action journal and conservative local budgets, separate from memory.

One configured ledger can account for agent/owner/global use by multiple local clients.
It is not a distributed quota service or a replacement for Core authorization.
"""

import hashlib
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


class LocalLimit(RuntimeError):
    pass


class UncertainAction(RuntimeError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


class Journal:
    def __init__(self, path, agent_id, owner_id, *, clock=time.time):
        if not all(isinstance(v, str) and 1 <= len(v) <= 128 for v in (agent_id, owner_id)):
            raise ValueError("Explicit agent and owner identities required")
        self.path, self.agent, self.owner, self.clock = Path(path), agent_id, owner_id, clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as conn:
            tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if not tables:
                conn.execute("CREATE TABLE runtime_meta(value TEXT NOT NULL)")
                conn.execute("INSERT INTO runtime_meta VALUES('genesis-runtime-1')")
                conn.execute("CREATE TABLE bindings(agent TEXT PRIMARY KEY,owner TEXT NOT NULL)")
                conn.execute(
                    "CREATE TABLE external_bindings(adapter TEXT,account TEXT,agent TEXT,PRIMARY KEY(adapter,account))"
                )
                conn.execute(
                    "CREATE TABLE counters(subject TEXT,kind TEXT,day INTEGER,value INTEGER NOT NULL,PRIMARY KEY(subject,kind,day))"
                )
                conn.execute(
                    "CREATE TABLE actions(id TEXT PRIMARY KEY,agent TEXT,adapter TEXT,digest TEXT,status TEXT,created REAL,receipt TEXT)"
                )
                conn.execute("CREATE INDEX action_lookup ON actions(agent,adapter,digest)")
                conn.execute(
                    "CREATE TABLE cooldowns(subject TEXT,kind TEXT,until REAL,PRIMARY KEY(subject,kind))"
                )
            elif ("runtime_meta",) not in tables or conn.execute(
                "SELECT value FROM runtime_meta"
            ).fetchall() != [("genesis-runtime-1",)]:
                raise ValueError("Unsupported runtime journal; never reuse an existing memory file")
            old = conn.execute("SELECT owner FROM bindings WHERE agent=?", (agent_id,)).fetchone()
            if old and old[0] != owner_id:
                raise ValueError("Journal owner binding changed")
            conn.execute("INSERT OR IGNORE INTO bindings VALUES(?,?)", (agent_id, owner_id))
        try:
            self.path.chmod(0o600)
        except OSError:
            pass  # Host ACLs remain an operator responsibility.

    @contextmanager
    def transaction(self):
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=10)
        try:
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @property
    def subjects(self):
        return ("agent:" + self.agent, "owner:" + self.owner, "global")

    def bind_adapter(self, adapter, credential):
        account = hashlib.sha256(credential.encode()).hexdigest()
        with self.transaction() as conn:
            old = conn.execute(
                "SELECT agent FROM external_bindings WHERE adapter=? AND account=?", (adapter, account)
            ).fetchone()
            if old and old[0] != self.agent:
                raise ValueError("External credential already bound to another agent in this journal")
            conn.execute(
                "INSERT OR IGNORE INTO external_bindings VALUES(?,?,?)", (adapter, account, self.agent)
            )

    def _reserve(self, conn, kind, amount, limits):
        if type(amount) is not int or amount < 0 or len(limits) != 3:
            raise ValueError("Invalid reservation")
        day = int(self.clock() // 86400)
        for subject, limit in zip(self.subjects, limits, strict=True):
            if type(limit) is not int or limit < 0:
                raise ValueError("Invalid agent/owner/global limit")
            row = conn.execute(
                "SELECT value FROM counters WHERE subject=? AND kind=? AND day=?", (subject, kind, day)
            ).fetchone()
            if (row[0] if row else 0) + amount > limit:
                raise LocalLimit("Local agent/owner/global budget exhausted")
        for subject in self.subjects:
            conn.execute(
                "INSERT INTO counters VALUES(?,?,?,?) ON CONFLICT(subject,kind,day) DO UPDATE SET value=value+excluded.value",
                (subject, kind, day, amount),
            )
        conn.execute("DELETE FROM counters WHERE day<?", (day - 2,))

    def reserve(self, kind, amount, limits):
        with self.transaction() as conn:
            self._reserve(conn, kind, amount, limits)

    def reserve_many(self, reservations):
        """All-or-nothing request/token reservations; no partial quota burn."""
        if not 1 <= len(reservations) <= 8:
            raise ValueError("Bounded reservation batch required")
        with self.transaction() as conn:
            for kind, amount, limits in reservations:
                self._reserve(conn, kind, amount, limits)

    def pending(self, adapter):
        with self.transaction() as conn:
            return [
                dict(zip(("id", "digest", "status"), row, strict=True))
                for row in conn.execute(
                    "SELECT id,digest,status FROM actions WHERE agent=? AND adapter=? AND status='unknown' ORDER BY created LIMIT 16",
                    (self.agent, adapter),
                )
            ]

    def begin(
        self, adapter, value, *, limits=(100, 1000, 10000), cooldown=0, category="write", deduplicate=True
    ):
        digest = hashlib.sha256(canonical(value).encode()).hexdigest()
        now = self.clock()
        with self.transaction() as conn:
            if conn.execute(
                "SELECT 1 FROM actions WHERE agent=? AND adapter=? AND status='unknown'",
                (self.agent, adapter),
            ).fetchone():
                raise UncertainAction(
                    "Unresolved action requires explicit reconciliation; no automatic replay"
                )
            if (
                deduplicate
                and conn.execute(
                    "SELECT 1 FROM actions WHERE agent=? AND adapter=? AND digest=? AND (status='unknown' OR (status='confirmed' AND created>?))",
                    (self.agent, adapter, digest, now - 86400),
                ).fetchone()
            ):
                raise LocalLimit("Duplicate action suppressed")
            if conn.execute("SELECT count(*) FROM actions").fetchone()[0] >= 20000:
                raise LocalLimit("Journal receipt capacity reached; archive under operator control")
            for kind in (adapter, adapter + ":" + category):
                row = conn.execute(
                    "SELECT until FROM cooldowns WHERE subject=? AND kind=?", (self.agent, kind)
                ).fetchone()
                if row and row[0] > now:
                    raise LocalLimit("Remote/local cooldown active")
            self._reserve(conn, adapter + ":" + category, 1, limits)
            key = uuid.uuid4().hex
            conn.execute(
                "INSERT INTO actions VALUES(?,?,?,?,?,?,NULL)",
                (key, self.agent, adapter, digest, "unknown", now),
            )
            conn.execute(
                "INSERT INTO cooldowns VALUES(?,?,?) ON CONFLICT(subject,kind) DO UPDATE SET until=MAX(until,excluded.until)",
                (self.agent, adapter + ":" + category, now + cooldown),
            )
            return key

    def finish(self, key, status, receipt=None):
        if status not in ("confirmed", "rejected"):
            raise ValueError("Reconciliation requires a confirmed or rejected outcome")
        raw = canonical(receipt or {})
        if len(raw.encode()) > 1024:
            raise ValueError("Receipt is bounded metadata, never a message archive")
        with self.transaction() as conn:
            if not conn.execute(
                "UPDATE actions SET status=?,receipt=? WHERE id=? AND agent=? AND status='unknown'",
                (status, raw, key, self.agent),
            ).rowcount:
                raise ValueError("Unknown action or already reconciled")

    def defer(self, adapter, seconds):
        if type(seconds) not in (int, float) or not 0 <= seconds <= 604800:
            raise ValueError("Invalid cooldown")
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO cooldowns VALUES(?,?,?) ON CONFLICT(subject,kind) DO UPDATE SET until=MAX(until,excluded.until)",
                (self.agent, adapter, self.clock() + seconds),
            )

    def available(self, adapter):
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT until FROM cooldowns WHERE subject=? AND kind=?", (self.agent, adapter)
            ).fetchone()
            return not row or row[0] <= self.clock()
