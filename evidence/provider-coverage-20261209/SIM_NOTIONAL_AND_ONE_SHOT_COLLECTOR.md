# PR-06 — notional model and bounded one-shot history collector

Exact runtime `f7e3d5c638d6895775aa256ddcb69233c9295d42` · [Sanitized receipt](SIM_NOTIONAL_AND_ONE_SHOT_COLLECTOR_AGENT37.json) · [Linux CI offline](https://github.com/zarbopiero963-droid/SIMMER-MASTER/actions/runs/48379491325/job/148573269516). Independent checks confirmed the collector's durable least-recently-attempted ordering eliminates starvation within a stable configured local list. The source pin covers the packaged modules; it is not complete executable-environment attestation, and authentic operation used an independently verified checkout and fixed venv.

## Model

Native STDIO, one authenticated and independently matched public Polymarket book: modelled selling NO into bids for a target of **100 normalized claim-notional units** (not 100 USD). Four observed levels used; weighted price, amount modelled, visible totals, residual, absolute adverse difference and `100 × adverse difference / best displayed price` were independently recalculated exactly. This is hypothetical, not an actual order or filled price. Commission is explicitly excluded, not assumed zero. Other outcomes/sides and insufficient/empty/stale states are not claimed as authentic from this sample.

## Collector

One bounded Free history operation on the prequalified market produced an archive batch with seven points and a verified checkpoint. An immediate invocation using the same private state returned `not_due`, zero attempts and zero reserved provider GETs. Collector has one process lock and persistent attempt reservation, per-market cadence, and no in-run retry. Limits are local, not provider-wide quotas across hosts. A fixture and disposable-process interruption test attest failure handling, not a fully autonomous host service or provider recovery.

Existing project scheduler configured for a once-per-hour, one-market price-only pilot, at most three GETs per scheduled run. First scheduled outcome and H24 not yet verified. No book collection, expiry backfill, universal coverage, or new HARD REAL credit claimed.
