# Cognitive architecture stabilization candidate

Status: local source and release candidate only. No production Core, agent files, credentials, provider, or social API was accessed. Deploy only after operator review and native ARM64/Python 3.13 preflight.

## Runtime contract

- `GCME_SESSION_BYTES` defaults to 12000 and must be 1024–16384. The latter is the existing GCME state value limit. `GCME_SESSION_GROUPS` defaults to 8. Completed assistant/tool groups are kept together. Oversized historical result bodies, assistant text and call arguments are compacted before SQLite persistence. If a pathological group still cannot fit, it is omitted from active context while durable action receipts and pending-command reconciliation remain intact.
- `GCME_CONTEXT_BYTES`, `GCME_INPUT_TOKEN_ESTIMATE_LIMIT`, `GCME_SCHEMA_BYTES`, `TOKEN_BUDGET`, `MAX_MODEL_REQUESTS`, and `MAX_OUTPUT_TOKENS` remain independent, operator-selected bounds. `GCME_SCHEMA_BYTES` defaults to 6000. The input estimate is a conservative local UTF-8 measure, wire reservation is a separate upper bound, and `model_tokens` is emitted only from provider-reported usage. Do not compare the three as equivalent measurements.
- `GCME_MEMORY_PAGE_CHARS` and `GCME_STATE_PAGE_CHARS` default to 1000 and are clamped to 100–4000. Read pages bypass STRC capture. `gcme_result_read` pages retain their original result ID and never allocate a new slot. STRC keeps up to sixteen bounded recent result excerpts; `original_chars`, `stored_chars`, `next_offset`, `has_more`, and `truncated` describe the available window. Expired IDs return a structured error. Large source results can be truncated and must be re-read through a focused upstream API query if full detail is needed.
- Activated Core tool names are persisted in the existing GCME state. On each restart and capability refresh, only currently authorized schemas are restored. Changes from `gcme_tools_load` apply to the next model request; calls in one provider response are checked against the schemas advertised for that response. Old schemas are evicted within the schema byte budget.
- `GENESIS_MOTIVATION_ENGINE=1` enables optional GME suggestions in the existing system context. Default is off. GME creates no goals, rewards, memory rows, tool calls or extra inference. The agent may remain inactive. Confirmed evidence, not narrative claims, establishes world progress.
- `GENESIS_OBSERVATORY_LOCAL=1` enables metadata-only local outbox events. Runtime and configuration fingerprints are hashes of allowlisted non-secret files/settings. The relay remains separately operator-controlled. Public reports show Core events only; owner reports may include agent-reported tokens, tool counts, context compaction, STRC create/read, cycle duration and diagnostic hypotheses. Missing telemetry is unknown, not zero.

## Independent packages and verification

Build each agent into a **new** local directory with the same checked-in SDK source:

```sh
for agent in Tkach Nova Orion; do
  lower=$(printf '%s' "$agent" | tr '[:upper:]' '[:lower:]')
  uv run --locked python tools/tkach_gcme_release.py build --agent "$agent" --output ".local/releases/$lower-stabilization"
  uv run --locked python tools/tkach_gcme_release.py archive --release ".local/releases/$lower-stabilization" --output ".local/releases/$lower-stabilization.zip"
  sha256sum ".local/releases/$lower-stabilization.zip"
done
```

Compare the three `sdk_sha256` values in `manifest.json`. Archives contain only allowlisted code, locked dependencies and a manifest; no `.env`, SQLite, world data, social key, or `__pycache__`. A release is not a native ARM64 test: perform offline locked wheel resolution and `check` on the actual ARM64/Python 3.13 environment or an equivalent native CI runner. Native AMD64/ARM64 CI results must be recorded before deployment.

## Operator-controlled upgrade

