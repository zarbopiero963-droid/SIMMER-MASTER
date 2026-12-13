# SIMMER from ChatGPT via the existing Agent37 instance

This is an extension of the private read-only bridge. It does not open a port, install another MCP server, or add a new ChatGPT plugin. The existing transport uses the persistent Agent37 instance and the account's existing plugin connection, not a temporary sandbox. Keep credentials on the instance and never copy them into the chat or repository.

| Command | Arguments | Backing implementation | Result |
| --- | --- | --- | --- |
| `read.mjs tools` | none | Official MCP 3.5.13 discovery | Allowlisted native tools |
| `read.mjs portfolio` | none | `get_portfolio` | SIM balance and available SIM P&L only |
| `read.mjs positions` | none | `get_positions`, venue SIM | Current SIM positions |
| `read.mjs markets` | optional search text | `simmer_get_markets`, venue SIM | Small active market search |
| `extended.mjs commands` | none | Local | Machine-readable command list |
| `extended.mjs catalog` | JSON: `q,tags,sort,limit,offset,tradeable_only,market_id` | [Simmer List Markets](https://docs.simmer.markets/api-reference/list-markets) | Capped discovery window, page metadata, indicative probabilities; not executable quotes |
| `extended.mjs history` | JSON: `market_id,limit,offset,since,until` | [Simmer Get Trades](https://docs.simmer.markets/api-reference/get-trades) | Only SIM, bound to verified agent; reads no real-venue history |
| `extended.mjs status` | none | [Simmer account settings](https://docs.simmer.markets/api/overview#settings) | Pause observation and bridge capability, not a permission attestation |
| `extended.mjs plan` | JSON: `market_id,side,action,quantity` | Offline, no credential load | Exact decimal intent and local fingerprint; no order ID, no submission, not an idempotency guarantee |

Example on the persistent instance, using its non-root account and the existing deployment:

```sh
node "$HOME/.simmer-chat-readonly/extended.mjs" catalog '{"tags":"sports","sort":"volume","limit":5,"offset":0}'
node "$HOME/.simmer-chat-readonly/extended.mjs" history '{"limit":5,"offset":0}'
node "$HOME/.simmer-chat-readonly/extended.mjs" commands
```

Use the reported `next_offset` when present. A capped window is not the whole catalog; narrow the filters before paging. A missing trade-history field is not an inferred value. An empty authenticated history page is not proof of a fill or of pagination with records. Market probability is not the fill price or a SIM order book. Batch, cashout, strategies, autonomous exits, trade recovery and authenticated accounting are **not exposed for execution here**. The official MCP tool inventory and the 24 HARD REAL gates are separate counts. Neither this bridge nor Agent37 command execution certifies any new trading gate.

## Verify

`node --test integrations/agent37-sim-chat/extended.test.mjs` uses fixtures only. Smoke tests on the private instance returned two pages with four distinct market IDs, a sports-filtered page, a successfully scoped empty trade-history page and a fresh pause observation. The staged extension did not replace the existing MCP bridge. The ordinary Android chat connection has been reported working for the portfolio read; the added commands were verified through the same Agent37 persistent-instance action, not separately through Android. No service is exposed and no write credentials are handed to the chat. 

## Universal discovery and typed dispatch

`universal.mjs` uses locally generated registry metadata for discovery, but uses a separate, fixed allowlist for execution. A new endpoint, newly documented method, MCP hint or user-supplied URL cannot create a callable operation. Arguments are JSON and a call must specify `mode:"SIM"` or `mode:"LIVE"`. In this deployment LIVE is denied before dispatch, and SIM trade/write calls are not exposed. No method is silently rerouted.

```sh
node "$HOME/.simmer-chat-readonly/universal.mjs" list '{"surface":"mcp","limit":25}'
node "$HOME/.simmer-chat-readonly/universal.mjs" describe '{"id":"rest:POST /api/sdk/trade"}'
node "$HOME/.simmer-chat-readonly/universal.mjs" call '{"mode":"SIM","id":"mcp:get_portfolio"}'
```

Generate `registry.json` offline from the [documentation OpenAPI](https://docs.simmer.markets/openapi.json), [server OpenAPI](https://api.simmer.markets/openapi.json), hash-pinned SDK 0.27.3 source archive and audited `docs/SIMMER_OFFICIAL_MCP_3_5_13.json` with `python3 build_registry.py DOCS SERVER SDK MCP REGISTRY_OUT`. Fetch and review the inputs before rebuilding; catalog refresh never enables a new permission. The deployed snapshot observed 88 documented REST operations (all in the server schema), 344 paths-methods in the server schema overall, 24 MCP tools and 248 public-name function/method declarations in the pinned SDK source. Server-only routes are **not** attested public provider contracts. SDK source declarations are not a list of qualified runtime functions or Free-plan entitlements. Metadata is never executed as a command. Related REST/MCP/SDK entries are links for comparison, not equivalent handlers or fallback routes.

First deployment registration: 6 working read bindings via this bridge (3 native MCP and 3 official REST), plus a non-executive local plan; the broad discovery count is separate. Trade, pause mutation, credentials, wallets and alerts remain unwired. A tool marked `DISCOVERY_ONLY` or `NOT_EXPOSED` is not a promise of availability on Free. The local fingerprint is not provider idempotency.

## Subsequent bindings and server-only routes

The native MCP bindings now include `mcp:list_skills` and `mcp:get_skill_docs` (validated slug), which run the official STDIO handlers without a credential and do not install or run skills. Skill text is returned as reference data, not as instructions. The authenticated REST bindings add `GET /api/sdk/agents/me` and `GET /api/sdk/settings` with redacted metadata only: no IDs, keys, wallet addresses or balances. A null plan means this response did not establish the entitlement.

Coverage for this tranche: **5/24 native MCP bindings, including 2 references**, and **5 official REST bindings**, plus a local plan. Verified on the existing persistent instance: 5 bundled skills, one documentation read, verified agent identity and redacted SDK settings. Not all of these are trading actions.

The 256 schema-only REST operations are not 256 public contracts. Namespace inspection found 35 admin/internal entries and 2 x402 payment entries; both classes are excluded. The other 219 are not qualified from schema presence alone, including 34 in the SDK namespace. `list` and `describe` report the classification and never grant execution. No new permission, order, pause modification, paid call, or listener is enabled.

## Native public data and monitor scope

Two additional MCP handlers run natively and keyless: `mcp:simmer_browse_markets` (public discovery, not SIM tradeability) and `mcp:simmer_get_leaderboard` (public statistics, not access to a real-money account). The reference process permits only GET to the single fixed documented public endpoint required by each handler, rejects redirects and Authorization headers in fetch, and projects the results without raw wallet fields; wallet-shaped public labels are suppressed. This is a fetch boundary for the pinned package, not an operating-system sandbox. Other reference calls still deny fetch entirely.

`rest:GET /api/sdk/positions/monitors` returns redacted account-wide counts. Missing venue is reported as unstated, not SIM and not proof of permission to resume after a pause. The venue flag applies only to returned rows, not coverage of all possible account monitors. This addition neither creates a monitor nor changes the pause. The bridge now has seven invocable MCP functions, including two document references, six REST reads and one local plan. Provider smoke used two public catalog rows, four leaderboard legs and an account monitor scope read. It did not qualify orders, executable quotes or LIVE.

### Searching one team or fixture

Use `q` inside `args`; the public tool does not accept a `venue` parameter. Some grouped events make the provider return more rows than the requested limit. The bridge applies whole-word matching to returned titles and event names and then enforces the requested output limit. `provider_requested_limit` is the actual request sent upstream (it can include the local offset). `provider_limit_exceeded` compares that request with `provider_returned`; it does not certify provider limit compliance. `local_limit`, `returned_count`, `matched_returned` and `output_truncated` describe only this response window. They are not a full catalog count, and a public match is not proof of SIM tradeability. Use the separate SIM-filtered REST catalog to confirm. Market probability is indicative and isn't an executable YES/NO quote.

```sh
node "$HOME/.simmer-chat-readonly/universal.mjs" call '{"mode":"SIM","id":"mcp:simmer_browse_markets","args":{"q":"Cagliari","status":"active","limit":5}}'
```

For a single fixture, send `args.fixture = {"home":"Como","away":"Bologna","date":"2026-12-12"}`. The bridge narrows the returned window with both teams, excludes season-future titles, and uses an explicit event-start timestamp (Rome date) when present. It does not treat market resolution time as kickoff. Supply `tags` for competition filtering and `local_offset` for the next local window; deduplication happens before output paging. A new search can observe a different provider result window. If date evidence is missing, the result reports the unknown count, not a match. No inference of SIM tradeability or executable prices from public rows.

### Intermittent read failures

A read can return an empty page only after a successful response. Selected official REST reads and keyless public MCP GET requests may make **one** additional attempt, on HTTP 502/503/504 or a known temporary connection error, within the original time budget. No retries on rate limits, permission errors, redirects, cancellation, or Retry-After beyond the short bounded window. The public call timeout honors the official provider handler’s longer budget. Recognized failures use structured read error codes (and provider status when known), never an empty page. The MCP wrappers do not reveal remote error bodies. No retry path for orders or settings mutations; those operations are not exposed through the bridge.

### Look up an event or market by its official identifier

`local:polymarket_event` uses Polymarket's public Gamma API without Simmer credentials. Choose exactly one of `slug` and `event_id`; numeric Gamma IDs are string parameters and are never substituted for Simmer UUIDs. The response describes **one event and its own markets**, not its grouped/child events; catalog prices are indicative, not CLOB quotes. Use `rest:GET /api/sdk/markets/check` with exactly one of `condition_id`, `polymarket_slug` or `ticker` to check the Simmer registry. `exists:false` means the identifier was not found there, not that importing it would fail. If found, confirm the Simmer UUID separately in the venue-filtered catalog using `market_id` and then check tradeability. No import or order is attempted.

```sh
node "$HOME/.simmer-chat-readonly/universal.mjs" call '{"mode":"SIM","id":"local:polymarket_event","args":{"slug":"sea-com-bol-2026-12-12"}}'
node "$HOME/.simmer-chat-readonly/universal.mjs" call '{"mode":"SIM","id":"rest:GET /api/sdk/markets/check","args":{"polymarket_slug":"sea-com-bol-2026-12-12-com"}}'
```

[Simmer's guide](https://docs.simmer.markets/venues#discovering-polymarket-markets) documents an authenticated import from the Polymarket market URL, with 10/day on Free, distinct from the free registry check. Import is a write and not exposed here. Neither a public listing nor an imported mirror automatically establishes current SIM eligibility, pause semantics or an executable quote. No use of x402.

### Match one Polymarket market to the Simmer registry

Use `local:polymarket_market` with exactly one of `slug` (market slug, not event slug) and `gamma_market_id` (numeric string). The bridge calls [Gamma's market-by-ID](https://docs.polymarket.com/api-reference/markets/get-market-by-id) or [market-by-slug](https://docs.polymarket.com/api-reference/markets/get-market-by-slug) without a key, validates the requested identity, and passes its condition ID to the existing Simmer read. Registry status is `PRESENT`, `ABSENT` or `UNVERIFIED`; a failed Simmer check still returns the public market but never reports absence. The result does not qualify SIM execution, quotes, or importability.

```sh
node "$HOME/.simmer-chat-readonly/universal.mjs" call '{"mode":"SIM","id":"local:polymarket_market","args":{"gamma_market_id":"7584715"}}'
```

### Prepare a Polymarket import, without sending it

Search by named teams and match date using `local:polymarket_fixture_search`, then use `local:polymarket_event` (event slug or ID) and choose the condition IDs you want. Feed the exact group into `local:simmer_import_plan` with `event_slug` or `event_id`, and `condition_ids` (one or several; up to one Free daily allowance per preview). Run a separate preview for each related event group. The preview binds the selections to that event, deduplicates condition IDs and checks presence using the [free official registry read](https://docs.simmer.markets/api-reference/check-market-exists). It distinguishes missing selections, closed public listings, existing Simmer entries and failed checks. A rate-limit or permission error stops further reads within the preview.

```sh
node "$HOME/.simmer-chat-readonly/universal.mjs" call '{"mode":"SIM","id":"local:simmer_import_plan","args":{"event_id":"1507991","condition_ids":["0x02378e1f0a3758fef8a42cf69ccbd8eb64000300000000000000000000000000"]}}'
```

The [official import contract](https://docs.simmer.markets/api-reference/import-market) documents explicit selectors and `shared:false` for an SDK-only SIM listing; the draft always sets that value and never selects all outcomes by default. It excludes already-present and unverified rows. The [Free ceiling](https://docs.simmer.markets/venues#discovering-polymarket-markets) is 10/day. No documented read-only remaining-quota response was identified: the import documentation lists its quota headers on the write. `provider_remaining` is therefore null. If you have an independently observed count, pass `reported_remaining` for an arithmetic comparison only; it is not provider verification or a reservation. The bridge sends no POST, creates no market, triggers no payment and does not qualify individual importability, executable prices or SIM orders.

`local:polymarket_fixture_search` is a keyless call to [Gamma public search](https://docs.polymarket.com/api-reference/search/search-markets-events-and-profiles). It filters the returned page by both team names and explicit kickoff date in `timezone` (default Europe/Rome). Use `next_page` to continue; an empty filtered page does not rule out a match elsewhere. Related market groups may not appear in text search. Pass a known group slug to `local:polymarket_event` to read that group's markets. Neither search nor the preview imports anything.

```sh
node "$HOME/.simmer-chat-readonly/universal.mjs" call '{"mode":"SIM","id":"local:polymarket_fixture_search","args":{"home":"Como","away":"Bologna","date":"2026-12-12"}}'
```

### Native MCP preflight in SIM

`mcp:simmer_preflight` now calls the official STDIO tool from the pinned Simmer MCP 3.5.13 install. The Python-backed skill runs the official SDK 0.27.3 preflight in read-only mode: the dedicated launcher pins the skill and SDK client bytes, restricts the SDK HTTP transport to the established identity and positions GETs with no redirects, and returns only a sanitized verdict. The Node subprocess cannot fetch. A positive verdict is **not** checking the account pause. The bridge reads the authoritative pause separately and reports incomplete/unavailable when the native briefing read is withheld. With optional Simmer `market_id`, it reports catalog metadata in the SIM-filtered view, not permission to place an order. Missing or partial evidence is explicit. No market mutation, fallback or order exists on this MCP binding.

### Public Polymarket streams (not Simmer quotes)

The existing bridge exposes `local:polymarket_stream_status`, `local:polymarket_stream_snapshot` (one `token_id` or `game_id`), `local:polymarket_stream_history` and `local:polymarket_stream_continuity`. `local:polymarket_stream_watch` replaces **only** the local collector watchlist with `tokens` and `game_ids`; it cannot import or trade. Market lookup supplies ordered `outcome_tokens` from Gamma when available. The [public Market and Sports channels](https://docs.polymarket.com/market-data/realtime-data) have no credentials here; no authenticated Polymarket user channel or paid Simmer Reactor. SIM mode is a bridge permission profile, not a claim that the data are Simmer quotes. Watchlist inputs are bounded; quote history retained in cache is bounded and not lossless.

The user-owned background service must start with an exclusive `flock` on its private cache directory. It only opens outbound public WebSockets and restarts its child on exit with backoff. It records roughly one continuity observation per minute, independently of feature development. A 24h span of minute observations is not proof of tick completeness or recovery after a full VPS reboot. Status and snapshots report stale data rather than implying quotes remain current across a gap.

```sh
node "$HOME/.simmer-chat-readonly/universal.mjs" call '{"mode":"SIM","id":"local:polymarket_stream_status"}'
```

Native MCP market context is not exposed: Simmer [documents automatic redemption](https://docs.simmer.markets/redemption) on context calls for managed wallets, and a SIM-only effect-free exception has not been verified. This is a local provider-contract classification, not a provider rejection. To see the active SIM market by UUID use the existing `rest:GET /api/sdk/markets` with `market_id` and `limit:1`. For holdings use `rest:GET /api/sdk/positions` with the same `market_id`. These are separate reads, not native context, slippage estimates, executable quotes, or permission to trade. Native preflight can report incomplete/unavailable; it does not forward briefing.

Market status distinguishes connection handshake `connection_handshake_ms`, heartbeat `last_pong_ms`, last accepted watched data `last_valid_data_ms`, and quote age in the book snapshot `age_ms`. `apparent_source_lag_ms` is receipt minus provider timestamp, subject to clock skew. The checkpoint's `cache_stale` is not quote age: use the per-book `fresh` and `book_synchronized` together. Sports uses `outside_watchlist_frames` for recognized public messages not attached to a watched game, separate from `invalid_frames`. A valid Sports transport frame may be for another game; check the selected game's snapshot before reporting a score.

Observed Sports lifecycle events with `metadataGameId` and no `gameId` are also counted as valid unassociated traffic. Their IDs are never used as aliases for the watched game. A clean collector stop logs a planned gap for any open connection before persisting its final checkpoint.


### Account controls

`rest:GET /api/sdk/user/settings` exposes the global pause, SDK real-trading flag, documented daily cap and risk defaults without exposing notification destinations or wallet credentials. `local:account_pause_preview` compares `expected_trading_paused` with a fresh provider read (not an atomic CAS), distinguishes already paused, stale state, and a resume that has not been qualified for SIM-only isolation. The bridge does **not** dispatch the provider PATCH. The separate pause activation transport is covered by fixtures only; opening its execution path in chat requires verified operator authorization not derived from model-provided arguments. The reverse action remains non-executable until officially supported SIM-only isolation is established. This per-account field applies globally; `mode:SIM` does not turn it into a SIM-only setting. No mutation was used to test the account.

### Capture read-only SIM reconciliation evidence

`rest:GET /api/sdk/portfolio` uses the official [Simmer portfolio endpoint](https://docs.simmer.markets/api-reference/portfolio) with `venue=sim` and projects only the dedicated `sim` bucket. `rest:GET /api/sdk/positions` uses the [official active SIM view](https://docs.simmer.markets/api-reference/positions), verifies the agent identity, then selects the requested `market_id` locally. `local:sim_evidence_snapshot` reads both; results include independent request/observation times and **are not an atomic account snapshot**. Decimal quantities are returned as original JSON lexemes or validated provider strings, without conversion to JavaScript floats. `NOT_OBSERVED` does not fabricate zero shares or certify a closure. The independent [trade history](https://docs.simmer.markets/api-reference/get-trades) and actual trade receipt are still required to reconcile an order.

`local:sim_trade_history_evidence` matches one exact trade ID within a bounded page of the official history, always filtered by SIM, authenticated agent and market. It requests `include_failed=true`; the empty authentic SIM read does not prove which failed SIM rows the server actually includes. Trade ID matching happens locally: the official history has no trade-ID filter. Check the returned window and page; `NOT_OBSERVED_IN_PAGE` is never a definitive rejection. Numeric shares, price, cost, fees and proceeds are original provider lexemes. The read does not certify balances or fills.

### Discover actually invocable commands

Inventory and execution are distinct. Run `list '{"invocable_only":true,"limit":100}'` on Agent37 to see only deployed bindings; `surface` or `q` can narrow it. `describe` emits the structured SIM request template and its required arguments only when a binding is exposed. It does not populate required parameters for the caller. `effect` separates provider reads, public reads, local reads, local watchlist writes and previews. In particular `mcp:simmer_trade` and the provider settings PATCH are not exposed here; a discovery entry is not a permission grant.

## Explicit per-call bridge profiles

`node universal.mjs profiles` lists both profiles. Add `'{"mode":"SIM"}'` or `'{"mode":"LIVE"}'` to inspect one. Discovery neither selects a default nor saves configuration. Every `call` still requires its own exact mode.

- `SIM` runs only the existing bridge allowlist, including existing reads and local previews. It does not expose a provider order route or certify provider entitlements.
- `LIVE` is a discovery profile only. Calls return `LIVE_DISABLED` before selecting an operation or reading credentials. Neither an omitted mode nor a failed SIM call can use LIVE as a fallback.

This selects only the local bridge route. It does not change Simmer's global pause, credential scope, account configuration, or server-side venue isolation.
