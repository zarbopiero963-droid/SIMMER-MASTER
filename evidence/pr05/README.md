# PR05 qualification — storage, checkpoint and local status

Coverage owner: `RECOVERY-IDEMPOTENCY`; runtime `sm_operation_status`.
No provider endpoint or SDK business method is invoked. REST/Simmer SDK
integration for this capability and authentic SIM mutations are not applicable.
Existing REST and pinned SDK suites still run for regression. External OpenClaw
and independent certification are **DEFERRED** to the integrated release.

- SQLite schema v1, scoped idempotency key and canonical intent digest supplied
  by the trusted caller, unique constraints and serialized write transactions.
- Persist the ambiguous state before any future side effect. Reconcile only
  with independently verified conclusive observations. This module cannot
  dispatch, replay, compensate or authenticate observations on its own.
- Fresh stores are created explicitly through `Journal(path, scope, create=True)`;
  omitted paths fail rather than opening or silently creating an empty store.
  Opt into gateway discovery with both `--journal-dir` and `--journal-scope`.
  Scope is trusted process configuration, not an MCP argument. Use a single
  local private directory and separate process per authorized principal.
- The tool returns typed status/checkpoint/resolution. The local SHA-256
  identifies the returned projection; it is not a Simmer receipt or proof of a trade.
- Use `snapshot` for a consistent SQLite copy and store its returned digest
  separately in trusted evidence. Stop writers to roll back; restore into a new
  private directory, compare digests and reconcile recent operations before
  switching configuration. Do not copy a live SQLite main file or restore over
  an active database. An older snapshot never authorizes a resend. Linux local
  filesystems qualified here; shared/remote filesystems are not certified.
- `tests/pr05_storage_runtime_test.py` exercises MCP SDK STDIO discovery and
  calls, scope isolation, idempotency races, illegal state transitions, four
  forced process exits (including one in an uncommitted transaction), tampering
  and digest-checked restore. No duplicate intents at any crash point.
- `python scripts/pr05_benchmark.py` reports p50/p95/p99 in milliseconds,
  three series of 1,000 plus 50 warm-ups for each concurrency level (1 and 4),
  verified restore time, and Linux high-water RSS. The checked-in sample is
  synthetic and local only. CI emits independent measurements on the PR SHA.

`coverage.csv` is the development status overlay for the frozen V3.1 matrix.
