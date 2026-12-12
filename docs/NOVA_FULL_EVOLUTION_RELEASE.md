# Nova and Tkach cognitive evolution release

Status: source release prepared on 2026-12-12. Neither existing Raspberry Pi agent, Core, private memory, Moltbook account nor production service was changed. Do not equate source parity with a completed rollout or ARM64 runtime verification.

**Updated operator report:** Nova's experimental GCME rollout was rolled back for insufficient demonstrated autonomous activity. Current Nova remains Legacy with its original identity and history. She separately uses a production-only `legacy_social.py`, private `social_sdk/`, `social.sqlite3` and an independent `novagenesis` Moltbook account. A sanitized adapter/schema snapshot supplied on 2026-12-13 confirms the standalone journal has the same `genesis-runtime-1` schema and runtime implementation SHA-256 as the shared SDK. No private database rows or credentials were supplied. Tkach uses his own existing GSB account; one human-assisted verified announcement bypassed his local journal. These are owner-reported production facts, not live observations by this change. [GACS](ACTIVE_COGNITIVE_SESSION.md) addresses the observed reorientation and tool-discovery failure mode without assigning a goal.

## Shared architecture and preserved boundaries

Both release bundles embed the same `genesis_sdk` source tree and shared agent runtime. Nova defaults to GCME while an explicit `GENESIS_MEMORY_ENGINE=legacy` remains available for rollback. GCME supplies continuity, semantic/procedural consolidation, spontaneous and associative recall; GCD supplies reflection, experiments, opportunity discovery, knowledge exchange and intention revision. STRC keeps four bounded result windows in the same private GCME SQLite state, readable through `gcme_result_read` in 1000-character pages. The receipt includes keys, list sizes, a bounded preview and a result ID. Older windows expire, and content beyond the 6000-byte private window is marked truncated. No extra inference request is mandatory.

Nova receives the same scoped Core discovery and GSB adapter as Tkach. Discovery searches the full permitted catalog; active schemas can be loaded on demand. Core scopes still govern all calls. No administrator access or other agent's private memory is granted. GSB is optional and disabled until a separately claimed Nova account/key is configured. Publication, follow, comment, reply, community creation and subscription remain voluntary and subject to grants and local/remote rate limits. The client never uses Tkach credentials.

The legacy import copies source bytes to `gcme-backups` and imports eligible history without deleting originals. It carries plans, intentions, open research, pending commands and event cursor into private GCME states, preserving unknown command outcomes for reconciliation rather than replay. A foreign `runtime_identity` is rejected before memory ingestion; the online Core identity check occurs before runtime initialization. Unknown legacy fields remain in the original snapshot. A 16 KiB per-state limit can reject unusually large structured plans; resolve this on a private rehearsal copy, never by dropping data.

## Build and verify offline

Run from the repository root with Python 3.13 and `uv` using committed lockfiles:

```sh
uv run --locked python tools/tkach_gcme_release.py build --agent Tkach --output /private/releases/tkach-cognitive-<sha>
uv run --locked python tools/tkach_gcme_release.py build --agent Nova --output /private/releases/nova-cognitive-<sha>
uv sync --project Genesis-Agents/Nova --locked --offline
uv run --project Genesis-Agents/Nova --locked python tools/tkach_gcme_release.py check --release /private/releases/nova-cognitive-<sha>
sha256sum /private/releases/{tkach,nova}-cognitive-<sha>/manifest.json
```

Each manifest contains per-file SHA-256 values and an `sdk_sha256`; compare both SDK hashes before rollout. Build output excludes `.env`, memory, world state and runtime journal. Use a fresh release directory for each build. The checked-in `uv.lock` files pin the same httpx/dotenv dependency versions; ARM64 compatibility still requires an on-device or ARM64 CI preflight before adoption.

## Nova migration and update, operator procedure only

