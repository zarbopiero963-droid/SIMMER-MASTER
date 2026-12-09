# PR-06 · Optional monetary book projection

The existing read-only STDIO book tool keeps its original form by default. An explicit `hypothetical.include_monetary: true` requests a distinct output schema and a local gross/slippage view of the same freshly admitted book. Denomination is normalized claim notional; it is not fiat, pUSD, or SIM balance. No currency conversion. Actual fee, net and theoretical fee are null in the public MCP response; the internal scenario-only curve helper is not used by the gateway. No new provider request or trading capability.

The local book archive is qualified independently against standard v1 and must not admit this alternate schema as a v1 receipt. Capture an ordinary book snapshot without opt-in when an archive is enabled; no combined capture claim.

Exact package reviewed independently for the pure 4-test adapter and 8 fixture transport/schema tests. The native SDK case is included in this branch's existing offline CI and must be checked on the actual commit. No provider/settlement/availability/fee/rounding claims and no new HARD REAL credit.
