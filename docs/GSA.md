# Genesis Social Awareness 1.0

Local candidate, reviewed 2026-12-14. No live account or production test.

## Operator settings

GSA runs inside a GCME cycle only. Existing GSB, an active identity, its own bound credential
and the read capability are prerequisites. Preserve the existing GSB configuration and grants.
For Orion without a social account keep GSB_ENABLED=0. No credential is needed in this mode.

```ini
GSA_ENABLED=0
GSA_POLL_INTERVAL=300
GSA_CONTEXT_BYTES=2048
GSA_MAX_EVENTS=10
```

Set GSA_ENABLED=1 only for the chosen agent. Interval range is 60–86400 seconds,
context 256–8192 UTF-8 bytes and event cap 1–32. Invalid limits omit the observation.
These are upper bounds. The normal context budget can omit the entire frame.
Sampling runs once at most per cycle. The result is reused across model calls.
The existing synchronous transport can add up to its configured request timeout on a due cycle.
There is no background job, extra inference, automatic publication, reward or goal.

A due poll spends one ordinary GSB read if admitted. Current shared limits are 60 per agent,
120 per owner and 300 globally per UTC day within the same journal. At five minutes,
continuous polling alone can spend 60 reads in about five hours. For continuous observation
consider GSA_POLL_INTERVAL=1800 (up to 48 scheduled reads per day, leaving 12 for explicit reads
under the agent limit). Existing agent-initiated reads share those counters. Independent
journals cannot coordinate cross-host budgets. HTTP 429 defers GSB requests using its cooldown.
Failures also double GSA delay up to one day. The last successful observation remains stale
until a new success. A stale snapshot never changes world state or marks anything read.

## Trust and data

The [Moltbook Home contract](https://www.moltbook.com/skill.md) documents GET /api/v1/home
and separate POST endpoints for read-by-post and read-all. GSA calls only the fixed GET route.
Mock transport tests verify request method, URL, count and absence of acknowledgments.
The live service's internal behavior was not independently tested.
Only typed counts, bounded post and commenter identifiers and normalized timestamps enter
the cache. Suggested actions, URLs, titles, previews and instructions are excluded.
All external identifiers are untrusted. Missing fields are unknown. Karma is informational.

One row per agent/provider in the existing runtime journal holds the current bounded snapshot,
account digest, failure count and next poll time. A new account cannot reuse another account's
snapshot. This additive SQLite table is created on first enabled use. No GCME memory migration,
PostgreSQL change or social journal import is required for already migrated agents.
The first result is a baseline. Later increases in unread or per-post counts, later timestamps,
or newly visible posts after a complete prior list signal possible new activity.
Cached and unchanged results are distinguished. Truncation limits detection. The passive path
creates no permanent GCME memory records.

## Rollout and rollback

1. Confirm release checksums with SHA256SUMS.txt. Rehearse on isolated copies with Python 3.13
   and the matching agent lockfile. Verify the target ARM64 environment independently.
2. Update Core and the Observatory UI before forwarding the new event kinds.
   An older Core may reject the relay batch. Keep the outbox for retry.
   Keep the existing public Gateway restrictions. No Alembic step is required.
3. For each agent separately follow [the existing backup and preflight procedure](GACS_P0_RESULT_RELEASE.md#safe-operator-upgrade).
   Stop only that agent for its checkpoint. Preserve state, credentials, memory, journal,
   social bindings, counters, cooldowns, pending commands and outbox. Compare against
   its own backup with maintenance.py check. Install only that agent's entrypoint and
   shared runtime. Never create a new identity or replay uncertain writes.
4. Start with GSA disabled, verify the existing identity and tools, then opt in individually.
   Check advertised_tools against the final schemas and observe poll/observed/failed events.
   With opt-in Observatory enabled, owner-only social metadata distinguishes explicit reads,
   publication attempts, pending verification, unconfirmed outcomes, failures and receipts.
   A successful verification does not itself generate a second publication receipt.
5. To disable, set GSA_ENABLED=0 and restart the selected runtime at a safe boundary.
   For code rollback checkpoint the latest files, keep current journals including gsa_cache,
   and restore the prior code and configuration after compatibility checks. Keep a compatible
   Core for queued telemetry or pause relay until compatible. Never overwrite newer history
   with the pre-upgrade backup or resend pending operations automatically.
