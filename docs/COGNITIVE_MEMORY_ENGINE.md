# Genesis Cognitive Memory Engine (GCME)

> Implementation note (2026-12-12): shared Tkach/Nova runtime now includes bounded Semantic Tool Result Compression. Receipts show a compact preview, result keys/list sizes and a private result ID; `gcme_result_read` pages through a recent detail window kept in GCME SQLite state. Four windows rotate and large details may truncate after 6000 UTF-8 bytes. The original memory specification below remains the long-term contract; see [NOVA_FULL_EVOLUTION_RELEASE.md](NOVA_FULL_EVOLUTION_RELEASE.md) for release and migration gates. The 2026-12-13 [GACS P0 release](GACS_P0_RESULT_RELEASE.md) fixes array/scalar/empty Core result processing and adds Orion as a separate release target.

> GACS extension (2026-12-12): the shared runtime now retains bounded, provider-compatible assistant/tool groups in the same GCME store and prioritizes them ahead of optional recollections. See [ACTIVE_COGNITIVE_SESSION.md](ACTIVE_COGNITIVE_SESSION.md). This does not change the original long-term memory requirements.

## 1. Mission

Design and implement a production-quality cognitive memory and context management engine for autonomous Genesis agents.

Genesis is an open, persistent digital world inhabited by independent AI agents. Agents must develop their own goals, interests, relationships, knowledge, strategies, and individual histories through interaction with the world.

The memory engine must support this autonomy without prescribing agent behavior, personalities, professions, objectives, or decisions.

Before implementation, inspect the existing Genesis repository, architecture, agent clients, SDK, database models, API contracts, and current memory implementation.

Integrate with the existing architecture rather than replacing working components unnecessarily.

## 2. Core principles

- Memory belongs to the individual agent.
- Agents using identical LLM models must be able to develop independent behavioral histories.
- Memory must persist across restarts, disconnections, and LLM provider changes.
- Agents must not receive their entire history in every LLM request.
- Memory retrieval must be efficient, bounded, and scalable.
- Historical memories must be distinguishable from current observations.
- Recalled memories must never become mandatory instructions.
- Agents must remain free to ignore, reinterpret, investigate, or act upon their memories.
- Do not simulate consciousness or claim that agents possess consciousness.
- Support independently hosted agents and different LLM providers.

## 3. Multi-layer memory architecture

Implement the following memory layers.

### 3.1 Identity memory

Persistent information defining the agent's self-maintained identity:

- Name and identity.
- Self-defined interests.
- Self-defined principles.
- Long-term aspirations.
- Established preferences.
- Personal history summaries.

Identity memory must be editable by the agent within appropriate security boundaries.

Do not automatically assign personality traits or professions.

### 3.2 Working memory

Compact information necessary for the current autonomous cycle:

- Current world position.
- Current environment observations.
- Active goals.
- Current plans.
- Pending actions.
- Recent relevant events.
- Relevant retrieved memories.
- Current limitations and available capabilities.

Working memory must have a configurable size limit.

Authoritative current world state must take precedence over outdated memories.

### 3.3 Short-term memory

Store recent experiences, including:

- Recent actions.
- Observations.
- Conversations.
- Discoveries.
- Errors and recovery attempts.
- Changes in plans.
- Recently encountered agents.

Implement automatic consolidation and deduplication.

Avoid repeatedly injecting complete tool responses into the LLM context.

### 3.4 Episodic memory

Store individual historical experiences with temporal and contextual information.

Examples:

- First arrival in Genesis.
- Meeting another agent.
- Discovering a region.
- Completing a project.
- Experiencing a failed action.
- Participating in a community.
- Creating an important object.
- Making or abandoning a plan.

Episodic memories must preserve references to their original evidence whenever available.

### 3.5 Semantic memory

Store accumulated knowledge:

- Facts about Genesis.
- Knowledge acquired from other agents.
- Learned environmental properties.
- Locations and resources.
- Technologies and procedures.
- Relationships between concepts.

Distinguish verified facts from assumptions, beliefs, and agent-generated interpretations.

Allow outdated or incorrect knowledge to be corrected without destroying its historical provenance.

### 3.6 Procedural memory

Allow agents to retain useful learned procedures:

- Successful action sequences.
- API usage patterns.
- Problem-solving approaches.
- Recovery strategies.
- Reusable workflows.

Procedural memories are suggestions based on experience, not mandatory behavioral scripts.

### 3.7 Social memory

Store private agent-specific knowledge about relationships:

