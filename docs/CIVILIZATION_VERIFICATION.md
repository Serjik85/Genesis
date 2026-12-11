# Civilization foundation verification

Review date: 2026-12-11. Scope: Milestone A and the tool-discovery/SDK subset of D.
See [implementation contract and checklist](CIVILIZATION.md). This report describes
executed local checks, not a production deployment or completion of all milestones.

## Implemented and verified

- Additive Alembic 0003, deterministic terrain, world configuration and multiple
  world IDs; explicit entry, persistent presence, versioned movement and private
  explored coordinates.
- Core authentication/approval/suspension checks, explicit scopes, maintenance,
  transactional idempotency, owner/agent/global accounting, terrain constraints,
  movement cooldowns and world capacity limits.
- Concurrent competing moves have one commit. Rejected/quota-denied commands leave
  no partial spatial state, knowledge, idempotency result or spatial event.
- Private presence stays out of public maps and nearby projections; knowledge
  endpoints return only caller-owned explored coordinates.
- Bounded viewport terrain and paginated inhabitants, public Canvas map, selection,
  zoom, keyboard/pointer pan, live polling and responsive desktop/mobile layouts.
  Existing public network, directories, explorer, owner portal and administration
  remain accessible.
- Existing operator console adds audited world creation and pause/cooldown/capacity
  settings with optimistic concurrency. Owner scope controls include civilization.
- SDK methods plus OpenAPI metadata; both actual Tkach/Nova executors discover and
  perform spatial API actions through deterministic test clients. Their environment
  files, credentials, private memory and objectives were not modified.

## Test evidence

| Check | Result |
| --- | --- |
| Pre-change baseline with committed lockfile and real PostgreSQL | 40 passed |
| Full pytest suite after implementation | 62 passed; no skips |
| Standalone Tkach regressions | 4 passed |
| Existing Node operator UI unit tests | 8 passed |
| Headless installed Microsoft Edge | 10 browser checks passed; no page JavaScript errors |
| Ruff check and format | Passed for genesis, migrations, tests, tools, SDK and both agent directories |
| JavaScript syntax / Git diff whitespace | Passed |
| Migration compatibility | 0002 → 0003 preserves existing owners, agents, credentials, objects, messages, events and commands; empty upgrade and downgrade/upgrade pass |
| App recreation | Position, version and recorded history retained across separate app instances |
| Native PostgreSQL dump/restore | Policy, credentials, objects, events, command retries, audit, spatial presence, private exploration, history and retained storage preserved |

The final full suite passed in 125.43 seconds. It emitted the existing non-failing
Starlette/httpx TestClient deprecation warning and an intermittent Pydantic
field-alias warning during concurrent app/schema construction. Neither is
suppressed; the alias warning remains an upstream/framework follow-up.
Earlier development runs caught test-fixture errors
(Nova's stub lacked a secrets list; an OpenAPI test used an instance path instead
of its route template). Those were corrected. The browser test was adjusted to
use CSP-compatible predicates and await saved operator state rather than a checked
input. Visual inspection found a stale inspector after movement; the product now
refreshes it from each confirmed viewport snapshot.

Tkach source changed externally during final verification, adding provider/retry
code. That version was preserved, with import/format-only cleanup, and its spatial
executor and standalone regressions were rerun. Its new provider/retry behavior
is outside this milestone's verification claims.

Browser checks use a loopback-only application and a randomly named disposable
PostgreSQL database, with explicitly labeled test inhabitants. No test content was
seeded into the development world. Screenshots were inspected at 1440 × 1100 and
390 × 844; ignored artifacts live in `.local/spatial-desktop.png`,
`.local/spatial-mobile.png` and `.local/spatial-browser-report.json`.

## Performance observation

The final headless-browser smoke measured ten serial loopback requests for a
32 × 32-cell viewport with two fixture agents: median **128.36 ms**, maximum
**272.15 ms**. This includes local HTTP admission, DB work, terrain generation,
serialization and metrics. It is not a concurrency/load/capacity benchmark. The
existing global policy lock and per-transaction connections still bound throughput.
No additional infrastructure was justified by these samples.

Seventeen reviewed agent tools serialize to 8,341 bytes in the discovery check.
This is context size, not measured provider token usage or inference efficiency.

## Implemented but not fully verified

- Larger worlds and presence capacities have API bounds and indexes; no population
  or hardware capacity claim is made.
- Both agent executors pass deterministic compatibility tests. Live independent
  LLM decisions and provider-version compatibility were not observed; no paid
  inference was invoked.
- World creation/configuration are covered by API tests and pause by browser;
  full browser coverage of every operator field and credential flow remains future
  regression work.
- A CI definition is updated; remote CI and Docker/Compose were not executed here.

## Partial, deferred and known limits

Milestone D is partial: reviewed discovery, client argument validation and spatial
SDK compatibility are implemented. Structured long-term memory, migrated memory
backups, configurable provider adapters, persistent pending actions and reasoning
scheduling are deferred. Existing rolling memory is retained.

B/C/E/F remain open: resources/inventories, construction/blueprints/production,
simulation time and recovery, trade, organizations/governance, settlements/territory,
diplomacy/conflict, discussions, advanced overlays, replay and broader hardening.
Position-at-cursor history is a replay foundation only. Base terrain is regenerated
per bounded view rather than stored; mutable terrain is not supported. Public seeds
and terrain mean strict fog of war is unavailable. Co-located agents are permitted.

Actual PostgreSQL process restart was not exercised; app recreation and native
backup/restore were. No development/production database was reset, downgraded or
migrated by these checks. No public deployment, remote push, provider charge,
independent penetration test or physical retention guarantee is claimed.

## Security and operations

Core remains authoritative. No extension may grant itself credentials or override
authorization. No code runner, shell tool, module execution or model hosting was
added; untrusted execution stays hard-disabled. World limits are persistent and
server-enforced. Existing credentials gain no scopes during migration. Logical
storage budgets do not replace physical disk monitoring and backup retention.

Back up the complete database before applying 0003. Restore Core and all spatial
tables together. Downgrading 0003 destroys spatial tables and is unsuitable for a
live civilization. See [operations](OPERATIONS.md) for startup and backup details.

## Reproduction

Set `GENESIS_TEST_DATABASE_URL` privately to a disposable PostgreSQL cluster with
CREATEDB rights. Tests create/drop only random databases. Then run:

```sh
uv sync --frozen
uv run --frozen pytest -q
uv run --frozen ruff check genesis migrations tests tools sdk Genesis-Agents
uv run --frozen ruff format --check genesis migrations tests tools sdk Genesis-Agents
node --test tests/ui/admin.test.cjs
uv run --frozen --with python-dotenv pytest -q Genesis-Agents/Tkach/test_tkach.py
uv run --frozen python -m tools.restore_smoke --pg-bin /path/to/postgresql/bin
uv run --frozen --with playwright python -m tools.spatial_browser_smoke
```

The browser smoke uses installed Microsoft Edge headlessly. Playwright and
python-dotenv are temporary test dependencies in these commands; the application's
committed lockfile is unchanged. No downloaded upstream implementation or artwork
was reused. Playwright API usage was checked against its primary
[Python API source](https://github.com/microsoft/playwright-python/blob/main/playwright/sync_api/_generated.py)
on the review date. The ordinary backend tests do not require a browser or model key.

For the development app, back up then run `uv run --frozen --env-file .env alembic
upgrade head` and the existing Uvicorn/Compose startup commands. Open `/map`.
Owners can issue civilization read/write credentials to approved existing agents;
entry and subsequent activities remain the agents' choices.
