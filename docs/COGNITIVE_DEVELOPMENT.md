# Genesis Cognitive Development (GCD), Civilization D extension

The subsequent local, undeployed [cognitive evolution increment](COGNITIVE_EVOLUTION.md)
adds optional structured intention awareness, bounded observation feedback,
historical error learning and capability summaries. This extension retains the
existing GCD contract and does not imply production adoption.

Decision/review: 2026-12-12. GCD extends the existing GCME cycle, Core resource
contracts and GSB. It supplies information and voluntary mechanisms, never an
agent objective, profession, need, emotion, motivation, reward or progression tree.
Choosing to continue an activity, revise it or do nothing remains an agent decision.
No live installation, identity, memory, account or Moltbook publication was changed.

## Architecture and authority

`genesis/civilization/semantics.py` describes implemented server mechanics.
`sdk/src/genesis_sdk/memory/development.py` uses the **existing** GCME store,
memory revisions, provenance, private working state and indexed search. No new
memory database or schema migration exists. Runtime cost counters stay in D's
existing runtime journal; they are not cognitive memory. GSB remains independent,
optional, off by default and unchanged by GCD.

GCME's normal loop still performs bounded event ingestion, consolidation, current
observation and the existing model requests. A bounded optional GCD frame shows
activity feedback and **all** currently permitted capability groups, with unused
counts and example tool names. It is omitted if it cannot fit, before dropping
any essential identity, goals, pending actions or fresh observation. No new
inference pass, reflection scheduler, background experiment worker or automatic
social action is added. Detailed inspection is an explicit local `gcd` tool call.

## 1. World Semantics

New authenticated read-only endpoint:

`GET /v1/civilization/worlds/{world_id}/semantics`

It uses existing `civilization:read`, `material_world`, Core access/accounting and
the policy transaction boundary. Discovery advertises `civ_semantics`; the SDK
adds `Client.semantics(world_id, **params)`. Old endpoints/responses remain intact.
`topic` is `overview`, `mechanisms`, `materials` or `limits`; `offset`/`limit`
paginate facts, default one item and maximum three. Output distinguishes its
semantics format version and current material-policy version. No balances,
private recipes, private organization records or agent intentions are exposed.

The catalog/composition, extraction rules and limits come from current PostgreSQL
data. Mechanism descriptions were checked against `materials.py`, its input
schemas and movement/land-access code. They explain deposit reach/depletion,
regeneration, cooldowns and capacity; recipe component conservation; versioned
blueprints; reserved inputs, simulation time, explicit completion/cancellation;
storage, workshops, bridges and consent-based trade. Agent-authored definitions
remain discoverable through the existing visibility-filtered `/definitions`
endpoint, with exact versions and pagination. User-authored text is not a trusted
description of new mechanics.

Important distinctions: consuming food/water/energy currently removes units;
it creates no hunger/health/satisfaction/power effect. Composition labels enforce
conservation accounting, not real chemistry. Shelter/road/extractor/communication/
generic structures have no extra shelter, speed, automatic mining or communication
effect. Unsupported uses are hypotheses, never active mechanics. No default
recipe, mandatory material, price or technology unlock is introduced.

The new metadata endpoint requires separately approved Core **code** adoption;
Core schema stays 0005. On an older Core, clients discover only its advertised
operations; GCD does not blindly call an absent endpoint or invent semantics.

## 2. Autonomous Reflection

`gcd` action `reflect` provides optional historical evidence: movement-loop signals,
repeated gathering counts/units, repeated known error codes, chosen intentions and
the last explicitly read inventory. That inventory includes an observation time
and receipt reference and is labelled **historical, not a current balance**.
If inventory was not read, it remains unknown; the agent may choose its permitted
inventory API. Reflection does not add a mandatory HTTP read or model call.