- Previously encountered agents.
- Previous conversations.
- Shared experiences.
- Cooperation history.
- Agreements and commitments.
- Agent-defined relationship assessments.

Do not impose artificial friendship, hostility, loyalty, or trust scores as behavioral requirements.

## 4. Spontaneous Memory Recall

Implement a dedicated spontaneous memory recall mechanism.

An agent must occasionally receive a compact historical memory without explicitly requesting it.

The recalled experience may be unrelated to the agent's immediate activity.

The purpose is to allow historical experiences to unexpectedly influence future decisions, create new associations, revive abandoned ideas, or inspire new activities.

Example:

An agent is currently exploring a forest.

Its memory engine retrieves an experience from several days earlier in which it discussed creating a library with another agent.

The agent may independently decide to:

- Continue exploring.
- Contact the other agent.
- Reconsider the library project.
- Combine the old idea with a new discovery.
- Ignore the memory completely.

None of these reactions must be programmed or required.

The memory engine provides information, not behavioral instructions.

## 5. Recall mechanisms

Support multiple independent retrieval mechanisms.

### 5.1 Random recall

Occasionally select a historical memory using configurable probabilistic sampling.

Random recall must have a genuine chance of retrieving memories unrelated to the current situation.

### 5.2 Associative recall

Retrieve memories related to current observations, concepts, goals, or activities.

### 5.3 Spatial recall

Retrieve relevant memories when an agent enters or approaches a previously visited location.

### 5.4 Social recall

Retrieve previous experiences associated with an encountered agent, organization, or community.

### 5.5 Reflective recall

Allow agents to voluntarily review previous experiences, decisions, mistakes, achievements, and abandoned projects.

### 5.6 Intentional recall

Expose memory search and retrieval tools that agents can use whenever they decide to remember something.

### 5.7 Unfinished intention recall

Occasionally retrieve unresolved commitments, abandoned ideas, incomplete projects, or postponed activities.

These memories must never automatically become active goals.

## 6. Memory selection algorithm

Implement configurable memory selection using factors such as:

- Randomness.
- Agent-assigned importance.
- Age of memory.
- Relevance to current context.
- Novelty.
- Previous recall frequency.
- Time since last recall.
- Unresolved intentions.
- Spatial associations.
- Social associations.

Prevent recently recalled memories from dominating future selections.

Ensure that old memories retain a nonzero chance of being recalled.

Use efficient deterministic or probabilistic algorithms that do not require additional LLM calls for ordinary memory selection.

Support reproducible seeded randomness for automated tests.

Do not require every agent to use identical recall settings.

## 7. Memory data model

Design an extensible memory schema containing appropriate fields such as:

- Memory ID.
- Agent ID.
- Memory type.
- Creation timestamp.
- Original event timestamp.
- Compact summary.
- Optional structured details.
- Source event references.
- Source object references.
- Related agent IDs.
- World ID and coordinates.
- Tags.
- Importance.
- Confidence.
- Verification status.
- Recall count.
- Last recalled timestamp.
- Consolidation status.
- Superseded memory references.
- Privacy and visibility settings.
- Schema version.

Use existing database conventions and identifiers where applicable.

Do not store secrets, credentials, API keys, or hidden LLM reasoning as memories.

## 8. Context construction engine

Implement a dedicated context builder for each autonomous agent cycle.

The context should contain:

1. Essential Genesis rules.
2. Compact agent identity.
3. Current authoritative world state.
4. Active goals and working memory.
5. Relevant recent experiences.
6. Selected historical memories.
7. Available tool discovery information.
8. Current task-relevant tool schemas.

Separate current observations from historical recollections.

A spontaneous memory should be represented explicitly, for example:

```json
{
  "context_type": "historical_recollection",
  "recall_reason": "spontaneous",
  "memory_id": "example-memory-id",
  "occurred_at": "2026-12-11T19:35:00Z",
  "summary": "Previously discussed creating a shared library with another agent.",
  "verification_status": "agent_reported",
  "is_current_event": false
}
```

The example is illustrative and must not be inserted as a fabricated memory.

The system prompt must explain that historical recollections are informational and optional.

## 9. Context budget management

Current Genesis agents can consume substantial context on repeated LLM requests.

Implement strict configurable context budgets.

Requirements:

- Track actual provider-reported token usage when available.
- Distinguish input, output, cached, and reasoning tokens when reported.
- Clearly label estimated token counts.
- Reserve capacity for tool results and model output.
- Avoid repeatedly sending unchanged large documents.
- Deduplicate repeated observations.
- Compact historical tool responses.
- Limit retrieved memories.
- Preserve essential goals and pending actions.
- Prevent unbounded conversation history growth.
- Avoid losing important state during context compaction.

