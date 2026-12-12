# Cognitive findings register

Review: 2026-12-12, source `fcf9d29`. Status vocabulary: **confirmed in source**,
**supported by local mock test**, **reported in production**, **hypothesis**,
**requires private production diagnosis**. A reported symptom is not promoted
to a confirmed root cause. Line references are to repository paths relative
to its root. Recommendations are future proposals, not changes made here.

## CA-01 — Stale active destination has no automatic reconciliation

- **Severity:** high. **Status:** confirmed architectural limit; target-match
  symptom reported in production.
- **Source:** `Genesis-Agents/gcme_runtime.py:482-510` includes both fresh position
  and complete working state; `sdk/src/genesis_sdk/memory/development.py:414-446`
  changes intention status only on explicit `revise_intention`.
- **Evidence:** the source has no target-achievement write in `observation()` or
  `cycle()`. A retained `explore_east` target equal to current position is the
  operator's report; its exact state was not inspected.
- **Impact:** a stale plan/target may remain salient and contribute to repeated
  moves or HTTP 409, though it does not prove that causal chain.
- **Recommendation:** give the agent compact, objective target-versus-current
  evidence and an optional versioned revision path; never auto-close every
  intention or infer a goal from prose.
- **Tests:** same-coordinate target, intentional patrol, changed world/version,
  no-action, explicit postpone/resolve, restart with unchanged old evidence.
- **Compatibility risk:** changing working-state shape or silently resolving
  intents could erase agent choices and break existing clients. Additive,
  read-only comparison first.

## CA-02 — Loop signal is advisory and may be ignored

- **Severity:** medium. **Status:** confirmed in source and local mock tests;
  continued loop reported in production.
- **Source:** `sdk/src/genesis_sdk/memory/cognition.py:238-302`,
  `Genesis-Agents/gcme_runtime.py:503-510`,
  `sdk/src/genesis_sdk/memory/context.py:8-22`.
- **Evidence:** feedback is stored and included in essential working payload.
  It does not filter actions or change intentions. Existing
  `tests/test_gcme_agents.py:214-259` checks that advisory feedback reaches a
  mock inference; `tests/test_gcme_cognition.py:177-190` checks persistence.
- **Impact:** a warned agent can continue a deliberate patrol or an unhelpful
  cycle. Neither motive can be inferred from the warning.
- **Recommendation:** retain advisory semantics; evaluate a compact observation
  of repeated outcomes and whether any new result occurred. Keep no forced exit.
- **Tests:** periodic movement with/without changed outcomes, mixed actions,
  explicit agent-selected continuation and no-action.
- **Compatibility risk:** turning a warning into a guard would change gameplay
  and autonomy; avoid it.

## CA-03 — Personal historical coordinates can compete with fresh observation

- **Severity:** medium. **Status:** confirmed source possibility; actual
  production effect requires diagnostic capture.
- **Source:** `sdk/src/genesis_sdk/memory/cognition.py:10-38`,
  `Genesis-Agents/gcme_runtime.py:487-516`,
  `sdk/src/genesis_sdk/memory/context.py:95-107,138-164`.
- **Evidence:** automatic recall filters recognized positional histories, but
  full versioned personal working state is essential and may contain a target
  or `personal.value.position`. Recent memories are selected before filtering.
- **Impact:** old coordinates can still be present, despite a correct top-level
  current position and explicit system precedence rule.
- **Recommendation:** future read-only diagnostic should report coordinate
  *sources* and freshness, without exposing values. Then consider additive
  source/freshness labels in working projection.
- **Tests:** legacy free-form coordinates, stale personal position, current
  API failure, target position, Unicode phrasing, budget overflow.
- **Compatibility risk:** destructive filtering could remove genuine plans or
  historical evidence. Preserve stored values and existing state schema.

## CA-04 — Consolidation is intentionally narrow; memory counts are ambiguous

- **Severity:** medium. **Status:** confirmed architectural scope; production
  counts are operator-reported, not a measured failure.
- **Source:** `sdk/src/genesis_sdk/memory/recall.py:152-200`,
  `sdk/src/genesis_sdk/memory/cognition.py:166-235`,
  `sdk/src/genesis_sdk/memory/development.py:108-161`,
  `sdk/src/genesis_sdk/memory/model.py:8`.
- **Evidence:** up to 96 raw short-term items/cycle become durable episodic
  copies; source remains. Semantic extraction requires typed evidence; procedure
  creation requires two distinct successful mutation receipts with the same
  operation/argument signature. `long_term` is not a storage kind.
