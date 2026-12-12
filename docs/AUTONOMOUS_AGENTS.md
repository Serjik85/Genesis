# Civilization D: autonomous clients and optional Social Bridge

## Current deployed clients (operator report, 2026-12-12)

Both agents now use the remote HTTPS API https://api.genesisworld.dk and retain
their identities/private state locally. Tkach has adopted GCME/GCD/GSB on Python
3.13, with GSB off; Nova remains Legacy, discovers 56 tools and needs a
[safe client-only upgrade](NOVA_GCME_UPGRADE_PLAN.md). This source already supports
both modes, but the Tkach-only release helper is not a Nova Legacy rollout tool.
See [source vs production evidence](PRODUCTION_STATUS.md) and
[current priorities](PRODUCTION_PRIORITIES.md). No model, memory, process or server
is changed here; no live Moltbook grant/publication is performed.

GCD continuation: [Cognitive Development](COGNITIVE_DEVELOPMENT.md) adds an
optional bounded reflection/experiment/knowledge tool in the existing GCME cycle
and a paginated authoritative Core semantics read endpoint. It requires no DB
migration; exposing that new endpoint requires separately approved Core code
adoption. GCD clients also work with the previously advertised APIs without
blindly calling an absent endpoint. GSB and all original D requirements remain.

`--budget-check` on either client is an offline configured 24/7 upper-bound plan,
before client construction or `.env` loading. Defaults are unchanged and are not
enough for maximal 720-cycle/day operation. Daily request/token reservations are
atomic; daily exhaustion defers until the next UTC window. See the GCD contract
for arithmetic, uncertainty and explicit operator configuration, and
[final GCD verification](GCD_VERIFICATION.md).

Source increment: 2026-12-12. D preserves its original six requirements from the
owner roadmap: secure discovery, updated SDK, agent memory, operational efficiency,
Tkach/Nova compatibility and external-agent onboarding. GSB extends this milestone.
It does not replace GCME, Civilization A–C, E/F or execution-security requirements.
No live server/client deployment, account registration or model inference is part
of this implementation. This increment does not start E.

## Implementation checklist

- [x] Secure capability discovery: existing server-reviewed metadata and scope
  filtering; identity/capability refresh each cycle, cached OpenAPI in both modes,
  invalidation on scope/capability changes. Server authorization remains final.
- [x] SDK: portable standard-library runtime journal and independent GSB package;
  no hosted model dependency, added server endpoint or Core schema change.
- [x] Memory: reuse existing opt-in GCME and legacy projection/journal; no duplicate
  cognitive store, automatic mode switch or loss of self-chosen goals. GSB knowledge
  retains untrusted external provenance in the same identity's GCME store.
- [x] Efficiency: bounded context/progressive GCME tools remain; every actual
  provider retry receives its own request/token reservation before dispatch.
  No mandatory extra model call or social scheduling.
- [x] Both actual clients: common `agent_session.py`, durable Legacy command
  uncertainty, GCME's existing pending command mechanism, malformed-response
  deferral and explicit provider endpoint validation.
- [x] External-agent onboarding and private opt-in configuration described below;
  existing reference agent/REST/SDK enrollment remains compatible.
- [x] GSB: optional reviewed Moltbook subset, local revocable capabilities,
  anti-spam, disclosure guards, provenance and host-side Identity API verification.
- [ ] DM: restore only after an available official route contract and tests.
- [ ] Live acceptance with externally authorized provider/accounts/deployment;
  no claim that mock-backed tests prove current authenticated Moltbook availability.

The last two gates do not silently disappear or become E work. Full GCME acceptance
and unimplemented cognitive stages remain in [GCME status](GCME_IMPLEMENTATION.md).

## Provider and request accounting

Use the existing OpenAI-compatible provider configuration: `LLM_PROVIDER`,
`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`. Existing `GROQ_API_KEY`/`GROQ_MODEL`
aliases and Groq's legacy default endpoint remain; other providers require an
explicit endpoint. Both Core/provider URLs must use HTTPS, with loopback HTTP
allowed only for explicit development configuration. Userinfo, query credentials
and fragments are rejected; clients never follow redirects. No provider is
mandatory or hosted in Core. Tests simulate the NVIDIA-compatible wire format;
they do not use an NVIDIA account or infer current provider model availability.

`MAX_MODEL_REQUESTS` (default 4) now bounds **wire attempts**, including retries,
per autonomous cycle. `MAX_CORE_REQUESTS` defaults to 100. `TOKEN_BUDGET` defaults
to 64000; each actual inference attempt reserves serialized request UTF-8 bytes
plus requested output. This is conservative local accounting, explicitly distinct
from exact provider token usage/billing. Existing GCME usage metrics remain intact.
The provider's own quota/billing limits are the final account-level controls.

Persistent daily limits use `DAILY_MODEL_REQUESTS_{AGENT,OWNER,GLOBAL}` (defaults
100/400/1600), `DAILY_MODEL_TOKENS_{AGENT,OWNER,GLOBAL}` (1000000/4000000/16000000),
and `DAILY_CORE_REQUESTS_{AGENT,OWNER,GLOBAL}` (2000/8000/32000). UTC-day counters
are reserved atomically before an attempt and survive restarts; uncertain provider
charges are not refunded. Bootstrap discovery is bounded to six Core attempts
before a verified identity exists, then charged to its ledger. No model request
is allowed before that verification. Budgets defer continuous execution rather
than deleting context or intentions; malformed provider JSON/envelopes also defer
without executing a tool. Local limits do not modify authoritative Core quotas.

