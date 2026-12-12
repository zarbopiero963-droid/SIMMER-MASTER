# PR04 · Offline catalog matrix

This independent slice is a **documentary/fixture-tested route inventory**, not a gateway, real invocation, implementation of import, account permission, or proof of market coverage. It pins the byte-identical [Simmer OpenAPI](https://docs.simmer.markets/openapi.json) snapshot already checked into V3.1 as `docs_acquired/openapi.md` and cross-checks PR04’s 12 OpenAPI GET rows. Public MCP browse is kept separately from authenticated SDK catalog. The rows for Polymarket and Kalshi import and the SDK-source-only Kalshi event import are all disabled; no financial operation, MCP exposure, or mutation can be issued from this artifact.

`pr04_catalog_matrix.json` retains provider parameters, places, requiredness, documented defaults, response keys, source links, and gate labels. Quotas come from the pinned [API Overview](https://docs.simmer.markets/api/overview) snapshot, not an account. Broad SDK quota is fallback **documentation**, not a runtime grant. Public read quotas are unknown here. Import descriptions and overview figures conflict; retain both rather than normalizing into an effective grant. Link/check route takes an identifier or provider reference on paper; never use arbitrary supplied URLs as destinations. No eligibility for sport/Correct Score, authenticated scopes, pagination completeness, rate behavior or market provenance is claimed beyond the supplied source contract.

A data source venue is not an execution mode. The executable-price route describes a Polymarket quote, never a SIM fill. Context is blocked for this SIM-scoped slice because its provider documentation says the response includes positions from all venues despite a filter. Upstream opportunity data is catalog metadata, not permission to generate predictions. Existing PR04 documentation labels the SDK source-only event import read-only despite its POST path; this matrix treats it explicitly as not executable and does not change the canonical files in other slices.

Reproducibility (from repository root, offline):

```sh
python3 contracts/catalog/build_pr04_matrix.py | diff -u contracts/catalog/pr04_catalog_matrix.json -
python3 -m unittest discover -s tests -p 'pr04_catalog_matrix_test.py' -v
```

Future runtime integration depends on PR02/PR03 and authorized read scope, observed output schemas, scoped caching and separate trusted evidence. Before merge/release, record authentic runs independently from these offline assertions. Any source digest drift requires new review, not automatic pin updates.

## Development implementation

PR04 adds an opt-in MCP discovery profile (`SIMMER_MASTER_ENABLE_CATALOG=1`),
nine functioning read tools plus two fail-closed diagnostic outcomes
(`context`, because upstream includes all-venue positions, and `holders`,
because the SDK uses a different host and wallet records). The profile exposes
none of the three import POSTs. Catalog identity uses the scoped SIM account;
public leaderboards never receive the account key. Shared local quotas apply
across market IDs; 429 and failed scope checks never retry or switch providers.
A quote is an observation of the external order book, not permission to trade;
provider recommendations and wallet fields are excluded from projections.

Fixtures exercise scoped sport queries, grouping by documented event and
outcome fields (including an illustrative Correct Score), bounded pagination,
history, explicit yes/no quotes and duplicate/drift rejection. A stable query
window is not a coverage claim for the sports catalog. The separate public
browse path remains source-only pending provider-contract validation and is
never an implicit fallback for authenticated reads. Import lookup and
importable listings are reads, not approval of an import. Real catalog
coverage and authentic external REST/SDK/OpenClaw tests remain **DEFERRED**;
context, holders and import remain separately blocked until their scopes and
contracts are approved and demonstrated. Nothing is deployed.

Public, unauthenticated read on 2026-12-03: `GET /api/leaderboard/all?limit=1`
returned one direct array row in each of the four leaderboard groups, while
the frozen OpenAPI describes object-valued sections. PR04 tests both the
observed array shape and the documented object/entries lane; neither returns
wallets or provider identities. No account data or credentials were used.