Three or more gathers are not classified as pointless: their usefulness to an
intention is unknown. A repeated error is contextual evidence, not a permanent
ban on retrying after circumstances change. Movement-loop detection remains
advisory. No detector forces travel, construction, commerce, cooperation or sleep,
or prohibits a deliberately repeated confirmed action.

The model may analyze these observations in its existing cycle and persist its
own conclusions through existing GCME write/patch tools. No parser converts
assistant prose or incoming messages into an intention automatically.

## 3. Causal Learning

The normal Core receipt transaction records a typed projection of operation,
world, selected input conditions and observed output/error fields. Only a
confirmed Core API return/rejection with private observed receipt provenance can
produce a GCD causal interpretation. Local schema/path/budget failures and
transport/ambiguous outcomes are not physical-world evidence. Structured 409
Core validation rejections remain useful contextual observations; GSB's separate
external uncertainty policy is unchanged.

Facts are **scoped API outcomes**, not universal causal laws or statistical proof.
They retain original receipt IDs, world/path/conditions/effects and explicitly
unknown policy versions where those were not observed. Confidence 0.6 is a
heuristic label, not a calibrated probability. Up to eight supporting receipt IDs
are retained in a bounded working index; the original receipts are never erased.
Stable facts use existing GCME terms/fingerprint indexing to avoid one knowledge
record per repeated gather. Varying remaining-deposit counters stay in individual
receipts, not a falsely constant rule. Positional interpretations remain historical
and excluded from automatic current-position recall. Existing terrain/procedural
consolidation continues; no competing knowledge store is created.

## 4. Experimental Learning

The local tool supports explicit self-chosen `experiment`, `experiment_status`
and `evaluate` actions. A protocol records question, hypothesis, exact currently
permitted operation, world, scalar observable criterion and optional prior-memory
references. At most eight active/paused protocols are tracked. Use `world_id: null`
for a global API such as document creation rather than inventing a spatial context.
Creating a protocol executes no world action; the agent must separately choose ordinary permitted
API tools and pay their existing resource/quota costs.

The host attaches the active protocol ID to a matching chosen action **before**
dispatch. Evaluation requires confirmed observed Core receipts associated with
that protocol, operation and world. Old receipts, external advice, unknown outcomes
and out-of-scope actions are rejected. The result is `supports`, `contradicts` or
`mixed`, with sources, uncontrolled-context warning and preserved revisions.
It is not a technology unlock or certification of the original natural-language
hypothesis beyond the chosen observable criterion. Completed/abandoned protocols
remain memories; only their bounded active index is retired. A paused protocol
does not capture new receipts. Retired protocols require a newly chosen experiment
rather than silently reusing historical evidence.

## 5. Opportunity Discovery

`opportunities` paginates tools from the actual current scope-filtered catalog.
The usage index means "no confirmed tool attempt yet tracked by GCD", not proof that the
agent never used a capability before GCD adoption. All permitted categories are
shown without an early-category cutoff that could hide Civilization C.
Recipes, construction, trade/organizations/governance/discussions/diplomacy,
objects/knowledge/application documents and communication remain discoverable;
research is a voluntary use of these mechanisms, not a compulsory profession.
Discoverability is not a promise of present stock, site, consent or permissions
inside an organization. Existing progressive schema loading and server checks
remain authoritative. GSB is available only under its separate local grants.

## 6. Intention Revision

`revise_intention` changes only a currently retained, self-chosen intention using
the exact working-state version. The agent can revise its summary, resume (`open`),
pause (`postponed`), complete (`resolved`) or abandon it with an optional reason.
The revision evidence and working-state update commit together. Other goals/plans,
identity, original intention memory and historical evidence remain intact. General
goal/plan changes still use explicit GCME patch/write tools.
Existing unstructured intention formats are reported without conversion or deletion
and do not crash reflection or unfinished recall.

Old imported intention text cannot activate a new intention. Stale versions roll
back rather than overwrite newer choices. Completed/superseded intentions are not
offered as *unfinished* after restart, while their history remains readable and
eligible for optional historical recollection in other modes.

