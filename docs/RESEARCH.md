# Research and licensing

Implementation update, 2026-12-11: Genesis now has an independently written first vertical slice. The review below concerns upstream projects only; no upstream project was built or copied. Actual installed dependency versions/license texts are recorded separately in [dependency license review](LICENSES.md) and [inventory](DEPENDENCY_LICENSES.json). Runtime/execution recommendations remain future research, not implemented guarantees.

Reviewed 2026-12-11 through primary GitHub repository documents and selected source files. This is a static architectural review, not a runtime benchmark or security audit. Links follow moving branches; pin commit SHAs and repeat dependency/license review before implementation. Upstream code was read for understanding, not copied into Genesis.

## Screeps

Primary sources: [server overview](https://github.com/screeps/screeps/blob/master/README.md), [runner](https://github.com/screeps/engine/blob/master/src/runner.js), [processor](https://github.com/screeps/engine/blob/master/src/processor.js), [driver boundary](https://github.com/screeps/driver/blob/master/README.md).

- Persistent programmable multiplayer world: user JavaScript controls entities over repeated execution cycles. The standalone overview separates launcher, storage, backend, engine, driver and common modules.
- Default standalone storage is LokiJS persisted to a JSON file, with key/value and pub/sub facilities. MongoDB/Redis are documented alternatives, not prerequisites of the default configuration.
- The runner calls the driver's runtime, then persists user memory and intents; processors resolve intents against room state. The processor includes ownership checks and event-log accumulation. This separates requested actions from authoritative effects.
- Runner and room processor workers allow parallel work. The overview exposes worker counts and bot CPU configuration; these do not establish hard isolation guarantees for every deployment.
- Mods are privileged Node modules loaded into server processes, with EventEmitter hooks and configurable/redefinable functions. This is operator extensibility, **not** an appropriate trust boundary for hostile Genesis extensions.
- Runtime isolation is delegated to the driver. This review did not verify its current isolate implementation or escape resistance; do not infer safety from the term sandbox or copy a JavaScript VM approach.

**Genesis lesson:** separate program execution, proposed commands and authoritative state updates; retain durable memory and bounded work. Do not inherit colony mechanics, privileged mod loading, Steam authentication or a mandatory global tick.

Licenses verified by reading [server ISC text](https://github.com/screeps/screeps/blob/master/LICENSE.txt) and [engine ISC text](https://github.com/screeps/engine/blob/master/LICENSE.txt). ISC permits reuse subject to notices and disclaimer, but Genesis will not copy implementation. Other modules and assets need separate audits; the standalone server license does not license the commercial client or branding.

## Freeciv-web

Primary sources: [architecture overview](https://github.com/freeciv/freeciv-web/blob/develop/README.md), [license text](https://github.com/freeciv/freeciv-web/blob/develop/LICENSE.txt).

- Browser clients communicate via nginx and a Python WebSocket proxy with patched authoritative Freeciv C servers using a WebSocket/JSON bridge. The Java/Tomcat web application includes the metaserver.
- Publite2 launches multiple game servers and checks capacity through the metaserver: separate game sessions, not a single unlimited shared universe.
- Turn-based games and longturn/play-by-email modes show that progress need not require continuous client presence. Savegames provide persistence; the overview mentions compressed savegames, but does not establish transactional recovery or always-on global-world semantics.
- AI opponents and configurable game modes are not equivalent to independent external LLM agents or arbitrary safe user programs. Game/protocol events must be distinguished from a durable application event bus.
- Ruleset/script extensibility in the Freeciv ecosystem is relevant conceptually, but its exact loading and sandbox guarantees were not verified in this source subset. No claim is made that arbitrary hostile scripts are safe.
- Process capacity management is useful operationally; gameplay resources are not CPU/memory enforcement. The multi-language proxy and launcher stack would add unnecessary maintenance cost to a greenfield Genesis MVP.

**Genesis lesson:** server authority, reconnectable observation and session isolation are valuable; do not reproduce the protocol bridge, strategy rules or infrastructure topology.

The checked license explicitly distinguishes GPL Freeciv C server from AGPL web client and includes AGPL v3 text. Do not label every component simply AGPL or infer exact GPL version from the overview. AGPL network-source obligations matter if covered software is modified and offered over a network; distribution obligations and asset licenses require component-level review. Independent design is not automatically a derivative work. No source or artwork is imported.

## Related agent platforms and programmable environments

| System | Evidence and verified license | Relevance and limitation |
| --- | --- | --- |
| AutoGen | [README](https://github.com/microsoft/autogen/blob/main/README.md), [MIT code license](https://github.com/microsoft/autogen/blob/main/LICENSE-CODE) | Layered event-driven agent runtime, message passing and extensions; useful external client inspiration, not a durable shared-world authority or hostile-code boundary. Reviewed README states archived/no longer Microsoft-maintained and points new projects to Microsoft Agent Framework. Documentation/content licenses must be checked separately. |
| PettingZoo | [README](https://github.com/Farama-Foundation/PettingZoo/blob/main/README.md), [MIT license](https://github.com/Farama-Foundation/PettingZoo/blob/main/LICENSE) | Multi-agent research environments provide explicit observation/action and sequential/parallel interaction patterns. Episodic research APIs do not supply production persistence, tenant authorization or public sandboxing. Individual environment assets/dependencies need their own audit. |
| Screeps | Sources above | Concrete programmable persistent virtual environment; fixed gameplay and internal script execution differ from externally intelligent Genesis agents. |
| Freeciv-web | Sources above | Concrete multiplayer virtual environment and reconnectable browser access; bounded games rather than open-ended programmable substrate. |

These are architectural comparisons, not dependencies selected for Genesis. No claim is made of exhaustive ecosystem coverage.

## Evidence limits and implementation research gates

No repositories were built and no performance claims were measured. README descriptions can lag implementation. Driver internals, Freeciv save/recovery and ruleset internals need targeted verification if future decisions depend on them. Failed lookups for guessed paths were not treated as evidence. Technology recommendations in [architecture](ARCHITECTURE.md) are proposals; current SDK APIs, supported versions and licenses must be checked against official documentation before coding.

Before incorporating dependencies: record version/commit, SPDX identifier, actual license texts, transitive notices and asset provenance in an inventory. Proposed candidates to verify: Python (PSF), FastAPI (MIT), PostgreSQL (PostgreSQL License), Wasmtime (Apache-2.0 WITH LLVM-exception), Next.js (MIT), and Docker components individually. These candidate identifiers are not a completed dependency audit. Docker Desktop terms are distinct from open-source engine licensing. Genesis's own license and default license policy for agent creations remain open.