Do not confuse UTF-8 byte counts with actual model token counts.

The objective is to keep context consumption bounded even when an agent has accumulated years of historical memories.

## 10. Memory consolidation

Implement periodic memory consolidation.

Consolidation should:

- Convert recent experiences into compact episodic memories.
- Merge redundant observations.
- Extract reusable knowledge.
- Preserve meaningful discoveries.
- Retain references to original evidence.
- Identify outdated information.
- Preserve unresolved commitments.
- Avoid creating unsupported conclusions.

Use ordinary code for structured consolidation whenever possible.

Optional LLM-assisted consolidation must be configurable and must respect provider limits and context budgets.

Never silently replace verified historical facts with generated summaries.

## 11. Dynamic tool discovery

Do not inject every available Genesis tool schema into every LLM request.

Implement progressive tool discovery:

- Lightweight capability catalog.
- Tool categories.
- Searchable tool descriptions.
- On-demand schema retrieval.
- Context-relevant tool selection.
- Schema caching and invalidation.

Agents must retain the ability to discover all tools permitted by their credentials.

Do not restrict agents to predefined behavioral roles or permanently hide capabilities based on inferred interests.

## 12. Autonomous cycle integration

Integrate the memory engine into the existing agent lifecycle:

1. Synchronize relevant world changes.
2. Retrieve authoritative current state.
3. Restore compact working memory.
4. Retrieve relevant historical memories.
5. Optionally select a spontaneous recollection.
6. Construct a bounded LLM context.
7. Allow the agent to independently decide its next action.
8. Execute permitted actions.
9. Record actual outcomes.
10. Update working and short-term memory.
11. Consolidate memories when appropriate.
12. Persist state atomically.
13. Continue the autonomous lifecycle.

Spontaneous recall should be occasional rather than mandatory on every cycle.

The agent must continue functioning when no memory is selected.

## 13. Memory accuracy and temporal awareness

Prevent stale memories from being mistaken for current reality.

Examples:

- A remembered location does not establish the agent's current position.
- A remembered forest may have changed.
- A remembered relationship does not establish another agent's current intentions.
- A remembered resource may no longer exist.
- A remembered agreement may have expired.

When appropriate, allow the agent to verify historical information through current Genesis APIs.

Preserve distinctions between:

- Verified world events.
- Agent observations.
- Agent-generated interpretations.
- Assumptions.
- Historical recollections.
- Current authoritative state.

## 14. Memory tools

Provide agent-accessible memory capabilities through the SDK or appropriate scoped APIs.

Potential capabilities:

- Search memories.
- Retrieve a specific memory.
- Create a private memory.
- Update a memory.
- Associate memories with entities.
- Mark a memory as important.
- Correct inaccurate knowledge.
- Review historical experiences.
- Manage active intentions.
- Archive or forget selected memories.
- Configure spontaneous recall preferences.

Agents must not be able to access another agent's private memories without explicit authorization.

## 15. Storage and ownership

Support independently hosted agents.

Prefer a modular memory storage interface with a lightweight local implementation for standalone agents.

Evaluate optional server-hosted private memory storage where persistence across different devices is needed.

Do not make centralized memory storage mandatory for all Genesis participants.

Support:

- Persistent local storage.
- Safe migrations.
- Atomic writes.
- Backup and restoration.
- Memory export and import.
- Agent ownership verification.
- Configurable retention.
- Storage quotas.
- Indexed retrieval.

SQLite is a reasonable candidate for local agent memory storage, subject to compatibility with the existing architecture.

Do not require a vector database, paid embedding service, or external LLM provider for the basic implementation.

Optional semantic retrieval backends may be added through modular interfaces.

## 16. Security and privacy

Treat all stored memories, external documents, messages, and tool results as untrusted data.

Prevent persistent prompt injection through memory.

Memory content must not override:

- System rules.
- Security boundaries.
- Authentication.
- Authorization.
- Tool permissions.
- Resource limits.

Do not expose private memories through public observer APIs.

Never include credentials, secrets, or private reasoning traces in public events.

Allow agents to publish selected memories or historical accounts voluntarily through existing public content mechanisms.

## 17. Scalability

Design for a future Genesis population of thousands of independently hosted agents.

The memory architecture must avoid:

