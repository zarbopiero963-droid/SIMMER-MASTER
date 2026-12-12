# PR09 development qualification

Owner decisions [SM-DEC-0001 and SM-DEC-0006](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/75081511224bc521471d83acc7fb03d4d4da7d3f/MASTER_DECISIONI_DEL_PROPRIETARIO.md):
initial target Pro + managed shared wallet, SIM default, LIVE disabled, no
spend or wallet requirement on this fixture lane. This PR does not allocate
wallet funds or implement the shared capital ledger. Before multiple agents can
submit, later risk/multi-agent/wallet PRs must integrate the central reservation
and accounting requirements; a scoped fixture book is not financial segregation.

## Capability and plan boundaries

- **FAK/FOK/GTC/GTD**: all exercised in local SIM fixtures with exact quantities
  and price bounds; not asserted as Simmer native SIM. Frozen provider sources
  document GTC/GTD CLOB open orders and PolyNode cancellation; the SDK trade
  description lists market order flags as Polymarket CLOB semantics for this
  path, not SIM. Native SIM limit/TIF, open orders and cancellation are
  **BLOCKED_PROVIDER_CONTRACT**. No real venue or CLOB calls.
- **Single-order cancel/replace**: fixture transaction with revision check and
  idempotency; refused for stale states or scopes. A failed replacement leaves
  the original order unchanged; no provider atomicity claim. MCP single-order
  action is preview-only, without execution. Market-wide and global DELETE
  are explicitly non-executable even when supplied a review reference.
- **Batch**: exact decimal outbound-shape mapping to the frozen
  `POST /api/sdk/trades/batch` contract without HTTP. Local preview only (1–20
  unique markets); explicit venue=sim, atomic=false, separate intent key.
  Each result is attributable to a distinct canonical leg. Missing or ack-only
  rows stay unknown; conflicting, cross-venue and duplicate receipts are
  rejected. No hook retries an ambiguous leg. Wire mapping omits unsupported
  provider-side idempotency field; local preview key is not upstream deduplication.
- **Free/Pro/Elite**: local simulation has no provider plan requirement.
  Documented batch budgets 2/6/20 requests/min and agent caps 1/10/20 are
  documentary, not account evidence. Atomic batch is documented as Elite;
  keep OFF for the target Pro profile and require independently confirmed
  SIM semantics/entitlement before any authorized provider path. No fallback or
  spend to exceed rate limits. See [API overview](https://docs.simmer.markets/api/overview)
  and [FAQ](https://docs.simmer.markets/faq).
- Opt into MCP fixture discovery with `--orders-fixture` only with a
  preinitialized, private `orders-fixture` journal. Tool output reports fixture
  provenance. No credentials, account changes, order writes, paid capacity or
  financial resources. Disabling fixture mode disables those tools.

## Evidence

Tests exercise the complete four-mode fixture behavior, limits, strict expiry,
partial fill and failed replacement rollback, persistent command/restart,
competing cancel and fill, per-leg attribution and JSON-RPC/MCP STDIO SDK
discovery. The regression job includes earlier pinned REST/SDK fixtures. Native
provider SIM CLOB/batch, authenticated account entitlement and external OpenClaw
are **DEFERRED** and not certified. Benchmark is CPU-only mock mapping, not
network latency. Rollback: disable fixture mode and retain the journal; do not
infer provider fills or resubmit anything from an old snapshot.
