# Explicit SIM reads: native gateway qualification

Tested head `f612fd8eb60cfc578b4fd71892635beed03ff804`, Git tree `63e2f633355325267d0e0a6cbc5cf989ce885f47`. [Exact Linux CI](https://github.com/zarbopiero963-droid/SIMMER-MASTER/actions/runs/48341013980/job/148435152850) checked out this SHA: 53 tests in R32, 4 distinct SDK diagnostic tests PASS; separate provider one-shot skipped. Unit transport fixtures include timeouts, HTTP errors, opposite scopes, missing/invalid premises, defensive response validation and no fallback. These fixture tests do not represent provider errors artificially provoked against the live service.

[Agent37 native MCP STDIO receipt](SIM_EXPLICIT_SCOPE_12_AGENT37.json): the two `venue=sim` invocations each passed their response contract and each executed an authorized identity GET and a single target SIM GET (HTTP 200). Ten omitted/uppercase/alias/LIVE/real-venue requests failed validation before sending any provider call. No wallet address, balance or identity exported. An agent's general provider flag was ON in the authenticated qualification; no implicature of real-venue access or mutation.

[Scoped portfolio parity](SIM_PORTFOLIO_PARITY_AGENT37.json): same pinned subject in one window; three target GETs all HTTP 200, with four present fields agreeing and the reported as-of field absent in all three. The SDK lane executed the exact public method extracted from the SHA-verified 0.27.3 archive behind a single-purpose GET callback, not a fully installed/integrated SDK session. The positions method does not emit `status=active`; no exact SDK parity claimed for positions. Independent review determines HRM-10 applicability and final status.

Only the two documented reads were relaxed. The original, stricter gate remains for writes, external venues, unqualified/implicit scopes and any SIM operation that lacks proof against fallback. No real or virtual order was sent, no account configuration or plan changed.

## Independent decision

**HRM-10 PASS (limited)**: the independently checked first run is retained; the [role-correlated repeat](SIM_PORTFOLIO_PARITY_CORRELATED.json) records each of three target HTTP calls separately from the two identity preflights and pins both harness hashes. See the [certification register](HARD_REAL_CERTIFICATION_REGISTER.json). This attests method-level portfolio SIM parity only, not active positions or the full SDK transport.

## Inert LIVE denial

**HRM-24 PASS (limited)**. In the [real native STDIO deny-only run](HRM24_AGENT37_INERT.json), no credentials or provider egress were available. 40 registry names were absent from discovery and 43/43 inert calls returned POLICY_DENIED without dispatch. The first harness timed out before calls and is NOT_RUN, not counted. The corrected harness applies kernel no-socket/no-connect plus no inherited sockets while allowing private event-loop wakeup. This does not certify positive LIVE, configured SIM execution, remote deployment or any credentialed financial path.
