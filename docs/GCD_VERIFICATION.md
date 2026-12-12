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
| Native Linux AMD64/ARM64 CI for cd81c47 | Subsequently executed by its approved push: both jobs succeeded, 271 tests each; see the dated CI record below |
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

## Approved push CI and operational preparation (2026-12-12)

`origin/main` was verified at `cd81c476a2615959e48023a5e1256474cc1e79a3`.
Its push-triggered [Tests run 8](https://github.com/Serjik85/Genesis/actions/runs/48985167630)
completed with conclusion **success**, not merely queued or inferred from local tests.

| Native target | Evidence |
| --- | --- |
| Linux AMD64, Python 3.13.18, PostgreSQL 16 | [Job 150666843408](https://github.com/Serjik85/Genesis/actions/runs/48985167630/job/150666843408): 271 passed, 75.68 s; all job steps succeeded |
| Linux ARM64, Python 3.13.18, PostgreSQL 16 | [Job 150666843678](https://github.com/Serjik85/Genesis/actions/runs/48985167630/job/150666843678): 271 passed, 125.58 s; all job steps succeeded |

Both jobs passed frozen dependency installation, Ruff check/format, eight Node
tests, native dump/restore, Docker build/import on the runner's native architecture,
migration 0005/preflight and HTTP readiness from a read-only container. No image
registry publication, live deployment, authenticated Moltbook call or inference was
performed. Existing dependency warnings did not fail CI; no lock was upgraded.

Subsequent operational changes are **separate from that CI commit**:

- Maintenance helper: runtime-directory backup, explicit custom/shared journal,
  journal-content/presence checkpoint comparison and legacy-evidence refusal.
  Focused local Python 3.13.18 regression suite: **4 passed**; disposable PostgreSQL
  cluster stopped afterward. Ruff check and formatting passed for all 85 files.
- Fresh Tkach-only frozen dependency installation under Python 3.13.18 succeeded;
  bundle AST/compile, imports and synthetic GCME identity preflight passed.
- Both supplied budget profiles: all nine scope limits pass the offline one-agent
  720-cycle/day arithmetic check. No real API request, billing estimate or SLA claim.
- Documented Python staging adapter and code-only rollback rehearsed on synthetic
  absent/directory-runtime installations; installed source hashes and complete
  memory/private-state/pending-journal fingerprints matched before/after.
- Local `.local/releases/tkach-d-gcd-gsb.zip`: 23 entries, only 22 manifest files
  plus manifest.json, no private data, caches or environment. Runtime source is
  cd81c47; maintenance helper is the separately tested version above.
  Archive SHA-256: `3c8521500a066bea903ca49429e869c60df117b1fe5f1bad37ee6a7b022c9418`.
  Maintenance SHA-256: `06fd32c8a69302a5e0947149e556841b511c75d2bed6942c33bbea07d8754215`.
  These identify this local artifact; a rebuild may have a different ZIP hash.

The current [safe update procedure](D_GCD_GSB_UPGRADE.md) keeps Nova Legacy and
preserves the world/agent stores. [NVIDIA/Moltbook operations](NVIDIA_AND_MOLTBOOK_OPERATIONS.md)
records primary-source review and optional configuration, without live operations.
New maintenance changes have local evidence above, **not** native two-architecture
CI evidence until their own commit is pushed/tested. Application CI remains pinned
to cd81c47. All unfinished GCME/GSB/D requirements and E/F remain open.

## Coverage and limits (application source)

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
