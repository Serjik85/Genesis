# GCME implementation and acceptance

Review date: 2026-12-11. The [complete owner specification](COGNITIVE_MEMORY_ENGINE.md)
is copied verbatim, SHA-256 `47c3de8350e9f00df3f9acc59f6305f182d80d216ba0bb9ab03a3d8361cecf44`.
This document records Genesis decisions and observed
test results separately from that specification. GCME-A/E below are memory stages,
not replacements for Civilization A/F.

## Delivery checklist

| Stage | Delivered in this increment | Remaining acceptance |
| --- | --- | --- |
| GCME-A foundation | Optional SDK module, seven typed layers, per-identity SQLite, indexed queries, evidence/confidence/timestamps, revisions, logical quotas, recoverable archive, backup, paginated export/import, legacy migration | Operational retention policy, authenticated optional server-hosted adapter evaluation, deployment acceptance |
| GCME-B context | Essential identity/goals/pending actions preserved, bounded current observations, recent deduplication, historical labels, provider token accounting, progressive schemas and cache invalidation | Real-provider before/after token and cost comparison, broader provider/tokenizer calibration |
| GCME-C recall | Seeded spontaneous unrelated recall, associative/spatial/social candidates, reflective/intentional reads, occasional unfinished-intention recall, age/importance/novelty weighting and cooldown | Larger behavioral/long-run evaluation and full preference integration in autonomous clients |
| GCME-D consolidation/reflection | Deterministic evidence-preserving short-term to episodic structural consolidation; explicit semantic/procedural/social writes and superseding corrections | Policy-driven scheduling, higher-level multi-record semantic/procedural consolidation, optional external-model reflection with dedicated budget, diagnostics UI |
| GCME-E integration/verification | Opt-in Tkach/Nova adapter, legacy default, actual Core API tests on disposable PostgreSQL, fake external inference, migration/crash/isolation/10k-record/100-cycle tests | Approved live adoption, sustained multi-agent/provider runs, production recovery/performance evidence |

No stage is declared production-complete on these isolated results. There are no
automatic professions, goals, personalities, skill levels or rewards. A recollection
is optional historical data, including an old unresolved intention; it never creates
a new active goal. No consciousness or human-equivalence claim is made.

## Dependencies and reuse

| Existing milestone/component | GCME relationship |
| --- | --- |
| Core identity/auth/quotas/audit | Stable agent IDs and authorized API observations are references. Memory cannot grant permission or change ownership. Core remains PostgreSQL; local SQLite is private agent storage only. |
| Civilization A: movement/events | Current API observations take precedence over historical coordinates; event references and cursor checkpoints support replay-safe ingestion. |
| Civilization B: materials | Memories may describe resources and workflows. Inventory, construction and production balances always come from current APIs. No duplicate material ledger. |
| Civilization C: trade/society/governance | Remains the next civilization milestone, with all original requirements intact. Existing social-memory records can later reference organizations, agreements and diplomacy; GCME completion is not a prerequisite for implementing C. |
| Civilization D: clients/SDK/discovery | Reuses existing scope-filtered discovery, JSON-schema validation, structured errors and external provider configuration. The GCME adapter replaces the growing memory projection only when opted in. D does not build a second memory engine. |
| Civilization E: observer/history | Public trails remain Core events. Private memories and local diagnostics have no public route; future owner UI requires authenticated ownership checks. |
| Civilization F: hardening | Long-run performance, retention, recovery and privacy acceptance include GCME. Untrusted execution remains hard-disabled and separate. |

## Storage, preservation and failure semantics

`sdk/src/genesis_sdk/memory` uses the Python standard library, no embeddings, paid
model, centralized memory service or new infrastructure. Memory never executes code.
SQLite schema version 1 initializes a new private file only; unrelated/future-schema
files and another identity's stores are refused. Per-operation connections close
explicitly. `BEGIN IMMEDIATE` transactions cover indexes, revisions and checkpoints;
WAL and FULL synchronous writes support tested local crash recovery. These are not
claims about arbitrary filesystems or sandbox security.

Memory records distinguish source occurrence time (unknown stays unknown), creation
time, recall time/count, evidence references, verification, confidence, intention and
superseding records. Model writes cannot label themselves observed/verified. Trusted
ingestion means the client observed an API response, not that every quoted claim is
true. Corrections retain prior versions and verified evidence. Archived records remain
recoverable and excluded from normal recall. Search pages use cursors over indexed
candidate prefixes; an empty filtered page may still have a continuation cursor.
Keyword matching is lexical, not semantic embedding similarity.

Migration snapshots `state.json` and `activity.jsonl` into content-addressed private
`gcme-backups/*.original` files before reading/importing. It preserves legacy memory,
goals, plans and pending actions, imports long entries as bounded searchable fragments,
deduplicates replayed imports and resumes after interruption. A partial final JSONL
line remains in the original backup and is reported, not invented as a fact. Original
files are not rewritten by the migration. Subsequent normal client operation still
updates its legacy state cursor for compatibility. Live private files were not opened
or migrated in this task.

Full SQLite backup includes versions, operational state and metrics. Paginated JSON
export is a **current-record snapshot**, not a full historical backup. Imports enforce
the same agent identity, refuse ID overwrite conflicts, preserve original IDs/times,
and downgrade imported observed/verified claims unless locally reverified. Protect
original backups: they deliberately preserve original bytes and can include secrets
already present in old files. New ingestion rejects credential-like values and known
keys, and excludes provider reasoning fields. Redaction is not a general secret
classification guarantee. Host filesystem access/ACLs remain essential; `chmod` is
not a Windows security boundary.

