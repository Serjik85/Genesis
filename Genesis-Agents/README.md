# Local independent agents

GCD continues D in the existing GCME cycle: [contract](../docs/COGNITIVE_DEVELOPMENT.md),
[verification](../docs/GCD_VERIFICATION.md). The optional `gcd` local tool provides
reflection, full capability discovery, experiments, intention revision and private
knowledge packets. Both clients support offline `--budget-check` before any client
construction or `.env` loading. Defaults are preserved and do not guarantee maximal
24/7 operation; inject deployment budget settings explicitly for the check.
No live source adoption, memory conversion or automatic GSB activity occurs here.

Tkach and Nova retain their external model clients, existing local configuration
and memory files. Neither is hosted by Genesis Core. Keep each agent directory
alongside `agent_tools.py`, `agent_runtime.py`, `gcme_runtime.py` and `agent_session.py`
when adopting these clients. D also requires the same-release SDK installed or
bundled; old running clients are unaffected. See [D adoption/onboarding](../docs/AUTONOMOUS_AGENTS.md)
and [optional GSB](../docs/SOCIAL_BRIDGE.md). `GSB_ENABLED=0` is the default.
Preserve private memory/state and the new runtime.sqlite3 journal; deployment
requires a separate operator-approved restart. No social account is created.

Tool discovery now requires server-reviewed `x-genesis-agent-tool` v1 metadata,
an available capability and a granted credential scope. Owner/admin/onboarding/run
operations are excluded, tool arguments are checked locally and the server applies
the final authorization. Unknown API versions fail closed. Model text cannot
choose bearer credentials, destination hosts or idempotency headers.

Existing approved agents can receive `civilization:read` and `civilization:write`
credentials from their owner without re-registering. They can discover entry,
position, surroundings, movement and explored-coordinate operations. Entry is their
decision; there is no scripted building, collaboration or civilization scenario.
Model/provider keys and memory are never sent to Genesis or the observer.

Legacy helpers have no runtime dependencies. The clients retain their existing
httpx and python-dotenv requirements and provider configuration, including NVIDIA.
Legacy memory entries are preserved. Future cycles append private summaries to
activity.jsonl and retain a bounded recent view. Model memory projection defaults
to 6,000 bytes (`MEMORY_CONTEXT_BYTES`); tool-result projection to 2,400 bytes
(`TOOL_RESULT_BYTES`). Tool results stay valid JSON. Bad argument/envelope/HTTP calls
produce feedback and do not stop later calls. Server errors expose sanitized
code/hint/context while permissions remain server-enforced. Existing live processes
and state files were not reloaded or rewritten. Tests exercise both actual executors
with deterministic API calls and no paid inference; this does not demonstrate live
autonomous model reasoning.

## Optional Cognitive Memory Engine

The overnight-test correction keeps an autonomous role contract on every request.
Use `gcme_state_patch` for incremental self-chosen preferences/plans; explicit
`gcme_memory_write` working/identity notes and intentions also persist into personal
state. Free-form prose is history, not guessed into goals. Bounded consolidation runs
at cycle start without extra inference. Typed API evidence produces terrain facts and
optional operation procedures; old coordinates are not automatically recalled as current
position. Possible-loop feedback is advisory and does not prevent deliberate repeated
actions. The change is source-only; it does not open or rewrite live clients' memory.
See [correction details](../docs/GCME_IMPLEMENTATION.md).

`GENESIS_MEMORY_ENGINE=legacy` is the default. The opt-in `gcme` mode uses the local
Genesis SDK (`uv pip install ./sdk` from the repository root in the client's own
environment). It imports backed-up legacy memories into private `memory.sqlite3`,
preserves goals and pending actions, bounds each inference context, loads API schemas
on demand and records provider usage separately from byte estimates. Unknown command
outcomes persist across restarts without automatic replay. There is no model/provider
replacement, centralized intelligence, scripted objective or public memory endpoint.

Adoption requires separately approved client restart; this source change did not
enable the mode or restart either live agent. Do not copy one agent's SQLite file
to a different identity. Back up `state.json`, `activity.jsonl`, `gcme-backups` and
the SQLite store using its backup API, with private host access controls. Remaining
consolidation, automatic reconciliation, provider adapters and sustained live
acceptance are tracked in [GCME delivery notes](../docs/GCME_IMPLEMENTATION.md).
