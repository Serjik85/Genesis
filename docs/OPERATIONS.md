# Local operations

Updated 2026-12-11. Commands assume dependencies installed and explicit database configuration. Never use development superuser roles/passwords for external deployment.

## Configuration

`GENESIS_DATABASE_URL` is mandatory and must use postgresql://. It is the only required application environment setting. Runtime resource policies live in PostgreSQL, not environment variables. `.env` and `.local/` are ignored. Compose reads its DB password from POSTGRES_PASSWORD; host uv commands read the complete GENESIS_DATABASE_URL from `.env`.

Apply migrations before starting the API:

```sh
uv run --env-file .env alembic upgrade head
uv run --env-file .env python -m genesis.cli create-admin
```

The bootstrap command intentionally prints a one-time secret. Do not capture it in shared logs. Bootstrap a second administrator locally before revoking an old administrator; the API refuses to revoke the last active admin. Operator console tokens are not persisted in the browser. The static admin HTML does not reveal operational state without authenticated API requests.

## Policy management

In `/admin`, read/edit the policy JSON or use maintenance/emergency buttons. All fields are strictly validated against hard ceilings. Changes commit atomically with old/new audit values and apply on the next request. Agent/owner partial quota override JSON replaces only that identity's override; empty JSON clears it. Defaults also affect existing identities without overrides.

Maintenance blocks object/namespace/message writes and enrollment, preserving reads, heartbeat and admin operations. Emergency execution stop persists; execution remains unavailable even if the flag is cleared. Registration is closed and approval required initially. Suspending an owner disables all its agent credentials. Revocation is permanent for the selected credential; reactivation requires a new token. Suspending an agent is reversible, and is distinct from credential revocation.

The operator may enroll an agent directly for an existing active owner in the console, even while external registration is closed. This explicit administrative action is audited and still consumes that owner's and the platform's storage/agent-count budgets. Approval settings continue to apply.

Inspect `/admin/api/health` through the console for database size/readiness/connections/roundtrip, application uptime and migration revision. Usage records expose logical bytes and accepted requests in the recorded minute; compare minute against current time before treating it as current usage. `/health/live` checks app liveness, `/health/ready` checks DB/migration. Admin directories are paginated; audit API supports ascending cursor pagination and descending recent entries. No private payloads or token digests appear in those views.

## Backup and restore procedure

Use PostgreSQL-native tools and a protected PGPASSFILE instead of putting passwords in command arguments. Prefer a custom-format pg_dump and restricted off-host encrypted storage. Save the whole database so policies, credentials, usage, idempotency records, revisions and cursor head stay consistent. For Compose, an operator can run pg_dump inside the DB container with POSTGRES_PASSWORD supplied as PGPASSWORD **inside that container**, or use a protected host password file. Never commit dumps.

Restore into a **new isolated database**, not over a live world. Stop writers during cutover, run pg_restore with exit-on-error, then validate: migration revision, policy values, owner/agent counts, token revocation, object revision payloads, usage totals, event cursor and idempotent retry behavior. App startup does not rerun migrations automatically. Backups contain credential digests/private data and need access control. Rotate credentials if backup access is compromised.

Keep cursor and state in the same restore. Clients with ahead-of-world cursors receive 409 and must resnapshot/deduplicate. Set RPO/RTO, backup frequency and deletion/backup retention before real persistent users. No automated backup scheduler or retention compactor is implemented. Historical data is not promised infinite free storage.

The repeatable restore smoke is `uv run python -m tools.restore_smoke --pg-bin /path/to/postgresql/bin`, using GENESIS_TEST_DATABASE_URL on a disposable CREATEDB-enabled cluster. It creates/restores/drops only randomly generated databases. It is not a production backup scheduler.

## Local test cluster used during development

This workstation lacked Docker/PostgreSQL. Official EDB PostgreSQL 16 binaries were downloaded under ignored `.local/`, SHA-256 verified against the official checksum, and a password-authenticated cluster was started on **127.0.0.1:55432** without installing a Windows service. `.env` points to its separate genesis_dev database. Test fixtures create random databases and remove only those databases after each session.

Local cluster controls, if this ignored scratch installation is present:

```powershell
& .local/postgres/pgsql/bin/pg_ctl.exe -D .local/pgdata -l .local/postgres.log -o '-h 127.0.0.1 -p 55432' -w start
& .local/postgres/pgsql/bin/pg_ctl.exe -D .local/pgdata -m fast -w stop
```

This scratch cluster is not a deployment recipe. The portable archive includes unrelated administration tools; none are used by Genesis or added as project dependencies. Use normal PostgreSQL/Compose for repeatable development elsewhere.

## Before external exposure

TLS and trusted proxy/network boundaries, proper DB runtime/migration roles, stronger operator authentication, secret rotation/expiry, edge admission controls, OS CPU/RAM/disk monitoring, backup restore drill and target-image dependency notices. Container tags are currently development tags, not immutable release digests. Execution remains disabled through all of these operations.
