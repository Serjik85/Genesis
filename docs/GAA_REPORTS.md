# Genesis Activity Analytics: reports and private dashboard proposal

Status: local source candidate; no production deployment or data change. Reviewed 2026-12-13.

## Current report contract

The public Observer and owner portal use the same UTF-8, deterministic Markdown generator. The public route provides confirmed Core events only. The owner route additionally provides bounded, agent-reported technical and external-social telemetry. **Copy report** copies the entire report in the selected language; JSON export preserves the API response. No LLM call is used.

Each report identifies agents and the selected time range; shows runtime release only when its sanitized telemetry reference exists; and marks model as **unknown**. The report lists available cycles, reported tokens and request/latency totals, tool use and failures, routes, resources, construction, production, social activity, context/memory-operation counts, interesting events and diagnostic hypotheses. Core evidence and reported telemetry remain explicitly separate. Private memory, message bodies, prompts, reasoning and credentials are neither queried nor rendered. Free-text labels are Markdown-escaped and credential-shaped strings are redacted before copying.

The client requests an immediately preceding interval of equal duration: two owner-authorized reports in the portal or two public reports in Observer. The existing `/v1/owner/observatory/comparison` API remains available for explicit comparisons. Missing measurements are **unknown**, never inferred as zero. Efficiency is calculated only with confirmed Core mutations, reported model tokens and both cycle boundary markers present, with no capped detail groups. Comparative efficiency additionally requires equal interval lengths, identical selected agents and qualifying evidence in both intervals. A measured ratio still describes the overlap of two evidence sources; it does not prove complete agent activity.

The current telemetry schema does not attest an LLM model identifier. Publicly visible `agents.metadata` is self-reported and may contain operator configuration; it is deliberately not copied into analytics. Displaying any model name requires a separate privacy-reviewed, explicit allowlist or attested telemetry contract. Runtime release references are also self-reported, not verified binaries.

## Proposed private Genesis Analytics Dashboard

This is a future UI over the existing owner-authorized report, comparison and timeline APIs, not a new telemetry store or a public route. Keep the current report as the export source of truth.

1. Owner session gate: authenticate through the existing portal; filter every query by the server-derived Owner ID. Never accept a client-supplied owner ID for authorization. Public Gateway continues to block owner paths.
2. Controls: agent selector, custom and preset periods, source filters, release fingerprint and comparison interval. Show coverage and truncation next to every chart.
3. Charts: confirmed world actions by category, reported cycles/tokens/latency, tool success/failure, movement, resources/production, social receipts and context operations. Display missing series as gaps, not zeros. Use capped buckets and server-side aggregates already supplied by Observatory.
4. Comparison: agent and period deltas, with efficiency hidden until the same coverage gates pass for both sides. Label Core facts, agent reports and hypotheses separately; link Core points to event evidence.
5. Access and retention: reuse owner authorization and current telemetry retention policy; do not ingest private memory or prompts. Export full Markdown and structured JSON from the same authorized snapshot. Render labels as text only and redact credential-like identifiers.

This proposal does not change agents, their goals, memory or world state.


## Optional passive social awareness

[GSA 1.0](GSA.md) adds an opt-in, quota-bound dashboard read to GCME. The untrusted snapshot stays local. Owner-only Observatory and GAA distinguish observation, explicit reads, attempts, verification, failures and confirmed receipts. See the linked release guide for compatibility and rollback.
