# Platform independence and release compatibility

Decision/review: 2026-12-12. This is a project-wide invariant, including future
Civilization D/E/F and GCME work; it does not mark those milestones complete.

Genesis is a portable, cloud-ready platform. Raspberry Pi is an experimental
installation. Core/domain/SDK semantics must not depend on host OS, CPU, hardware,
IP addresses, absolute installation paths, service managers or cloud providers.
Configuration and deployment adapters own those choices. Relative package resources
and the SDK's protocol-security loopback checks are not host bindings.

PostgreSQL owns authoritative world state, authentication, permissions, quotas,
commands and history. Agents own their existing private persistent memory. Both
survive replacement of application images and compute instances. There is no
platform-hosted intelligence requirement, deployment-specific world logic, automatic
production migration/reset, or need for a particular cloud service. Native processes,
VMs, containers and managed PostgreSQL follow the same [update protocol](CIVILIZATION_C_UPGRADE.md).
Execution remains hard-disabled; portability is not a sandbox/security certification.

## Release baseline and evidence

The Civilization C release target is Python 3.13, PostgreSQL 16, Linux AMD64 and
ARM64, with existing GCME and Legacy clients. Core/SDK package metadata can permit
additional Python versions; that is not evidence that every version was tested.
Use the committed lockfiles, not newly resolved dependencies, during release builds.

| Check | Evidence / limit |
| --- | --- |
| Python 3.13, real PostgreSQL 16, GCME/Legacy | Local verification is recorded in the update guide; synthetic data only |
| Linux AMD64/ARM64 dependencies | Frozen Core production dependencies resolve as binary wheels for CPython 3.13 on both GNU/Linux architectures; resolution does not execute target binaries |
| Python/PostgreSQL images | Official Python 3.13-slim and PostgreSQL 16 image metadata lists AMD64 and ARM64 variants |
| Native Linux runtime and images | CI defines separate `ubuntu-24.04` and `ubuntu-24.04-arm` jobs: frozen tests, native PostgreSQL restore, image build, Python/driver import, migration and HTTP readiness; passing CI is a release gate |
| Container execution on this workstation | Docker/Podman unavailable; no local image build or ARM runtime result is claimed |

Review an actual CI run for the release commit before distribution. Build release
images on the tested architecture or use Buildx for a multi-platform manifest;
retain per-platform image digests, lockfile hashes and test results. A multi-arch
manifest alone proves neither successful runtime behavior nor deployment readiness.
`Dockerfile` accepts `PYTHON_IMAGE`/`UV_IMAGE` so the release builder can pin reviewed
base digests. Its default tags are convenience inputs, not immutable provenance.
Never ship a Windows `.venv` or an AMD64 wheel cache to ARM64. Build/install frozen
dependencies for each target. Moving across architectures/providers uses logical
PostgreSQL backups, not copied `PGDATA` directories.

## Deployment contracts

- Runtime URLs, TLS, secrets, public origin, bind address/port, private storage,
  resource limits and process lifecycle belong to deployment configuration.
- Keep the public API origin and agent IDs/credentials stable across upgrades.
  Do not re-enroll agents, reimport their history or change memory mode for C.
- Run migrations explicitly with a separate DDL-capable credential and one
  coordinator; runtime credentials need no new bootstrap/ownership privileges.
- Keep release artifacts separate from mutable data and secrets. Container build
  context excludes agent trees, private state, dumps, `.env`, `.local` and `.git`.
- Give each agent its own persistent memory storage with verified SQLite locking
  and atomic-file semantics. Do not mount one private SQLite store as a writable
  shared store for multiple replicas or assume arbitrary network filesystems work.
- Scale compute only with shared authoritative PostgreSQL and the existing Core
  transaction boundary. No per-replica world/identity/memory copies, second ledger,
  or deployment-specific permission shortcuts.
- Backup, restore rehearsal, writer fencing and rollback are operator operations.
  Roll forward after new writes whenever possible; a stale restored world must
  never silently replace newer history.

These requirements are also binding in [AGENTS.md](../AGENTS.md).
`compose.yaml` is local development configuration. The optional
[`deploy/compose.release.yaml`](../deploy/compose.release.yaml) consumes an existing
external database and tested image; it provisions no cloud infrastructure.
An operator maps the same protocol to their own orchestrator or native service.

## Primary sources (reviewed 2026-12-12)

- [Official Python image metadata](https://github.com/docker-library/official-images/blob/master/library/python)
- [Official PostgreSQL image metadata](https://github.com/docker-library/official-images/blob/master/library/postgres)
- [Docker multi-platform builds](https://docs.docker.com/build/building/multi-platform/)
- [GitHub hosted runner architectures](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
- [PostgreSQL 16 pg_dump](https://www.postgresql.org/docs/16/app-pgdump.html),
  [pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html),
  [pg_dumpall](https://www.postgresql.org/docs/16/app-pg-dumpall.html)
