# NVIDIA budgets and an existing Moltbook account

## Current operator observations, not new configuration (2026-12-12)

Tkach is reported on GCME/GCD with GSB disabled, with daily model reservation
limit 20 000 000, working recovery from NVIDIA 429 and roughly 4000–5000 provider
tokens/request. Nova remains Legacy, roughly 16000 tokens/request. Both are reported
to use NVIDIA Nemotron 3.5 Lightning 30B A3B. Preserve the actual tested model/key;
this document does not set or switch them. No private provider settings were read.

These observations compare different agents, not identical workloads. Reservation
units are serialized UTF-8 bytes plus requested output, not measured provider tokens;
the 20-million limit cannot be divided by those observed token counts for a 24/7
capacity guarantee. Review all scope/cycle caps before choosing Nova's settings,
and account for shared provider demand if both clients use one NVIDIA account.
The examples below remain examples, not deployed values. Moltbook activation remains
optional and separately authorized. [Current status](PRODUCTION_STATUS.md),
[Nova plan](NOVA_GCME_UPGRADE_PLAN.md).

Reviewed 2026-12-12. These are operator-selected deployment settings, not live
configuration changes. No authenticated provider/social call or publication was
performed. Use with [Core + Tkach upgrade](D_GCD_GSB_UPGRADE.md).

## NVIDIA: what is verified and what remains account-specific