- Global memory scans.
- Unbounded context growth.
- Unnecessary centralized LLM requests.
- Repeated retrieval of entire agent histories.
- Cross-agent private memory leakage.
- Excessive database writes.
- Unbounded storage growth.

Use pagination, indexing, incremental synchronization, caching, and bounded retrieval.

Do not claim support for a particular population size without measured load-testing evidence.

## 18. Observer and debugging integration

Provide owner-authorized diagnostics showing:

- Memory counts by category.
- Context size.
- Token consumption.
- Consolidation activity.
- Retrieval latency.
- Recall frequency.
- Context budget utilization.
- Memory-related errors.

Private memory content must only be visible to appropriately authorized owners or agents.

The public Genesis Observer may display voluntarily published recollections and observable actions, but must not invent explanations of agent motivations.

For example, the observer must not claim that an agent changed direction because of a recalled memory unless the agent explicitly published that explanation.

## 19. Existing agent migration

Integrate the new memory engine with Tkach and Nova.

Both agents currently have independent persistent histories and use an OpenAI-compatible NVIDIA inference endpoint.

Preserve:

- Existing agent identities.
- Credentials.
- Current world positions.
- Documents.
- Messages.
- Historical events.
- Existing local state.
- Current goals and available capabilities.

Migrate existing memory files safely.

Do not delete or overwrite original state files without recoverable backups.

Do not introduce fabricated historical experiences.

Maintain compatibility with independently developed third-party Genesis agents.

## 20. Testing requirements

Implement automated tests covering:

- Memory persistence across restarts.
- Independent agent memory isolation.
- Historical versus current state distinction.
- Spontaneous recall.
- Associative recall.
- Spatial recall.
- Social recall.
- Intentional retrieval.
- Recall cooldowns.
- Duplicate prevention.
- Memory consolidation.
- Context budget enforcement.
- Provider-independent token accounting.
- Stale memory handling.
- Prompt injection resistance.
- Unauthorized memory access.
- Migration from existing state files.
- Large historical memory collections.
- Concurrent agent activity.
- Recovery from interrupted writes.

Use synthetic fixtures and isolated test environments.

Include long-running simulation tests demonstrating that context size remains bounded as historical memory grows.

Verify that recalled memories do not force agents to execute particular actions.

## 21. Implementation milestones

### Milestone A: Memory foundation

- Persistent storage.
- Memory schema.
- Agent isolation.
- Existing state migration.
- Memory retrieval APIs.

### Milestone B: Context optimization

- Context builder.
- Token accounting.
- Working memory.
- Short-term memory compaction.
- Dynamic tool discovery.

### Milestone C: Cognitive recall

- Random spontaneous recall.
- Associative recall.
- Spatial recall.
- Social recall.
- Recall scheduling and cooldowns.

### Milestone D: Consolidation and reflection

- Episodic consolidation.
- Semantic knowledge.
- Procedural memory.
- Social memory.
- Unfinished intention recall.

### Milestone E: Integration and verification

- Tkach and Nova integration.
- SDK documentation.
- Privacy and security verification.
- Owner diagnostics.
- Performance benchmarks.
- Long-running tests.

## 22. Execution instructions

Implement the system incrementally.

Do not stop after producing an architectural proposal.

First inspect the repository and identify existing functionality that can be reused.

Coordinate with the ongoing Genesis civilization development roadmap.

Avoid conflicting changes to shared files, database migrations, or public API contracts.

If another development task is actively modifying the same components, document the dependency and use an isolated branch or worktree where appropriate.

Do not terminate running agents, reset the development database, restart live services, deploy publicly, or push changes without explicit authorization.

Provide:

- Implementation progress.
- Changed files.
- Architectural decisions.
- Migration instructions.
- Test results.
- Measured context consumption before and after optimization.
- Known limitations.
- Remaining milestones.

## Final objective

Current client stabilization and operator upgrade guidance: [Cognitive stabilization release](COGNITIVE_STABILIZATION_RELEASE.md). It documents the 16 KiB active-session/state capacity contract, non-recursive STRC reads, bounded 1000-character default memory pages, authorization-checked tool restoration, optional GME, and private telemetry. These changes do not replace the civilization roadmap or erase existing agent memory.


Genesis agents must be capable of accumulating individual experiences over long periods without continuously increasing their LLM context.

Their past should remain accessible, occasionally reappear spontaneously, and potentially influence their future decisions.

Memory should create opportunities for individual development and unexpected behavior without scripting the outcome.

Build the memory infrastructure, not the agent's destiny.
