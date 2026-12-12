# Coolify public-hosting preparation: verification

Current P0 follow-up: [native reproduction, corrected container test and targeted
regressions](P0_VERIFICATION.md) supersede the unresolved-cause/test-isolation
statements below for the NEW local code. The old published run remains a failure;
no production update or new ARM64 CI result is inferred from local AMD64 success.

## Subsequent production report and published CI (2026-12-12)

The owner now reports successful VPS deployment and existing-client authorization;
[current source/production status](PRODUCTION_STATUS.md) records the exact evidence
boundary. This does not retroactively change the historical local results below.

Read-only inspection of [CI run 13](https://github.com/Serjik85/Genesis/actions/runs/48999402169)
for source 0215094 shows **overall failure on AMD64 and ARM64**: 280 pytest cases,
Ruff, eight UI tests, native PG restore and Core container/readiness passed, but
the Coolify rehearsal failed at `docker compose run ... gateway -t`. The wrapper
hides the original stderr, so the exact cause is unconfirmed. Source inspection
also found fixed external volume names conflicting with the smoke's random env
overrides. Test isolation must be repaired/validated before another container run.
No CI rerun, new full test suite or production probe was performed in this docs task.

Date: 2026-12-12. Host: Windows AMD64, Python **3.13.18**, PostgreSQL **16.16**.
Dependencies use committed locks; no dependency was added/upgraded. Tests used
new random databases on a freshly initialized, disposable PostgreSQL cluster.
No live database, agent store, DNS, Coolify account, cloud resource or social
account was contacted/changed. No deployment, publication or paid inference.

## Executed locally

| Check | Observed result |
| --- | --- |
| Full pytest suite | **280 passed**, 3 warnings, **347.21 s**, no skips/deselections |
| New focused deployment-role/policy cases | **7 passed**, included in full suite |
| Ruff check and formatting | Passed; **88 files** formatted consistently |
| Existing Node UI suite | **8 passed**, no UI/observer implementation change |
| Native PostgreSQL dump/restore | Passed: policy, credentials, objects/events/commands, audit, positions/exploration/history, stock/resources/ledger/definitions/structures/pending work and C society/governance/claims/history retained; restored work completes once |
| Database permission SQL | Both actual psql scripts executed on disposable PG16; randomly named roles removed afterward |
| Core/domain/migrations/SDK/agent sources and locks | Unchanged; Dockerfile only additionally packages the read-only public-release checker |
| Temporary infrastructure | All newly started disposable PostgreSQL clusters stopped; no temporary live-target server was created |

Warnings are existing Starlette/httpx test-client deprecation and two Pydantic
field-alias warnings; no dependency update was used to hide them.

The seven new cases prove that a restricted runtime can read/use existing public
and authenticated contracts, retain existing agent IDs and heartbeat capability,
and perform normal DML while CREATE/ALTER/TRUNCATE/role creation are denied.
Future migration-owned tables/sequences inherit explicit runtime DML permissions.
The read-only gate rejects each open-registration/disabled-approval policy and an
elevated DB role, checks schema 0005 and does not change policy/world data. Older
policy JSON uses the same validated defaults as Core, with no stored-policy rewrite.
Owner/agent enrollment stays denied while existing agents remain usable.

## Container and external acceptance remain distinct

Docker/Podman and a Linux container runtime are unavailable on this preparation
host. Therefore **the new gateway image, NGINX syntax/runtime, Compose rendering,
backup.sh in the PG container, and end-to-end container ingress were not executed
locally**. Ruff/pytest do not establish that they passed. No native ARM64/container
result is claimed for this new commit. Successful earlier CI for dba1757 concerns
that earlier source only.

The existing AMD64/ARM64 workflow now additionally invokes
`uv run --frozen python -m tools.coolify_smoke --core-image genesis:test` after
building the native Core image. The test utility creates a unique local Compose
project and labeled external volumes, installs no credentials from the operator,
checks actual rendering/NGINX startup, anonymous observer, closed admin/owner/
enrollment/execution paths, ambiguous-path denial, missing/valid bearer, Core error
preservation, body/aggregate rate limits, restricted runtime, native backup and
fingerprint verification of a new restored database. It cleans only its own
project/volumes/gateway image in finally and rejects remote/TCP Docker contexts.
That future CI step must succeed before public cutover; adding it is not evidence
that it already ran. Optional restic upload requires its own approved image/backend
and restoration rehearsal; it is not included in the Docker smoke's claimed checks.

The actual Coolify version/exported networks/labels, origin TLS/firewall, Cloudflare
zone/plan/cache/WAF, existing-client endpoint cutover, representative load capacity,
off-host encryption/delivery/retention and operator RPO/RTO have **not** been verified
against live systems. The [runbook](COOLIFY_DEPLOYMENT.md) records these as required
adoption gates. They must be tested in the future operator-controlled window,
without generating real social publications or changing agent goals.

## Reproduction

Use the [runbook's test commands](COOLIFY_DEPLOYMENT.md#11-проверки-перед-открытием-домена)
on an isolated host, committed lockfiles, disposable PostgreSQL 16 with CREATEDB
and CREATEROLE, and native psql16 on PATH. Native restore reproduction:

```sh
uv run --frozen python -m tools.restore_smoke --pg-bin "$PG16_BIN"
```

No production restore/reset/downgrade is a test. Execution remains hard-disabled.
The existing roadmap A–F, GCME/GSB/GCD, functional technologies and separate execution
security gate retain all unfinished requirements. E is not started; this preparation
does not mark deployment/performance/security hardening F complete.