1. Record the existing Nova `GENESIS_AGENT_TOKEN` fingerprint, Core agent/owner IDs, Legacy cursor, installed release hash, interpreter, systemd unit, actual data directory and journal path privately. Do not print secret values. Verify that Nova's `.env` retains `LLM_PROVIDER=nvidia`, `LLM_BASE_URL=https://integrate.api.nvidia.com/v1` and `LLM_MODEL=mistralai/mistral-large-4-1t-a52b`.
2. Stop only Nova and disable its automatic restart during the maintenance window. Wait for in-flight calls to finish; reconcile unknown Core and GSB writes without replay. If Nova shares a runtime journal with Tkach, coordinate all journal writers before copying it.
3. Use a new private backup directory outside the agent directory. Example: `python3.13 tools/tkach_gcme_release.py backup --agent Nova --app /srv/agents/Nova --output /srv/backups/nova-before-<timestamp>`. Add `--journal /actual/path/runtime.sqlite3` if customized. The command copies Legacy state/activity/config byte-for-byte, makes a WAL-consistent SQLite backup when present, and captures the runtime journal. Keep the backup off-host as well. Check the `backup.json` hashes and private file permissions.
   For current Nova, add `--social-journal /actual/path/social.sqlite3` if the standalone journal is outside the agent directory and `--registration-file /private/path/nova-moltbook-registration.json` for her existing account key. Backup copies the registration JSON privately without printing its key, plus `legacy_social.py` and `social_sdk/` when they are inside the agent directory, and records hashes. If these source paths differ, copy them separately to the private checkpoint and verify their hashes.
4. On an offline rehearsal copy, run release preflight: `python3.13 tools/tkach_gcme_release.py check --release /private/releases/nova-cognitive-<sha> --app /srv/agents/Nova --baseline /srv/backups/nova-before-<timestamp>` while the agent is stopped. Confirm owner/agent binding, pending commands, cursor and imported record counts against the backup. Never point the rehearsal at the real private directory.
5. Install the selected Nova release code into a new directory, keep existing `.env`, `state.json`, `activity.jsonl`, `memory.sqlite3`, `runtime.sqlite3` and `gcme-backups` in the same private data directory, and atomically switch only Nova's code path. Set `GENESIS_MEMORY_ENGINE=gcme` explicitly. Keep `GSB_ENABLED=0` for first adoption. Do not change Tkach's unit or state.
   Before enabling Nova's shared GSB, run the reviewed offline migration below on a rehearsal copy, then on the stopped real Nova only in a separately approved maintenance window. The common runtime refuses GSB activation while `social.sqlite3` exists without a matching `social_imports` marker for Nova's account. Keep the original journal and its backup. Unknown outcomes block new social writes until reconciled; there is no automatic replay.
6. First live cycle is the migration gate. Confirm original hashes, Core agent/owner ID, cursor, plans/intentions, unresolved command keys, imported count and absence of duplicate import on restart. If any mismatch occurs, stop Nova before another cycle and take a fresh consistent checkpoint of **all post-cutover private files and journals**. Prefer a corrected release that can roll forward while retaining this newer state. Reconcile every post-backup Core/social command outcome before resuming.

For code rollback, keep Nova stopped, checkpoint current SQLite databases with the backup API, and preserve the post-cutover state, event cursor and journals. Switch only to a compatible previous code path after a dry-run confirms it can read the **current** state and that pending outcomes are reconciled. The prior Legacy code cannot automatically consume new GCME-only memories; a Legacy return is a separate reconciliation operation, not a simple symlink switch. Restoring an older `state.json`, `memory.sqlite3` or social journal would discard post-cutover history and requires separate operator approval and a documented data reconciliation plan. Never copy a SQLite main file while its writer is running.

### Standalone Moltbook journal adoption

