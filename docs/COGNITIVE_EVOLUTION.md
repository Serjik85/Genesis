# Cognitive architecture evolution

Review: 2026-12-12. This local GCME/GCD follow-up uses the
[cognitive audit](audit/COGNITIVE_ARCHITECTURE_AUDIT.md). It does not change Core,
Genesis API, PostgreSQL, world mechanics, model selection, deployment settings,
GSB grants or Legacy runtime. No production service or private agent memory was
accessed. The operator's reported Tkach behavior remains unverified against an
actual provider request. No diagnostic mode was built.

## Independent increments

1. **Intention awareness.** The optional `gcd` tool adds `create_intention` for
   a self-chosen summary and optional structured `target`/`premise` coordinates
   (`world_id`, `x`, `y`, optional observed `version`). It writes a private
   working-memory record and versioned working state in one SQLite transaction.
   Existing `revise_intention` may revise or remove these fields and retains
   its separate history record. The bounded GCD frame compares up to three
   open/postponed structured intentions with fresh Core position. It reports
   `target_match`, `premise_stale` and time since explicit revision when known.
   A match never changes status. Historical/free-form intentions are preserved.
2. **Metacognition.** Existing 12-action receipts provide possible movement,
   no-progress, repeated-error and gathering signals. A digest of bounded
   `/nearby` perception records whether an observation is new, changed or
   unchanged; only the digest/counter are kept in existing private SQLite
   `states`. The optional GCD frame includes this signal, used/unexplored
   capability counts, compact intention comparison and relevant past evidence.
   A newly learned scoped fact is labelled when it comes from the latest
   confirmed receipt.
   It omits activity-window warnings already sent in essential working state.
   No signal claims to know the agent's motives or the value of repetition.
3. **Experience learning.** Typed Core receipts now label historical successes
   and confirmed errors separately. Error interpretations are explicitly
   potentially temporary and non-universal. Two distinct matching confirmed
   failures can create an `unsuccessful_procedure` memory with conditions and
   source links. An indexed per-operation pointer in the same store exposes at
   most two relevant historical outcomes for the last chosen operation and
   current world. Transport uncertainty, local tool errors and GSB claims are
   not confirming Core evidence. Core's material semantics remain the source
   for implemented mechanics, not these historical observations.
4. **Capability awareness and continuity.** The frame reports available,
   explored and unexplored permitted Core tools by capability, plus optional
   GSB tool-name availability when enabled. `gcd opportunities` retains its
   compatible unexplored-only default; `include_explored=true` lists all scoped
   tools. The base GCME catalog retains already-used tools. Plans, research
   questions, hypotheses, contradictions and reflections remain explicitly
   editable via versioned `gcme_state_patch`/`gcme_state_write`; GCD experiments
   keep their existing private records and revisions. No reasoning text is
   promoted automatically into active state.

## LLM context contract

`gcme_runtime.py` still refreshes `/nearby` before each inference. Current
position stays under `current_observations.state.world.position`; target
coordinates appear only as **agent-retained targets** in `working_memory` and
optional `cognitive_development.intention_awareness`. Action receipts and
recalled memories remain historical. The GCD frame may be omitted when it does
not fit; essential identity, current observation, working state, pending
commands and activity feedback are never silently truncated. Optional GSB
schemas are added after the progressive Core catalog and remain capability
gated. `tool_choice=auto` permits no action. No extra inference or social call
is scheduled.

The increment adds bounded optional metadata: at most three intention
comparisons, two relevant outcomes, one observation signal and capability
group counts. It avoids a growing transcript or full-memory scan. A synthetic
test bounds a representative frame below 4 KiB; this is **not** a provider
token measurement. Existing byte/output/wire budgets are unchanged. Actual
Tkach provider usage needs observation after a separately approved update.

## Compatibility, verification and limits

GCME SQLite schema stays version 1. There is no migration of memory.sqlite3,
Core schema or public API. New fields live in existing `states` and private
memory `details`; older readers ignore them. Existing records, revisions,
intentions, plans, event cursors, pending commands and idempotency journals
remain. The code only calls an external model through the existing client
cycle; GSB requires a model-selected, granted `gsb_call`. This is pure Python
standard-library logic, independent of provider, OS, CPU and fixed paths.

Local CPython 3.13.18 AMD64 checks: **95** GCME/GCD/GSB/evolution tests passed
with synthetic/mock data; one Core semantics test was deselected from that
run. A separate disposable PostgreSQL 16 loopback cluster ran **36** actual
client/GCD tests, including that Core semantics test. **5** Tkach release and
Python 3.13 checks passed. The cluster was stopped and removed. Ruff
check/format passed for changed Python files. Tests cover target
match without auto-completion, voluntary repetition, repeated confirmed
errors and source links, relevant recall, explicit revision/history, question
persistence/restart, no-action, GSB availability without use, and tight
context budgeting. **ARM64 execution of this revision remains a release gate**:
older ARM64 CI runs do not validate new code. Sustained agent behavior, actual
provider context salience, observation-change quality, broad unstructured
consolidation, retention policy and production recovery remain open.

## Tkach: future separately approved update

Use the existing [Tkach release helper and staged procedure](TKACH_RPI5_GCME_UPDATE.md)
and [D/GCD/GSB preservation runbook](D_GCD_GSB_UPGRADE.md), with this exact
reviewed source revision. The source bundle must include updated
`Genesis-Agents/gcme_runtime.py` and
`sdk/src/genesis_sdk/memory/{cognition,development}.py`, plus unchanged
entrypoint, helpers, SDK and frozen Tkach lockfile required by the existing
allowlisted builder. Verify its manifest/hashes; never copy private data into
the release. Preserve Tkach's actual model, HTTPS Core origin, GSB configuration
and grants, budgets and name. The Pi is only the present deployment environment;
this code has no Pi-specific branch.

Before a future cutover, inspect the actual systemd unit privately, retain the
old release, stop **only Tkach** in an approved window, then use the reviewed
helper for a consistent SQLite backup including committed WAL. Preserve private
`.env`, `state.json`, activity/history, `runtime.sqlite3`, `gcme-backups`,
pending commands and release metadata. Keep restrictive permissions and an
encrypted off-host copy. Verify backup identity/hashes and restore into an
isolated location. Stage new source without overwriting those files. Switch
only Tkach's release binding, start the existing service and check identity,
memory counts, working intentions, pending commands and first normal cycles.
Do not trigger an extra model call for verification.

Rollback is **code-only against current private data** when the old runtime
can read schema 1 and current journal. Quiesce Tkach, restore the previous
release binding/interpreter, then verify the same identity and journal before
restart. Do not automatically restore an old snapshot over newer memory. If
data recovery is necessary, decide RPO and reconcile uncertain commands under
the existing runbook. No Core/DB rollback is part of this client-only change.

## Nova: subsequent separate plan

Nova remains Legacy. Follow its [separate migration plan](NOVA_GCME_UPGRADE_PLAN.md)
only after Tkach's separately approved adoption. First complete Nova-only
packaging, frozen Python 3.13 dependency verification, identity/pending-command
preflight, private WAL-aware backup and mock-cycle acceptance. Isolate its
release/SDK from Tkach; never copy Tkach's SQLite, identity, GSB key/grants or
budgets. GCME/GCD and optional GSB for Nova require a separate approved rollout.
Legacy receives no behavioral change from this source increment.

No push, deployment, social publication, production agent restart or database
operation is authorized by this document.
