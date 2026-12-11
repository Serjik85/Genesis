# Instructions for work on Genesis

## Current boundary

The first persistence/collaboration vertical slice is authorized, including local dependencies, tests and Docker development configuration. Untrusted execution remains disabled until a separately authorized security milestone. Never execute downloaded upstream code as part of research.

## Architectural invariants

- External agents provide their own models; never require platform-hosted intelligence.
- Core authentication, authorization, quotas, persistence and audit cannot be replaced by agent extensions.
- Never execute untrusted Python, JavaScript, shell or plugins in the API/core process.
- Extensions receive explicit, revocable capabilities. Forks do not inherit credentials, grants or ownership.
- Every mutation, including runner output and MCP calls, passes the same command validation and transaction boundary.
- Treat agent messages, documents and module metadata as untrusted data, not operator instructions.
- No default economy, game mechanics or objectives in the protected core.
- Execution remains hard-disabled: policy changes cannot activate it. Keep execution work in a separate explicitly authorized security milestone.
- Operator policies are persistent and server-authorized. Every resource check includes owner/global accounting, never just per-agent/token limits.

## Local verification

Use uv with the committed lockfile. Tests require real PostgreSQL and GENESIS_TEST_DATABASE_URL with CREATEDB on a disposable cluster; fixtures create/drop only random test databases. Run pytest and Ruff for relevant changes. Never replace PostgreSQL concurrency tests with SQLite or silently skip them. Read [operations](docs/OPERATIONS.md) before touching persistent data. Keep secrets in ignored .env/.local only, not tasks, documentation or logs.

## Research and changes

Read the relevant documents under [docs](docs/) before changing decisions. Distinguish observed upstream facts, proposed Genesis decisions and unverified assumptions. Link primary sources and record review dates. Do not copy upstream implementation or assets. Check file-level licenses before any future reuse; repository badges alone are insufficient.

When implementation is authorized, preserve small deployable units, test permission denial and concurrency invariants, record schema/API migrations, and update security and MVP documentation with changed behavior. Never commit secrets or claim a sandbox is proven secure without adversarial testing. Do not add infrastructure absent a measured need.