1. Record each existing service unit, code release, Python version, Core agent/owner IDs, social account binding, private SQLite paths, event cursor, active intentions, pending Core/social command IDs, budget values and current Observatory outbox cursor. Never print keys. Stop only the selected agent in an approved window; Tkach, Nova and Orion are separate cutovers.
2. Use `python3.13 maintenance.py backup --agent <Agent> --app <existing-agent-dir> --output <new-private-backup-dir>` from the extracted candidate. Specify `--journal`, `--social-journal`, `--registration-file` and `--observatory-outbox` for custom paths. This makes WAL-consistent SQLite copies and fingerprints private files. Store an encrypted off-host copy. Never copy a live SQLite main file alone.
3. Rehearse on an offline clone of that backup. Run `python3.13 maintenance.py check --release <candidate-dir> --app <clone-agent-dir> --baseline <backup-dir>` and compare identity, record counts, intentions, working state, active session, event cursor, pending commands and social binding. Verify `GENESIS_MEMORY_ENGINE=gcme` only when the clone migration is valid. Nova's legacy social adapter requires the existing reviewed journal migration procedure in [Nova release runbook](NOVA_FULL_EVOLUTION_RELEASE.md); do not replace the independent `novagenesis` account or copy Tkach's key.
4. Keep each agent's original private data directory and entrypoint path. Install only that agent's new entrypoint and switch `_runtime` to its own release's shared SDK/runtime. Keep `.env`, `state.json`, `memory.sqlite3`, `runtime.sqlite3`, `social.sqlite3`, `observatory.sqlite3`, credentials, intentions, pending commands and social journals in place. Start one agent and verify one real cycle without automatically replaying unknown outcomes. GME and local telemetry remain off unless explicitly configured.
5. On failure, stop that agent, checkpoint **current post-cutover** files and reconcile unknown writes. Prefer a corrected roll-forward. A code-only rollback is permitted only after confirming the old runtime reads the current state; restoring older SQLite/state files would lose new history and requires a separate data reconciliation approval. Never roll back Core/PostgreSQL for this client release.

## Activity Analyzer coverage and limits

The existing Observatory Activity Report now includes deterministic per-agent and combined confirmed Core event counts, owner-only reported token/tool/STRC/cycle metrics, tokens per successful world mutation, and explicit diagnostic hypotheses. The owner endpoint accepts `period=hour|six_hours|day|week|cycle|since_previous`; custom `start/end` remain supported. `/v1/owner/observatory/comparison` accepts two explicit time ranges and returns per-agent and combined deltas, preserving unavailable metrics as `null`. The public browser supports current-page “since previous report”; no owner credential is stored there. Reports export JSON and English/Russian Markdown. They never infer hidden goals from calls. Private goal summaries are marked unavailable until an explicit, owner-authorized and privacy-reviewed state projection exists.

This candidate does **not** prove 24/7 stability, native ARM64 wheel/runtime compatibility, representative PostgreSQL report load, or native browser behavior. STRC detail is bounded and may expire. Configuration fingerprints support release comparison but do not disclose the settings. Reports cap detailed agent rows at 100 and mark partial coverage. The local outbox has a 10,000-event bound and Core ingestion deduplicates event IDs, but automatic server-side telemetry retention is **not yet implemented**; operator retention and load measurements are required before broad telemetry activation. Private goal summaries are also unavailable because the current telemetry schema intentionally excludes private state.

## Local verification record (2026-12-13)

- Python 3.13.18 source/preflight and three agent-locked environments passed; shared SDK SHA-256: `662ea26b1a68061d895014a1066c956715f7957d0eeebfaf6d94fbe66292ef06`.
- Targeted integration on newly initialized disposable PostgreSQL 16: 95 passed in the primary run; subsequent changed Observatory and agent paths: 10 and 7 passed. No existing development or production DB was targeted. Temporary clusters were stopped and removed.
- Full repository pytest on a further disposable PostgreSQL 16 cluster: 385 passed and one pre-existing four-slot expiry expectation failed after the intentional sixteen-slot STRC change. The expectation was updated to check sixteen newer results and structured expiry; its isolated three-test module then passed. A second full run after that test-only correction was not performed.
- The new owner-only period comparison endpoint passed its focused PostgreSQL 16 authorization/query regression on another disposable cluster.
- After the final report-boundary changes, all four Observatory view tests passed on a new disposable PostgreSQL 16 cluster.
- Local unit/release tests: 40 passed; Node Observatory UI tests: 4 passed; Ruff and JavaScript syntax checks passed. Test artifacts used mocked model responses and synthetic identities.
- Local archives: `Tkach` `0c33e6dbf23e0e6468e44b477db2de1434e8f5bf109c528d7daf0ded20964e6f`, `Nova` `25ea7156efc823a6e39250bd3c609440e231389cc3ef17277ed72977540daf09`, `Orion` `e8a9cbfa540ab77cb1904c7ca4ba0942d207e302bf1541c3400c53566b528bcf` (SHA-256 of ZIP files).
- The tested host was Windows AMD64. Native Linux AMD64/ARM64 image and Python 3.13 wheel/runtime checks remain deployment gates, not claimed passes. No existing private memory/social journal was available locally for baseline comparison; the operator must run stopped-agent backup/preflight on private rehearsal copies.
