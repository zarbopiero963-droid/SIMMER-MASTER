# PR07 offline portfolio reconciliation

Deterministic fixture-only checker against closed fields; it validates an asserted
cashout or binary settlement in synthetic history, **never executes, prices or
sends it**. It deliberately omits SDK, provider reads, auth, MCP registration,
settlement/refunds in live environments, and redemption. PR07 integration
depends on PR06 and prior acceptance. No authenticated result is claimed.

All amounts and shares use positive/nonnegative bounded decimal strings (up to
12 whole and 8 fractional digits). Exact decimal arithmetic compares before/after
positions and the supplied credit/fee history; unfilled/void/unconfirmed events
are not silently normalized. IDs are synthetic, duplicate IDs are blocked, and
the report emits counts and a digest rather than account data or raw receipts.
The binary synthetic rule used here is held shares paid 1 SIM each for a win and
0 SIM for a loss; unusual fees, voids/refunds and cost-basis changes require
separate verified contracts, not defaults. Gross cashout is given by the fixture,
not predicted; zero/partial/full cases are observations, not availability claims.

```sh
python3 -m qa.pr07_fixture.reconcile < qa/pr07_fixture/portfolio.v1.json
python3 -m unittest discover -s tests -p 'pr07_fixture_test.py' -v
```
