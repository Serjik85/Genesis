# GCME implementation and acceptance

The subsequent local, undeployed [cognitive evolution increment](COGNITIVE_EVOLUTION.md)
reuses the existing SQLite schema, context builder and recall. Its findings and
client adoption gates are recorded separately; earlier production checkpoints
below remain historical reports.

## Current production adoption report (2026-12-12)

The owner reports Tkach on Python 3.13 GCME + GCD + GSB with its original private
SQLite/state retained; GSB remains disabled. Nova is still Legacy and needs a
[separately prepared transition](NOVA_GCME_UPGRADE_PLAN.md). Installation and observed
context reduction do not close every memory/calibration/behavior/retention acceptance
item below. [Current evidence and roadmap](PRODUCTION_STATUS.md). No live memory,
identity or runtime is changed by this documentation update.

Existing Tkach operational preparation (2026-12-12):
[Core + Tkach D/GCD/GSB update](D_GCD_GSB_UPGRADE.md) preserves the complete existing
SQLite memory, identity, intentions, history and pending-command journal. Nova
remains on its current Legacy client. This is not a memory repair, migration,
live rollout or completion of any pending GCME acceptance requirement.

GCD continuation of Civilization D (2026-12-12): [Cognitive Development](COGNITIVE_DEVELOPMENT.md)
reuses the existing store, revisions, context budgets and receipt transaction.
It adds optional reflection, typed Core-backed causal interpretations, self-chosen
experimental protocols, full capability-group summaries, explicit intention
revision and private knowledge packets. External GSB advice stays untrusted;
it cannot become confirming evidence. Completed/superseded intentions are filtered
from unfinished recall without deleting their original records. No extra mandatory
model request or automatic objective is added. Every remaining GCME stage and the
unchanged complete owner specification below remain in force. See
[GCD verification](GCD_VERIFICATION.md); no live memory was accessed.

Civilization C update (2026-12-12): society/economy is now delivered as a separate
bounded source increment ([contract](SOCIETY.md)); next development is D. No GCME
feature/backlog item is removed or declared complete by C. The operator reports
Tkach updated to GCME on Pi while Nova remains Legacy for comparison; C performs
no further deployment or private-memory access. Earlier sections retain historical
statements about C being next at the time of the GCME correction.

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
| GCME-D consolidation/reflection | Scheduled bounded episodic consolidation, typed terrain facts and evidence-backed API usage procedures; explicit semantic/procedural/social writes and corrections | Broader unstructured consolidation, optional external-model reflection with dedicated budget, retention policy and diagnostics UI |
| GCME-E integration/verification | Opt-in Tkach/Nova adapter, legacy default, actual Core API tests on disposable PostgreSQL, fake external inference, migration/crash/isolation/10k-record/100-cycle tests | Approved live adoption, sustained multi-agent/provider runs, production recovery/performance evidence |

No stage is declared production-complete on these isolated results. There are no
automatic professions, goals, personalities, skill levels or rewards. A recollection
is optional historical data, including an old unresolved intention; it never creates
a new active goal. No consciousness or human-equivalence claim is made.

## Focused overnight-test correction (2026-12-12)

The operator reported assistant-role drift, empty identity/working states, 2,373
memories dominated by short-term/imported episodes, stale-coordinate recall and
repeated movement. These counts are operator evidence, not a local database inspection.
No deployed memory was opened, imported, rewritten or repaired during this task;
no Raspberry Pi deployment, agent/server restart or production migration was performed.

Code inspection confirmed five gaps:

1. The GCME system prompt did not explicitly distinguish autonomous observations
   from human chat requests. Empty migration input produced empty personal state.
2. `gcme_memory_write(kind="working"/"identity")` wrote records but did not bridge
   them into essential personal state. Free-form prose remained history, not a plan.
3. `RecallEngine.consolidate()` was never called by the autonomous cycle and could
   only copy records into episodic memory. There was no structured knowledge extraction.
4. Old position receipts re-entered recent/spontaneous context. Compaction could wrap
   current position in `data`, so runtime spatial lookup missed it. Old action receipts
   also appeared alongside current observations.
5. No bounded activity window compared repeated outcomes or movement cycles.

The source correction adds:

- An autonomous, non-chat system contract on every request, with no assigned goal
  or profession and the choice to do nothing. Missing identity scaffold stores the
  existing agent ID/name/operating mode; missing working scaffold has empty goals,
  plans and intentions. Existing personal values are retained. Historical prose and
  old abandoned intentions never automatically become active goals.
