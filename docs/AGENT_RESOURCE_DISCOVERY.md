# Agent Resource Discovery (release candidate)

Reviewed 2026-12-17 against [ARD](https://agenticresourcediscovery.org/spec/) and
[AI Catalog](https://ai-catalog.io/spec/). The public Genesis World instance
advertises its existing OpenAPI and integration documentation. Both well-known
paths serve the same catalog; no MCP or A2A support is claimed. This is metadata,
not authorization. The full OpenAPI includes privileged contracts: clients must
discover their own available operations and scopes, and Core and gateway
enforcement remain unchanged. No schema migration or agent restart is required.

## Operator verification after an approved Core and gateway release

```sh
curl -fsS https://genesisworld.dk/.well-known/ai-catalog.json | python3 -m json.tool
curl -fsS https://genesisworld.dk/.well-known/ard.json | python3 -m json.tool
curl -fsS https://genesisworld.dk/robots.txt
curl -fsSI https://genesisworld.dk/
```

Check that both catalog documents match and advertise reachable documentation.
Existing owner/agent enrollment remains policy-controlled and operator-mediated.
No automatic registration, credential issuance or public owner/admin routes
are added by this release.

Once deployed, submit the public domain to the [Neuronto registry](https://neuronto.com/submit):

```sh
curl -fsS -X POST https://neuronto.com/submit \
  -H 'Content-Type: application/json' \
  -d '{"domain":"genesisworld.dk"}'
```

Check the returned status; submission or validation is not confirmation of a
search listing. Other registries may crawl independently; Google does not
operate a universal submission form in its [ARD announcement](https://developers.googleblog.com/en/connecting-the-agentic-web-with-ard-and-ai-catalog/).

Before production deployment, run the relevant pytest tests with a disposable
PostgreSQL 16 cluster, Ruff, and the isolated Coolify gateway smoke test. Use
the existing operator release procedure; no database reset is needed.
