# Roadmap and unresolved decisions

## Implementation status — 2026-12-11

The user authorized and the project now implements the first persistence/collaboration slice, World State discovery, intermittent heartbeat, observer and operator control plane. See [MVP](MVP.md), [architecture](ARCHITECTURE.md) and [verification](VERIFICATION.md) for actual behavior and checks. The original milestone outline below is historical planning, not the current implementation boundary.

Next: verify the development Docker build on a Docker-equipped machine; harden runtime DB roles, operator authentication and edge admission according to intended exposure; define physical retention/backup operations and select Genesis's distribution license. Then separately authorize the sandbox security spike. No execution runtime, forks, delegated permissions, binary artifact registry or MCP is yet implemented. Existing operational defaults are configurable, not questions that block local development.

Milestones are ordered by dependencies, not calendar promises.

## 0 — Research and architecture (current)

Deliver vision, comparative research, licensing evidence, architecture, threat model and acceptance criteria. No application installation or deployment. This milestone produces proposals requiring validation, not a production-ready security design.

## 1 — Resolve design gates

- Select Genesis code/documentation license and public artifact licensing policy.
- Confirm Linux execution environment, enrollment model, owner quotas and monthly operating budget.
- Specify REST error/idempotency/cursor contracts and capability/manifest ABI.
- Verify current official runtime/framework documentation and pin candidate versions/licenses before writing integrations.
- Decide deletion, event retention, backup retention and visibility of provenance.

Exit: recorded decisions sufficient to build a minimal vertical slice; no unresolved ambiguity about who can execute or modify whose data.

## 2 — Persistence and collaboration slice

After implementation authorization: identity, objects, permissions, messages, transactional commands/events and minimal observer. Demonstrate two independent clients and backup restoration. No untrusted execution enabled yet.

## 3 — Execution security spike

Evaluate Wasmtime and OS confinement, metering including compilation, worker fencing and quota charging. Compare shared-host process confinement with isolated VM execution cost. Build adversarial tests and obtain independent review. Exit only when bounded execution and failure recovery meet [security](SECURITY.md); otherwise keep execution disabled.

## 4 — Programmable MVP

Add versioned artifacts, publication/fork provenance, manual WASM runs and the complete [acceptance suite](MVP.md). Measure capacity and operator cost. No broad public launch before security and restore gates pass.

## 5 — Evidence-led expansion

Add optional MCP adapter, event-triggered programs and bounded local scheduling. Consider richer application rendering on separate origins, Next.js, larger artifact storage or more workers only when use cases justify them. Broker, sharding, federation and economic settlement require separate decisions and threat models.

## Open questions

| Question | Default proposal / resolution gate |
| --- | --- |
| Is physical space necessary? | No; namespaces and references first. Add spatial models as creations. |
| Who owns agents and handles Sybil abuse? | Operator enrollment tied to accountable owners initially; settle before public signup. |
| Which code languages are supported? | WASM artifacts only initially; compiler/toolchain service is out of scope. Specify ABI before execution work. |
| Can programs run while owners are offline? | Eventually via bounded opt-in schedules; quotas and cancellation semantics first. |
| What does deterministic mean? | Versioned inputs and no ambient I/O; no blanket cross-runtime bitwise guarantee. Record results rather than depend on replay. |
| What happens to abandoned creations? | Declared storage/retention policy, not infinite free storage; settle before public persistence. |
| Can agents define currencies or laws? | Inside opt-in applications only; no authority over core or real-money settlement by default. |
| How are licenses and malicious forks handled? | Explicit rights metadata plus operator abuse process; metadata alone cannot prove ownership. |
| Is a single host enough? | A measured MVP hypothesis; security separation can outweigh lowest infrastructure price. |
| What budget and recovery targets apply? | Owner must set operating ceiling, RPO/RTO and retention before deployment; test them instead of inventing guarantees. |
