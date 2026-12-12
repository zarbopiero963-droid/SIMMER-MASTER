# Cumulative regression

Run `python -m unittest discover -s tests -p '*_test.py' -v` from the repository
root, not from this directory. At PR26 the run contains 174 executions, with
zero skips in Linux CI when configured as below. Some cases are also exercised
by other suites; report per-run executions, not a count of unique tests.

Follow the [PR26 workflow](../../.github/workflows/pr26-review-gateway.yml)
to check the pinned SDK 0.27.3 source SHA-256, install it without wallet extras
and set `SIMMER_SDK_SDIST` and `SIMMER_SDK_RUNTIME_TEST=1`. Record and explain
skips when the SDK, platform or other prerequisites differ. Do not provide
secrets to these suites or treat a skipped case as PASS.
