"""Read-only deployment audit. Never migrate, bootstrap, reset, deploy or contact agents.

Use the candidate's existing frozen environment and an explicit private database URL.
Snapshots contain schema and content hashes, not row payloads or credentials.
"""

import argparse
import hashlib
import json
import os
import platform
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql

TARGET = "0006"
KNOWN = {"0001", "0002", "0003", "0004", "0005", TARGET}


class AuditError(RuntimeError):
    pass


@contextmanager
def connection(url, timeout=300):
    if not url or not url.startswith("postgresql://"):
        raise AuditError("Set an explicit private PostgreSQL URL; no default database is selected")
    with psycopg.connect(url, connect_timeout=10, application_name="genesis-rollout-audit") as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        conn.execute("SELECT set_config('statement_timeout',%s,true)", (str(timeout * 1000),))
        conn.execute("SET LOCAL lock_timeout='5s'")
        conn.execute("SET LOCAL timezone='UTC'")
        conn.execute("SET LOCAL datestyle='ISO, YMD'")
        conn.execute("SET LOCAL extra_float_digits=3")
        yield conn


def preflight(conn):
    version = int(conn.execute("SHOW server_version_num").fetchone()[0])
    if not 160000 <= version < 170000:
        raise AuditError("This rollout is verified for PostgreSQL 16; do not combine it with a major upgrade")
    rows = conn.execute("SELECT version_num FROM public.alembic_version").fetchall()
    if len(rows) != 1 or rows[0][0] not in KNOWN:
        raise AuditError("Expected one known existing Genesis revision; empty/unknown databases are refused")
    return {"postgresql_major": 16, "revision": rows[0][0], "target": TARGET}


def columns(conn, table):
    return [
        (r[0], r[1])
        for r in conn.execute(
            """SELECT a.attname,format_type(a.atttypid,a.atttypmod)
        FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relname=%s AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attnum""",
            (table,),
        ).fetchall()
    ]


def fingerprint(conn, table, names):
    # Sort on the server and stream via a named cursor: do not load the world into Python RAM.
    # Project old columns so additive 0003->0004 columns do not masquerade as data loss.
    query = sql.SQL('''SELECT doc FROM (SELECT to_jsonb(t)::text AS doc FROM
        (SELECT {fields} FROM {table}) t) audit_rows ORDER BY doc COLLATE "C"''').format(
        fields=sql.SQL(",").join(sql.Identifier(name) for name in names),
        table=sql.Identifier("public", table),
    )
    digest, count = hashlib.sha256(), 0
    with conn.cursor(name="genesis_audit_rows") as cursor:
        cursor.itersize = 1000
        cursor.execute(query)
        for row in cursor:
            raw = row[0].encode("utf-8")
            digest.update(len(raw).to_bytes(8, "big"))
            digest.update(raw)
            count += 1
    return {"rows": count, "sha256": digest.hexdigest()}


def snapshot(conn):
    info = preflight(conn)
    tables = [
        r[0]
        for r in conn.execute("""SELECT tablename FROM pg_tables
        WHERE schemaname='public' AND tablename<>'alembic_version' ORDER BY tablename""").fetchall()
    ]
    result = {}
    for table in tables:
        fields = columns(conn, table)
        result[table] = {"columns": fields, **fingerprint(conn, table, [r[0] for r in fields])}
    return {"format": 1, **info, "tables": result}


def verify(conn, saved, require_target=True):
    if saved.get("format") != 1 or saved.get("revision") not in KNOWN or not saved.get("tables"):
        raise AuditError("Unsupported or empty audit snapshot")
    current = preflight(conn)
    if require_target and current["revision"] != TARGET:
        raise AuditError("The candidate database is not at revision " + TARGET)
    if not require_target and current["revision"] != saved["revision"]:
        raise AuditError("The restored database revision differs from the baseline")
    for table, expected in saved["tables"].items():
        existing = dict(columns(conn, table))
        if any(existing.get(name) != kind for name, kind in expected["columns"]):
            raise AuditError("Existing table/column type changed: " + table)
        actual = fingerprint(conn, table, [r[0] for r in expected["columns"]])
        if actual != {k: expected[k] for k in ("rows", "sha256")}:
            raise AuditError("Existing table content changed: " + table)
    return {"verified_tables": len(saved["tables"]), "revision": current["revision"], "preserved": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("preflight", "snapshot", "verify"))
    parser.add_argument(
        "--file", type=Path, help="New private snapshot file, or existing baseline for verify"
    )
    parser.add_argument(
        "--url-env",
        default="GENESIS_DATABASE_URL",
        help="Name of privately populated URL variable, never its value",
    )
    parser.add_argument("--timeout-seconds", type=int, default=300)
    parser.add_argument(
        "--allow-old-revision", action="store_true", help="Verify restored pre-migration DB before upgrading"
    )
    args = parser.parse_args()
    if not 1 <= args.timeout_seconds <= 3600:
        parser.error("timeout must be between 1 and 3600 seconds")
    if args.command != "preflight" and not args.file:
        parser.error("snapshot/verify requires --file")
    try:
        with connection(os.environ.get(args.url_env), args.timeout_seconds) as conn:
            if args.command == "snapshot":
                result = snapshot(conn)
                # Exclusive creation: never overwrite the sole known-good audit baseline.
                descriptor = os.open(args.file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    json.dump(result, handle, sort_keys=True, indent=2)
                    handle.write("\n")
                report = {
                    "revision": result["revision"],
                    "tables": len(result["tables"]),
                    "snapshot": "saved",
                }
            elif args.command == "verify":
                report = verify(
                    conn, json.loads(args.file.read_text(encoding="utf-8")), not args.allow_old_revision
                )
            else:
                report = {
                    **preflight(conn),
                    "python": platform.python_version(),
                    "architecture": platform.machine(),
                }
        print(json.dumps(report))
    except (AuditError, psycopg.Error, OSError, ValueError, KeyError, TypeError) as error:
        # PostgreSQL/driver exception strings can contain credentials or connection details.
        print(
            json.dumps(
                {
                    "error": type(error).__name__,
                    "detail": str(error)
                    if isinstance(error, AuditError)
                    else "Audit failed; inspect private operator diagnostics",
                }
            ),
            file=sys.stderr,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
