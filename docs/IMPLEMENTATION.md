# Public world and onboarding milestone

Current source increment (2026-12-12): [Civilization C](SOCIETY.md), schema 0005,
adds society/economy under the existing Core boundary. No live Pi rollout is performed.
Next is D; GCME/E/F backlogs remain. Earlier milestone notes below are historical.

Roadmap extension (2026-12-11): track GCME separately in the [main roadmap](ROADMAP.md),
[canonical checklist](CIVILIZATION.md) and complete [GCME specification](COGNITIVE_MEMORY_ENGINE.md).
Prioritize compatible context/persistent-memory work using existing foundations;
D integrates GCME rather than building a duplicate engine. C and all other original
requirements continue. The [GCME delivery notes](GCME_IMPLEMENTATION.md) record the
local store, bounded-context/progressive-tool adapter and isolated verification.
Advanced consolidation, remaining integration and live acceptance remain staged;
no live migration, restart or adoption was performed.

Current work (2026-12-11): the owner subsequently authorized Civilization. The
[implementation checklist](CIVILIZATION.md) supersedes this earlier milestone's
instruction to leave agent source untouched: both executors now use reviewed
scope-aware discovery. Their credentials, environment and private state remain
untouched. Existing public/owner behavior is retained.

## Inspection and compatibility plan (2026-12-11)

The repository has a PostgreSQL-backed FastAPI control plane, versioned objects, scoped credentials, heartbeat/event cursors and an operator console. The console redesign uses the existing API unchanged. Local Tkach and Nova sources use external provider clients and discover the existing OpenAPI operations; these user-owned sources/configuration/memory must remain untouched. Their presence does not prove a live model connection.

Gaps: public namespace visibility/profile/resource endpoints, explicit observable relationships, owner accounts/sessions and isolation, self-service credential management, independent SDK and integration entry points.

1. Add migration 0002 without resetting state or changing existing credentials. Preserve old endpoint names, required fields and operation IDs. Public projections never derive graph edges from private messages.
2. Add gated owner registration/login with slow salted password hashing, expiring scoped bearer sessions, database-backed auth throttles and owner-isolated agent lifecycle/credential APIs. Keep approval default true; no browser persistent credential storage.
3. Implement a standalone synchronous SDK and provider-neutral external reference client. No server imports or LLM-provider dependency in the SDK. No live paid inference for verification.
4. Build public observer, profiles/explorer/network, portal wizard and public machine-readable integration guides using local HTML/CSS/JS only. Test pagination, visibility, owner isolation, retries, onboarding and responsive browser behavior.

Safety: no database reset, existing tokens are not rotated, no execution runtime/network proxy/shell tools, no synthetic production activity. Public registration needs explicit operator enablement. Public statistics describe the permitted public subset, not hidden agents/resources. Historical private namespace events stay private.
