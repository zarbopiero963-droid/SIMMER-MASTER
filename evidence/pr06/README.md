# PR06 development qualification

SIM-only BUY/SELL options, a guarded exact REST mapping, MCP preview and journal
integration. No wallet, signing, real venue, price/TIF, environment API-key
fallback, retry, redirects or production deployment. PR09 owns TIF.

- REST source: frozen Simmer OpenAPI `POST /api/sdk/trade`, SDKTradeRequest.
  Upstream requires a JSON number; render validated exact decimals without
  binary float conversion. Development caps at 500 SIM or shares and six
  decimals, never a provider entitlement. Explicit `venue=sim` and `dry_run`;
  preview uses a disjoint deduplication key and makes no ledger writes.
- Response schema for HTTP 200 is unspecified by OpenAPI. The SDK field names
  are source evidence, not proof of actual SIM responses; its missing fields
  fallbacks are not adopted. The response is rejected unless it explicitly
  acknowledges the request identities and mode. No inferred fill price: the
  SDK's `new_price` is the post-trade market price. A receipt without positive
  independently read ledger evidence is not a confirmed fill.
- A configured adapter binds an exact authority to one order and uses the same
  key for provider identity (agent match/real trading off) and POST. Without a
  journal and proof, fail closed. Commit the one-shot claim before transport.
  A timeout, redirect, 429, unknown acknowledgement or restart cannot trigger a
  repeat. Use `sm_operation_status` and independently sourced SIM receipts.
  An older snapshot is not permission to repeat a provider write.
- No CLI configuration enables the network order adapter. `--sim-order-fixture`
  is opt-in synthetic validation only, with no price, fill, or write. The
  guarded provider adapter is exercised with a mock HTTP transport and fixture
  receipt verifier. Real dry-run outcome, actual OpenClaw and independent
  audit are **DEFERRED**. Enabling the provider lane requires authentic
  SIM-only identity/market/response proof, authorized separate BUY/SELL
  one-shots, independent portfolio and trade readback, and preview pre/post
  comparison. No provider balance or real-capability claim is made here.
- The frozen official SDK trade method does not accept an idempotency key.
  Do not execute it as a fallback; CI retains pinned SDK read regressions.
  Native limits and plan claims are as documented in the frozen PR card,
  not verified account entitlements or a subscription authorization.

Run all workflows and see PR head CI for exact tree results. Synthetic
performance bound measures local preview and wire serialization only, not upstream rates.
