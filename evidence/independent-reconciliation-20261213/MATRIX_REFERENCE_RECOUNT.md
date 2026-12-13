# Exact inventory reference recount — 2026-12-13

## Provenance

- Baseline: `main` at `5dcfd508e595b00db20ba1e5d8a0783732cf2298`.
- `FULL_COVERAGE_MATRIX.csv` blob SHA: `69d443ad144342a50b3625cb5457fbdb163eabc1`.
- `MCP_EXTENSION_MATRIX.csv` blob SHA: `6411bed817498b3d9a349c616f20cc35361fe3a8`.
- `CANONICAL_CAPABILITIES.csv` blob SHA: `33495916ea5d50ff936c384b12ade9bebecb8726`.
- Recount CSV blob SHA: `8a748578f37e5fd436b2a59cd8f0a2e290d0f785`.
- Reproducible rule: include only rows with `record_kind=INVENTORY`; group by `capability_canonica`; classify each exact `id` by literal prefix `REST-`, `SDK-`, `MCP-`; keep all other IDs in `other_refs`. Count distinct IDs, not non-empty placeholders or descriptive text.

## Results

| Measure | Count |
|---|---:|
| INVENTORY rows | 367 |
| Canonical seed groups | 137 |
| Exact REST references | 88 |
| Exact SDK references | 223 |
| Exact MCP references | 26 |
| Other / auxiliary references | 30 |
| Groups with more than one primary REST/SDK/MCP reference | 68 |
| Groups spanning more than one primary surface | 52 |
| Groups with no primary REST/SDK/MCP reference | 13 |
| Group memberships identical between the two matrices | 137/137 |

The 56 groups not in the multi-reference or no-primary sets have exactly one primary reference; 16 groups have multiple references within one primary surface; 52 span multiple primary surfaces; 13 have no primary reference. These disjoint classes sum to 137. The two matrices contain the same 367 inventory IDs under the same 137 canonical group IDs. This is a reference-count reconciliation, **not** proof that the 137 groups are semantically valid capabilities.

## Reproduced defects in the previous audit recount

The existing `CAPABILITY_RECONCILIATION.csv` blob `ba84d07b69cfd98949985a141c8c860d14faba00` contains counts that do not match exact inventory IDs:

- `CAP-AGENT-WALLET-LIST`: previous recount says REST/SDK/MCP = 1/1/1; exact inventory is 1/1/0. Its `mcp_refs` text is `non dedotto`, not an MCP ID.
- `CAP-BACKTEST-REPORT`: previous recount says 4/61/3; exact inventory is REST/SDK/MCP = 0/59/1, plus one `BACKTEST` auxiliary row.
- `CAP-BACKTEST-REPORT` contains 59 distinct SDK symbols spanning replay stores, engine, simulated state, fee schedule, paper ledger, CLI and skill configuration. It cannot be accepted as one atomic behavior solely because the legacy key groups them together.

Consequently, the previously reported 44/43 and 51 counts are not accepted as reproducible canonical counts. Under the explicit rule above, the comparable results are 68 multi-reference groups and 52 multi-surface groups. Any alternate number must publish its exact inclusion rule and list of IDs.

## What remains open

- Review every group semantically: behavior, trigger/effect, inputs/outputs, state scope, error behavior, provider boundary, tests, and exact SHA.
- Decide whether composite groups must split into atomic capabilities or remain composed with explicit sub-actions.
- The 137-group denominator remains provisional. Do not derive the seven final indicators or a PR-residual count from this recount.
- Existing selective review remains 33 groups; 104 groups have no direct RE-comment review in the prior report. The 33 are not a representative sample.
- No PASS is inferred from a reference, SDK declaration, MCP discovery, fixture, PAPER result or provider documentation.

No change to `main`, no PR opened, no merge, no provider write, no account change. LIVE remains OFF.
