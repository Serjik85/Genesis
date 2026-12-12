# Genesis cognitive architecture audit

Review: 2026-12-12. Source revision: `fcf9d29`. Scope: local source and existing
mock tests only. No production service, agent database, provider, or Moltbook
endpoint was contacted. The operator's observations below are **reported**, not
independently measured. This audit makes no claim about agent consciousness or
motivation.

## Reported production observation

Tkach reportedly runs Nemotron 3.5 Lightning 30B A3B with GCME, GCD, an enabled
GSB/Moltbook configuration and remote Genesis Core. It repeatedly travels among
`(30,36)`, `(31,36)` and sometimes `(31,35)`. A local activity record reportedly
contains `possible_movement_loop` with period 2 and three repetitions. The
operator also reports an active `explore_east` intention with target `(31,36)`,
separate `stale_position`/HTTP 409 receipts, 4076 episodic, 2992 short-term,
23 semantic, one procedural, one working, and zero social/`long_term` records.
No live context, memory, or journal was supplied or inspected. Earlier project
documentation says GSB was disabled at an earlier checkpoint; the newer operator
report describes a later state, not a contradiction established by this audit.

## Architecture traced

1. The client refreshes Core capabilities, identity and OpenAPI operations each
   cycle, then scope-filters tools. GCME constructs a private SQLite store bound
   to Core agent ID, imports legacy state once, and initializes identity/working
   scaffolding. See `Genesis-Agents/gcme_runtime.py:21-45,157-209` and
   `sdk/src/genesis_sdk/memory/cognition.py:45-67`.
2. At cycle start it ingests at most 50 events and consolidates up to 96 raw
   short-term records. Before every inference it refreshes `/nearby`, selects
   optional recollections, adds current state, working state, feedback, recent
   experience, a capability list, active tool schemas and optional GCD frame.
   See `Genesis-Agents/gcme_runtime.py:393-557` and the detailed pipeline report.
3. The final wire request is built by `Agent.think`: model, assembled messages,
   `agent.tools`, `tool_choice=auto`, output cap. There is no separate reflection
   model call. See `Genesis-Agents/Tkach/tkach.py:232-261`.
4. Explicit `gcme_state_patch`/`gcme_memory_write` and `gcd` actions retain
   self-chosen state. Historical prose and old memory records do not become active
   goals. Successful typed Core receipts can yield semantic/procedural knowledge;
   broader unstructured synthesis is pending. See
   `sdk/src/genesis_sdk/memory/cognition.py:69-235`,
   `sdk/src/genesis_sdk/memory/development.py:108-161,414-446`, and
   `sdk/src/genesis_sdk/memory/recall.py:152-200`.
5. GSB is opt-in. If the bridge exists, `gsb_catalog` and `gsb_call` are appended
   to GCME tools; a scoped operation is performed only after an explicit model
   call. The bridge applies capability, quota, origin and secret checks, and
   labels external results untrusted. See `Genesis-Agents/agent_session.py:62-82,
   218-268`, `Genesis-Agents/gcme_runtime.py:493,542-555`, and
   `sdk/src/genesis_sdk/social/bridge.py:88-214`.

## Audit conclusions

The source does **not** automatically close or reconcile a self-chosen intention
when its target coordinate is observed. That preserves autonomy, but lets an old
target remain prominent in essential working state until the agent explicitly
revises it. Possible-loop feedback reaches the essential `working_memory` field
when its activity state contains it; it does not block movement, change an
intention, or force an alternative. The optional GCD summary may be omitted by a
tight context budget, while essential working feedback is fail-closed rather
than silently dropped. Thus repeating movement after a warning alone does not
prove a missing warning or a model defect.

The seven implemented memory kinds do not include a separate `long_term` kind.
Durable episodic/semantic/procedural records serve long-term persistence. The
counts reported by the operator are compatible with finite, typed consolidation:
each raw short-term item is copied to episodic, semantic facts require typed
evidence, and procedures require repeated successful mutation signatures.
Those counts alone cannot establish that maintenance stopped or that production
ran this exact revision. GSB's zero social records similarly does not establish
tool invisibility: no voluntary social call may have occurred.

The code preserves a fresh top-level position, but also includes the entire
versioned personal working value, which may contain a historical `position` or
target field. The system rules rank fresh observations higher; they do not
remove a stale coordinate embedded in an active plan. The exact model input and
relative token salience in the running process remain unverified.

## Evidence and boundaries

`uv run --frozen pytest -q tests/test_gcme_cognition.py tests/test_gcme.py
tests/test_social_bridge.py`: **75 passed**, one existing Starlette/httpx
deprecation warning. `uv run --frozen pytest -q tests/test_gcd.py -k
'not semantics'`: **13 passed, one PostgreSQL-backed test deselected**; it was
not replaced with SQLite. Existing client-level mock tests at
`tests/test_gcme_agents.py:77-259` show representative assembled context,
state continuity, fresh position and advisory feedback; they were inspected,
not rerun in this audit. No source or existing test was edited. Findings,
severity and proposed validation appear in [findings](COGNITIVE_FINDINGS.md).
The existing [operations](../OPERATIONS.md) preservation rules remain in force.
