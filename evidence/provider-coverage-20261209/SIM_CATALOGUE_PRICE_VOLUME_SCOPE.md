# PR-05 / PR-06 — catalogue observations, not executable prices

The existing opt-in SIM-only MCP page, `sm_sim_catalog_page`, additionally projects these optional provider fields. It preserves missing, null and zero distinctly:

* `external_price_yes`: last observed external YES price, when available, not an executable quote.
* `volume_24h`: reported underlying venue activity, not order-book liquidity or harmonized currency volume.
* `seconds_to_resolution`: provider-computed signed seconds to the scheduled resolution time, not evidence that the market settled.

The [official List Markets reference](https://docs.simmer.markets/api-reference/list-markets) documents text search, AND tag filters, and time to resolution. The archived OpenAPI market schema documents nullable underlying price and volume. The change does not add transport routes, writes, venue defaults, or fallback. History, depth, complete outcome grouping and exhaustive taxonomy remain separate gates.

On runtime `4fe33964`, [sport and election search receipt](SIM_CATALOGUE_SPORT_POLITICS_AGENT37.json) extends authentic Free catalogue sampling. The sports tag and NBA/election text queries returned five rows each, and tennis text returned zero for that exact active SIM query. The nonempty pages reported capped/truncated windows. This is not a map of all sports, competitions, countries or categories. The receipt confirms observation of the three extra wire fields but does not qualify their new MCP output projection. That requires an authentic check on the new runtime and independent review. No HARD REAL promotion.