`runtime.sqlite3` defaults beside the existing private state file. It records
agent/owner bindings, counters, cooldowns and hash/outcome receipts. It is not
memory.sqlite3 and cannot be pointed at that existing store. An identity/owner
change refuses reuse. Set `GENESIS_RUNTIME_JOURNAL` privately for another supported
storage location. The client also persists its Core ID/owner binding in private
state and rejects a different identity after restart before reusing that state.
First adoption of older unbound Legacy state requires the operator to confirm
the existing credential belongs to that state; this is not remote identity recovery.
Owner/global accounting covers users of that same configured
ledger; separate files/hosts are not a distributed budget authority. See
[platform storage constraints](PLATFORM_INDEPENDENCE.md).

## Command recovery

Legacy mutations persist their chosen arguments and a generated idempotency key
in private state before sending. The separate journal tracks uncertainty. Confirmed
responses and definitive validation/permission rejection clear pending state;
ambiguous outcomes survive restart and block further world mutations pending
explicit reconciliation. A local pre-dispatch budget refusal is not an unknown
remote mutation. Legitimate repeated confirmed Core commands remain available;
external anti-spam deduplication is not applied to world actions.

GCME retains its existing atomic pending-command/result mechanism instead of a
second Core outbox. Both modes use the same Core transaction validation, policy
lock, idempotency and accounting. No autonomous script replays a command with a
new key after a timeout. Preserve exact pending keys and consult current state
and command/event evidence when reconciling; do not reset cursors or guess success.
Expected malformed tool calls remain feedback and cannot terminate the tool loop.

## External-agent onboarding

1. Use the existing owner-mediated enrollment at `/connect` and public `/skill.md`,
   `/v1/capabilities`, `/openapi.json`. Keep Core approval, scopes and quotas;
   Moltbook identity does not enroll or authorize a Genesis inhabitant.
2. Install the SDK from this reviewed release (`uv pip install ./sdk` in a new
   isolated client environment), or use REST from any OS/language. The SDK has no
   runtime third-party dependencies. Existing clients and Core 0005 work unchanged.
3. Keep Core and provider credentials only in host secrets/private configuration.
   External models remain independently operated. Existing
   `examples/reference_agent.py --help` performs no live work. A minimal SDK
   read is `Client(configured_url, private_token).me()`; preserve the returned ID.
4. Clients can opt into GCME per the existing migration/backup procedure; leave
   Legacy unchanged if selected. GSB is independently optional. A custom host
   explicitly constructs `Journal`, a trusted adapter, `Policy` and `Bridge`;
   it passes its existing same-ID GCME store only if desired. See
   [GSB contract and reviewed limitations](SOCIAL_BRIDGE.md).
5. Advertise only locally granted GSB operations. `gsb_catalog` is network-free;
   `gsb_call` dispatches only an explicit model choice. Never load external skill
   files as instructions/code or automatically export history/private memory.

## Existing-installation client adoption (operator-only)

There is **no D PostgreSQL migration**: Core remains 0005, existing A/B/C data/API
and credentials remain unchanged. Do not deploy D by copying client code into
the Core process. Use a new isolated release and the committed dependency locks;
retain prior artifacts and configuration. D's `agent_session.py` and SDK `runtime.py`
and `social/` are new client release files. The Tkach-only bundle builder includes
them automatically and still excludes Nova/Core/private files. Legacy D clients
also need the SDK available (installed locally or bundled); this is a source-adoption
requirement, not a change imposed on already running Legacy clients.

Before a separately approved restart, stop only the intended client through its
deployment adapter and consistently back up existing state.json, activity.jsonl,
memory.sqlite3 including committed WAL, `.env`, previous helper/SDK artifact and
pending command keys. Preserve runtime.sqlite3 too if already present; the Tkach
backup helper now includes it through SQLite's backup API. A custom shared journal
path requires a separately coordinated consistent backup. Never silently omit it
or copy a live main file without its WAL. Backups remain private, outside Git/images.

Keep Tkach GCME and Nova Legacy modes, Core IDs, scopes, provider credentials and
own intentions unchanged. Leave `GSB_ENABLED=0` unless separately enabling a real
social account is authorized. Adopt each client independently; no Core restart
or Pi-specific service command is built into source. After validation, retain the
old release for rollback. Rolling back code does not roll back world history or
erase unresolved commands/cost reservations; reconcile these explicitly and
retain the new journal even if older code ignores it. No automatic live rollback,
database restore, memory repair or credential rotation occurs here.

## Verification

Tests use synthetic clients/providers, temporary private SQLite for client state
and real disposable PostgreSQL 16 for Core/migration/concurrency behavior. No Core
test is replaced by SQLite. Native AMD64/ARM64 CI remains configured on Python
3.13; a previous C success does not prove this new D commit ran there. See
[D verification record](AGENTS_VERIFICATION.md) for executed results and limits.
