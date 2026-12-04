# SM-DEC-0009 · Exact offline maximin review

Base: `76ed438916db930ee406609e63a1833bea4bbb4c`.
This experimental Python-only model leaves the existing proportional preview,
historical corpus and MCP contracts unchanged. No interaction with provider,
pricing, credentials, accounts or orders. The archived [Trade](../../docs_acquired/Trade.md)
and [Trading Venues](../../docs_acquired/Trading_Venues.md) sources distinguish
SIM pricing from live venues; neither supplies a universal linear fee or depth
formula. The model accepts only explicit integer upper unit costs and scenario
credits supplied by the offline caller; it does not invent provider fees.

## Objective and independent checks

At a fixed total debit, choose integer cents (s_i) to maximize the minimum
covered payout (equivalently minimum net after the common debit). For each
scenario the modeled gross cents are confirmed credit (b_i) plus
floor(`s_i * 1_000_000 / p_i`), where (p_i) is the supplied cost upper bound
in millionths of SIM per share. Any candidate threshold (t) requires at least
ceil(`max(0,t-b_i) * p_i / 1_000_000`) cents, plus the leg minimum. The
threshold is attainable exactly when each requirement is below its cap and
their sum fits the fixed budget. These are inequalities on the fixture model,
not assumptions about actual prices, fills or costs.

- Independent exhaustive assignment on 120 seeded bounded fixtures (2–5 legs);
  two-leg 100 SIM case compares all 9,981 admissible allocations.
- Preserved counterexample at 100 SIM with costs .533, .532, .581, .069. Largest
  remainder gives 31.08/31.02/33.88/4.02 and worst modeled net −41.74 SIM.
  Exact maximin gives 31.08/31.02/33.87/4.03 and worst modeled net −41.71 SIM.
  Raising the gross threshold from 58.29 to 58.30 requires at least
  31.08+31.02+33.88+4.03 = 100.01 SIM, so it is infeasible.
- Explicit prior debit and lower-bound credits model a known partial result.
  The independent oracle checks repricing and depth caps; infeasible bounds
  are rejected without fallback. Uncovered scenario remains distinct: losing
  the full committed stake cannot be excluded. No guarantee of execution,
  profit or complement inference.
- Zero tolerance at modeled cent resolution. The result does not certify
  provider payout/fee models, market liquidity, dynamic slippage, receipt
  provenance, cashout or multi-agent capital. HARD_REAL_MCP remains NOT_RUN.

Run `PYTHONPATH=src python -m unittest discover -s tests/hard -p test_dutching_optimal.py -v`.