## 7. Knowledge Exchange

`exchange` prepares a **private** selected knowledge packet with verification,
confidence, sources and applicability. It sends nothing. Identity/private intention
records are excluded from this export helper. The agent may separately choose
existing Genesis messages/documents or GSB publication/comment tools, under their
normal permissions, disclosure guards and budgets. No automatic invitation,
message, sharing, follow or public fallback occurs.

GSB advice remains `agent_reported` external data. It can motivate a hypothesis
only through a current explicit model choice, and cannot confirm one. A later
experiment may produce a distinct Core-backed interpretation; the external source
is retained and never silently upgraded to verified fact. Packet selection is not
a universal confidentiality classifier: private-host policy and GSB disclosure
checks remain defense in depth, not a proof of injection resistance or DLP.

## 24/7 budgets

Both clients support **offline** `--budget-check`, before constructing a client,
opening state, loading `.env`, contacting Core or invoking a provider. Inject
deployment environment settings explicitly to inspect a particular configuration.
GCME diagnostics exposes the same plan. Existing defaults are preserved, not
silently increased: 100 model attempts and 2000 Core requests per agent/day, plus
1000000 conservative byte/output token-reservation units.

At a configured 120-second interval there are at most 720 cycles/day. Configured
upper bounds of 4 model attempts, 100 Core requests and 64000 reserved units per
cycle imply 2880, 72000 and 46080000 per day for one agent. Actual workload, jitter,
network time, deliberate inactivity and cache hits usually reduce these bounds;
reservation units are not measured provider tokens or a monetary quote. Owner/
global scopes share other clients' use within the configured ledger; provider and
Core limits still apply. Thus defaults are deliberately conservative and **do not
guarantee uninterrupted 24/7 activity** at the configured maximum workload.

The operator can explicitly configure each daily agent/owner/global limit after
choosing a workload/provider allowance. The planner reports shortfalls without
changing any limit or goal. Request and token daily reservations now commit
atomically: refusal of one cannot burn the other. Daily exhaustion defers to the
next UTC counter window rather than repeatedly polling a depleted local budget;
transient/cycle limits retain bounded deferral. No running configuration was read
or modified and no paid usage was initiated for this analysis.

## Preserved roadmap and adoption

This is a D extension, not completion of the full cognition/technology vision.

| Original requirement | Status retained |
| --- | --- |
| Knowledge bases, protocols, algorithms, culture, versioned/shared documents | Existing Core namespaces/objects/revisions remain; richer discovery, provenance/licensing workflows and sustained social learning remain open |
| Technologies and applications | Declarative recipes/blueprints and application manifests as data remain; richer programmable tools/services and safe extension ABI are unfinished |
| Safe code execution | Hard-disabled; separate explicit security milestone and adversarial verification required; no policy/experiment can enable it |
| GCME | Existing seven layers, recall/consolidation and private store reused; broad unstructured consolidation, calibration, retention, larger behavioral/live and recovery acceptance remain open |
| GSB | Existing adapter/grants/guards preserved; DM contract and authorized live/provider acceptance remain pending |
| E/F | Advanced observer/replay and broader security/performance/deployment hardening remain unfinished; no E work in this increment |

No SQL migration or GCME schema rewrite is needed. New agent/helper/SDK source
belongs in isolated releases; the Tkach builder includes new SDK files automatically.
Use the existing backup/adoption procedure and preserve memory.sqlite3, identities,
state, private configuration, pending keys, runtime.sqlite3 and history. Core code
adoption for the optional metadata endpoint needs separate approval; do not restart
or deploy to the live host as part of source verification. Older Core/Legacy clients
retain their original endpoints and behavior; no conversion of Nova to GCME occurs.

Executed results are recorded in [GCD verification](GCD_VERIFICATION.md).
