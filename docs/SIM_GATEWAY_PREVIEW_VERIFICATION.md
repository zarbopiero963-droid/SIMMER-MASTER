# SIM gateway authorization and account preview

Baseline: `main` at `5dcfd508e595b00db20ba1e5d8a0783732cf2298`.

- The Python STDIO provider profile checks its local SIM intent or strategy-grant binding before starting provider preflight or registering tools. This is existing local order authorization, not a second account pause. HTTP and mismatched identity remain excluded; the SIM wire remains fixed to `venue: "sim"`.
- The Android bridge operation `local:account_pause_preview` only reads current settings. It cannot supply a mutation transport and reports `patch_attempted: false`, `provider_http_status: null`, and `execution_authorized: false`. There is no new PATCH route.
- The standalone transport helper retains the current branch's contract. The tests cover the explicit booleans and the existing default. An omitted value is not a suitable operator input for an account change.
- Offline fixtures separate local authorization denial from an observed provider response, and verify that account flags cannot turn the explicit SIM order wire into a LIVE order, or retry a refusal. These are not authentic order certification.

## Piero Agent: authentic read-only observation

2026-12-13 00:23:11 UTC: the provider returned `trading_paused=true` and `sdk_real_trading_enabled=false`. The SIM portfolio was readable with 10,000 virtual units and no open SIM positions. This read does not certify write entitlement.

The [official settings reference](https://docs.simmer.markets/api/overview#settings) describes the active switch as pausing all trading and does not document a SIM exception there. The previously observed HTTP 400 concerned the account resume PATCH, not a SIM order. For this run, BUY, receipt, follow-up position, SELL and end-to-end reconciliation were **not run**: no trade request or settings mutation was submitted. No QA-agent outcome was substituted.

## 2026-12-13: evidence levels and receipt reconciliation

The read-only observation above predates a separate
[authentic REST SIM BUY/SELL](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7663077864).
The later run observed both trades in authenticated SIM history while the
account pause remained active. That is evidence for the tested Piero Agent
and REST contract, not for unpausing, all agents, or native MCP/SDK writes.

| Operation / contract | Qualification | Implementation and evidence |
| --- | --- | --- |
| [POST /api/sdk/trade](https://docs.simmer.markets/api-reference/sdk-trade/trade), explicit SIM | Authentic REST BUY/SELL observed; full reconciliation open | The native REST adapter accepts a safe receipt reference as **pending** when the successful reply omits scope echoes. Present contradictory or null echoes are rejected. No filled quantity, execution price, or confirmation is exposed from this path. |
| Authenticated REST SIM history, bounded by market and time | Authentic pair observed; matching logic exercised offline | Checks the scoped identity, receipt hash, action and side. A truncated page is incomplete even if it contains the expected reference. No match or mismatch permits order replay. |
| SIM portfolio and positions (REST / SDK / MCP) | Authentic read checks; not write parity | [Read parity and residual](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7663154737). The receipt records a small nonzero residue; the provider's portfolio rounds the displayed balance. Exact balance, fees, dust threshold and full settlement remain unqualified. |
| SDK and official MCP SIM writes | Not certified | No native write parity implied by REST receipts or by tests of SIMMER MASTER's own STDIO gateway. |
| LIVE read-only | Separate qualification | No reuse of SIM results as evidence of LIVE read coverage. |
| LIVE execution isolated without real funds | No authentic LIVE execution | Fixture safety checks do not certify real-money execution. LIVE remains OFF. |

The tests use synthetic IDs and no real credentials. They exercise the
provider-shaped BUY and SELL through the STDIO entry point, explicit scope
contradictions, incomplete history and no replay after consuming a durable
attempt. Test classes: `test_provider_sim_transport`,
`test_sim_provider_mcp_gate` and `test_sim_provider_restart`.
