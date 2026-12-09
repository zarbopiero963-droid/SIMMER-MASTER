# SIMMER coverage audit · 9 December 2026

**Coverage subject:** #87 head `1dfbce5444b3901afc2b6a9c903b149bc7429c83`, tree
`b7ad06b81498eab8e43f73c1b760e56becd3cfb9`. This is a coverage observation,
not the HARD REAL operational certification register. No real trading, account
changes, new paid plans or provider entitlements were tested here.

- [Official documentation index](https://docs.simmer.markets/llms.txt) and
  [complete bundle](https://docs.simmer.markets/llms-full.txt): all **92/92**
  unique indexed pages downloaded individually; all 92 match the historical
  repository manifest by SHA-256, including the two previously flagged name
  collisions. All 92 also have distinct source sections in the full bundle.
  This denominator is the published index, not unpublished provider material.
- [OpenAPI](https://docs.simmer.markets/openapi.json), SHA-256
  `ae38aedafd82c48578d210b003bdbb3fc04c2a8b63bdf7716247e03d533bb4c1`,
  matches the archived copy byte-for-byte, **82 paths, 88 method/path pairs**.
  57 empty HTTP 200 schema declarations do not certify response coverage.
- The [505-key coverage CSV](COVERAGE_505.csv.gz) has 367 inventory rows,
  137 canonical MCP contracts and one supplemental fixture. Its nine
  isolated local `tools/list` profiles announced **85/137** canonical tools
  plus one supplemental tool; 52 canonical tools were not announced in
  those profiles. Default STDIO and loopback: 4 each; private health
  fixture: 1. This is profile discovery, not execution of all tools.
- [SDK 0.27.3](https://pypi.org/project/simmer-sdk/0.27.3/#files): 69 public
  SimmerClient declarations including construction, 59 with statically
  reachable HTTP literals and 49 distinct exact documented REST matches.
  Reachability is not proof of an equivalent, effect-free invocation.
- [Official MCP 3.5.13](https://github.com/SpartanLabsXyz/simmer-sdk/tree/f973118b5931bc8f2f38a4972fba5375bb25508b/mcp)
  has a separate [24-slot crosswalk](MCP_OFFICIAL_CROSSWALK.csv). This is
  stock official-package registration, not the 137 project contracts.
  The located SDK websocket is venue-specific, not evidence of a general
  authenticated Simmer WebSocket. See [non-REST notes](NON_REST.md).
- [Plan overlay](PLAN_OVERLAY_505.csv.gz) covers the same identities.
  [Feature tiers](PLAN_FEATURES.csv) separate documented entitlements from
  unknown account eligibility. Fields named archive_* are historical data,
  not the current provider policy. Unknown is explicit rather than counted as
  Free, Pro or Elite. `LIVE=OFF` for every audited project scope.

## Plan caveats and priority

[API overview](https://docs.simmer.markets/api/overview#rate-limits)
and the [FAQ](https://docs.simmer.markets/faq#tiers-and-limits) document
Free / $19 Pro / $49 Elite. Quotas are not account checks.
Use the lower stated rate for conflicts: import overview 6/18/60 per minute;
route text may say 10 per minute or narrower per-agent daily allowances.
[Kalshi import](https://docs.simmer.markets/api-reference/import-kalshi-market)
is not guaranteed 100/day on Pro. Batch 2/6/20 per minute; the optional
Elite atomic mode is not guaranteed for every endpoint, venue or execution.
[Practice modes](https://docs.simmer.markets/venues#practice-modes) distinguish
persistent $SIM from an offline simulation, and Kalshi dry-run is denied
by the current SDK. No paid overages.

There is no observed evidence that buying Pro clears #87. Public upstream reads
and local transports are separate from an authorized account-scoped response,
an exact SDK parity check and actual remote-client accessibility. See
[blockers](PR87_BLOCKERS.md). HARD_REAL_MCP remains **0/24**; the coverage work
does not close a gate. Test observation: 30 existing read/transport fixture
tests passed, 17 SDK runtime tests skipped in that invocation; 9 coverage
automation unit tests passed.

## Regenerate and monitor

```sh
python audit/official_coverage_sync.py --fetch --all-indexed-pages \
  --repository-openapi docs_acquired/openapi.md \
  --previous evidence/provider-coverage-20261209/OFFICIAL_BASELINE.json \
  --save-pages /private/new-simmer-docs-snapshot > /private/new-simmer-docs-summary.json
python -m audit.r22_operational --sdk /private/simmer_sdk-0.27.3.tar.gz --out /private/mcp-coverage
python audit/coverage_tiers.py --matrix /private/mcp-coverage/MASTER_OPERATIONAL_R22.csv --out /private/plan-coverage
```

The synchronizer detects official section and page digest changes, method/path
additions or deletions, deprecations, changed route parameters/response schemas
and local transitive schema references. It does not interpret new contract text
as authorization or implement/make provider calls automatically. Route novel
contracts into the existing backlog and test offline first. A failed
download is not a deletion. Maintain the independent HARD REAL register.