- `gcme_state_patch` merges explicitly chosen changes with optimistic version checks.
  Existing `gcme_state_write` replacement semantics remain compatible. Current working/
  identity memory writes also preserve bounded personal notes; explicit intentions
  retain IDs/status/evidence references. Superseding an intention retains its source.
  Narrative is not guessed into goals: the prompt asks the agent to save chosen plans
  through advertised tools in its existing response. Hidden reasoning is never parsed.
- One consolidation transaction at cycle start, handling at most **96** raw,
  non-archived short-term records. It retains source records/verification and creates
  durable episodes. Typed successful API observations yield historical terrain facts;
  at least two distinct successful API receipts yield an operation/argument-name
  procedure labelled **interpretation**, not a universal rule. Coordinates/versions,
  balances, permissions and prose claims are not promoted into timeless current state.
  Terrain facts are spatially indexed near their observed region; duplicate fact sets
  are merged. Unsupported old unstructured imports remain evidence, not fabricated facts.
- Fresh nearby position remains top-level independently of compaction. The last
  successfully accessed world is remembered rather than always observing `main`.
  Observation failures leave current state unknown, never substituted with remembered
  coordinates. Structured location receipts and recognizable coordinate narratives
  are excluded from **automatic** recent/recall injection, but remain manually readable
  and searchable as history. This conservative lexical filter is not a complete
  natural-language fact checker. Action receipts explicitly mark their position stale.
- A persistent window of **12** API mutation receipts. Three identical commands and
  outcomes (ignoring versions), or three repetitions of a two/three-step position cycle,
  emit **possible** no-progress/loop feedback. Distinct outcomes count as progress;
  mixed work breaks a pure movement pattern. Signals are advisory: they do not infer
  motives, alter goals, forbid movement, choose destinations or force escape. A deliberate
  patrol may ignore them. Feedback clears as recent evidence changes; no full-history
  scan or growing transcript is required.

There is no new LLM call, inference provider, HTTP API, Core migration, SQLite schema
version or memory category. The seven layers remain; episodic/semantic/procedural
records already constitute durable long-term storage. Raw short-term counts include
retained evidence: consolidation marks processed sources and adds knowledge, rather
than destructively reassigning categories. Existing byte/output/cycle budgets and
progressive tool loading still apply, including fail-closed handling of oversized
essential plans. This adds bounded prompt/metadata bytes; it is not a zero-overhead
or measured NVIDIA token-saving claim.

This extends GCME only. **Genesis A–F, including every incomplete C/D/E/F requirement,
remain intact; Civilization C remains next.** Broad reflection, retention, owner UI,
provider calibration, security/load work and sustained live acceptance are pending.
Synthetic tests verify data/context behavior, not a guarantee of live model behavior.

Verification on 2026-12-12: **144 passed** in 190.83 seconds, including **17 new
regression cases** (11 cognition/storage cases and six new actual-client cases across
Tkach/Nova). All 18 current GCME client cases passed on real disposable PostgreSQL;
no database test was skipped or replaced with SQLite. Ruff passed across the complete
source/test/tool trees. Tests retained bounded request sizes and checked exact scripted
model-call counts, restart continuity, current/unknown position handling and advisory
loop behavior. The previous local test port was unavailable; a fresh loopback-only
cluster was created for verification and stopped afterwards. No temporary HTTP server
or real inference call was needed. Original specification SHA-256 remains unchanged.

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

## Civilization D / GSB integration (2026-12-12)

D integrates the existing GCME rather than replacing it. The optional
[Social Bridge](SOCIAL_BRIDGE.md) stores external observations in the same private
GCME store as `social` / `agent_reported`, retaining endpoint, resource/author data
when supplied, timestamp and request/response hashes. It does not promote claims
to verified knowledge or update identity, working intentions or current world
position. Local social tools are added only when configured and revoked on
refresh; no model request is added by ingestion. Known social credentials join
the existing redaction set. D reuses GCME's pending Core command mechanism and
bounded context; a separate runtime journal stores counters/outcome metadata,
not a second memory engine. Local pre-dispatch budget refusal is not an ambiguous
remote mutation. All unfinished GCME stages/acceptance criteria in this document remain open;
the complete original specification is unchanged. No live memory was accessed.
