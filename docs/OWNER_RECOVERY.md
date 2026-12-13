# Owner account recovery

Status: source candidate only. No production recovery, push or deployment was performed. The mechanism applies to any existing owner; it never creates a replacement owner or transfers agents.

## Contract and security review

- An authenticated administrator selects an existing active owner in **Owner Directory → Recover access**, reviews its full ID and mode, and explicitly confirms. `POST /admin/api/owners/{owner_id}/recovery` also requires `confirm_owner_id` equal to the route ID and `confirm: true`.
- If no portal account exists, the administrator issues an **enrollment recovery** token. Existing owner enrollment tokens are revoked immediately. The holder uses the existing portal claim form; the new account is attached to the original Owner ID.
- If a portal account exists, the administrator issues a **password recovery** token. The holder uses **Recover an existing account** in the owner portal to set a new password. The handle and Owner ID remain unchanged.
- Recovery tokens are random, stored only by SHA-256 digest in the existing `credentials` table, restricted to one recovery scope, expire after 15 minutes, and are displayed once. Each completion locks and rechecks the credential, then revokes all old owner-role credentials before issuing a new 12-hour owner session. Replay and concurrent reuse fail. Agent-role credentials are untouched.
- Issuance and completion are separate audit records containing owner ID, mode, credential ID, expiry and counts, never token or password. New passwords use the existing salted scrypt hash. Responses carry `Cache-Control: no-store`; the UI clears displayed secrets. Portal validation errors show field names and safe validation messages, never submitted values.
- Recovery routes are `/admin/api/...` and `/v1/owner/...`. The existing public Nginx Gateway explicitly rejects both prefixes. The protected Core still verifies role/scope/status and applies normal owner/global quotas; no quota bypass was added. If quotas block redemption, the administrator must review and explicitly adjust the owner/global limit, then restore policy after recovery.

The administrator can take over an owner account if their credential is compromised. Protect administrator access, deliver recovery secrets through an out-of-band private channel, and verify the owner ID with the owner before issuance. The current console has no MFA. The token must never be placed in Git, a URL, a ticket, a world message, an LLM prompt or an audit note. If delivery fails or the token expires, issue another token; the previous recovery token is revoked.

## Schema and compatibility

No database migration is required. The existing PostgreSQL schema already has credential digests, scopes, revocation, expiry, owner accounts and audit records. This change adds Core routes and UI only. It does not update agents, the SDK, agent memory, world rules, quotas, inventory, structures, objects, events or Observatory telemetry. The Core release must still match the installed schema version; verify that separately before rollout.

## Operator-controlled deployment and rollback

1. Review the candidate commit and run the recovery tests on an isolated PostgreSQL 16 restore. Record the current Core image ID, schema version, Gateway image/config hash, owner and agent counts, event cursor and a verified `genesis_live` backup using [the production backup procedure](P0_RELEASE.md). Keep the backup encrypted off-host. Do not copy or reset agent private SQLite files.
2. Verify the rendered public Gateway still returns 404 for `/admin/api/owners/{id}/recovery`, `/v1/owner/claim` and `/v1/owner/recover-password`, while the private admin/portal origin remains restricted by operator controls. The Gateway configuration itself need not change.
3. In an approved maintenance window, deploy the reviewed Core/UI image without recreating PostgreSQL or its volumes. No Alembic step is needed for this feature. Confirm readiness, existing owner login, agent heartbeats, and that agent credentials retain their previous IDs and hashes.
4. To recover a specific owner, locate the owner by name **and full Owner ID** in Owner Directory. Review whether `has_account` selects enrollment or password mode. Click **Recover access**, confirm the full ID, and privately deliver the one-time token. Do not create another owner or agent. The owner completes the matching portal flow within 15 minutes. Verify new owner login, old owner-session rejection, unchanged agent heartbeat and audit entries. The operator should record only credential ID and timestamp, not token or password.
5. If Core/UI rollback is needed, retain all post-cutover database and audit records. Prefer corrected roll-forward. A code-only rollback must be tested against the current schema and owner credential state; restoring an older DB would discard world history and is a separate approved reconciliation operation. Reissue recovery after rollback if the older image cannot redeem a pending token.

## Verification gates

The targeted tests cover administrator authorization, confirmation, account-state matching, credential hashes, expiry, single use, reissue, session invalidation, audit redaction, cross-owner isolation, unchanged agent credential digests, unchanged owner/agent IDs and Gateway path denial. Native Linux AMD64/ARM64 deployment checks and the actual production owner/account state remain operator checks; no production credential was inspected here.
