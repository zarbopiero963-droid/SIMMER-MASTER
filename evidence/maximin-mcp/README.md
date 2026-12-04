# SM-DEC-0009 · opt-in Maximin in MCP STDIO

Baseline `aca7d7f417ccc34381a9ca6438ceee77415908d4`. Enable with trusted
`--dutching-maximin-fixture` in addition to `--correct-score-fixture` and the
existing isolated `score-fixture` journal. Neither request parameters nor
provider data may select it. The original profile stays the default, with the
same legacy response and pending-intent fingerprints. New responses contain
`data.plan.algorithm_version = "fixture-maximin-v1"`. The packaged runtime
schema admits just this additional optional field; the frozen V3.1 schema
and historical corpus are not rewritten. Enabling the new profile with an
old idempotency key cannot silently reinterpret a different plan.

| Level | Evidence and limits |
| --- | --- |
| Mathematical | Separate exact certificate checks every resulting cent allocation, all outcome nets and infeasibility of improving it by one cent; prior independent enumeration and confirmed synthetic partial-credit regression remain in the suite. |
| Economic | Fixed explicit synthetic per-leg charge; document-only zero SIM LMSR base component, not a missing-fee fallback. Cost is rounded upward to millionths, depth cap floored from unrounded unit cost. Uncovered scenarios report the whole budget at risk. No real fee, quote, tick or liquidity parity. |
| Operational | Local pinned MCP client compares both profiles with their Python plans, confirms fixture provenance, schema, PREPARED-only journal and rejection of non-dry-run. No external MCP route, provider mutation, expense or wallet activity. Authentic SIM, fill/charge reconciliation and remote clients remain NOT_RUN. |

Regenerate `corpus_v1.json` using
`PYTHONPATH=src python tests/mathematical/run_maximin_preview.py --expect evidence/maximin-mcp/corpus_v1.json`.
100,000 distinct explicit test vectors, every budget cent from 0.02 to 500.00,
2–20 selected outcomes, variable fixture cost/depth and coverage; permissible
input domain includes infeasible combinations which must be refused, not
force-filled. CI also reruns the independent previous 100,000-case manifest.
