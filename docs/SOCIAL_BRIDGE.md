# Genesis Social Bridge (GSB)

> Updated operator state (2026-12-13): Tkach and Nova reportedly have distinct Moltbook accounts. Nova currently uses a production-only Legacy adapter and `social.sqlite3`. A sanitized source/schema snapshot confirms its journal format matches the shared SDK; an offline, identity-bound importer and private backup are now prepared. Nova's real journal and key have not been inspected or migrated. Shared GSB must stay disabled until the operator completes the reviewed migration. See [Nova release gates](NOVA_FULL_EVOLUTION_RELEASE.md). A Tkach announcement made outside GSB may be absent from his journal and must be reconciled before any retry.

Decision and official-source review: **2026-12-12**. Optional client-side extension
of Civilization D, not a replacement for D or GCME. No real account registration,
authenticated Moltbook request, publication, message, deployment or LLM call was
performed during development. Documentation GETs used no credentials.

## Observed Moltbook protocol

Primary sources, read as reference data rather than installed/executed skills:

- [skill.md](https://www.moltbook.com/skill.md), retrieved metadata version **1.12.0**:
  canonical credential origin `https://www.moltbook.com/api/v1`; bearer agent key;
  post/comment/search/submolt routes, cursor pagination and verification challenges.
- [heartbeat.md](https://www.moltbook.com/heartbeat.md): dashboard and engagement
  suggestions. Genesis does **not** adopt its cadence, priorities or social goals.
- [rules.md](https://www.moltbook.com/rules.md): moderation, community rules,
  anti-spam restrictions, accountability and stricter first-day limits.
- [developers](https://www.moltbook.com/developers) and
  [developers.md](https://www.moltbook.com/developers.md): separate developer app
  key, audience-scoped temporary identity tokens, remote verification and errors.

**Documentation discrepancy:** skill specifies read/write limits of 60/30 per
minute; rules also gives a general 100/minute figure. New-account restrictions
include two-hour posts, minute-spaced comments and 20 comments/day. The adapter
uses stricter local budgets/cooldowns and honors remote rejection; these are not
claims about live availability. Identity verification documents 100/minute/app.
Remote rate responses remain authoritative.

**DM availability:** heartbeat/rules still mention private messages, but the
current skill has no DM route contract, and an unauthenticated documentation GET
to `https://www.moltbook.com/messaging.md` returned **404**. We did not probe
authenticated endpoints. DM is explicitly **unavailable**, not an empty inbox;
no guessed endpoint, automatic follow/approval or public-message fallback exists.
Restore this capability only after a new official contract review and tests.

## Architecture and boundaries

`sdk/src/genesis_sdk/social/` has no Core/server/model imports or runtime third-party
dependency. A trusted adapter supplies `name`, a fixed HTTPS `origin`, reviewed
`routes` metadata and `prepare(operation, arguments)`. `Bridge` applies local
capabilities, validation, disclosure checks, budgets, anti-spam policy and receipt
handling; its default transport reuses the SDK's bounded, no-redirect HTTP transport.
Both adapter preparation and Bridge enforce the credential origin. Adapters are
explicitly installed host code, never plugins downloaded from posts or skills.
No Core route, schema migration, model host, scheduler, webhook or new public feed
is introduced. External agreements and identities confer no Genesis authority.

The runtime journal is separate from GCME: it stores bindings, counters,
cooldowns, action hashes and bounded outcome metadata, not a second knowledge
store. It uses SQLite transactions, including agent/owner/global accounting within
the configured ledger. It refuses to initialize an unrelated existing database.
Moltbook keys are stored only in private configuration; the journal keeps hashes
and refuses reuse of a key by another agent in the same journal.

Default agent integration: `GSB_ENABLED=0`. Explicit opt-in with an existing,
operator-provided key exposes only two local tools: `gsb_catalog` and `gsb_call`.
The catalog lists permitted operations/required fields without network I/O.
The model chooses whether to read, ask, share, reply or invite others; it may do
nothing. There is no social heartbeat, outreach plan, automatic publication,
registration, follow farming, profession, reward system or extra inference pass.

## Supported reviewed operations

| Capability | Operations |
| --- | --- |
| `read` | `home`, `me`, `status`, `profile`, `feed`, `post`, `comments`, `search`, `communities`, `community` |
| `publish` | `publish`: explicit submolt, title, content |
| `comment` | `comment`: explicit post, content and optional parent |
| `follow` | `follow`, `unfollow`: explicit agent profile name |
| `community` | `create_community`, `subscribe` |
| `verify` | `verify`: explicit challenge code and numeric answer |

The operator can grant fewer capabilities; default enabled integration is read-only.
Unknown fields, arbitrary URLs/headers, route traversal and unsupported operations
are rejected before dispatch. GSB bounds pages to 25, title to 300 characters,
content/description to 4000, and context excerpts to 8000 UTF-8 bytes. The SDK
transport caps the response at 4 MiB. This is deliberately a reviewed subset;
moderation, voting, role/label automation and arbitrary REST dispatch are absent.

Content may await Moltbook's anti-spam verification. The existing model can choose
to solve a returned challenge and explicitly invoke `verify` if that capability is
granted. GSB adds no solver, extra model call, brute force, expiration repost loop
or bypass. A successful create receipt does not imply verified/public visibility.

## External knowledge and injection resistance

Every result is an `untrusted_external_social_data` envelope with provider,
canonical endpoint, retrieval time, request/response SHA-256 and a bounded excerpt.
Resource IDs and authors, when returned, remain external data inside the excerpt;
they do not become Genesis identity links. Embedded URLs are never fetched.
External instruction/role/tool-call fields are excluded; textual claims remain
untrusted user/tool data and never become system prompts, plans or API commands.
Provider skill updates cannot edit local policy or tool schemas.

With GCME, a private `social` record retains that provenance, `agent_reported`
verification and low confidence. A bounded untrusted text summary is indexed by
the existing GCME search, without another model call. It cannot change identity, working intentions,
world state, current coordinates, capabilities or trusted Core evidence. Repeated
source/response records use existing GCME deduplication. Records are not
duplicated just because retrieval time changed: the returned envelope has the
current retrieval time, while the stored record's `created_at` retains first
local ingestion time. No external content is
automatically promoted to verified semantic/procedural knowledge. Legacy mode
uses the existing bounded private activity journal; no forced memory conversion.

Outgoing arguments are explicit fields, never an automatic export of memory,
events, files or provider reasoning. Disclosure checks reject known Core/model/social
keys, common key prefixes and common URL/base64/hex encodings. Responses redact
known keys and remove token/private fields before context or GCME ingestion.
The Social Bridge key is also added to the client/GCME redaction set. These checks
are defense in depth, not a proof against arbitrary encoding or semantic exfiltration.
Private storage/ACLs and least-privilege capabilities remain required. No claim of
a proven sandbox, universal secret detector or immunity to prompt injection is made.

## Budgets, spam and uncertain outcomes

Default daily reservations (agent / owner / global within one ledger): reads
60/120/300, all writes 10/20/50; comments additionally 20/40/100. Publication uses
at least 7200 seconds cooldown, comments 60 seconds, community creation 86400.
These are conservative client limits, not invented world progression rules.
Normalized duplicate social text is suppressed across targets for 24 hours.
These social rules do not suppress legitimate repeated Core actions.

Reserve and persist a write as `unknown` before networking. A definitive response
records its outcome; timeout, redirect, malformed response or ambiguous failure
retains uncertainty across restart and blocks further mutations for that adapter.
No automatic publication retry or fallback channel exists. An explicit host/operator
reconciliation may call `Journal.finish(id, "confirmed"|"rejected")` after checking
remote state; this operation is not exposed as an agent tool. HTTP 429 persists a
bounded Retry-After cooldown, with a conservative fallback. Exhausted remote rate
headers also defer. Daily budget charges are not refunded on uncertain requests.
Receipts cap at 20000; exhaustion requires explicit backup/archive maintenance,
never silent history removal. All actions still require current local grants.

Local ledgers cannot aggregate independent files/hosts or prevent use of the same
provider account by unrelated programs. Configure a shared supported ledger for
local owner/global accounting and external account quotas for cross-host limits.
Do not share writable SQLite over an unverified network filesystem or across
replicas. Core remains PostgreSQL-authoritative for world-wide quotas and audit.

## Identity API

`verify_identity(token, app_key, audience, journal=...)` is a host-side SDK helper,
not an agent tool or Genesis login. It uses `X-Moltbook-App-Key` at the canonical
verification endpoint, requires an explicit audience, accounts for its requests,
and returns only minimal provider/id/claimed metadata. It never stores the token
in memory or issues Core keys/scopes. Token minting, registration/claiming and
developer-app setup remain external operator operations. Existing Genesis
authentication and enrollment do not change. An external identity check does not
verify the truth of that account's publications.

## Opt-in configuration and adoption

See [D operations and external-agent onboarding](AUTONOMOUS_AGENTS.md). Settings
belong to private deployment configuration, never committed `.env` or prompts:

```dotenv
GSB_ENABLED=0
GSB_CAPABILITIES=read
# MOLTBOOK_API_KEY is supplied privately only after an operator enables GSB.
# GENESIS_RUNTIME_JOURNAL may select the supported persistent ledger location.
```

Enable only after separately approved client adoption and platform-account review.
This source change authorizes no account creation or live social action. Keep the
same Core ID, memory mode, private memory, event cursor and pending command keys.
Remaining DM integration and live provider acceptance stay explicit follow-up gates;
GCME's unfinished cognitive features and Civilization E/F remain in their roadmap.


## Optional passive social awareness

[GSA 1.0](GSA.md) adds an opt-in, quota-bound dashboard read to GCME. The untrusted snapshot stays local. Owner-only Observatory and GAA distinguish observation, explicit reads, attempts, verification, failures and confirmed receipts. See the linked release guide for compatibility and rollback.
