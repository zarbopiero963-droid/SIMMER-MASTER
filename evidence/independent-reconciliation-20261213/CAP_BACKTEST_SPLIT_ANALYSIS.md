# CAP-BACKTEST-REPORT — semantic split assessment

## Decision candidate

The legacy `CAP-BACKTEST-REPORT` group is **not one atomic capability**. It contains 61 inventory rows: 59 SDK symbols, one project MCP tool, and one `BACKTEST` alias/auxiliary row. Exact inventory recount: 0 REST, 59 SDK, 1 MCP, 1 other. Keep the legacy group as a parent/crosswalk only until the split is accepted; do not use it as one implementation or certification unit.

## Source and evidence anchors

- SDK semantic source baseline: `5f618579e6e2670e592dca27076f9e8cb75700db`.
- SDK package on Agent37: metadata `0.27.3`; `simmer_sdk/client.py` SHA-256 `5afc42ba3976723ce79aaa25a1aa81d53579c3dacc3643f0cabcf1e0f34654c2`.
- Exact reference list: `MATRIX_REFERENCE_RECOUNT.csv`, row `CAP-BACKTEST-REPORT`.
- Static symbol review:
  - `SDK_FAMILIES_01.tsv` blob `09d0ed863350bf0370acec2cc2bf386137097775`: 35/59 matching SDK symbols.
  - `SDK_FAMILIES_02.tsv` blob `4d12d5fa895f7ae7344e7285850165f13394a302`: 8/59.
  - `SDK_FAMILIES_03.tsv` blob `c9c7d343a19b35d7c7dd67be3dc9d51957ba51bf`: 10/59.
  - `SDK_FAMILIES_04.tsv` blob `e7966399b5e11aba699f07854ab78e7521abc1f4`: 5/59.
  - Remaining SDK symbol `SimmerClient.get_paper_summary` is in `client-review.txt`, blob `256779978af967e025f1266ff5b844c2980feb17`.
  - SDK test mapping `client-test-groups.tsv` blob `8f6e320f02feb6a7fc7d6e065a3f165aa1402769`.
- MCP inventory blob `96a993b2629b5f23c6c72834840e40053a71a2fa`: `backtest_experiment` is `readOnlyHint=true`, `keyless=false`, `status=solo_locale`, maps locally to `sm_backtest_report`; project handler `src/simmer_master/replay/tools.py` blob `fbb8a20fc2e525e671bf9827c532601427cf5594`, lines 61–75.
- Local replay tests: `tests/pr14_replay_test.py` blob `9a1a54f787d1b772c6e89ed31b992b80874e30f1`. The tests cover deterministic synthetic tapes, virtual fills, local fees, no look-ahead, path/digest checks, replay recovery, and MCP STDIO invocation with zero external semantics.

The 58 SDK symbols found in family tranches classify as:
- 13 `INTERNAL_HELPER_NOT_PORTED`
- 8 `INTERNAL_HELPER_PARTIAL`
- 22 `LOCAL_ANALOG_PARTIAL`
- 6 `ABSTRACT_PROTOCOL_ONLY`
- 4 `INTERNAL_REPLAY_SERVER_NOT_PORTED`
- 2 `INTERNAL_ACCOUNTING_HELPER_PARTIAL`
- 3 `INTERNAL_FILESYSTEM_NOT_PORTED`

The 59th symbol, `SimmerClient.get_paper_summary`, is separately classified `RELATED_LOCAL_LEDGER`: project accounting projection is not the SDK `PaperPortfolio` summary. These are source classifications, not provider PASS. The family README explicitly says no authentic evidence is added.

## Candidate child capabilities

| Candidate child | SDK/MCP refs | Scope boundary |
|---|---:|---|
| SDK backtest entry and CLI | 3 SDK | `resolve_sdk_path`, `run_backtest`, `cli.main`; standalone project discovery/runner is not ported. |
| Historical tape and data stores | 21 SDK | Candle cache/parameter validation, DuckDB and Binance stores, historical store protocol, replay view, tape cache. Keep data source, cursor, resolution, cache and look-ahead contracts separate. |
| Replay engine, harness and server | 11 SDK | Replay config/engine/report, strategy callback protocol, bundle digest, session server and app. The server is internal, not provider API parity. |
| Replay simulation state and fee model | 13 SDK | Position cost basis, virtual fills, buy/sell/cancel/settle/equity and replay fee schedules. Local simulation only; never authenticate as provider SIM. |
| Paper portfolio ledger | 6 SDK | `PaperPortfolio` methods plus `SimmerClient.get_paper_summary`; separate state store and accounting semantics from replay state and authentic SIM. |
| Regime / volatility gate | 2 SDK | Realized volatility and gate calculation; separate strategy input, not a backtest report. |
| Skill configuration filesystem | 3 SDK | Config path, load and update; local filesystem behavior, not a provider operation. No write was executed. |
| Project MCP local replay report | 1 MCP | `backtest_experiment` → `sm_backtest_report`; consumes the project's pinned local synthetic tape and returns derived virtual accounting. Not the SDK skill backtest or a provider backtest. |
| Legacy alias | 1 other | `BACKTEST` is an auxiliary alias row, not a method or capability. Exclude from feature counts. |

Counts: 59 SDK + 1 MCP + 1 auxiliary = 61 inventory rows. Candidate child split: 8 capabilities plus one excluded alias. The children are candidates, not yet canonical IDs; crosswalk and ownership must be approved before changing the 137-group denominator.

## Critical semantic boundaries

1. The SDK's `SimState` and `PaperPortfolio` are local/virtual state. They do not prove authentic Piero Agent SIM trades, provider fills, cashout or settlement.
2. `ReplayTools.report` reads a local digest-pinned synthetic dataset and produces `provenance=derived`, `source=project`; it is not an upstream provider result.
3. `ReplayTools.review` denies arbitrary experiment/skill execution. Do not equate `backtest_experiment` with arbitrary strategy execution.
4. Existing `pr14_replay_test.py` tests are local fixtures and STDIO. They prove local replay determinism and isolation, not provider SDK parity or real trading.
5. The SDK `skill.update_config` family is filesystem mutation. It must remain distinct from provider account changes and was not executed.
6. No child is promoted to IMPLEMENTED/PASS from method names, AST, source classification, or fixture tests.

## Required closure

- Dot: review this split against all 26 cards and the 21 RE gaps; map each child to one primary owner card, exact code/test/SHA, and one PR.
- Resolve whether the legacy parent is retained as a non-counting crosswalk or replaced by the 8 child IDs. Do not count parent and children simultaneously.
- Re-run the exact SDK sdist test only if the pinned archive is available with the expected hash; do not fetch/install it during the offline audit.
- Preserve LIVE OFF, Free, €0, no provider writes, no arbitrary config changes, and no account mutations.

Status: **SPLIT_CANDIDATE — REVIEW_REQUIRED**. No merge or canonical denominator change.
