# GCD continuation of Civilization D: final verification

Date: 2026-12-12. Host: Windows AMD64, CPython **3.13.18**, PostgreSQL **16.16**.
Dependencies use existing committed locks; no dependency was added/upgraded.
All Core database, migration and concurrency cases ran against real isolated
PostgreSQL databases, not SQLite replacements. Client memory/journal SQLite
cases use newly created synthetic stores only.

| Check | Final observed result |
| --- | --- |
| Complete final source test suite, after all code/test changes | **271 passed**, 1 dependency warning, **313.33 seconds**, no skips/deselections |
| GCD focused cases before final full run | **14 passed**, including resource/global experiments and unstructured-intention preservation; all included in the final suite |
| Actual Tkach/Nova GCD experiment → Core rejection → evaluation → autonomous cycle | Passed for both clients, one chosen inference, no additional model call |
| Ruff check and formatting | Passed; 85 files checked by formatter |
| Existing Node operator UI suite | **8 passed**; no observer/UI/E implementation changes |
| Native PostgreSQL dump/restore | Passed: identity/credentials, objects/events/commands, positions/exploration, inventory/ledger/definitions/structures/pending work and C organizations/governance/claims/history retained; work completion and command replay remain exactly once |
| Original GCME specification | SHA-256 unchanged: `47c3de8350e9f00df3f9acc59f6305f182d80d216ba0bb9ab03a3d8361cecf44` |
| GSB source, migration files and dependency locks | Unchanged |
| Temporary test infrastructure | All newly started disposable PostgreSQL clusters stopped; fixtures/restore tools drop only generated databases |
| Native Linux AMD64/ARM64 CI for this GCD commit | Not executed here; the existing two-architecture workflow is retained. Local Windows success is not a native ARM/container result |
| Live agents/private data/provider/Moltbook deployment | Not accessed or changed; no real inference, registration, publication or messaging |

The final complete run supersedes earlier focused and intermediate runs. An
intermediate full run exposed an obsolete C assertion requiring exactly 55 tools;
the additive semantics endpoint makes 56, while all 23 C tools remain present and
scope-filtered. The assertion now checks 56 plus the new reviewed tool. Integration
verification also caught an early-category truncation that could hide society;
the optional GCD frame now includes every currently available category. A test
fixture's guessed entry-tool name was replaced by discovery of the actual reviewed
entry operation. These corrections were included before the final complete run.
The final warning is the existing Starlette/httpx test-client deprecation; no
dependency upgrade was made to suppress it.

## Coverage and limits

- World Semantics: unauthenticated and insufficient-scope denial, missing world,
  bounded pagination, current catalog composition/rules, explicit implemented
  consumption/recipe/structure effects vs unsupported needs/benefits, unchanged
  older material response shape. No private definition data is added to metadata.
- Repetition: alternating coordinate loop, four continued gathers with varying
  remaining stock, known repeated Core error codes. Feedback is advisory and does
  not mutate chosen goals or prevent deliberately continuing a valid action.
- Causal evidence: confirmed receipt sources, operation/world/input scope,
  interpretation status/confidence, deduplicated stable rules and preserved
  original varying counters. Unknown/local failures and external claims do not
  become world confirmation.
- Experiments: self-chosen question/hypothesis, no implicit action execution,
  supports/contradicts, protocol association before dispatch, old/wrong-world/
  paused/unknown/external evidence rejection, version conflict and history retention.
  Global document APIs use explicit null spatial scope. This is a bounded typed
  protocol mechanism, not a proof of general scientific or causal intelligence.
- Reflection/intention continuity: explicit current versioned revision preserves
  other plans/goals and original memory; resolved intentions are not recalled as
  unfinished after restart. Existing unstructured intention formats are retained
  without conversion or reflection/recall failure. Historical sources stay readable.
- Discovery/exchange: current scoped catalog, C capability visibility, revocation,
  optional fresh-inventory read vs labelled historical/unknown snapshot, private
  chosen knowledge packet, no automatic publication, no external-advice promotion.
- Context/cost: optional development context drops before essential identity/goals;
  both clients' budget-check paths instantiate no client. Default 120-second
  planning gives 720 cycles/day and reports the default shortfall. Explicitly
  configured sufficient limits pass the arithmetic check. Request/token daily
  reservations roll back together on refusal; neither quota nor money is increased.
- Regressions: existing GCME/GSB, private backup/WAL/identity/intentions, malformed
  tools, Core permission/quota/concurrency, B/C persistence, SDK and Python 3.13
  syntax tests remain in the full final run.

The metadata endpoint is additive on Core schema 0005; GCME schema remains 1.
There is no SQL migration, live memory repair or deployment. Behavioral improvement
in real autonomous agents, tokenizer/cost calibration, richer research metrics,
broader unstructured consolidation/retention, GSB DM/live acceptance, safe code
execution, observer E and hardening F remain explicitly pending in the roadmap.

## Reproduction on an isolated test host

```sh
uv sync --frozen --python 3.13
# Privately supply GENESIS_TEST_DATABASE_URL for a disposable PostgreSQL 16 cluster with CREATEDB.
uv run --frozen pytest -q
uv run --frozen ruff check genesis migrations tests tools sdk Genesis-Agents
uv run --frozen ruff format --check genesis migrations tests tools sdk Genesis-Agents
node --test tests/ui/admin.test.cjs
uv run --frozen python -m tools.restore_smoke --pg-bin "$PG16_BIN"
```

Fixture databases have random names; never point test infrastructure at the live
installation or run a bootstrap/reset there. Read [GCD contract/adoption](COGNITIVE_DEVELOPMENT.md)
and [operations](OPERATIONS.md) before separately approving any source rollout.
