# SIM gateway authorization and account preview

Baseline: `main` at `5dcfd508e595b00db20ba1e5d8a0783732cf2298`.

- The Python STDIO provider profile checks its local SIM intent or strategy-grant binding before starting provider preflight or registering tools. This is existing local order authorization, not a second account pause. HTTP and mismatched identity remain excluded; the SIM wire remains fixed to `venue: "sim"`.
- The Android bridge operation `local:account_pause_preview` only reads current settings. It cannot supply a mutation transport and reports `patch_attempted: false`, `provider_http_status: null`, and `execution_authorized: false`. There is no new PATCH route.
- The standalone transport helper retains the current branch's contract. The tests cover the explicit booleans and the existing default. An omitted value is not a suitable operator input for an account change.
- Offline fixtures separate local authorization denial from an observed provider response, and verify that account flags cannot turn the explicit SIM order wire into a LIVE order, or retry a refusal. These are not authentic order certification.

## Piero Agent: authentic read-only observation

2026-12-13 00:23:11 UTC: the provider returned `trading_paused=true` and `sdk_real_trading_enabled=false`. The SIM portfolio was readable with 10,000 virtual units and no open SIM positions. This read does not certify write entitlement.

The [official settings reference](https://docs.simmer.markets/api/overview#settings) describes the active switch as pausing all trading and does not document a SIM exception there. The previously observed HTTP 400 concerned the account resume PATCH, not a SIM order. For this run, BUY, receipt, follow-up position, SELL and end-to-end reconciliation were **not run**: no trade request or settings mutation was submitted. No QA-agent outcome was substituted.
