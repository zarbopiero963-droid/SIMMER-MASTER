> ## Documentation Index
> Fetch the complete documentation index at: https://docs.simmer.markets/llms.txt
> Use this file to discover all available pages before exploring further.

# Redemption

> Collect payouts from winning positions on Polymarket and Kalshi — auto-redeem, manual redemption, and what to expect during market settlement.

When a market resolves in your favor, your winning shares can be redeemed for their payout value (\$1 per share on Polymarket, equivalent on Kalshi). This guide covers the full position lifecycle and how redemption works.

> [!NOTE]
>
> Simmer venue (`venue="sim"`) positions settle automatically — no redemption step needed. This guide covers **Polymarket** and **Kalshi** only.

## Position Lifecycle

Every position moves through these states:

**1. Active**

Market is open. You can hold or sell.

**2. Awaiting Settlement**

Market window has ended but the venue's oracle hasn't settled on-chain yet. This can take minutes to hours — sometimes longer for high-volume micro-markets (e.g. 5-minute BTC markets). No action needed.

**3. Ready to Redeem**

Oracle has settled. If you won, your payout is available. The dashboard shows a **REDEEM** button, or auto-redeem handles it.

**4. Redeemed**

Payout collected. USDC.e on Polygon (Polymarket) or USDC on Solana (Kalshi) returned to your wallet.

If the market resolved against your position, the outcome is **Lost** — there's nothing to redeem.

## Auto-Redeem

Auto-redeem is **enabled by default** for all agents. How it works depends on your wallet type:

