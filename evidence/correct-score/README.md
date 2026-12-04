# Correct Score selected-candidate observation (READ only)

Sources consulted: archived [List Markets](../../docs_acquired/List_Markets.md)
and [Get Market](../../docs_acquired/Get_Market.md), the matching OpenAPI and
[API Overview](../../docs_acquired/API_Overview.md); SDK catalog behavior
follows the same read route. See [SM-DEC-0007](../../MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0007--implementazione-basata-sulla-documentazione-ufficiale).

`ScoreCatalogReads.observe_selected` uses the project's fixed authenticated GET
allowlist and mandatory pinned SIM identity, then one bounded `/api/sdk/markets`
request with trusted caller-selected IDs (2–20) plus mandatory canonical
`event_ref` on every returned sibling. The official detail documentation
prefers this field to legacy `event_id`; no title parsing or legacy fallback.
Response order does not affect output. Extra, missing, duplicate, incorrectly
grouped, nonactive or truncated results are not silently accepted.

Explicit `ids` lookups are diagnostic and need not be `sim_tradeable`.
A valid response therefore proves only the selected metadata matches the
requested group. An `other` row does not establish a complement, completeness,
settlement rules, stake availability, fees or executable odds. No price is
returned by this reader. The existing public MCP tool remains fixture-only;
this is a Python-only provider bridge, not an authorized MCP or SIM order.
Authenticated provider shape/parity is BLOCKED_AUTHORIZATION. No account
network call in tests. No LIVE, spending, or effect on funds.
