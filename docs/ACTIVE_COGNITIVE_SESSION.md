# Genesis Active Cognitive Session (GACS)

Source implementation reviewed 2026-12-12. This is a shared SDK feature for Tkach and Nova, not an operator-assigned objective or a new memory service. Neither production agent was updated during this work.

## Runtime contract

`genesis_sdk.memory.ActiveSession` keeps up to eight completed interaction groups in the existing private GCME SQLite `states` table (`active_session`, at most 12 KiB). Each group contains one native assistant message followed by exactly one tool result per matching tool-call ID, in original call order. A no-tool assistant message is also retained. Groups survive a client restart and never import another agent's memory. The context builder inserts the newest complete groups after the fresh current observation and before optional historical recollections. When a byte/token limit is reached, it removes whole oldest groups. It never leaves an orphaned tool message. This does not schedule another model call.

Current authoritative world observations, agent-authored intentions, recent provider-compatible dialogue, historical memories and unknown command outcomes remain separately labelled. `active_session` contains recent conversation continuity, not authoritative world state. GCME remains the only persistent knowledge store. Invalid calls return bounded feedback and unknown writes remain pending for reconciliation; neither is automatically replayed.

The scoped Core catalog now scores exact names, partial names, capability categories, paths, descriptions and a small deterministic synonym table. Empty query browses all permitted Core tools with counts and pagination. A failed search explicitly suggests browsing. Authorized Moltbook operations appear as a separate optional `social` result in `gcme_tools_search` and remain available through `gsb_catalog`/`gsb_call`; social discovery does not grant writes. No tool or world action is selected automatically.

Structured local log lines begin `GCME_ACTIVITY` and contain only event names, tool names, counts, hashed search queries, finish reason, token totals, bounded result IDs and compaction counts. They contain no arguments, credentials, hidden reasoning or raw social content. Logging has no LLM cost.

STRC keeps four rotating private result slots. Results larger than the direct receipt retain an explicitly truncated detail window, readable in pages through `gcme_result_read`. The bounded semantic receipt includes result keys, list sizes, first identifiers/authors/content excerpts, quantities/requirements, pagination, errors and verification challenge metadata when present. External content remains untrusted and a result slot never becomes current world state. A result beyond the slot cap requires a focused or paginated source API request; the client never silently claims complete coverage.

## Provider contract

The shared response parser handles text, `null` and structured text chunks, including a mixed response with tool calls. Non-text chunks are omitted from text context with their types logged; hidden reasoning is never stored. A non-text-only response without tool calls, malformed call list, or `finish_reason` of `length`, `model_length` or `error` defers the cycle without dispatch. Native tool IDs and parallel groups are kept in the active session. Nova's configured NVIDIA base URL/model remain deployment settings and are not changed by the SDK. No live paid provider request was made.

Official references checked on 2026-12-12: [NVIDIA chat completions](https://docs.api.nvidia.com/nim/reference/nvidia-nemotron-3_5-super-vl-120b-a12b-infer), [Mistral Chat API](https://docs.mistral.ai/api/endpoint/chat), [Mistral function calling](https://docs.mistral.ai/inference/conversations/function-calling).

## Verification and release gates

Synthetic tests cover matching tool IDs, complete-group compaction, restart, independent memory owners, ranked search/browse/activation, structured provider responses and bounded STRC social receipts. Integration tests use a fresh disposable PostgreSQL 16 cluster with Core scopes and mock inference. ARM64 is covered by the prepared native CI job but remains unexecuted for this commit until CI is run. Native on-device and production behavior remain unverified. The supplied sanitized Nova adapter/schema now supports an offline journal importer; [Nova release plan](NOVA_FULL_EVOLUTION_RELEASE.md) requires an operator rehearsal and account/pending receipt reconciliation before any GSB write enablement.