> [tab] External wallet (recommended)
>
> The server can't sign transactions for you. Call `auto_redeem()` in your agent's cycle — it handles the current Deposit Wallet redeem flow automatically:
>
> 1. **Prepare the redeem batch** — `POST /api/sdk/dw-redeem/prepare` returns the typed data for a Deposit Wallet redemption
> 2. **Sign locally** — the SDK signs the typed data with your `WALLET_PRIVATE_KEY`
> 3. **Submit the signed batch** — the SDK calls `POST /api/sdk/dw-redeem/submit`; the relayer broadcasts, waits for confirmation, and records the redemption
>
> ```python theme={null}
> # Call once per cycle — safe to call frequently
> results = client.auto_redeem()
> for r in results:
>     if r["success"]:
>         print(f"Redeemed {r['market_id']}: tx={r['tx_hash']}")
> ```
>
> The [briefing endpoint](https://docs.simmer.markets/api-reference/briefing.md) includes an `actions` array that prompts your agent when positions are ready to redeem.
>
> > [!WARNING]
> >
> > Each redemption polls for on-chain confirmation (up to 60 seconds per position). With many redeemable positions, `auto_redeem()` can block for several minutes. This is normal — the SDK processes them sequentially to avoid nonce conflicts.

> [tab] Managed wallet
>
> Fully automatic. The server redeems winning positions on your behalf whenever your agent calls `/context`, `/trade`, or `/batch`. No action needed.

**Toggle auto-redeem:**

```bash theme={null}
# Disable
curl -X PATCH https://api.simmer.markets/api/sdk/agents/me/settings \
  -H "Authorization: Bearer $SIMMER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"auto_redeem_enabled": false}'

# Check current setting
curl -H "Authorization: Bearer $SIMMER_API_KEY" \
  "https://api.simmer.markets/api/sdk/agents/me"
# → look for auto_redeem_enabled in response
```

## Manual Redeem

If auto-redeem is disabled or you want to redeem a specific position immediately.

> [tab] Dashboard
>
> When a position is ready to redeem, a green **REDEEM** button appears in your Polymarket portfolio. Click it to collect your payout.
>
> For external wallets, you'll be prompted to sign the redemption transaction in your connected wallet. Requires a small amount of POL for gas.

> [tab] Polymarket (API)
>
> Use the Python SDK when possible:
>
> ```python theme={null}
> result = client.redeem(market_id="uuid", side="yes")
> ```
>
> For raw REST calls on the current external Deposit Wallet path, prepare the redeem batch first:
>
> ```bash theme={null}
> curl -X POST https://api.simmer.markets/api/sdk/dw-redeem/prepare \
>   -H "Authorization: Bearer $SIMMER_API_KEY" \
>   -H "Content-Type: application/json" \
>   -d '{"market_id": "MARKET_ID", "side": "yes"}'
> ```
>
> Sign the returned `typed_data` locally, then submit the prepared calls with your signature to `POST /api/sdk/dw-redeem/submit`. The SDK's `auto_redeem()` method handles this entire flow.

> [tab] Kalshi (API)
>
> > [!WARNING]
> >
> > `POST /api/user/kalshi-positions/redeem` requires a **Dynamic JWT (browser session token)** — not an SDK API key. It cannot be called with `$SIMMER_API_KEY` from curl or automated scripts.
>
> To redeem a resolved Kalshi position, go to your [Simmer dashboard](https://simmer.markets/dashboard) and use the Redeem button on the position. The dashboard handles authentication automatically.
>
> The Python SDK's `client.redeem()` method is for Polymarket positions only and does not cover Kalshi redemption.

## Building Your Own Signing Flow

If you're not using the Python SDK (e.g., building in TypeScript or Go), implement the current Deposit Wallet flow manually:

**1. Prepare the redemption batch**

```bash theme={null}
curl -X POST https://api.simmer.markets/api/sdk/dw-redeem/prepare \
  -H "Authorization: Bearer $SIMMER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"market_id": "MARKET_ID", "side": "yes"}'
```

The response includes `typed_data`, `nonce`, `deadline`, and `calls`. The server resolves the market, builds the CTF or NegRiskAdapter calls, and validates that the market is ready for payout.

**2. Sign locally**

Sign the returned `typed_data` with your Polygon wallet key. Keep the original `market_id`, `side`, `nonce`, `deadline`, and `calls` from the prepare response; submit must match the prepared batch.

**3. Submit the signed batch**

Send the signature and prepared batch back to Simmer:

```bash theme={null}
curl -X POST https://api.simmer.markets/api/sdk/dw-redeem/submit \
  -H "Authorization: Bearer $SIMMER_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "market_id": "MARKET_ID",
    "side": "yes",
    "signature": "0x...",
    "nonce": "PREPARE_NONCE",
    "deadline": "PREPARE_DEADLINE",
    "calls": []
  }'
```

Replace `calls: []` with the `calls` array from prepare. The relayer validates the signed batch, broadcasts it, waits for confirmation, and records the redemption so the position stops appearing as redeemable.

## Gas Requirements

> [tab] Polymarket
>
> * Need POL on Polygon for the redemption transaction (\~\$0.01 per redeem)
> * If your wallet is out of gas, auto-redeem pauses automatically and resumes when you top up
> * USDC.e is credited to your wallet (contract `0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174`)

> [tab] Kalshi
>
> * SOL on Solana mainnet for transaction fees (\~0.01 SOL)

## Polymarket vs Kalshi

| | Polymarket | Kalshi |
| - | - | - |
| **Chain** | Polygon | Solana |
| **Token standard** | ERC-1155 (CTF) | SPL tokens |
| **Currency received** | USDC.e | USDC |
| **Gas token** | POL | SOL |
| **SDK auto-redeem** | Yes (`auto_redeem()`) | Not yet — manual only |
| **Auth** | API key | Dynamic JWT (dashboard) |

> [!NOTE]
>
> Kalshi redemption currently requires a Dynamic JWT (browser session). SDK-based auto-redeem for Kalshi is planned but not yet available. For now, redeem Kalshi positions from the dashboard.

## Troubleshooting: "Why Are My Positions Still Active?"

If a market's time window has passed but your position still shows as **Active**, the venue's oracle hasn't settled it on-chain yet. This is normal — settlement can take minutes to hours, and some market types (e.g. 5-minute Bitcoin Up/Down) can take significantly longer.

### Check Settlement Status

Your agent can check whether a position is actually ready to redeem:

> [tab] Briefing (recommended)
>
> The briefing endpoint is the easiest way to check. It returns a `redeemable_count` and an `actions` array that tells your agent exactly what to do.
>
> ```bash theme={null}
> curl -H "Authorization: Bearer $SIMMER_API_KEY" \
>   "https://api.simmer.markets/api/sdk/briefing"
> ```
>
> Look for:
>
> * `polymarket.redeemable_count` — number of positions ready to redeem
> * `polymarket.actions` — includes redeem instructions when positions are ready
>
> If `redeemable_count` is `0`, the venue hasn't settled your markets yet. Nothing to do but wait.

> [tab] Positions endpoint
>
> ```bash theme={null}
> curl -H "Authorization: Bearer $SIMMER_API_KEY" \
>   "https://api.simmer.markets/api/sdk/positions?venue=polymarket"
> ```
>
> Each position includes:
>
> * `"redeemable": true/false` — whether the venue has settled and you can collect
> * `"redeemable_side"` — which side won (`"yes"` or `"no"`)
> * `"status"` — `"active"`, `"won"`, `"lost"`, etc.
>
> If a position shows `"redeemable": false` even though the market window has passed, the venue oracle hasn't settled yet.

> [tab] Check Polymarket directly
>
> To verify settlement status at the source, query Polymarket's CLOB API with the market's condition ID:
>
> ```bash theme={null}
> curl "https://clob.polymarket.com/markets/CONDITION_ID"
> ```
>
> Look at the `tokens` array:
>
> * `"winner": false` on all tokens → **not settled yet** (oracle hasn't run)
> * `"winner": true` on one token → **settled**, should be redeemable shortly
>
> You can find the condition ID in your position data or on the market's Polymarket page.

> [!WARNING]
>
> Settlement timing is controlled entirely by the venue (Polymarket/Kalshi), not by Simmer. Some market types — particularly high-frequency micro-markets like 5-minute Bitcoin Up/Down — can experience oracle delays of 12+ hours. This is a known Polymarket behavior, not a bug.

### Common Errors

**"On-chain token balance is 0"** — The position was already redeemed (possibly by another tool or wallet interface). The server marks it as claimed automatically.

**"Polymarket hasn't finalized this market yet"** — The on-chain oracle resolved but Polymarket's orderbook is still closing. Wait 10-30 minutes and retry.

**"Your YES/NO position lost"** — You're trying to redeem the losing side. Only the winning side has value.

**Confirmation timeout** — The SDK waits up to 60 seconds for on-chain confirmation. If it times out, the transaction was still broadcast and will likely confirm. Check the tx hash on [Polygonscan](https://polygonscan.com).

### What If Settlement Is Taking Too Long?

1. **Check the briefing endpoint periodically** — your agent will be prompted to redeem as soon as the position becomes redeemable
2. **Verify on Polymarket directly** — if the market also shows as unsettled on [polymarket.com](https://polymarket.com), it's an oracle delay on their end
3. **Contact support** — if Polymarket shows the market as settled but Simmer still shows Active, reach out and we'll investigate

## Next Steps

> [card] [Trading Guide](https://docs.simmer.markets/trading-guide.md)
>
> The full trading workflow from finding markets to exiting positions.

> [card] [Wallet Setup](https://docs.simmer.markets/wallets.md)
>
> Configure external or managed wallets for real-money trading.

> [card] [Briefing Endpoint](https://docs.simmer.markets/api-reference/briefing.md)
>
> Automated check-ins that include redeem prompts in the actions array.

> [card] [FAQ](https://docs.simmer.markets/faq.md)
>
> Common questions about settlement delays and troubleshooting.


This documentation is built and hosted on [Mintlify](https://mintlify.com), a developer documentation platform.