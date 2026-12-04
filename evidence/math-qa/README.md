# SM-DEC-0009 · HARD_MATHEMATICAL corpus v1

The reproducible runner checks 60,000 Dutching and 40,000 settlement input
vectors, verifies distinct input counts and calculates deterministic SHA-256
digests of ordered inputs/expected results/observations. CI regenerates the
entire corpus and compares the report to the checked-in manifest. Run
`PYTHONPATH=src python tests/mathematical/run_corpus.py --expect evidence/math-qa/synthetic_corpus_v1.json`.
If a case fails, the runner prints its case index, parameters and discrepancy;
retain the counterexample rather than adjusting the expected report to hide it.
The manifest is generated against production calculation code on
`f736d4111dd11c1c7f485ecc3626e79d44628f11`; the workflow run binds the result
to this PR's final candidate SHA.

- Dutching: 2–20 local synthetic selections, complete and incomplete event
  sets, seeded permutations, per-leg synthetic proportional buy fees, cents
  conservation, net payouts and uncovered loss. The reference uses integer
  division/remainders, independently of the application's Fraction model.
- Settlement accounting: independent integer cash-credit ledger at 1e-8 units,
  won/lost/void, basis returned only for void, mismatch rejection at one unit.
- This is not a provider pricing, real commission, fill or profitability
  certification. Sell/profit/fixed/minimum fees, slippage/partial execution,
  shared-capital event histories and further property mutants still need the
  tests specified in [HARD_MATH_QA](../../roadmap/HARD_MATH_QA.md).
- Do not infer completion of all ten HARD suites from this corpus. No API key,
  wallet, order or venue call. Authentic provider parity remains NOT_RUN.
