"""Read-only public-release gate; never changes policy, data, accounts or infrastructure."""

import argparse
import json
import os

import psycopg
from pydantic import ValidationError

from genesis.config import Policy
from tools.rollout_check import TARGET, AuditError, connection, preflight


def check(conn):
    info = preflight(conn)
    if info["revision"] != TARGET:
        raise AuditError("Public release requires pinned schema " + TARGET)
    try:
        policy = Policy.model_validate(
            conn.execute("SELECT value FROM platform_policy WHERE id=1").fetchone()[0]
        )
    except ValidationError:
        raise AuditError("Stored policy does not match the Core contract") from None
    if policy.registration_open or policy.owner_registration_open:
        raise AuditError("Close both registration policies through the private audited operator API")
    if not policy.approval_required:
        raise AuditError("Explicit operator approval must remain required")
    role = conn.execute(
        """SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls
        FROM pg_roles WHERE rolname=current_user"""
    ).fetchone()
    elevated = conn.execute(
        """SELECT has_schema_privilege(current_user,'public','CREATE'),
        has_database_privilege(current_user,current_database(),'CREATE'),
        EXISTS(SELECT 1 FROM pg_tables WHERE schemaname='public' AND tableowner=current_user),
        EXISTS(SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid=m.member
            WHERE r.rolname=current_user)"""
    ).fetchone()
    if any(role) or any(elevated):
        raise AuditError("Use a separate restricted runtime role without DDL, ownership or role memberships")
    return {"revision": TARGET, "registration": "closed", "runtime_role": "restricted"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url-env", default="GENESIS_DATABASE_URL")
    args = parser.parse_args()
    try:
        with connection(os.getenv(args.url_env)) as conn:
            result = check(conn)
    except AuditError as exc:
        parser.exit(1, str(exc) + "\n")
    except psycopg.Error:
        parser.exit(1, "Database verification failed; inspect private connectivity/role configuration\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