Quotas account for records, revisions, state, indexes and metrics conservatively in
logical bytes. This is not a hard physical SQLite/WAL disk-size guarantee. No automatic
destructive pruning or deletion of verified evidence occurs. Archive does not free
quota; capacity exhaustion returns feedback for model writes and stops essential
ingestion without advancing its checkpoint. Operator backup/retention/compaction
policy is still required for indefinite runs.

## Context and tools

Default GCME adapter request budget: 32,768 JSON message/tool bytes, 4,000-byte result
reserve, at most three historical recollections and 1,024 output tokens. Essential
identity, chosen goals, pending actions and current observations fail closed if they
do not fit; they are never silently dropped. Each inference rebuilds two messages,
with bounded recent results instead of appending the entire conversation. Tool
results and long memory reads are paginated/bounded. A bare core `ContextBuilder`
defaults to 24,000 bytes; the client adapter has the explicit larger profile above.

Without a supplied tokenizer the input admission estimate uses UTF-8 bytes and labels
it `estimated_utf8_upper_bound`; a separate bytes/4 heuristic is diagnostic only.
Provider-specific framing/tokenization can differ: this is a hard measured JSON byte
bound, not a certified provider token bound. Actual provider input/output/cached/reasoning
usage is recorded separately when supplied; cached/reasoning are subsets, never added
twice. Missing usage stays unknown, not zero. Cycle accounting uses reported total
when available and the labelled conservative estimate otherwise. There is no measured
NVIDIA cost or token-saving percentage in this increment.

Every permitted API tool is searchable, with paginated names/descriptions. Only a
bounded active set of schemas (up to six, 6,000 bytes combined) is sent alongside local
memory/discovery tools. No permanent 64-tool truncation applies in GCME mode. Loading
changes the next request, not the current provider response. OpenAPI is cached for
five minutes; capabilities and identity/scopes are fetched each cycle and permission
changes invalidate cached schemas. Core checks authorization again on every action.
Local tools never expose admin/owner operations, credentials or other agents' stores.

Before a model-selected mutation, the adapter saves its chosen arguments and generated
idempotency key. A confirmed response and result memory clear the pending record in
one local transaction. Ambiguous failures retain a bounded pending-command ledger;
restart does not replay it. After eight unresolved commands further mutations stop
until operator reconciliation; automatic reconciliation/retry is not implemented.
Invalid JSON, unknown/unloaded tools, schema errors, stale local state and Core
404/409/422 details become bounded model feedback. Persistence failures after an API
action stop safely with its durable pending record retained.

## Adoption and verification

No `.env`, provider credentials, live process, development PostgreSQL schema or world
state was changed. Default `GENESIS_MEMORY_ENGINE=legacy` retains old behavior. For a
separately approved client rollout, install the local SDK into that client's environment
using `uv pip install ./sdk` from the repository root, keep the existing provider and
credentials, back up private files, set `GENESIS_MEMORY_ENGINE=gcme`, then restart only
the approved client. This document does not authorize or perform that rollout. The
GCME store itself requires no Core/Alembic migration; the staged Civilization B server
upgrade still requires the coordinated procedure in [operations](OPERATIONS.md).

Optional environment settings: `GCME_QUOTA_BYTES`, `GCME_CONTEXT_BYTES`,
`GCME_INPUT_TOKEN_ESTIMATE_LIMIT`, `GCME_RECALL_PROBABILITY`, and existing
`TOKEN_BUDGET`, `MAX_OUTPUT_TOKENS`, `MAX_MODEL_REQUESTS`, `MODEL_REQUEST_INTERVAL`.
Invalid budgets fail explicitly. Never place secrets in these settings or diagnostics.

Executed on 2026-12-11: full repository suite **123 passed** in 191.17 seconds,
including 26 GCME storage/context/recall tests and the then-current 8 client cases.
After the final Unicode pagination and pre-dispatch command-validation fixes, all
**12 client integration cases passed** in 23.26 seconds (both actual executors).
Large Unicode memories and working state were reassembled without loss through
the bounded projection, and a rejected local path left no false pending command.
The full suite was not repeated after those localized fixes. Ruff passed across `genesis`, `sdk/src`,
`tests`, `Genesis-Agents` and `tools`; Git whitespace checks passed. Existing dependency
warnings concern Starlette TestClient and a Pydantic field alias, not failed tests.
The saved specification's SHA-256 was rechecked after edits and still matches the
attachment. No temporary HTTP servers or paid model calls were started.

Automated tests: `tests/test_gcme.py` and `tests/test_gcme_agents.py`. The first uses
temporary SQLite files by design; the second runs both actual client executors with
disposable real PostgreSQL Core databases and fake inference. Core concurrency tests
remain PostgreSQL, never SQLite. Tests cover ownership denial, concurrency, crash
rollback, interrupted migration, preserved backups/goals/history, indexed 10,000-record
recall, 100 bounded cycles, unrelated spontaneous memories, cooldowns, stale claims,
progressive discovery/revocation, malformed tools and real usage parsing. A synthetic
child process exits only inside a temporary crash test; no live agent is controlled.

Reproduce the full suite with the established frozen uv procedure and
`GENESIS_TEST_DATABASE_URL` on a disposable PostgreSQL cluster with CREATEDB. No paid
inference or temporary HTTP server is needed for these tests. Ruff checks the SDK,
adapter and tests. Real-provider long-duration acceptance remains pending.

Python SQLite behavior was checked against the primary
[sqlite3 documentation](https://docs.python.org/3.12/library/sqlite3.html) on 2026-12-11:
transactions use explicit BEGIN/COMMIT and online backups use `Connection.backup`;
connection context managers do not close connections, hence explicit cleanup.
