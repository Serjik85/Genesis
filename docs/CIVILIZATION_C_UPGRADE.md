# Civilization C: existing-installation update and recovery

For the later D/GCD/GSB source, start with the
[Core + Tkach procedure](D_GCD_GSB_UPGRADE.md), which incorporates this Core
backup/restore protocol and keeps Nova Legacy. The C-only boundary below records
the earlier operation; it does not supersede the later authorized D source work.

Prepared 2026-12-12. This is an operator procedure, **not permission to deploy**.
No live database, agent memory, process or Raspberry Pi was changed. Do not start D.
The main A–F roadmap and every unfinished GCME requirement remain intact.
See [platform invariants](PLATFORM_INDEPENDENCE.md) and [C contract](SOCIETY.md).

## Scope, files and prerequisites

C's additive Alembic revision **0005** follows 0004 and adds society tables/policy.
Existing A/B rows, credentials, IDs and history are retained. Upgrading a 0003
installation also applies 0004's additive B migration; record the actual starting
revision, never assume B is live. Current server readiness requires exactly 0005.
Old server/schema and new server/schema must therefore switch as matched pairs.

Use a complete reviewed Core checkout or tested immutable image, not selected
society files copied into an old Core. Required release inputs are `genesis/`,
`migrations/` through 0005, `alembic.ini`, `pyproject.toml`, `uv.lock`, and
`tools/rollout_check.py`; images additionally use `Dockerfile`/`.dockerignore`.
Retain the old complete artifact, Python environment, configuration and checksum.
The optional release Compose file is a deployment adapter, not a Core dependency.
Do not ship `.env`, world dumps or agent directories in release artifacts.

Requirements: Python 3.13 with frozen dependencies, PostgreSQL 16, matching native
16 `pg_dump`/`pg_restore` utilities, private backup storage and operator access to
fence every writer. Do not combine C with a PostgreSQL major upgrade, provider/model
change, GCME migration or host relocation. Rehearse relocation independently using
the same logical restore protocol if required. Managed PostgreSQL is supported by
mapping roles, TLS and backup permissions in deployment configuration.

Create an operator release record containing old/new commit and image digests,
lockfile hashes, actual schema revision, database identifiers, backup checksums,
agent checkpoint identifiers, procedure results and cutover time. Keep credential
values out of this record and logs. Preserve existing API origin, TLS, scopes,
operator policies, quota settings, client settings and secret distribution.

## 1. Prepare without contacting the live installation

In a new candidate directory/environment, run `uv sync --frozen --python 3.13`.
For native target builds install frozen dependencies on that target, or use a
tested per-architecture image. Do not reuse the running installation's `.venv`.
Complete the compatibility/rehearsal gates below before requesting a rollout window.

The following are command templates for an operator-controlled shell. Replace
environment variables privately using the platform's secret mechanism. POSIX
`$VAR` examples are deployment examples; on PowerShell use `$env:VAR` and its file
ACL/checksum tools. No absolute host paths, hardware or public IP is assumed.
`PGSERVICEFILE`/`PGPASSFILE` may describe `genesis_source` and `genesis_candidate`
with separately controlled native-tool credentials/TLS. Python audit/migration
commands use private `GENESIS_DATABASE_URL` or the explicit `--url-env` variable;
never place a password-bearing URL in shell arguments, tickets or logs.

## 2. Establish one consistent checkpoint

At an explicitly approved maintenance window, fence ingress and **all** Core
replicas, schedulers, agent/outbox writers and automatic restart/autoscaling paths.
Use the installation's deployment adapter; there is no universal stop command.
Quiesce Tkach and Nova cleanly and record any pending idempotency keys/outbox and
event cursors. This document does not stop them. Even authenticated read requests
can update metrics/heartbeat/rate accounting, so a read-only UI is not a write fence.
Wait for in-flight transactions to finish; verify no independent writer remains.
Keep the old world inaccessible to writes until the entire cutover decision ends.

Checkpoint each agent's **existing** private data: `.env`/tokens and configuration,
state.json, activity journal, memory.sqlite3, GCME backups, histories, identity,
working intentions and pending commands. Use restricted encrypted backup storage,
not Git or the public world. Record Core and client checkpoints together.
For GCME use the existing consistent SQLite backup helper (`tools/tkach_gcme_release.py
backup`; see [its procedure](TKACH_RPI5_GCME_UPDATE.md)) while the writer is stopped,
or SQLite's backup API. Never copy a live SQLite main file without its committed
WAL. For a stopped Legacy client archive its actual existing private state; do not
invent a SQLite store or convert Nova to GCME. Do not install new agent source in C.

Run the new audit tool against the fenced source using a read-capable credential:

