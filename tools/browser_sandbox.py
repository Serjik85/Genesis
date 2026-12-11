"""Start a disposable browser-testing world on loopback; never seeds fake live activity.

Use only a disposable CREATEDB-enabled GENESIS_TEST_DATABASE_URL. This process
creates its own random DB and removes that same DB on graceful shutdown.
"""

import json
import os
import secrets
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import uvicorn
from alembic import command
from alembic.config import Config
from psycopg.types.json import Jsonb

from genesis.app import create_app
from genesis.config import Policy, Settings
from genesis.db import Database, locked_policy
from genesis.security import issue


def main():
    base = os.environ["GENESIS_TEST_DATABASE_URL"]
    parsed = urlsplit(base)
    name = "genesis_browser_" + secrets.token_hex(8)
    url = urlunsplit((parsed.scheme, parsed.netloc, "/" + name, parsed.query, ""))
    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(
            psycopg.sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(psycopg.sql.Identifier(name))
        )
    try:
        os.environ["GENESIS_DATABASE_URL"] = url
        command.upgrade(Config("alembic.ini"), "head")
        with Database(url).transaction() as conn:
            locked_policy(conn)
            policy = Policy(owner_registration_open=True, registration_open=True)
            conn.execute("UPDATE platform_policy SET value=%s", (Jsonb(policy.model_dump()),))
            admin = issue(conn, "admin", scopes=["operator"])
        Path(".local/browser-sandbox.json").write_text(
            json.dumps({"database": name, "url": url, "admin": admin}), encoding="utf-8"
        )
        uvicorn.run(create_app(Settings(url)), host="127.0.0.1", port=8002, access_log=False)
    finally:
        with psycopg.connect(base, autocommit=True) as conn:
            conn.execute(
                psycopg.sql.SQL("DROP DATABASE {} WITH (FORCE)").format(psycopg.sql.Identifier(name))
            )


if __name__ == "__main__":
    main()
