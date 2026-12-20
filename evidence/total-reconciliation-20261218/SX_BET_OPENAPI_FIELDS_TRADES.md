# SX Bet — OpenAPI per campo: TRADES

Pin: [OpenAPI SX Bet](https://docs.sx.bet/openapi.json), SHA-256 `35528932da1211442c9d9af60fffd39c1d337a4fe3cf282d297ef67451b3be1a`.

Estrazione strutturale ripetibile, non lettura semantica completa e non certificazione. Nome, obbligatorietà, tipi, default, vincoli e codici dichiarati; gli esempi sono indicati senza riportarne i valori. Per i modelli richiamati, seguire il puntatore in [schemi comuni](SX_BET_OPENAPI_FIELDS_SCHEMAS.md). `—` = non pertinente come indicatore di obbligatorietà. Una risposta tipizzata o una chiave dichiarata non prova il comportamento reale. Tutte le operazioni: runtime NOT_RUN.

## GET /trades-v3 · getTradesV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.marketHash` | no | `type="string"` |
| `query.status` | no | `type="string"; enum=["MATCHED","LOCKED","SETTLED","FAILED"]` |
| `query.startDate` | no | `type="string"; format="date-time"; example declared` |
| `query.endDate` | no | `type="string"; format="date-time"; example declared` |
| `query.sortAsc` | no | `type="boolean"; default=true` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.trades` | no | `type="array"` |
| `response.200[application/json].data.trades[]` | — | `#/components/schemas/TradeV3` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /trades-v3/{tradeId} · getTradeV3ById

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `path.tradeId` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"; required=["trade"]` |
| `response.200[application/json].data.trade` | yes | `#/components/schemas/TradeV3` |
| `response.404[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /fills-v3 · getFillsV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.tradeId` | no | `type="string"` |
| `query.orderId` | no | `type="string"` |
| `query.status` | no | `type="string"; enum=["MATCHED","LOCKED","SETTLED","FAILED"]` |
| `query.startDate` | no | `type="string"; format="date-time"; example declared` |
| `query.endDate` | no | `type="string"; format="date-time"; example declared` |
| `query.sortAsc` | no | `type="boolean"; default=true` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.fills` | no | `type="array"` |
| `response.200[application/json].data.fills[]` | — | `#/components/schemas/FillV3` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /positions-v3 · getPositionsV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.status` | yes | `type="string"` |
| `query.eventId` | no | `type="string"; minLength=2; maxLength=64` |
| `query.marketHash` | no | `type="string"` |
| `query.sortBy` | no | `type="string"; enum=["gameTime","netMaxWin","maxLoss","pnl"]; default="gameTime"` |
| `query.sortAsc` | no | `type="boolean"; default=false` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.positions` | no | `type="array"` |
| `response.200[application/json].data.positions[]` | — | `#/components/schemas/PositionV3` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /positions-v3/public · getPublicPositionsV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.userAddress` | yes | `type="string"` |
| `query.status` | yes | `type="string"` |
| `query.eventId` | no | `type="string"; minLength=2; maxLength=64` |
| `query.sortBy` | no | `type="string"; enum=["gameTime","maxLoss"]` |
| `query.sortAsc` | no | `type="boolean"; default=false` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.userAddress` | no | `type="string"` |
| `response.200[application/json].data.positions` | no | `type="array"` |
| `response.200[application/json].data.positions[]` | — | `#/components/schemas/PublicPositionV3` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.404` | — | `nessuna content dichiarata` |

## GET /trades-v3/public · getPublicTradesV3

Security operazione: `[]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.marketHash` | no | `type="string"` |
| `query.eventId` | no | `type="string"; minLength=2; maxLength=64` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.trades` | no | `type="array"` |
| `response.200[application/json].data.trades[]` | — | `#/components/schemas/PublicTradeV3` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |
