# Civilization D / GSB: executed verification

Date: 2026-12-12. Host: Windows AMD64, CPython **3.13.18**, real disposable
PostgreSQL **16.16**. Frozen Core dependencies and the existing Tkach locked
dotenv dependency were used; no dependency lockfile was changed. All Core tests
used random fixture databases, never SQLite substitutes or the development DB.

| Check | Observed result |
| --- | --- |
| Full source suite | **244 passed**, 3 dependency warnings, 291.39 seconds; no skipped tests |
| Final D/GSB/GCME/packaging/syntax regression selection | **91 passed**, 47.60 seconds; includes Core-repeat/pre-dispatch, independent-adapter and restart identity-binding cases added after full-suite collection, plus final evidence deduplication/search |
| Final external-evidence deduplication/search regression selection | **38 passed**, 0.74 seconds, after making retrieval timestamps independent of memory fingerprints and indexing bounded topic summaries |
| Ruff check and formatting | Passed across Core, migrations, tests, tools, SDK and both agents; 82 files |
| Operator UI tests | **8 passed**; no UI/source changes or E implementation |
| Temporary cluster cleanup | Eight newly initialized clusters stopped; fixtures drop only their generated databases |
| Actual D AMD64/ARM64 Linux CI | Configured workflow retained; **not executed for this local D commit**; previous C results are not D evidence |
| Live provider/Moltbook/account/Pi acceptance | **Not performed**; prohibited by this task |

The full run preceded the final small client-recovery and evidence-deduplication
changes. Their affected modules were covered by the final selections above; this
report does not claim that a single final full-suite run collected every added case.
Warnings are existing FastAPI/Starlette/Pydantic dependency notices; no packages
were upgraded to silence them.

## Coverage

- Both actual agent sources: discovery/schema caching with fresh scope checks,
  invalid calls, strict provider endpoint configuration, malformed completion
  envelopes, fake-transport retries charged before each actual attempt, token
  reservations, daily persistence and restart refusal of a foreign Core identity
  before reusing private state. Existing GCME event ingestion, context
  limits, self-chosen goals, autonomous continuity and uncertain commands remain
  covered. No additional inference pass is introduced by social tools/ingestion.
- Legacy Core writes: chosen arguments/key saved before dispatch; unknown result
  survives restart, reworded unsafe retries blocked, known rejection cleared,
  local preflight refusal not misclassified as a remote mutation, legitimate
  confirmed repeated commands allowed. Original private memory/goals retained.
- Social adapter: reviewed route shapes, strict parameter/field validation,
  fixed credential origin, arbitrary URL/header/path escape denial, disabled
  defaults, capability revocation, absent registration/DM/minting/execute tools,
  host-side audience/app-key identity verification without Core login.
- Injection/disclosure: adversarial external role/instruction/secret fixtures,
  untrusted source/hash/time provenance, current intentions unchanged, known-key
  and common encoding rejection, credential/identity isolation, no automatic
  external URL fetching, memory export or public fallback. These are targeted
  regressions, not a proof of universal DLP or prompt-injection immunity.
- Persistence/limits: owner/global concurrent reservation has exactly three
  winners at capacity three; 429 cooldown survives restart; ambiguous remote
  results/redirects retain uncertainty; normalized duplicate social content is
  suppressed; repeated identical external observations do not inflate GCME.
- Packaging/backup: Tkach-only source allowlist, Python 3.13 syntax, manifest
  integrity, no Nova/Core/private payload inclusion, committed SQLite WAL,
  historical memory revisions, identity/intentions and pending runtime receipts
  retained through a consistent backup. Unrelated memory DB cannot become a journal.
- Full Core suite: existing access denial, atomic trade/material/governance,
  concurrency, quotas, schema preservation and SDK behavior remain passing.
  Core/API/schema and authoritative world data were not changed by D.

## Reproduction

On an isolated test host with disposable PostgreSQL 16 and CREATEDB rights:

```sh
uv sync --frozen --python 3.13
# Privately configure GENESIS_TEST_DATABASE_URL for a disposable cluster only.
uv run --frozen pytest -q
uv run --frozen ruff check genesis migrations tests tools sdk Genesis-Agents
uv run --frozen ruff format --check genesis migrations tests tools sdk Genesis-Agents
node --test tests/ui/admin.test.cjs
```

The focused additions are `tests/test_agent_session.py`, `tests/test_social_bridge.py`
and the added GCME/backup cases. Private client SQLite tests do not justify skipping
PostgreSQL Core tests. No test creates a live social account, sends a real message
or invokes a model. Official documentation was read via credential-free GET only;
`messaging.md` returned HTTP 404. See [review and limitations](SOCIAL_BRIDGE.md).

Deployment acceptance, current authenticated DM contracts, broader adversarial/load
verification, remaining cognitive features and E/F stay explicitly pending. This
report does not authorize or perform any deployment or expansion into E.
