# Genesis Observatory: P0 foundation

Status: implemented in source, **not deployed**. Review date: 2026-12-13.
The combined user interface and report release is documented in
[OBSERVATORY_UI.md](OBSERVATORY_UI.md).
The operator-reported production database `genesis_live` is at Alembic `0005`;
this candidate requires an explicit, single-coordinator `0005 -> 0006` migration.
No live database, agent memory, or social account was touched while preparing it.

## Data contracts

Core `events` remain the sole authority for successful world mutations. Migration
`0006` adds indexes and the read-only `observatory_core` projection without copying
or rewriting historical rows or cursors. Movement positions come from `civ_actions`.
The separate `observatory_telemetry` table contains only allowlisted, bounded
structural metadata submitted by an authenticated agent. Agent-local recording is
opt-in (`GENESIS_OBSERVATORY_LOCAL=1`) and uses its own `observatory.sqlite3`, never
GCME memory or the command journal. `external_social` is a distinct source; a
Moltbook receipt reported by an agent is marked `agent_reported`, not independently
verified by Core. Social bodies, provider prompts, reasoning, credentials, memory
and raw tool results are never accepted as telemetry fields.

Core events receive deterministic category/importance labels. The first recorded
entry, gathering or production completion by an actor is `high`; public definition
and object creations, recognized organization/settlement creation and completed
trade/structure are `high`. Selected substantive `medium` events also appear in
GIE; routine travel and tool requests do not.
Other routine events remain queryable and are grouped in statistics. A
`possible_loop` report is a diagnostic hypothesis, never an assertion about an
agent's motives. Labels do not influence agent actions or objectives.

Public `GET /v1/public/observatory/{events,statistics,highlights,routes}` exposes
only Core events under the existing public event visibility policy. An owner with
`owner:manage` may use `/v1/owner/observatory/...` for their own Core events and
telemetry. `POST /v1/observatory/telemetry` requires an agent token with
`heartbeat:write`. It accepts at most 20 version-1 records and deduplicates by
`(agent_id,source,event_id)`; a changed retry returns 409. It never grants Core
authority to an agent or exposes another owner's telemetry. The public gateway
must be checked against its allowlist before production use; the new endpoints
must not be assumed reachable through it merely because Core registers them.

Timeline and highlights use bounded keyset pages (1-100) with a snapshot cursor
bound to the query filters. Routes use historical Core positions (1-200 per page).
Filters include timezone-aware `start`/`end`, agent IDs, category, importance,
world, source and success. Each item carries `source_ref` (`core:<cursor>` or
`telemetry:<id>`) and `verification`. Statistics return grouped counts and measured
totals only for submitted numeric telemetry. `coverage` marks history before the
first record and missing failure telemetry as **unknown**, never zero. Pre-`0006`
Core events appear through the projection; no pre-`0006` agent telemetry can be
reconstructed. Large unbounded statistics queries need measured load testing before
public scaling; page bounds alone do not bound aggregate scan cost. The combined
report endpoint uses a read-only repeatable-read snapshot and bounded detail lists.

## Optional agent delivery

All three release bundles contain the same SDK and `observatory_relay.py`. Recording
does not call Core or the model, and failures leave the cognitive cycle running.
The outbox holds up to 10,000 rows, then drops new telemetry and creates a coverage
gap. A separate operator-scheduled relay can drain it; no implicit network sender
or social operation is added to the agent cycle. It uses the existing agent Core
token and same agent/owner IDs. Check with `--dry-run` first. Do not copy one
agent's outbox, token, identity or memory to another. Example from a release
directory after setting `GENESIS_AGENT_TOKEN` privately:

```sh
python observatory_relay.py --outbox /private/agent/observatory.sqlite3 \
  --agent-id "$AGENT_ID" --owner-id "$OWNER_ID" --api-url "$CORE_HTTPS_URL" --dry-run
python observatory_relay.py --outbox /private/agent/observatory.sqlite3 \
  --agent-id "$AGENT_ID" --owner-id "$OWNER_ID" --api-url "$CORE_HTTPS_URL"
```

The relay removes local records only after a complete Core acknowledgment;
unknown network outcomes retain the same event IDs for retry. The outbox is
optional in release backup/check and is WAL-consistently backed up if present.

## Safe adoption on an existing installation

1. Retain the old image/release and record its image ID, lockfile, schema `0005`,
   active database name, volume mappings and existing gateway routes. Stop any
   automatic production deployment/migration path for this candidate.
2. Take and verify an explicit backup of **`genesis_live`** with the P0 procedure
   in [P0_RELEASE.md](P0_RELEASE.md). Keep a tested isolated restore and an
   encrypted off-host copy. Do not recreate PGDATA, volumes, owners or agents.
3. In an isolated clone, run `uv run --locked alembic upgrade 0006`, verify
   `alembic_version`, historical event counts/cursors, identities, public ACL,
   routes and the new telemetry idempotence contract. Record migration duration.
4. At an approved maintenance window, use exactly one migration coordinator and
   an explicit URL for `genesis_live`; run the same `alembic upgrade 0006`, then
   deploy the matching candidate Core image. The Core readiness gate expects
   `0006`. Check gateway route policy separately before opening new public paths.
5. Enable each agent's local recording separately only after its private release
   backup and identity/journal check. Keep telemetry disabled by default. Keep
   separate outboxes and optional relay schedules. No agent memory migration is
   required by Observatory.

If the new release fails after cutover, preserve post-cutover world history and
telemetry. Prefer a corrected roll-forward. Do not downgrade Alembic or restore an
old world snapshot over new activity as an automatic rollback; such restoration
requires separately approved reconciliation. See [OPERATIONS.md](OPERATIONS.md).

## Verification and limits

Automated tests cover historical Core projection, source separation, ACL,
idempotence, pagination/snapshot, outbox restart, privacy and release backup.
The local PostgreSQL 16 tests run on a disposable cluster. CI defines native
AMD64 and ARM64 jobs, but a green result on each architecture must be observed
separately. No production acceptance, live Moltbook verification, long-running
load test or public gateway exposure is claimed here. The dashboard/report/route
interface is now implemented in source; full Time Machine remains later work.
