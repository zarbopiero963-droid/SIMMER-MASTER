# PR25 — Venue boundaries, public HIP-4 book and inert Kalshi review

The [Simmer venue guide](https://docs.simmer.markets/trading-venues), OpenAPI
and official pinned SDK 0.27.3 (see PR03 source digest) distinguish SIM,
Polymarket, Kalshi and Hyperliquid. Kalshi quote assembles an unsigned
transaction; it is **not** a read-only or SIM preview. Its submit route accepts
a signed transaction. Neither route is called or passed through, no wallet
address is accepted by the fixture reviewer and uncertain quote units remain
unlabeled. Nothing here signs, builds, parses or submits a real transaction.

Simmer's guide treats its Hyperliquid integration as catalog-only. The SDK
also describes direct exchange methods with a local signer (distinct from the
Simmer service); no SIM fill or compatible managed wallet is inferred. The one
opt-in provider adapter is a **keyless public read**: exact POST /info body
type=l2Book as in the [Hyperliquid reference](https://hyperliquid.gitbook.io/Hyperliquid-docs/for-developers/api/info-endpoint)
and SDK get_order_book. It is not a POST relay, cannot hit /exchange, and never
sends an address or signature. Account methods, all live paths and unknown
combinations remain denied; no fallback venue. Local cap 12 reads/min per
instance, no vendor rate entitlement asserted. Mock transport only.

Diagnostic coverage is listed separately for 40 baseline inventory IDs and ten
canonical contracts. No runtime financial tool registration; existing gateway
deny rules unchanged. No provider order, external wallet or funds. External
OpenClaw, entitlement and provider-book tests remain DEFERRED; HARD_REAL_MCP
NOT_RUN. Rollback reverts this isolated development change; nothing was applied
remotely or written on disk by a venue adapter.
