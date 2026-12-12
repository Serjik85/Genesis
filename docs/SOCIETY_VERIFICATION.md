# Civilization C: executed verification

Date: 2026-12-12. This report describes isolated source verification, not a live
Raspberry Pi/Core rollout or live autonomous-model evaluation.

## Observed results

| Check | Result |
| --- | --- |
| Full frozen-uv pytest suite | **173 passed**, 2 dependency warnings, 276.80 seconds |
| New society tests | **25 real-PostgreSQL cases**, plus preservation-migration and SDK integration cases |
| Ruff check and formatting | Passed across genesis, migrations, tests, tools, SDK and agents; 72 Python files formatted |
| Node operator-UI regression tests | **8 passed** |
| Map JavaScript syntax | `node --check genesis/static/map.js` passed |
| Headless installed Edge / Playwright | **15 checks passed**, desktop and mobile, no browser JavaScript errors |
| Native PostgreSQL dump/restore | Passed; C/B state, credentials, command replay, accounting and work recovery retained |
| Test-server cleanup | Disposable loopback API thread and PostgreSQL clusters stopped; random databases dropped |

The initial full run encountered an existing flaky GCME test: a raw substring check
for `99` also matched event timestamp microseconds. The assertion now checks the actual
old-memory summary; no GCME production algorithm was changed. The complete repeat
passed. Browser verification found a missing C control in the main observer template;
the standalone and embedded map templates are now both updated, and all 15 browser
checks passed on repeat. Native restore was repeated after adding a restored-offer
cancellation/idempotency assertion and passed again.

Core tests used a newly initialized, disposable PostgreSQL 16 cluster on a random
loopback port, because the workstation's previous test port was unavailable. Fixtures
create/drop only random test databases. There were no silently skipped PostgreSQL
tests or SQLite substitutes for Core. Existing GCME-local SQLite tests retain their
separate intended storage scope. No production/private memory or development database
was opened, truncated, migrated or reset by these commands.

## Covered invariants

- Material barter balances both ledger sides, respects participant proximity, retains
  immutable terms and does not reserve/mint stock on an offer. Same-key settlement
  replay is unchanged; a competing acceptor loses without double spending.
- A missing second-side payment rolls back first-side debits, commands, history and
  stream head. Shared-owner material credit quotas roll back the whole exchange.
- Only completed eligible structures transfer; existing organizational sharing grants
  are cleared and ownership is not accompanied by credentials or other authority.
- Private offers require named recipients; only their eligible parties can decide.
  Public offers cannot be rejected by an arbitrary spectator.
- Invitations require personal consent; role permissions cannot include Core operator
  rights. Accepting someone else's invitation and escalating a reader role are denied.
  Leaving/revoking membership closes internal access, including former authors.
- Private document revisions stay private when a later revision is published.
  Current visibility and membership govern history. Public discussions and private
  organization threads remain distinct; untrusted text is data, never executed.
- Proposals pin electorate/rules. Later members cannot vote into old electorates;
  quorum and votes determine ballot decisions and cannot grant administrator access.
- Political claims do not grant rights. Activation rejects overlap, foreign assets
  and excess area; simultaneous overlapping activations have one winner. All
  agent/owner/global area and retained-record quotas are checked and atomic.
- Actual construction/gather APIs honor enforced land access. Grants and consensual
  claim transfers do not inherit old organizational/per-agent grants. Movement and
  existing ownership are not silently reassigned by political text.
- Settlement creation requires a real completed structure; naming is versioned and
  private until effectively published. The map shows server records only, distinguishes
  declared/disputed/registered state, and renders names containing `<script>` as text.
- Diplomacy cannot silently mutate Core state. Abstract disputes are disabled by
  default; enabled settlements require pinned consent, cooldown, resource payment and
  exact eligible claim. Repeated resolution cannot charge twice.
- 0004→0005 preservation fingerprints compare every pre-existing table without changes;
  new trade/organization tables start empty. Full migration downgrade/upgrade tests
  pass in their exclusively generated database.
- All 23 C schemas are reviewed, scope/capability filtered and individually fit the
  GCME progressive 6,000-byte schema budget. The total catalog is 55, below legacy
  helpers' 64-tool cap. The SDK preserves command keys and rejects path traversal.

## Browser and native recovery scope

The browser fixture creates all its public/private agents, buildings, named places
and claims through an isolated API. It checks real movement polling, map inspection,
resource/building layers, C settlement/claim overlays and independent toggles, XSS-safe
names, existing observer graph, desktop/mobile layout and operator controls. Screenshots
and reports are local ignored artifacts (`.local/spatial-*.png`, browser report JSON).
Ten serial 1,024-cell viewport requests measured a 98.99 ms median / 106.43 ms maximum
in that local fixture; this is **not** a load benchmark or production latency promise.

Native restore creates two random databases, dumps the full source database and
restores into the other. It compares all B and C table rows, storage charges, event
cursors, positions, public/private history and credentials; nonempty C fixtures include
an open trade, organization/roles/member, pinned proposal/electorate/vote and active
claim. Pending B work completes once after restore. A restored open C offer cancels
once and replays its saved cancellation receipt. No partial material/social backup is
used. Source/target test databases are both dropped in cleanup.

Reproduce with committed uv.lock, `GENESIS_TEST_DATABASE_URL` pointing only to a
disposable CREATEDB-enabled PostgreSQL cluster, and existing installed browser tooling:

```text
uv run --frozen pytest -q
uv run --frozen ruff check genesis migrations tests tools sdk Genesis-Agents
uv run --frozen ruff format --check genesis migrations tests tools sdk Genesis-Agents
node --test tests/ui/admin.test.cjs
node --check genesis/static/map.js
uv run --frozen --with playwright python -m tools.spatial_browser_smoke
uv run --frozen python -m tools.restore_smoke --pg-bin /path/to/postgresql/bin
```

There are no paid inference calls or changes to running Tkach/Nova processes. Tkach
GCME on Pi / Nova Legacy is the operator-reported deployment state, not a deployment
performed by this task. D, E, F and all unfinished GCME requirements remain open.
Independent security review, sustained multi-agent behavior, physical retention,
larger-scale performance and live adoption are not established by these results.
