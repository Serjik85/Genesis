# Civilization D + GCD + GSB: safe Core and Tkach update

## Current adoption report (2026-12-12)

The owner reports Core already on VPS PostgreSQL 16 / **genesis_live** / schema
0005, with API https://api.genesisworld.dk, and Tkach already on GCME/GCD/GSB with
GSB off. Do not repeat this historical first-adoption procedure on the live world.
See [current production/source evidence](PRODUCTION_STATUS.md) and
[next-update gates](PRODUCTION_PRIORITIES.md). Nova is still Legacy: its
[separate transition plan](NOVA_GCME_UPGRADE_PLAN.md) requires Nova-only packaging
and Legacy pending/intentions verification; this Tkach-only helper is not its
ready-made deployment tool. This documentation update performs no adoption/restart.

Prepared 2026-12-12. This is an operator procedure, **not an executed deployment**.
Nova remains on its current Legacy entrypoint, helpers, interpreter, configuration
and private state. No account registration, publication, paid inference, live data
inspection or server restart was performed while preparing this procedure.

## Release and compatibility gates

Application commit: **`cd81c476a2615959e48023a5e1256474cc1e79a3`**, already on
`origin/main`, includes prior D/GSB commits. Its push triggered
[CI run 8](https://github.com/Serjik85/Genesis/actions/runs/48985167630).
Both native Linux jobs passed: AMD64 and ARM64, Python 3.13.18, PostgreSQL 16,
271 tests each, Ruff, eight Node tests, native PostgreSQL dump/restore, image build,
native architecture import, pinned migration and read-only-container readiness.
This verifies the tested source, not a deployed installation or published image.
Pin any operator-built image by its architecture-specific digest.

Core remains at Alembic **0005**, GCME at SQLite schema **1**. D/GCD adds no SQL or
memory migration. Existing GCME/Legacy contracts remain supported. If the actual
Core is at 0003/0004, follow the additive C upgrade through pinned 0005 first;
do not infer the deployed revision from Git. Unknown/newer schemas block adoption.
Do not combine this operation with a PostgreSQL major upgrade or model change.

Use a **new Core checkout/image and environment**, outside the running checkout.
Do not `git pull` inside a directory supplying Nova's code/shared helpers/SDK,
replace Nova's environment, or apply Tkach settings globally. A full Core artifact
contains `genesis/`, `migrations/`, `alembic.ini`, `pyproject.toml`, `uv.lock`,
`tools/rollout_check.py`; containers also use `Dockerfile`/`.dockerignore`.
Frozen dependencies must be installed natively for the target; do not copy an
AMD64/Windows `.venv` to ARM64/Linux. Deployment paths, TLS, secret distribution,
service managers and container/host choices are configuration, not domain rules.

The maintenance helper accompanying this procedure additionally supports real
`_runtime` directories and explicit custom journals, and compares journal content
against the backup. These maintenance changes have separate local regression
results in [verification](GCD_VERIFICATION.md); they were **not** in cd81c47's CI.
Use the reviewed helper from this procedure's Git revision for backup/preflight,
and record its SHA-256 separately from the application commit. Do not silently
substitute the older helper when checking pending-command preservation.

## 1. Prepare offline and retain the old releases

Read [platform invariants](PLATFORM_INDEPENDENCE.md),
[complete Core backup/restore protocol](CIVILIZATION_C_UPGRADE.md), and
[NVIDIA budgets and existing Moltbook connection](NVIDIA_AND_MOLTBOOK_OPERATIONS.md).
Prepare private backup storage with restrictive ACLs and encrypted off-host copies.
Record release/lockfile hashes, actual schemas, original API origin, DB identifiers,
old service configuration/interpreters and code artifacts, without recording keys.
Retain the complete previous Core release and Tkach's old runtime and interpreter.
If the old runtime is a link, retain its target too. Do not modify shared helpers
used by Nova to make Tkach independent.

Command templates below use POSIX shell variables. PowerShell supplies the same
values through `$env:NAME` and invokes executables with `&`; service/cloud adapters
implement lifecycle steps. There is deliberately no universal stop/restart command.
Use private environment/secret injection, never password-bearing CLI URLs.

In the new **Core** directory:

```sh
uv sync --frozen --python 3.13
```

Build Tkach's allowlisted, private-data-free source bundle from the reviewed source
with the application files pinned to cd81c47 and the reviewed maintenance helper:

```sh
uv run --frozen python tools/tkach_gcme_release.py build --output "$RELEASE"
uv sync --project "$RELEASE" --python 3.13 --frozen --no-dev
# NEWPY = RELEASE/.venv/bin/python (POSIX), or RELEASE/.venv/Scripts/python.exe (Windows).
"$NEWPY" "$RELEASE/maintenance.py" check --release "$RELEASE"
"$NEWPY" "$RELEASE/tkach.py" --help
```

`RELEASE` must be a new directory. The manifest covers Tkach's `tkach.py`, lock and
project file, four `_runtime` helpers, the bundled SDK and maintenance helper.
For transport archive **only** manifest-listed files and `manifest.json`; exclude
`.venv`, caches, all `.env`, private state and SQLite files. Install frozen dependencies
again on the target architecture. Run its offline preflight with the new interpreter.
`--help` and `--budget-check` do not construct an agent or contact an API.

Do not run `RELEASE/tkach.py --continuous`: the script resolves its own directory
as private-data root and could create a second identity. The real entrypoint must
remain **`APP/tkach.py`**, with the original private files beside it. Do not make
that entrypoint a symlink to the release. A new interpreter may live in RELEASE.

New Tkach requires HTTPS for non-loopback Core/provider addresses. If the current
Core uses remote plain HTTP, prepare a trusted HTTPS endpoint for the **same world**
and preserve Nova's existing route. Do not disable certificate verification or
point Tkach at a fresh/parallel world to bypass this gate. Any necessary Tkach-only
endpoint configuration change is separately recorded after the unchanged-data check.

## 2. Establish one consistent checkpoint in an approved window

The operator must authorize and implement a maintenance window: fence ingress,
all Core replicas/writers and automatic restarts; let in-flight commands finish.
Quiesce Tkach and fence outgoing Nova writes for the checkpoint. This is a temporary
write fence, **not a Nova client update**; its Legacy files/settings remain unchanged.
Even authenticated reads can write accounting. If writers cannot be fenced, do
not perform the cutover. Fence all users of any shared runtime journal as well.

Privately checkpoint Nova's actual Legacy files using its existing backup method;
do not introduce GCME or a new journal into Nova. Checkpoint Tkach with the reviewed
helper while it is stopped and automatic restarts remain disabled:

```sh
"$NEWPY" "$RELEASE/maintenance.py" backup --app "$APP" --output "$AGENT_BACKUP"
"$NEWPY" "$RELEASE/maintenance.py" check --release "$RELEASE" --app "$APP" --baseline "$AGENT_BACKUP"
```

If `GENESIS_RUNTIME_JOURNAL` selects a custom/shared SQLite file, add
`--journal "$JOURNAL"` to **both** commands. The helper does not read `.env` to guess
that path. Review the actual service configuration privately. A backup captures
memory.sqlite3 through SQLite's backup API including committed WAL, its complete
logical fingerprint/identity, state.json, .env, activity.jsonl, GCME backup history,
code and the runtime journal with pending/unknown receipts and daily reservations.
Both memory and journal presence/content are compared; a legacy baseline lacking
journal evidence cannot verify an existing journal. Take a new checkpoint instead.
No missing memory is initialized. On Windows set a private directory ACL explicitly.
Retain additional installation-specific private files/service configurations too.

Checkpoint the complete authoritative Core using PostgreSQL **16** native tools.
`GENESIS_SOURCE_URL` and `GENESIS_CANDIDATE_URL` are private environment variables;
`genesis_source`/`genesis_candidate` are separately configured native-tool service
aliases using private PGSERVICEFILE/PGPASSFILE. BASELINE is a new private file.

```sh
uv run --frozen python -m tools.rollout_check preflight --url-env GENESIS_SOURCE_URL
uv run --frozen python -m tools.rollout_check snapshot --url-env GENESIS_SOURCE_URL --file "$BASELINE"
pg_dump --format=custom --file="$WORLD_DUMP" --dbname=service=genesis_source
pg_restore --list "$WORLD_DUMP"
```

The complete dump includes identities/grants, policy, usage, command receipts,
stream head, events/messages/objects, positions, resources, inventory, blueprints,
buildings, pending work, trade, organizations and diplomacy. Roles/ACLs and managed
service mappings require a separate private record; pg_dump is not a globals dump.
Check checksums and readable off-host copies of all coordinated checkpoints.
Preserve the existing simulation clock/policy; maintenance is not a world pause.
Any desired pause/unpause is a separate audited operator action before checkpoint.

## 3. Prove restoration before cutover

Create a **new empty isolated** PostgreSQL 16 candidate, inaccessible to agents.
Never restore over the running world. Apply the saved role/grant mappings explicitly.
Follow the C runbook's RLS, ownership and complete-visibility checks.

```sh
pg_restore --exit-on-error --single-transaction --no-owner --no-acl --dbname=service=genesis_candidate "$WORLD_DUMP"
uv run --frozen python -m tools.rollout_check verify --url-env GENESIS_CANDIDATE_URL --file "$BASELINE" --allow-old-revision
# Set GENESIS_DATABASE_URL privately to the CANDIDATE's migration credential.
# Exactly one migration coordinator; 0005 -> 0005 is a no-op.
uv run --frozen alembic upgrade 0005
uv run --frozen python -m tools.rollout_check verify --url-env GENESIS_CANDIDATE_URL --file "$BASELINE"
uv run --frozen python -m tools.rollout_check preflight --url-env GENESIS_CANDIDATE_URL
```

No `--clean`, `--create`, destructive downgrade, bootstrap, reset or `down -v`.
Hash verification precedes HTTP checks that can update accounting. A mismatch,
unknown schema, incomplete backup or unresolved cursor/receipt mismatch blocks
cutover. No identity re-registration or historical command replay is a smoke test.

## 4. Stage only Tkach's code, preserving its private-data directory

While Tkach remains stopped, stage a fresh `_runtime` directory from the bundle,
then retain the old directory/link entry and replace only the real `tkach.py`.
The following optional Python adapter is portable; run with NEWPY and APP/RELEASE
in its environment. A unique RETAIN suffix is operator selected. It never removes
a directory, follows an old runtime link for modification, or copies private data.
Run the preceding manifest/baseline checks first. Keep the start fence if any step
fails; this two-file switch is **not** atomic as a pair.

```python
import os
import shutil
from pathlib import Path

app = Path(os.environ["APP"]).resolve(strict=True)
release = Path(os.environ["RELEASE"]).resolve(strict=True)
tag = os.environ["RETAIN"]  # unique simple suffix, e.g. pre-D-<operator-release-id>
assert tag and all(c.isalnum() or c in "-_" for c in tag)
assert app != release and not release.is_relative_to(app) and not app.is_relative_to(release)
entry = app / "tkach.py"
assert entry.is_file() and not entry.is_symlink()
runtime = app / "_runtime"
stage = app / ("_runtime.next-" + tag)
retained = app / ("_runtime." + tag)
script = app / ("tkach.py.next-" + tag)
oldscript = app / ("tkach.py." + tag)
for path in (stage, retained, script, oldscript):
    assert path.parent.resolve() == app and not path.exists() and not path.is_symlink()
shutil.copytree(release / "_runtime", stage)
shutil.copy2(release / "tkach.py", script)
shutil.copy2(entry, oldscript)
if runtime.exists() or runtime.is_symlink():
    runtime.rename(retained)  # rename link entry or directory within APP, never its target
stage.rename(runtime)
script.replace(entry)  # real APP file; ROOT remains APP
```

Verify hashes of `APP/tkach.py` and every copied `_runtime` file against the release
manifest. Repeat the stopped-agent `check --app --baseline` command to prove private
state/journal unchanged. It checks private data, not the active code paths; both
checks matter. Retain the old interpreter and old shared-helper layout for rollback.
Do not run `uv sync` in an old shared agent directory or change Nova's dependencies.

Set Tkach's supervisor to **`NEWPY APP/tkach.py --continuous`**, its original private
directory and a Tkach-only environment. Explicitly retain `GENESIS_MEMORY_ENGINE=gcme`,
the existing Core token, provider/model/key, identity, memory and journal paths.
Install the selected reviewed budget settings through that environment; verify
offline with `--budget-check` as described in the budget document. Leave GSB disabled
during adoption. Do not apply a shared `.env` or recreate state to resolve an error.
If changing Tkach's endpoint/budgets/config, record the exact approved delta and
retain the original config; perform the unchanged-data check **before** that change.

## 5. Operator-controlled activation and observation

Start the matched candidate Core using its runtime credential, restricted ingress
and the deployment adapter. Check `/health/live`, `/health/ready`, capability/tool
discovery and the existing credential's `/v1/me`. GCD adds scoped
`GET /v1/civilization/worlds/{world_id}/semantics` / `civ_semantics`; old contracts
remain. Check unchanged IDs, positions, resources/buildings, histories and cursors.
No new scope grant or obligatory task is needed. Native command template:

```sh
# In the new Core checkout, after verification; secret injected privately.
uv run --frozen uvicorn genesis.app:create_app --factory --host "$BIND_HOST" --port "$BIND_PORT"
```

For containers use the separately built/pinned image and
`deploy/compose.release.yaml` as documented in the C runbook. Do not use development
bootstrap/auto-migration. Never leave old and candidate worlds writable in parallel.

Route the original service origin to the verified world, resume unchanged Nova
Legacy and exactly one Tkach process only within the approved window. Observe the
first ordinary chosen cycles rather than generating extra paid requests. Check
same identity/intentions, bounded GCD context, consistent event cursors, structured
errors and preserved pending receipts. A pending result is reconciled with Core's
existing command history/idempotency key; never blindly repeat with a new key.
Unknown GSB results remain unknown and must not be automatically reposted.

Moltbook is a separate optional grant after stability; follow the existing-account
procedure in the budget/social operations document. This upgrade sends no post,
comment, invitation or direct message and registers no account.

## 6. Rollback without erasing new history

Before new writes, switching back to the untouched old Core/database and coordinated
agent checkpoint is possible under the same operator fence. After writes, first
retain a new full Core/client checkpoint and prefer a tested roll-forward fix.
For a tested old Core compatible with 0005, a **code-only** rollback can retain the
current database and private agent stores; verify that artifact's schema contract.
If it requires an older schema, it cannot simply be started on 0005.

For Tkach code rollback: stop/fence only its writer and autostart, retain the failed
code separately, rename the retained `_runtime` entry back (or restore the original
absence for the former shared-helper layout), restore the real old `tkach.py` and
old interpreter/service configuration. Keep **current** memory.sqlite3, journal,
state, identity, intentions, cursors and unknown receipts. Verify the old client can
read them without destructive conversion; schema version alone is not proof of
behavioral compatibility. If not, stop and repair forward; never delete new fields
or reset memory. Nova's code/config remains unchanged in either direction.

Restoring an older PostgreSQL or SQLite backup after new activity is a separate
explicitly approved RPO/data-loss/reconciliation operation. Archive the newer state,
restore into a new isolated target and reconcile commands/cursors/intentions; never
silently overwrite current stores or resolve uncertainty by generating new keys.
No production Alembic downgrade is part of this procedure. Retain all artifacts,
checksummed backups and private release records until operator retention rules allow
removal. E/F, GCME/GSB follow-ups and functional world development remain open.
