# SM-DEC-0009 · Fee components by venue, document-only

Candidate baseline: `ba0a7df4d5980b9db7c18294fc3c55301c0b2d4a`. These
components do not connect to a provider, invoke cashout, validate a trade,
grant account scope, or substitute a universal fee coefficient. The matching
market rate and liquidity role must be supplied explicitly. Charges in SIM,
USDC and USD are not interchangeable.

| Surface | Official basis | Implemented offline | Remains unverified |
| --- | --- | --- | --- |
| Simmer SIM | [Trading Venues](../../docs_acquired/Trading_Venues.md), [Trade](../../docs_acquired/Trade.md) | SIM LMSR baseline fee component only; no conversion to a live wallet. | Exact observed price/amount, slippage/guard, cashout and deductions, authorized receipt. |
| Polymarket | [Fees](https://docs.polymarket.com/trading/fees) | Exact pre-rounding model with explicit rate and market, zero maker fee component with explicit zero. | Charged amount incl. rounding at fill, market/route rate, rebates, Simmer wrapper, complete cashout. No actual zero fee inferred from missing data. |
| Kalshi | [Fee schedule](https://kalshi.com/fee-schedule), [Fee rounding](https://docs.kalshi.com/getting_started/fee_rounding) | Model base component with explicit resolved coefficient; ceiling trade fee to millionths and floor signed balance delta to selected direct/non-direct precision. | Effective series fees and membership/applicability through Simmer, per-order accumulator and rebates, final debit/credit and cashout. |
| Hyperliquid/other | No established matching contract for this use | Unsupported by this offline function; no fallback. | Fee details and authorization for each path. |

Sources refreshed 2026-12-04; hashes of the acquired official Markdown bytes
are in [sources](sources.csv). Kalshi schedule PDF was reachable in public
search but direct acquisition returned HTTP 429; no digest claimed for it.
No commercially licensed source copied into this repository.

[Tests](../../tests/hard/test_venue_fee_review.py) use exact rational expected
values (for example 100 shares at 0.50 and 0.05 imply a 1.25 model component),
mirror prices, distinct currencies, negative/positive aligned balance changes
and invalid/unknown inputs. No billed fee or cashout result is returned. The
offline cent optimizer remains separate; no provider component is silently
used as an upper cost bound. HARD_PROVIDER_PARITY and HARD_REAL_MCP remain
unproven; resolving tests needs exact authorized market/fill/fee evidence.
