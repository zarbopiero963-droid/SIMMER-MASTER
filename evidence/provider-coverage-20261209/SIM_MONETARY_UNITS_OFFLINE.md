# PR-06 · Exact monetary units (internal)

The internal amount types distinguish pUSD, fiat USD, Simmer SIM, instrument/outcome-specific shares, and basis-specific normalized notional. No built-in conversions. Explicit conversion only accepts directional, timed records already verified by a trusted future registry. Digest fields are identifiers, not automatic checks of authority. Do not construct such records from MCP callers.

Gross, adverse slippage, fee and net are separate; an unknown fee keeps net unknown. Explicit zero must be supported by a qualified fee record. Gross already includes modeled price impact. The internal net is a signed algebraic result, not a proceeds promise. No customer-facing negative-net policy, provider rounding, fee curve ingestion or MCP wiring is included. This module has no I/O.

4/4 independent unit test methods passed. Separate 64-case matrix validates the existing book model against exact rational expectations, not the new primitives' use from the gateway. Existing book source blob `90c6902965cb729548742b9c270bb5a8262fb0c4` verified on parent `2c6de22e976184664332845090b990d1582940a6`. Tests cover fixture cases, no real/SIM orders, no new HARD REAL credit.

Provider limits and source reconciliation: [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7564485437).
