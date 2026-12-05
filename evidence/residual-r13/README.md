# R13: tape pin and fixed-plan experiment comparisons

Source base: R12 at `945c24a18b5f486aa0b1881782a56e7a837d555d`.
R13 depends on R02, R03 and R05. Existing PR14 report bytes are not changed.

`python -m simmer_master.replay.experiments` accepts this JSON on stdin:

```json
{"version":1,"tape_sha256":"e7c81510c2d75494ea42057eb5b09274ebe9e8db3a6b56c766fd2982c1ba370a","start_epoch_s":1000,"end_epoch_s":1010,"fee_bps":[0,100,333]}
```

The local executor compares the same fixed signal plan and starting cash under
up to eight fee settings. It selects a half-open UTC epoch-second window (up
to 31 days), excludes quotes at the signal timestamp or after the window, and
marks positions at the last in-window bid. Every scenario gets a separate
replay ledger. The manifest digest includes the model version; the comparison
digest binds input tape, window, assumptions and observed outputs. Fee is a
deliberate local notional-bps model rounded up to micros, not Simmer's
documented tape fee formula. This is a fixed-action comparison, not a benchmark
of an externally supplied strategy.

The bundled sample is pinned separately from imported local tapes. An operator
may explicitly supply a trusted local directory with files named by digest.
A declared historical import is not proof of provider provenance; the import
format uses bid/ask and depth and its candle projection is midpoint OHLC,
not official provider trades or candles. The SDK's documented tape service
and authenticated backtest are not exercised. See
[`Backtesting.md`](../../docs_acquired/Backtesting.md) and
[`Autoresearch.md`](../../docs_acquired/Autoresearch.md).
No private skill publication, subprocess skill runner, provider transport,
external callback, paid path or reward claim is enabled. Existing runtime MCP
experiment tools retain their explicit denial. Integration gap F09 stays open.

Tests: `python -m unittest discover -s tests -p 'residual_r13_experiments_test.py' -v`.
Independent Fraction oracle checks fee rounding, boundary and marked P&L;
negative cases, tape pin, historical-import labeling, and deterministic CLI
readback are exercised. The two historical math corpora are not replaced.
No HARD_REAL_MCP claim. No network or provider authentication.
