# P0 verification — 2026-12-12

Bounded implementation only; [operator handoff](P0_RELEASE.md). Production was not
contacted, deployed, inspected or changed. No agent/private memory/provider/social
operation occurred. No Core/domain/SDK/agent/migration/dependency-lock change.

| Check | Evidence |
| --- | --- |
| Targeted regression suite on Windows AMD64 / Python 3.13.18 / disposable PostgreSQL 16 | **34 passed**, one existing dependency warning, 23.33 s; P0, public-release privileges, rollout preservation and Tkach backup regressions |
| Final P0 subset after inventory-output refinement | **16 passed**, 7.60 s; no skips; fresh isolated PG cluster stopped afterward |
| Ruff check + format | Passed for the repository; **91 files** formatted consistently |
| Native Linux AMD64 Core image | Built with committed frozen lock and Python 3.13.18; no new dependencies |
| Exact baseline gateway failure reproduction | Original 0215094 Compose, new disposable Docker Engine, no production-named volumes: `external volume "genesis_world_data" not found`, exit 1 **before NGINX** |
| Corrected container rehearsal | Passed: rendered/frozen resource guards, NGINX syntax/startup, anonymous observer, protected agent routes, blocked admin/enrollment, original Core errors, 413/429, restricted DB role, standalone inventory, explicit genesis_live backup and complete restored-world fingerprint |
| Native shell backup regression | Explicit random target rather than POSTGRES_DB/PGDATABASE, wrong/missing/DSN target refusal, injected PGSERVICE ignored, checksum and whole-PG16 restore with material inventory/structure and organization state retained |
| Denial tests | Production volume/shared network/host namespace/socket/public-port/foreign DB/env/config rejection; failed validation cannot call run/up/down/create/build; cleanup refuses production/preexisting/relabelled volumes |
| Secret-output fixtures | No environment values, SQL/DSN/bearer credentials, unsafe auth labels or Cmd/Args in diagnostic output; public routes, image/container IDs and mount mappings remain usable |

The 34-case run was selected because this package changes only operational tools,
deployment configuration and documentation. No repeat of the entire 280-case suite
was needed after unchanged Core invariants had relevant preservation/permission
coverage and the native end-to-end Docker release gate passed. No false full-suite
or native ARM64 success is claimed for this new commit.

The test host initially had no Docker Engine. A temporary Alpine Linux 3.22.8 WSL2
distribution was imported **under the workspace**, using the official rootfs and
matching SHA-256. Docker Engine 28.3.3 / Compose 2.36.2 were installed only in that
disposable test distribution. No Windows feature/production service was reconfigured.
It used its own Unix socket, images, random test networks/volumes and synthetic
credentials; not the Contabo daemon. Existing upstream NGINX writable-temp fixes
were fast-forwarded from origin and preserved. Cleanup evidence is recorded below
after stopping this temporary environment.

Final cleanup: Docker reported **no containers and no volumes**; only its built-in
bridge/host/none networks remained. The task-owned daemon shut down gracefully.
Only the UUID-named temporary WSL distribution under the checked workspace path
was terminated/unregistered; no other daemon/distribution or production resource
was selected. Native PostgreSQL test clusters were stopped in their helpers' finally.

## Limits and release boundary

- The old published CI run 13 remains a historical failure; it was not rerun or
  relabelled green. Corrected local native Docker evidence is separate.
- Native ARM64 needs the existing CI after a safe push; AMD64 local evidence is
  not an ARM64 claim. No new services or project dependencies were introduced.
- Real Coolify networks/env_file/build metadata/image layers, Cloudflare routes,
  off-host delivery/retention and production backup contents still require the
  operator's private checks. Inventory does not evaluate arbitrary proxy policies
  or certify absence of secrets in layers; no such claim is made.
- The working production deployment revision and auto-deploy state were not read.
  A GitHub-only workflow review cannot rule out a Coolify webhook, therefore
  **no push** is performed. Changes stop at a local commit and an ops-only bundle.
- GSB/Moltbook for Tkach → Nova update/equivalent capabilities → external autonomous
  agents is the next priority order only. None is activated here; Observer/Time
  Machine and broad E/F work remain deferred with all requirements preserved.