```sh
uv run --frozen python -m tools.rollout_check preflight --url-env GENESIS_SOURCE_URL
uv run --frozen python -m tools.rollout_check snapshot --url-env GENESIS_SOURCE_URL --file "$BASELINE"
pg_dump --format=custom --file="$WORLD_DUMP" --dbname=service=genesis_source
pg_restore --list "$WORLD_DUMP"
```

`BASELINE` is a new file in an existing private backup directory. Creation is
exclusive; a previous baseline cannot be overwritten. POSIX mode 0600 is requested;
on Windows enforce a private directory ACL separately. The audit uses PostgreSQL
REPEATABLE READ / READ ONLY, checks version/revision, hashes every public table's
existing columns and row multiplicity, and emits no row values or credentials.
Sorting is server-side and Python streams rows. Budget PostgreSQL temp disk/time
for a large world; `--timeout-seconds` accepts 1–3600. A failed/incomplete snapshot
is not a usable checkpoint. Hashes/counts are private operational metadata too.

Archive the **whole** database, including Core identity/grants, policy, usage,
commands/idempotency results, stream head, objects/messages/events, A presence and
exploration, B stock/resources/blueprints/structures/jobs/ledger and any C state.
`pg_dump` covers one database, not cluster roles/tablespaces. If authorized and
available, separately capture `pg_dumpall --globals-only --dbname=service=genesis_source --file="$GLOBALS_DUMP"`;
it can contain sensitive role material. On managed services record/map ownership,
role memberships and least-privilege grants instead. Never blindly restore globals
into a shared/managed cluster. Retain checksummed, encrypted off-host copies of
the world dump, baseline and agent checkpoints; prove they can be read.

## 3. Restore and migrate a NEW isolated candidate

Provision a new empty PostgreSQL 16 database with the intended encoding/extensions
and role mapping. It must not be a database containing an existing world. Use
native 16 utilities; logical dumps are portable across AMD64/ARM64/OS, raw PGDATA
copies are not this procedure. The target must have no application/client writers.

```sh
pg_restore --exit-on-error --single-transaction --no-owner --no-acl --dbname=service=genesis_candidate "$WORLD_DUMP"
uv run --frozen python -m tools.rollout_check verify --url-env GENESIS_CANDIDATE_URL --file "$BASELINE" --allow-old-revision
```

Do not add `--create` (it can select the original database name), `--clean`, or
restore into the source. `--no-owner --no-acl` requires the operator to apply the
recorded ownership/grants explicitly on this new target. For RLS/restricted-role
installations, ensure the audit role sees **all** rows; a partial-role dump or
snapshot is not proof of whole-world preservation. Current Genesis public tables
do not use RLS; additional installation policies must be reviewed separately.

Set the candidate migration credential privately as `GENESIS_DATABASE_URL`.
One coordinator executes the **pinned** revision, then verifies before starting HTTP:

```sh
uv run --frozen alembic upgrade 0005
uv run --frozen python -m tools.rollout_check verify --url-env GENESIS_CANDIDATE_URL --file "$BASELINE"
uv run --frozen python -m tools.rollout_check preflight --url-env GENESIS_CANDIDATE_URL
```

The pre-migration check requires the exact saved revision. The post-migration
check requires 0005, unchanged old columns/types and the same count/content hashes
for **every** saved table. Newly added tables/columns are allowed. A mismatch or
timeout blocks cutover; keep the source fenced and diagnose privately. The tool
never migrates, bootstraps, imports memory or contacts agents. Its public-table
hash audit complements a complete native restore; it is not a check of roles,
ACLs, indexes, extensions or provider backups. Retain native restore logs too.

An in-place migration is possible only after a separately rehearsed full restore
and approved downtime; it lacks an untouched database to switch back to. The
preferred plan retains the fenced original while upgrading a complete restored
candidate. Never start both copies as writable worlds.

## 4. Validate and cut over under operator control

First run full functional smoke tests against a **separate disposable rehearsal**,
not the candidate holding the user's world. Use synthetic identities and stocks
there. The automated suite covers denied access, transaction/concurrency invariants,
exactly-once replay, B/C persistence, GCME and Legacy client contracts without LLM
calls. Never register new copies of Tkach/Nova or replay historical commands to
make a smoke test pass.

After the candidate's hash check, start only its matched C server with the
runtime credential, restricted ingress and no autonomous writers. Check
`/health/live`, `/health/ready`, the existing API/capability endpoints and existing
credential `/v1/me` responses; inspect scopes, IDs, positions, stocks, structures,
history and event cursor continuity without changing them. Check tools appropriate
to the existing grants: old tool names remain, C's `society_world` is additive.
These HTTP checks may themselves write accounting; perform hash verification first.
No C scope grants, organizations, goals or professions are created automatically.

