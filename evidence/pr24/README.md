# PR24 — Combo catalog and inert review

The frozen V3.1 card assigns nine inventory IDs and four planned contracts. The
[official trading guide](https://docs.simmer.markets/trading-guide), frozen
Python SDK 0.27.3 (`combo.py`, `combo_signing.py`, `client.py` and
`polymarket_contracts.py`), its bundled official combo builder skill and OpenAPI
were checked. The SDK's public combo feed is **Polymarket**, not a Simmer REST
route; the Simmer OpenAPI references combo-position reads, not a SIM order/RFQ
contract. The official SDK describes the combination of single-leg prices as an
offline estimate; the actual price may differ because outcomes can be correlated.
The bundled skill explicitly distinguishes dry-run planning from SIM fills and
uses a funded, signed live RFQ path for execution. No quote, WebSocket, signing,
activation, settlement or financial request is issued by this PR.

- Opt-in Python read adapter: fixed keyless catalog GET, only limit and bounded
  cursor, HTTPS, no ambient proxy/cookies/credentials, no redirects or retry, 12
  calls/minute locally (provider quota not inferred). Report 403, do not bypass.
  Bounded response; sanitized binary IDs and decimal prices; pagination explicit,
  unexpected shape denied. No authentic invocation or schema certification.
- Inert independent-legs estimate uses exact rational arithmetic; one side per
  condition, no correlated/quoted pricing claim, no balance change. Local limit
  2–20 legs, not an asserted provider limit. Exact deterministic fixture
  attribution validates missing, duplicated, incorrect and unavailable legs.
  It cannot infer native execution, atomicity or any financial effect.
- No new public runtime tools. PR13 reserved-name denial remains unchanged.
  Live signed placement, receipt dependencies and preflight are
  BLOCKED_AUTHORIZATION; provider SIM placement is NOT_SUPPORTED by the reviewed
  combo skill. Dedicated wallet plan and actual account entitlements are not
  verified. No purchases, activation, real transactions or net stake guarantee.
- Benchmark is local; CI checks FAST, HARD, cumulative regression, frozen V3.1,
  source hashes and credential-pattern scan. External OpenClaw and authentic
  provider tests DEFERRED; HARD_REAL_MCP NOT_RUN. No deployment.
- Rollback: revert development merge; no schema migration, persistent mutation
  or remote effect to compensate. Fixture recomputation produces the same digest
  and never emits a request. Validate restored code against PR23 and PR13 gates.
