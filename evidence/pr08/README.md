# PR08 development qualification

**Scope:** local Correct Score grouping and Dutching preview. Uses no wallet,
order dispatcher, provider credential or external HTTP. Tools are not present
by default. The optional CLI fixture uses `--correct-score-fixture` with a
private preinitialized journal and `--journal-scope score-fixture`. It never
publishes a provider quote. Its snapshot expires 30 seconds from process start.

- Validate same SIM event, canonical mutually exclusive exact scores and unique
  legs. Only an independently checked set of rules explicitly defining the
  "other" complement can certify exhaustive coverage. A subset may lose the
  entire modeled budget on unselected outcomes. A PR04 market list is not that
  rule proof, and a real-venue executable-price result is not a SIM quote.
  The join helper requires exact matching IDs, event, outcome and active status.
- Allocate integer cents using exact fractional weights:
  `yes_price_sim * (1 + modeled_fee_rate)`. Allocate remaining cents by
  descending fractional remainder and then ascending market ID. No implicit
  size increase: if a leg rounds to zero or exceeds supplied depth, stop.
  Gross estimates round down exactly; net estimates subtract the full budget.
  This is a fixed upfront fee model on the synthetic input: not provider fee
  policy, professional odds advice, risk-free profit or fill certainty.
- Example fixture: budget 100.00 SIM, four disjoint outcomes including Other,
  stakes 20/25/25/30 SIM. Modeled gross 99.00, modeled net -1.00 SIM if each
  leg fills as assumed. No promise of atomics; partial or missing fills can
  change all outcomes. Explicit simulated receipts map per leg; absence stays
  unknown. Never infer a bundle fill or resubmit.
- Separate local preview idempotency key binds the sorted canonical plan, quote
  values, age and rules. Concurrent use and restart reuse the same intent;
  changed parameters conflict. Only a journal PREPARED checkpoint is made, no
  dispatch. The wire result adds an explicit typed `plan` to the frozen shape.
- There is no native Correct Score or Dutching route in this adapter. Genuine
  catalog and scoped SIM quote/depth/fee rules remain **BLOCKED_PROVIDER_CONTRACT**
  until verified. Authentic OpenClaw and provider preview/authorized execution
  are **DEFERRED**; `dry_run=false` is refused. No claim of provider support,
  current market coverage or entitlement.
- FAST/HARD fixtures include 140 order permutations, fractional-cent limits,
  stale/missing quotes, settlement complement drift, one-leg receipts, negative
  permissions, restart/concurrency and full MCP STDIO schema. CI also repeats
  the pinned SDK and REST fixtures of earlier PRs. Local benchmark is not provider
  latency. Rollback: disable fixture mode and retain the audit journal.
