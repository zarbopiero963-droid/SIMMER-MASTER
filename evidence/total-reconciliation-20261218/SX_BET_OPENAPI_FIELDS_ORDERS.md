# SX Bet — OpenAPI per campo: ORDERS

Pin: [OpenAPI SX Bet](https://docs.sx.bet/openapi.json), SHA-256 `35528932da1211442c9d9af60fffd39c1d337a4fe3cf282d297ef67451b3be1a`.

Estrazione strutturale ripetibile, non lettura semantica completa e non certificazione. Nome, obbligatorietà, tipi, default, vincoli e codici dichiarati; gli esempi sono indicati senza riportarne i valori. Per i modelli richiamati, seguire il puntatore in [schemi comuni](SX_BET_OPENAPI_FIELDS_SCHEMAS.md). `—` = non pertinente come indicatore di obbligatorietà. Una risposta tipizzata o una chiave dichiarata non prova il comportamento reale. Tutte le operazioni: runtime NOT_RUN.

## POST /heartbeat · registerHeartbeat

Security operazione: `[{"ApiKeyAuth":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["requestor","timeoutSeconds"]` |
| `request[application/json].requestor` | yes | `type="string"` |
| `request[application/json].timeoutSeconds` | yes | `type="integer"; minimum=0; maximum=3600` |
| `response.201[application/json]` | — | `type="object"` |
| `response.201[application/json].status` | no | `type="string"` |
| `response.201[application/json].data` | no | `type="object"` |
| `response.201[application/json].data.requestor` | no | `type="string"` |
| `response.201[application/json].data.timeoutSeconds` | no | `type="integer"` |
| `response.201[application/json].data.expiresAt` | no | `type="string"; format="date-time"` |
| `response.400` | — | `nessuna content dichiarata` |

## GET /orders-v3 · getOrdersV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.marketHash` | no | `type="string"` |
| `query.eventId` | no | `type="string"; minLength=2; maxLength=64` |
| `query.sortBy` | no | `type="string"; enum=["createdAt","event","totalBetSize"]; default="createdAt"` |
| `query.sortAsc` | no | `type="boolean"; default=true` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.orders` | no | `type="array"` |
| `response.200[application/json].data.orders[]` | — | `#/components/schemas/OrderV3` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /orders-v3 · createOrdersV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["orders"]` |
| `request[application/json].orders` | yes | `type="array"` |
| `request[application/json].orders[]` | — | `#/components/schemas/CreateOrderItem` |
| `request[application/json].waitForOutcome` | no | `type="boolean"; default=false` |
| `request[application/json].maxWaitTime` | no | `type="integer"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.orders` | no | `type="array"` |
| `response.200[application/json].data.orders[]` | — | `#/components/schemas/CreateOrderResult` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.400[application/json].oneOf[2]` | — | `#/components/schemas/ErrorOrderRule` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403` | — | `nessuna content dichiarata` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## DELETE /orders-v3 · cancelOrdersV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["orders"]` |
| `request[application/json].orders` | yes | `type="array"` |
| `request[application/json].orders[]` | — | `type="object"; required=["orderId"]` |
| `request[application/json].orders[].orderId` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.cancelled` | no | `type="array"` |
| `response.200[application/json].data.cancelled[]` | — | `#/components/schemas/CancelByIdItem` |
| `response.200[application/json].data.notCancelled` | no | `type="array"` |
| `response.200[application/json].data.notCancelled[]` | — | `#/components/schemas/CancelByIdItem` |
| `response.200[application/json].data.unconfirmed` | no | `type="array"` |
| `response.200[application/json].data.unconfirmed[]` | — | `#/components/schemas/CancelByIdItem` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.500[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /orders-v3/{orderId} · getOrderV3ById

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `path.orderId` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"; required=["order"]` |
| `response.200[application/json].data.order` | yes | `#/components/schemas/OrderV3` |
| `response.404[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /orders-v3/batch · getOrdersV3ByIds

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.orderIds` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"; required=["orders"]` |
| `response.200[application/json].data.orders` | yes | `type="array"` |
| `response.200[application/json].data.orders[]` | — | `#/components/schemas/OrderV3` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /orders-v3/client/{clientOrderId} · getOrderV3ByClientId

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `path.clientOrderId` | yes | `type="string"; maxLength=64; pattern="^[A-Za-z0-9_-]+$"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"; required=["order"]` |
| `response.200[application/json].data.order` | yes | `#/components/schemas/OrderV3` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.404[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## DELETE /orders-v3/all · cancelOrdersV3All

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.cancelledSubmitted` | no | `type="array"` |
| `response.200[application/json].data.cancelledSubmitted[]` | — | `#/components/schemas/CancelByIdItem` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.500[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## DELETE /orders-v3/event · cancelOrdersV3Event

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.eventId` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.cancelledSubmitted` | no | `type="array"` |
| `response.200[application/json].data.cancelledSubmitted[]` | — | `#/components/schemas/CancelByIdItem` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.500[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## DELETE /orders-v3/market · cancelOrdersV3Market

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.marketHash` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.cancelledSubmitted` | no | `type="array"` |
| `response.200[application/json].data.cancelledSubmitted[]` | — | `#/components/schemas/CancelByIdItem` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.500[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /heartbeat/v3 · setHeartbeatV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["timeoutSeconds"]` |
| `request[application/json].timeoutSeconds` | yes | `type="integer"; minimum=0; maximum=3600` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.proxyAddress` | no | `type="string"` |
| `response.200[application/json].data.timeoutSeconds` | no | `type="integer"` |
| `response.200[application/json].data.expiresAt` | no | `type="string"; format="date-time"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /orderbook-v3/snapshot/market · getMarketOrderbookSnapshotV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.marketHash` | yes | `type="string"` |
| `query.showTakerPerspective` | no | `type="boolean"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.marketHash` | no | `type="string"` |
| `response.200[application/json].data.outcomeOne` | no | `type="array"` |
| `response.200[application/json].data.outcomeOne[]` | — | `#/components/schemas/OrderbookLevel` |
| `response.200[application/json].data.outcomeTwo` | no | `type="array"` |
| `response.200[application/json].data.outcomeTwo[]` | — | `#/components/schemas/OrderbookLevel` |
| `response.200[application/json].data.version` | no | `#/components/schemas/OrderbookVersion` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.404[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /orderbook-v3/snapshot/event · getEventOrderbookSnapshotV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.eventId` | yes | `type="string"` |
| `query.nextKey` | no | `type="string"` |
| `query.showTakerPerspective` | no | `type="boolean"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.eventId` | no | `type="string"` |
| `response.200[application/json].data.markets` | no | `type="array"` |
| `response.200[application/json].data.markets[]` | — | `type="object"` |
| `response.200[application/json].data.markets[].marketHash` | no | `type="string"` |
| `response.200[application/json].data.markets[].outcomeOne` | no | `type="array"` |
| `response.200[application/json].data.markets[].outcomeOne[]` | — | `#/components/schemas/OrderbookLevel` |
| `response.200[application/json].data.markets[].outcomeTwo` | no | `type="array"` |
| `response.200[application/json].data.markets[].outcomeTwo[]` | — | `#/components/schemas/OrderbookLevel` |
| `response.200[application/json].data.markets[].version` | no | `#/components/schemas/OrderbookVersion` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /orders-v3/odds/best · getBestOddsV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.marketHashes` | yes | `type="string"` |
| `query.showTakerPerspective` | no | `type="boolean"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.bestOdds` | no | `type="array"` |
| `response.200[application/json].data.bestOdds[]` | — | `#/components/schemas/BestOddsV3` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.404` | — | `nessuna content dichiarata` |

## GET /orders-v3/public · getPublicOrdersV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.marketHash` | yes | `type="string"` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.orders` | no | `type="array"` |
| `response.200[application/json].data.orders[]` | — | `#/components/schemas/PublicOrderV3` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.404` | — | `nessuna content dichiarata` |

## GET /orders-v3/public/user · getPublicUserOrdersV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.userAddress` | yes | `type="string"` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.orders` | no | `type="array"` |
| `response.200[application/json].data.orders[]` | — | `#/components/schemas/PublicOrderV3` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.404` | — | `nessuna content dichiarata` |
