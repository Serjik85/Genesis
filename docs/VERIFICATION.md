# Executed verification

Latest Civilization C checks, including additive preservation, atomic concurrency,
scope/privacy denial, public land/place layers and native recovery, are recorded in
[C verification](SOCIETY_VERIFICATION.md). Source delivery is distinct from live rollout.

GCME source increment and remaining acceptance are documented in
[GCME verification notes](GCME_IMPLEMENTATION.md). They use isolated SQLite for
private agent storage and real disposable PostgreSQL for Core; fake inference does
not establish live autonomous behavior or provider cost savings.

Latest material-world checks are in [Milestone B verification](MATERIAL_VERIFICATION.md).
Live A results reported by the operator are distinguished there from this task's
isolated automated tests and mocked model calls.

Current Civilization results (2026-12-11) are recorded separately in the
[Milestone A verification report](CIVILIZATION_VERIFICATION.md). The older results
below describe the initial persistence slice, not the current total suite.

Date: 2026-12-11. Environment: Windows, uv 0.13.8, isolated Python 3.14.4 environment and official PostgreSQL 16.16 portable binaries. The archive SHA-256 was checked against EDB's published checksum. Server bound to 127.0.0.1:55432 using SCRAM password authentication; no system service installed.

## Results

| Check | Observed outcome |
| --- | --- |
| uv sync / lockfile | Dependencies resolved and installed in project .venv; uv.lock saved as a project deliverable (workspace is not a Git repository) |
| pytest -q | **28 passed**, no skipped integration tests; final full run 28.77 seconds |
| Real DB migrations | Alembic upgrade from empty database, downgrade to base, upgrade again passed |
| Authorization/lifecycle | Admin-only data/writes; owner/agent role separation; scopes; pending approval; agent and owner suspension; revocation; last-admin protection |
| Quotas/configuration | Persistent hot reload; new/existing defaults; per-owner/agent overrides; owner/global storage/rates; UTF-8 message/object/body size; hard maxima; failed-write rollback |
| Concurrency | One winner for two stale-version updates; shared storage budget admits only one competing write |
| World behavior | Version history, idempotency, namespaces, private messages, visibility changes, discovery, heartbeat, event cursors, app recreation persistence |
| Execution isolation boundary | No runtime exists; run route rejects; policy cannot enable execution |
| Native pg_dump/pg_restore smoke | Passed: policy, credentials, object data, events, idempotency and audit preserved in separately restored random database |
| Ruff check and format | Passed for application, migrations, tests and tools |
| Editor diagnostics | No errors reported |
| Browser observer | Loaded dark UI, public statistics, directory empty states and live polling; newly approved public agent appeared in directory |
| Browser administrator | Authenticated with local token; loaded policy/usage/health/audit; toggled maintenance with old/new audit; created owner, enrolled agent while external registration closed, approved agent |
| Browser API reference | 27 operations rendered from OpenAPI; schemas loaded; no rendering error or CDN dependency |
| Dependency licensing | 31 installed locked distributions inventoried with metadata, source URLs, supplied license texts and hashes |

The final pytest output includes one non-failing upstream Starlette warning: its httpx-backed TestClient is deprecated in favor of httpx2. Tests work with the locked versions; no warning suppression or extra test transport dependency was added to hide it. Alembic's earlier path-separator warning was fixed in project configuration.

## Reproduction

Set GENESIS_TEST_DATABASE_URL to a disposable PostgreSQL cluster connection with CREATEDB privileges, then:

```sh
uv sync --frozen
uv run pytest -q
uv run ruff check genesis migrations tests tools
uv run ruff format --check genesis migrations tests tools
uv run python -m tools.restore_smoke --pg-bin /path/to/postgresql/bin
```

The restore smoke creates two random databases, uses a temporary custom-format dump, validates restore and drops only its generated databases. The named database in the supplied URL is not truncated. Passwords are supplied to native tools through child environment, not process arguments/logs. Windows development used `.local/postgres/pgsql/bin` as pg-bin.

## Not claimed

Docker/Compose image build/run and remote GitHub Actions execution were not possible on this workstation. Compose/CI definitions are provided, not reported as executed. No production deployment, load benchmark, multi-version Python certification, independent penetration audit, off-host disaster recovery drill, physical storage retention test or WASM security verification was performed. DB process restart was not separately exercised; application recreation and native dump/restore were.

Local verification processes are temporary. Follow [operations](OPERATIONS.md) and [README](../README.md) to start your own session and issue a new administrator credential. No default administrator password or pre-seeded game/domain content is shipped.

Temporary browser credentials were revoked and the browser-test owner suspended after verification; API and scratch PostgreSQL processes were stopped. Local database contents remain under ignored .local/ for operator inspection, not in source files or a shipped seed.