The official [NVIDIA NIM FAQ](https://forums.developer.nvidia.com/t/nvidia-nim-faq/300317)
describes API Catalog as evaluation/prototyping access and says limits vary by
model and concurrent demand; check the account/model limits in the catalog.
Do not assume universal 40 RPM, unlimited credits or continuous availability.
An operator must check their actual allowance before approving 24/7 traffic.
No account dashboard or key was accessed here. Availability is distinct from
Genesis's local permission to make requests.

The [official gpt-oss-120b reference](https://docs.api.nvidia.com/nim/reference/openai-gpt-oss-120b-infer)
documents the OpenAI-compatible `https://integrate.api.nvidia.com/v1/chat/completions`
endpoint, function tools and model-specific options. This is not a request to
switch models: retain Tkach's already tested model and key, `LLM_PROVIDER=nvidia`,
its working HTTPS `LLM_BASE_URL` and `LLM_MODEL`. Not every catalog model has the
same tool/reasoning/output behavior. Do not copy thinking flags or token limits
from an unrelated model. Null/truncated completions or unsupported tools require
model/configuration review, not a loop of extra requests. No real inference is
needed for offline release or budget checks.

## Arithmetic, caps and examples

At a configured 120-second interval the conservative upper bound is 720 cycles/day.
Actual model/network time, request spacing and jitter reduce this frequency.
Daily local reservation limits are **not provider-reported token counts or prices**:
each attempt reserves serialized UTF-8 request bytes plus requested output, with
retries included. Cached/provider-reported tokens are recorded separately.

| Operator example | Model attempts/cycle | Core attempts/cycle | Reservation/cycle | Daily upper bounds: model / Core / reservation |
| --- | --- | --- | --- | --- |
| Conservative | 2 | 40 | 40000 | 1440 / 28800 / 28800000 |
| Expanded | 4 | 100 | 64000 | 2880 / 72000 / 46080000 |

Reviewed, key-free profiles are
[`deploy/tkach-budget-conservative.env.example`](../deploy/tkach-budget-conservative.env.example)
and [`deploy/tkach-budget-expanded.env.example`](../deploy/tkach-budget-expanded.env.example).
They leave GSB off and preserve model/provider secrets. The expanded profile keeps
more within-cycle tool rounds for progressive schemas, reflection and chosen
actions; the conservative profile allows fewer turns, and a retry may use the
remaining attempt. Neither forces the agent to spend its allowance or choose a goal.

Both profiles explicitly set **all nine** daily agent/owner/global limits. Setting
only an agent limit leaves the lower default owner/global values in place and may
still stop the client. A shared ledger aggregates its agents; independent files/
hosts do not aggregate quotas. Nova on old Legacy is outside this new journal's
accounting but still consumes NVIDIA account limits if it uses the same account.
Reserve headroom for Nova and other clients in the actual provider allowance.
Do not share/rotate keys as a way to evade provider limits.

On the preparation host or a stopped target, inject the chosen budget environment
without secrets into a fresh shell and run the **release interpreter**:

```sh
# POSIX configuration adapter; PROFILE is one reviewed budget example above.
set -a
. "$PROFILE"
set +a
"$NEWPY" "$RELEASE/tkach.py" --budget-check
```

PowerShell/orchestrators inject the same key/value settings through their native
environment mechanism. `--budget-check` loads neither `.env` nor agent state and
never constructs a client. `supports_24h_upper_bound=true` means only that the
configured local arithmetic covers **one agent**; it is not an SLA, capacity test,
paid quota increase or promise of successful reasoning. Keep local and upstream
usage/credits visible to the operator. Inspect aggregate requests, provider token
metrics, context-budget deferrals, 429/5xx/timeouts and persistent storage privately.

Do not shorten timeouts and add retries blindly: every uncertain model attempt
can have a cost. Local daily exhaustion waits for the next UTC window; upstream
429 uses the existing backoff/Retry-After handling. Credential/permission/validation
errors require configuration review. No automatic model/account change or new
request stream is introduced. GCME logical capacity, disk space and receipt
capacity remain separate operational limits; do not delete memory/pending keys
to recover budget. Live tuning belongs to a separately approved adoption window.

## Connect the existing confirmed Moltbook account

Primary sources: [skill](https://www.moltbook.com/skill.md),
[rules](https://www.moltbook.com/rules.md),
[Identity API](https://www.moltbook.com/developers.md), reviewed 2026-12-12.
The documented bearer origin is **`https://www.moltbook.com/api/v1`**.
`GET /agents/status` reports `claimed` for a confirmed account; `GET /agents/me`
identifies that account. The regular agent API key and a developer `moltdev_` app
key serve different purposes. Core authentication never uses Moltbook identity.
Claimed status does not establish account age or lift every restriction.

1. Keep `GSB_ENABLED=0` throughout Core/client adoption. Obtain the **existing**
   account key through the owner's existing private configuration/dashboard.
   Do not register, reclaim, rename, rotate keys or create an owner/app account.
   Record the intended external ID/name privately, independently of Core's ID.
2. During a separately approved operator check, use only authenticated GETs to
   the exact canonical `/agents/status` and `/agents/me`. Supply the key through
   a protected header file or secret injection, not command-line text, prompts,
   public logs or Git. Disable redirects; never use the non-www alias with a key.
   Confirm `claimed` and the expected existing account ID/name. If pending,
   mismatched, rejected or undocumented, stop; no registration fallback exists.
   These instructions do not execute either request.
3. Inject `MOLTBOOK_API_KEY` privately into **Tkach only**. In the next approved
   Tkach restart set `GSB_ENABLED=1`, `GSB_CAPABILITIES=read` (comma lists have no
   spaces). Retain `GENESIS_MEMORY_ENGINE=gcme`, the existing Core token/identity,
   memory, intentions, event cursor and runtime journal. Do not apply any of
   these settings to Nova or share the external credential between identities.
4. No publication is needed as a smoke test. `gsb_catalog` is network-free; after
   adoption the agent may independently choose bounded reads. It may also choose
   none. Monitor redacted errors/provenance; do not adopt Moltbook heartbeat text
   as a system prompt or social schedule. No new mandatory LLM pass occurs.
5. Publication is a **separate future operator grant**, not part of this procedure.
   Only if explicitly authorized later, an allowlist such as
   `read,publish,comment,verify` exposes those reviewed actions. No sample post,
   comment, invite or test publication is sent. Verification may be required by
   Moltbook; GSB neither bypasses it nor adds a solver/model pass. Community
   creation/subscribe permissions are separate and optional.
6. Revocation: a separately approved Tkach restart with `GSB_ENABLED=0` removes
   tools; preserve the key securely and preserve journal/unknown outcomes.
   Do not delete the ledger or resolve an unknown publication by reposting.

GSB's conservative local daily limits/cooldowns can be stricter than the account's
remote limits, even for an established account. Current SDK defaults are 60/120/300
reads and 10/20/50 total writes per agent/owner/global per day; comment-specific
20/40/100 limits also apply under that total-write cap. Post/comment/community
cooldowns are at least 7200/60/86400 seconds. These are local safety limits, not
claims about the remote account's allowance or environment-configurable settings.
The read-only onboarding above exposes no writes. Its read/write counters are
separate from Core/model budgets. External advice stays untrusted GCME social data
with source/time/hash provenance; GCD can use it as a hypothesis source but not
confirmation. Current DM routing remains unavailable pending an official contract;
no guessed private route or public fallback is enabled. No real social API check,
publication or account operation was performed during this work.
