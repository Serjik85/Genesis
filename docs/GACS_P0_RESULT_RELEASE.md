# GACS P0: JSON tool results and agent releases

Status: local source fix; no production agent, Core, memory, journal, social account, or external API was touched. ARM64 runtime adoption requires a separate on-device or ARM64 CI preflight.

## Fix and scope

GCD evidence projection previously called `.items()` on every successful API result. Valid JSON arrays crashed the cognitive cycle after an API command returned. Evidence now derives typed facts only from object responses; the original JSON result remains in the short-term receipt and STRC window. Confirmed mutation activity receipts distinguish JSON types and hash the actual sanitized result. The minimal confirmed receipt and removal of the pending command commit before optional memory processing; evidence projection exceptions produce bounded structural diagnostics. Empty successful Core HTTP bodies become JSON null. Inventory and current observation projections check response shape. Compact terrain previews ignore malformed array entries. No Core API or schema changed.

## Independent bundles

The release builder supports `Tkach`, `Nova`, and `Orion`. Each archive contains one entrypoint, one agent lockfile, and the same shared SDK/runtime source. Orion has its own data directory and requires its own `GENESIS_AGENT_TOKEN` and `LLM_API_KEY`; its sample config leaves GSB disabled and contains no credentials. No personality, memory, plan, budget, or social binding is copied from another agent. The archive command packs only manifest-listed files and excludes bytecode, `.env`, SQLite, state and journal data.

From a clean source checkout with Python 3.13 and `uv`:

```sh
for agent in Tkach Nova Orion; do
  lower=$(printf '%s' "$agent" | tr '[:upper:]' '[:lower:]')
  uv run --locked python tools/tkach_gcme_release.py build --agent "$agent" --output "/private/releases/$lower-p0"
  uv run --project "Genesis-Agents/$agent" --locked --offline python tools/tkach_gcme_release.py check --release "/private/releases/$lower-p0"
  uv run --locked python tools/tkach_gcme_release.py archive --release "/private/releases/$lower-p0" --output "/private/releases/$lower-p0.zip"
  sha256sum "/private/releases/$lower-p0.zip"
done
```

Check that all three `sdk_sha256` values in `manifest.json` match. Extract each archive into a **new** code directory. For an existing agent, its entrypoint must remain under its existing private data directory because `ROOT` is resolved from that file. Do not copy one agent's `.env`, state, memory, journal, credentials, or registration file to another agent.

## Safe operator upgrade

1. Reconcile unresolved Core and GSB commands without resending them. Stop **only the selected agent** after in-flight requests complete; prevent its automatic restart during the checkpoint. Do not stop or change other agents.
2. Record current release hash, Core agent ID, memory identity, cursor, pending commands, intentions, runtime/social journal paths and account binding privately. For an **existing** agent, run `python3.13 maintenance.py backup --agent <Tkach|Nova|Orion> --app <existing-agent-dir> --output <new-private-backup-dir>` from the extracted release. Include `--journal`, `--social-journal`, and `--registration-file` when those existing private files use custom paths. A new Orion has no old data to migrate and must receive independently issued credentials through private configuration. For Nova's Legacy/social migration, follow [the existing procedure](NOVA_FULL_EVOLUTION_RELEASE.md); this P0 fix does not perform it.
3. On a stopped **rehearsal copy** with the selected agent's locked dependencies installed, run `python3.13 maintenance.py check --release <new-code-dir> --app <rehearsal-agent-dir> --baseline <private-backup-dir>` with the same explicit journal paths. Confirm memory, identity, intentions, pending commands, event cursor and social account binding. On ARM64/Python 3.13, resolve locked wheels offline and run the same preflight before adoption.
4. With the selected agent still stopped, install its new entrypoint at the **same path in its existing private data directory** and point that directory's `_runtime` to the new release `_runtime` (or replace the old runtime code after retaining a copy). Keep the service working directory, `.env`, `state.json`, memory and journals in place. Start it once and verify one cycle, identity, pending command count, result processing and no replayed mutation. Keep GSB capabilities and budgets at their existing values.
5. If a problem occurs, stop that agent and checkpoint its **newer** state/journals before switching code. Prefer a corrected roll-forward. Use old code only after checking it can read newer data and reconciling pending outcomes. Never restore an old SQLite snapshot over post-cutover history without a separate approved reconciliation plan.

Confirmed responses are committed to the local activity window and removed from `pending_commands` in the same transaction. An ambiguous transport outcome remains pending and is never automatically retried. A local persistence failure still stops safely with the command unresolved; the operator must compare with Core state before further mutations.