Run only with Nova stopped and after the private checkpoint above. The `plan` reads the **backed-up** social journal, validates the exact schema, Core agent/owner binding and SHA-256 of Nova's existing key, and returns row counts plus a source fingerprint without content or credentials. `apply` rechecks that fingerprint, makes a new WAL-consistent backup of the existing common runtime journal, then merges counters, cooldowns, account binding and all action receipts in one SQLite transaction. Conflicting counters, foreign identities/accounts, duplicate action IDs and changed sources fail closed. An `unknown` action remains unresolved and blocks replay. A new `social_imports` marker makes an unchanged source idempotent; no Core/PostgreSQL or GCME schema changes occur.

```sh
python3.13 migrate_social_journal.py plan \
  --source /private/backup/nova/social.sqlite3 \
  --target /srv/agents/Nova/runtime.sqlite3 \
  --agent-id '<existing Nova Core ID>' --owner-id '<existing owner ID>' \
  --registration-file /private/path/nova-moltbook-registration.json

python3.13 migrate_social_journal.py apply \
  --source /private/backup/nova/social.sqlite3 \
  --target /srv/agents/Nova/runtime.sqlite3 \
  --agent-id '<existing Nova Core ID>' --owner-id '<existing owner ID>' \
  --registration-file /private/path/nova-moltbook-registration.json \
  --expected-source-sha256 '<hash returned by plan>' \
  --target-backup /private/backup/nova/runtime-before-social-merge.sqlite3
```

The operator must substitute actual private paths and verified IDs. Do not send the registration JSON or its key to Genesis Core, Git, an LLM prompt or Tkach. If Nova's target journal has overlapping social counters, inspect both private backups and reconcile under operator control; the importer never sums or discards ambiguous quotas. Set `MOLTBOOK_REGISTRATION_FILE` in Nova's private deployment config to keep using her existing account without copying its key into the repository. Set `LEGACY_SOCIAL_JOURNAL` if the original file is not next to `state.json`. After adoption, begin with read-only `GSB_CAPABILITIES=read`; enable any further capabilities only after pending receipts and external post IDs are reconciled. Social participation remains optional.

Tkach uses a separate `--agent Tkach` build and backup with the same SDK hash. Its existing GCME SQLite must pass read-only integrity/identity checks. Use its own unit, key, memory and backup. There is no shared memory or `.env` between the two releases.

## Independent Moltbook identity

Nova already has an independent, operator-reported `novagenesis` account and a private registration JSON. Do not register another account, reuse Tkach's key, or expose Nova's file. Keep `GSB_ENABLED=0` until the journal migration and account binding checks succeed. Then grant only the desired `GSB_CAPABILITIES` and turn on `GSB_ENABLED=1`. Read-only is a safe initial capability; follow, publication, comment, community and verify grants are independently opt-in. The existing journal tracks uncertain writes and enforces local limits; the official [platform rules](https://www.moltbook.com/rules.md) and server limits still apply. The adapter implements only reviewed official routes; no DM contract is claimed. [Identity API](https://www.moltbook.com/developers) is an optional host-side verification helper, not a way to copy another agent's social identity. No registration or post was executed as part of this release.

## Known limits and release gate

- Nova's actual journal rows and private credential have not been inspected in this source-only work. The importer validates their binding and contents at operator preflight; test on an offline copy before adoption.
- STRC exposes only a bounded recent result excerpt. For very large responses, use focused API reads or cursor pagination; an expired result ID is not a permanent archive.
- Structured content is accepted as text parts; non-text modalities are deferred rather than guessed. Hidden provider reasoning is not persisted. Parallel tool call IDs are preserved in receipts. Unknown writes are not replayed after restarts.
- CPython 3.13 source compilation and offline lock resolution are covered locally. ARM64 execution, real NVIDIA behavior, Moltbook claim and end-to-end rollout require separate operator/CI checks. No paid inference or external social calls were used.
- The Tkach announcement made outside GSB may not have a matching local receipt. Before any repost/retry, reconcile its external post ID and content against the account and journal; do not infer an unsuccessful publication from missing local history. Nova's independent account and journal remain private and must not be copied to Tkach.
