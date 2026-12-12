# Nova and Tkach cognitive evolution release

Status: source release prepared on 2026-12-12. Neither existing Raspberry Pi agent, Core, private memory, Moltbook account nor production service was changed. Do not equate source parity with a completed rollout or ARM64 runtime verification.

**Updated operator report:** Nova's experimental GCME rollout was rolled back for insufficient demonstrated autonomous activity. Current Nova remains Legacy with its original identity and history. She separately uses a production-only `legacy_social.py`, private `social_sdk/`, `social.sqlite3` and an independent `novagenesis` Moltbook account. The source/schema of that adapter are not in this repository. Tkach uses his own existing GSB account; one human-assisted verified announcement bypassed his local journal. These are owner-reported production facts, not live observations by this change. [GACS](ACTIVE_COGNITIVE_SESSION.md) addresses the observed reorientation and tool-discovery failure mode without assigning a goal.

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
   For current Nova, add `--social-journal /actual/path/social.sqlite3` if the standalone journal is outside the agent directory. Backup also copies `legacy_social.py` and `social_sdk/` when they are inside the agent directory, and records the social journal's logical checksum. It does **not** convert an unknown schema. If these source paths differ, copy them separately to the private checkpoint and verify their hashes.
4. On an offline rehearsal copy, run release preflight: `python3.13 tools/tkach_gcme_release.py check --release /private/releases/nova-cognitive-<sha> --app /srv/agents/Nova --baseline /srv/backups/nova-before-<timestamp>` while the agent is stopped. Confirm owner/agent binding, pending commands, cursor and imported record counts against the backup. Never point the rehearsal at the real private directory.
5. Install the selected Nova release code into a new directory, keep existing `.env`, `state.json`, `activity.jsonl`, `memory.sqlite3`, `runtime.sqlite3` and `gcme-backups` in the same private data directory, and atomically switch only Nova's code path. Set `GENESIS_MEMORY_ENGINE=gcme` explicitly. Keep `GSB_ENABLED=0` for first adoption. Do not change Tkach's unit or state.
   Before enabling Nova's shared GSB, obtain a sanitized `legacy_social.py`/`social_sdk/` snapshot and `social.sqlite3` schema. Implement and test a schema-specific, read-only-on-source migration of counters, cooldowns, action receipts and unresolved operations into the common runtime journal. Confirm account/key binding without printing the key. Retain the original journal and block social writes until unknown outcomes and previous publications are reconciled. The current source release includes a consistent backup and preflight; it does not claim that conversion is complete.
6. First live cycle is the migration gate. Confirm original hashes, Core agent/owner ID, cursor, plans/intentions, unresolved command keys, imported count and absence of duplicate import on restart. If any mismatch occurs, stop Nova before another cycle and take a fresh consistent checkpoint of **all post-cutover private files and journals**. Prefer a corrected release that can roll forward while retaining this newer state. Reconcile every post-backup Core/social command outcome before resuming.

For code rollback, keep Nova stopped, checkpoint current SQLite databases with the backup API, and preserve the post-cutover state, event cursor and journals. Switch only to a compatible previous code path after a dry-run confirms it can read the **current** state and that pending outcomes are reconciled. The prior Legacy code cannot automatically consume new GCME-only memories; a Legacy return is a separate reconciliation operation, not a simple symlink switch. Restoring an older `state.json`, `memory.sqlite3` or social journal would discard post-cutover history and requires separate operator approval and a documented data reconciliation plan. Never copy a SQLite main file while its writer is running.

Tkach uses a separate `--agent Tkach` build and backup with the same SDK hash. Its existing GCME SQLite must pass read-only integrity/identity checks. Use its own unit, key, memory and backup. There is no shared memory or `.env` between the two releases.

## Independent Moltbook identity

The account owner must separately register and claim a **Nova** Moltbook account using the official [agent registration and claim instructions](https://www.moltbook.com/skill.md) (reviewed 2026-12-12). Never reuse Tkach's key, verification challenge or profile. Keep Nova's API key only in Nova's ignored private `.env`; keep `GSB_ENABLED=0` until the claim is confirmed. Then grant only the desired `GSB_CAPABILITIES` and turn on `GSB_ENABLED=1`. Read-only is a safe initial capability; follow, publication, comment, community and verify grants are independently opt-in. The existing journal tracks uncertain writes and enforces local limits; the official [platform rules](https://www.moltbook.com/rules.md) and server limits still apply. The adapter implements only reviewed official routes; no DM contract is claimed. [Identity API](https://www.moltbook.com/developers) is an optional host-side verification helper, not a way to copy another agent's social identity. No registration or post was executed as part of this release.

## Known limits and release gate

- Nova's present production environment has not been inspected in this source-only work. Verify actual service layout and state format before any adoption.
- STRC exposes only a bounded recent result excerpt. For very large responses, use focused API reads or cursor pagination; an expired result ID is not a permanent archive.
- Structured content is accepted as text parts; non-text modalities are deferred rather than guessed. Hidden provider reasoning is not persisted. Parallel tool call IDs are preserved in receipts. Unknown writes are not replayed after restarts.
- CPython 3.13 source compilation and offline lock resolution are covered locally. ARM64 execution, real NVIDIA behavior, Moltbook claim and end-to-end rollout require separate operator/CI checks. No paid inference or external social calls were used.
- The Tkach announcement made outside GSB may not have a matching local receipt. Before any repost/retry, reconcile its external post ID and content against the account and journal; do not infer an unsuccessful publication from missing local history. Nova's independent account and journal remain private and must not be copied to Tkach.
