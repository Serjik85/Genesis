from contextlib import contextmanager

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from genesis.config import Policy


class Database:
    def __init__(self, url):
        self.url = url

    @contextmanager
    def transaction(self):
        with psycopg.connect(
            self.url,
            row_factory=dict_row,
            connect_timeout=5,
            options="-c statement_timeout=10000 -c lock_timeout=5000",
        ) as conn:
            yield conn


def locked_policy(conn):
    row = conn.execute("SELECT value FROM platform_policy WHERE id=1 FOR UPDATE").fetchone()
    if not row:
        raise HTTPException(503, "Database not initialized")
    return Policy.model_validate(row["value"])


def audit(conn, actor, action, target, previous, new):
    conn.execute(
        "INSERT INTO admin_audit(actor,action,target,previous,new) VALUES (%s,%s,%s,%s,%s)",
        (actor, action, target, Jsonb(previous), Jsonb(new)),
    )


def emit(conn, kind, actor, target, audience="public", recipient=None):
    # Caller holds the singleton policy row lock until commit: cursor order == commit order.
    seq = conn.execute("UPDATE stream_head SET cursor=cursor+1 WHERE id=1 RETURNING cursor").fetchone()[
        "cursor"
    ]
    conn.execute(
        "INSERT INTO events(cursor,kind,actor,target,audience,recipient) VALUES (%s,%s,%s,%s,%s,%s)",
        (seq, kind, actor, target, audience, recipient),
    )
    return seq
