# R15: Bounded local settlement reconciliation

Base: R14 `d9d9535067db35a72193e90c4e5437e64118e237`. Dependencies R09, R14.
The review inbox already retained ambiguous observations. In R15 an incomplete
observation can advance only when its exact pending evidence SHA-256 is supplied
and verified in the same SQLite write transaction. The pending digest already
binds tenant, ledger, agent, position and receipt ID. Missing, stale, and
different-position references fail without changing the existing rows. Identical
rereads after a commit or process exit observe the existing result and cannot
re-arm it. There is no payment, balance update, upstream callback, or retry.
Storage format is unchanged; old settled fixture rows remain inspectable.

| Path | Applicability and result |
| --- | --- |
| Local close/void reconciliation | Synthetic SIM accounting only; no provider settlement or capital recycling proof. |
| Provider SIM | [Trading Venues](../../docs_acquired/Trading_Venues.md) documents a virtual venue with durable positions. Its settlement read-back was not taken; no timing, payout or user entitlement claim. |
| Native redeem endpoint | [Redeem](../../docs_acquired/Redeem.md) documents winning Polymarket positions for USDC.e, not virtual SIM; this endpoint is not a SIM adapter. |
| Deposit-wallet redemption | [Wallet Setup](../../docs_acquired/Wallet_Setup.md) distinguishes deposit-wallet prepare/submit. Signing, broadcasting and finality checks on real funds remain disabled. |

Regression confirms ambiguous to final, wrong anchors, 32 concurrent identical
rereads, and post-crash read-back before and after commit. No authentic test,
provider-side fee, payout, real redemption, or closure of F02/F03/F06.