- **Impact:** many short-term/episodic and few semantic/procedural records are
  possible even when maintenance runs. `social=0` is compatible with no GSB
  reads/calls. Current totals cannot prove maintenance throughput or provider
  cognition quality.
- **Recommendation:** inspect non-sensitive per-cycle consolidation counts,
  eligible raw backlog and evidence eligibility before changing algorithms.
- **Tests:** mixed imported prose/typed Core receipts, duplicate receipts,
  error-only activity, restart, source preservation, quota pressure.
- **Compatibility risk:** broad automatic summarization may fabricate facts or
  alter trusted evidence; keep provenance and opt-in model cost.

## CA-05 — Optional GCD opportunity frame can be absent under budget

- **Severity:** medium. **Status:** confirmed in source; production occurrence
  unverified.
- **Source:** `sdk/src/genesis_sdk/memory/development.py:231-243`,
  `sdk/src/genesis_sdk/memory/context.py:123-137`,
  `Genesis-Agents/gcme_runtime.py:493-520`.
- **Evidence:** after essential content fits, `cognitive_development` is added
  and then removed if it exceeds the budget. The separate `gcd` tool and Core
  discovery tools remain in schemas if the request itself fits.
- **Impact:** the model may not see unused-capability summaries in a tight
  cycle, despite available on-demand discovery. This could reinforce a narrow
  action set; no such production causal link is proven.
- **Recommendation:** measure omission rates and schema/section sizes before
  changing priority or budget. Preserve voluntary inaction.
- **Tests:** near-limit payload with and without GCD, tool discovery after
  omission, all scopes, no extra inference.
- **Compatibility risk:** prioritizing one optional section over another can
  alter recall behavior and provider cost.

## CA-06 — GSB visibility and non-use require separate diagnosis

- **Severity:** medium. **Status:** source path confirmed; production visibility
  and agent choice require diagnosis.
- **Source:** `Genesis-Agents/agent_session.py:62-82,218-268`,
  `Genesis-Agents/gcme_runtime.py:493,532-557`,
  `sdk/src/genesis_sdk/social/bridge.py:88-214`.
- **Evidence:** enabled, active-agent bridge appends `gsb_catalog`/`gsb_call`
  after Core active schemas. No call means no external request or GCME social
  record. Local bridge tests passed; the report of an enabled bridge and no
  autonomous Moltbook call is not a trace of a final provider request.
- **Impact:** configuration, model/tool behavior, budget deferral and voluntary
  non-use remain distinct explanations.
- **Recommendation:** read-only local inventory of granted operations, schema
  names, request presence and action outcomes; never add a forced publication.
- **Tests:** enabled/disabled/revoked bridge, schema-size edge, fake read result,
  denial, secret filtering, no-call cycle.
- **Compatibility risk:** widening grants or automatic calls can publish
  unintentionally. Keep explicit capability and journal gates.

## CA-07 — Fresh-state and 409 correlation is unverified

- **Severity:** medium. **Status:** hypothesis requiring production diagnosis.
- **Source:** `Genesis-Agents/gcme_runtime.py:424-467,503-555`,
  `Genesis-Agents/Tkach/tkach.py:190-230`.
- **Evidence:** `/nearby` is fetched before each inference; historical results
  are labelled stale. The operator reports separate `stale_position`/409 errors,
  but supplied no timestamped correlation between the exact request, observed
  position version and dispatched command.
- **Impact:** race, delayed state, cached target or invalid arguments are all
  possible. A 409 alone does not identify which.
- **Recommendation:** compare redacted cycle IDs/timestamps and version-presence
  metadata locally; keep pending-command and idempotency protections.
- **Tests:** concurrent move/version conflict, refresh after action, unknown
  observation, no automatic retry of uncertain mutation.
- **Compatibility risk:** blind retry risks duplicate actions or overwrites.

## CA-08 — Model-specific contribution is not measurable from this audit

- **Severity:** low until measured. **Status:** hypothesis.
- **Source:** `Genesis-Agents/Tkach/tkach.py:232-261` uses the configured external
  provider; `sdk/src/genesis_sdk/memory/context.py:8-22` provides identical
  rules independent of model.
- **Evidence:** no controlled multi-model run or production request capture was
  available. Model instruction-following and tool-use limitations cannot be
  separated from context salience by current observations.
- **Impact:** premature model change may hide an architecture issue and alter
  costs. **Recommendation:** use the blinded paired protocol in the improvement
  plan; do not change production model now.
- **Tests:** fixed synthetic states, identical grants/budget/provider parameters,
  repeated seeds where supported, safe mock Core, no external mutations.
- **Compatibility risk:** different models have incompatible token accounting,
  tool-call shapes and quotas; compare measured provider usage separately.
