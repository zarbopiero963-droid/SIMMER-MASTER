# PR07 development qualification

Opt-in portfolio tools with `SIMMER_MASTER_ENABLE_PORTFOLIO=1`, scoped read key,
and pinned SIM agent. No provider mutations are enabled by CLI. Reads pin
identity first and request only SIM. Output omits balances in other currencies,
wallets, mixed totals and raw messages. Conservative budgets: 6 portfolio reads
and 12 positions/trade reads per minute locally, independent of plan claims.
Raw unsupported payloads are refused, not inferred. Positions API lacks a
certified cursor; the result is bounded, with explicit truncation. Trades use a
scope- and limit-bound opaque offset token, not a consistent provider snapshot.
Expiry uses the scoped positions feed and is partial if deadlines are absent.
No use of the mixed-venue expiring endpoint. MCP typed rows include a local
computed position handle for cashout; this is not a native provider ID.

- Scoped REST routes: GET `/api/sdk/positions`, `/api/sdk/portfolio`,
  `/api/sdk/trades` (includes fixed pinned agent filter). Declared SDK parity
  exercises the pinned SDK against fixtures, not a real account.
- Six JWT/pooled user and agent routes remain **BLOCKED_AUTHORIZATION** in this
  gateway: the browser token/ownership contract is separate from the SDK API key,
  and pooling may cross pinned agents. No speculative reuse of either credential.
  `/api/sdk/outcomes` **BLOCKED_PROVIDER_CONTRACT** without a verified SIM selector.
  Real-world fee helpers are source-only for SIM, not displayed or applied.
- Cashout composes a scoped SIM SELL on a freshly verified owned position,
  either exact partial shares or full observed shares. Both require the
  same operator-scoped one-shot order permit; never revives or falls back to
  the real venue. Ack is not a fill. A separate read-only observer must
  corroborate the receipt and balance/position effect. No CLI activates it.
- Read-only settlement verifier accepts explicit scoped resolution and paired
  credit/holding observations, only with exact decimals. Void requires documented
  cost-basis evidence; no clock-triggered settlement or real redemption.
  The caller supplies the observed receipt set and persists reconciliation evidence,
  not an automatic payout or mutation. Controlled fixtures show partial and full
  closes (2/2), duplicate rejection and negative payout checks.
- Authentic Simmer reads, authorized cashout, provider settlement and
  independent OpenClaw are **DEFERRED**; no entitlement, account receipt, live
  execution or provider PASS claimed. Rollback: disable portfolio mode, retain
  journal and reconcile in read-only scope; never reissue an uncertain sell.