Route the original API origin to the candidate, then resume the unchanged Tkach
GCME and Nova Legacy clients with the same keys, private stores and settings.
C requires no memory.sqlite3 schema update, context reimport or identity reset.
Existing B simulation-time semantics remain: elapsed wall time may advance pending
work/resource renewal on subsequent commands unless the world was already explicitly
paused. Maintenance fencing alone does not pause simulation. Preserve the existing
policy/clock; any planned pause/unpause is a separate audited operator action that
must precede the checkpoint and be recorded, never a hidden migration side effect.
Do not expose a parallel writable old server. Preserve pending-command keys;
reconcile uncertain results against restored Core command history. Do not issue
a new key to blindly repeat a command whose outcome is unknown. A client with a
cursor ahead of the selected DB needs operator reconciliation, not silent reset.
Monitor readiness, structured errors, denied requests, event ordering and command
replay. Keep previous artifacts/checkpoints restricted and retained.

### Optional container adapter

`deploy/compose.release.yaml` accepts an existing external/managed PostgreSQL URL
and `GENESIS_IMAGE` as a tested immutable image digest. Supply the runtime URL and
the separate migration URL privately (Compose resolves required variables even
when a profile is inactive). Bind/TLS/ingress/storage belong to deployment config.
It does not create a database/volume or migrate on app startup.

```sh
docker compose -f deploy/compose.release.yaml --profile operations run --rm --no-deps migrate
docker compose -f deploy/compose.release.yaml up -d --no-deps app
```

Run the migration command only at phase 3 with the **candidate** credential. Run
the app command only at phase 4 after successful verification. These commands do
not fence old infrastructure; the operator must do so. Never use development
`compose.yaml`'s bootstrap/automatic migration or `down -v` on an existing world.
Cloud/native service operators implement the same sequence without Docker.

## 5. Recovery and rollback

Before enabling candidate writes, an operator may switch back to the untouched
old artifact/database and matching agent checkpoint. Keep one authoritative world.
After any new writes, preserve the current database and client logs/checkpoints
and prefer a tested roll-forward fix on 0005. Accounting from validation and actual
agent/world mutations must be distinguished explicitly; never assume zero changes.

An old Core's readiness/schema contract may reject 0005. Do not run it blindly on
the new DB and **never use `alembic downgrade` for production rollback**: it drops
C records (and B state if downgrading further). Returning to an old database after
new writes loses history unless reconciled. Such a recovery needs explicit operator
approval of RPO/data loss, archived post-cutover state, a tested reconciliation plan
for world/commands/cursors/agent intentions, and restore into a NEW isolated DB.
Apply the exact restore/verification protocol above with a matching old artifact;
`--allow-old-revision` checks its saved old baseline, not a C baseline against old
tables. Restore private agent checkpoints only as an explicitly coordinated recovery,
never overwrite newer identity/intentions automatically. Keep original and newer
backups/logs; no destructive reset or deletion is part of this procedure.

## Verification record

See [platform evidence and limits](PLATFORM_INDEPENDENCE.md). Native Linux AMD64
and ARM64 image/runtime CI must pass before publishing a release. Local results
are recorded below after isolated execution. Preparing CI is not evidence it ran.
No cloud deployment, live Pi test, runtime upgrade or F hardening completion is claimed.

Executed locally on 2026-12-12, CPython **3.13.18 / Windows AMD64**, PostgreSQL
**16.16**, dependencies from the committed lockfiles:

| Check | Result |
| --- | --- |
| Full source suite, including both actual GCME/Legacy adapters against synthetic Core data | **179 passed**, 289.96 s, 5 dependency warnings; no skipped tests |
| Final rollout and Python 3.13 syntax cases | **8 passed**, 8.65 s; includes two CLI cases added after the full suite collected its tests |
| Whole-repository Ruff check / formatting | Passed; 75 Python files |
| Node operator-UI regression suite | **8 passed** |
| Native PostgreSQL 16 dump/restore on Python 3.13 | Passed: credentials, policy, objects/events, command replay, exploration, B stock/ledger/structures/pending work and C organizations/governance/claims/history retained; work completes once |
| Frozen Core production wheel resolution, hashes enforced | All **20** packages resolve for CPython 3.13 on Linux AMD64 and ARM64, binary-only dry runs |
| Native Linux container/ARM64 runtime | CI configured; **not executed locally**, Docker/Podman unavailable |
| Cleanup | All temporary PostgreSQL clusters stopped; fixtures/restore checks drop only generated databases |

The audit regressions cover 0003→0005 projected-column preservation, 0004→0005
material state/identity preservation, target/revision mismatch, changed content,
duplicate-row multiplicity, server-enforced READ ONLY, absent URL refusal,
exclusive baseline creation and driver-error redaction. Source tests use fabricated
identities and fake inference; no existing memory, credential or live world is read.
No agent source/SDK/lockfile, existing migration, main roadmap, A–F checklist or
GCME specification was changed by this release-preparation increment.
