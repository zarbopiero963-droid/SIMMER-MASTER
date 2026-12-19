# SX Bet — OpenAPI per campo: DISCOVERY

Pin: [OpenAPI SX Bet](https://docs.sx.bet/openapi.json), SHA-256 `35528932da1211442c9d9af60fffd39c1d337a4fe3cf282d297ef67451b3be1a`.

Estrazione strutturale ripetibile, non lettura semantica completa e non certificazione. Nome, obbligatorietà, tipi, default, vincoli e codici dichiarati; gli esempi sono indicati senza riportarne i valori. Per i modelli richiamati, seguire il puntatore in [schemi comuni](SX_BET_OPENAPI_FIELDS_SCHEMAS.md). `—` = non pertinente come indicatore di obbligatorietà. Una risposta tipizzata o una chiave dichiarata non prova il comportamento reale. Tutte le operazioni: runtime NOT_RUN.

## GET /sports · getSports

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="array"` |
| `response.200[application/json].data[]` | — | `#/components/schemas/Sport` |

## GET /leagues · getLeagues

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.sportId` | no | `type="integer"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="array"` |
| `response.200[application/json].data[]` | — | `#/components/schemas/League` |

## GET /leagues/active · getActiveLeagues

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.sportId` | no | `type="integer"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="array"` |
| `response.200[application/json].data[]` | — | `type="object"` |
| `response.200[application/json].data[].leagueId` | no | `type="integer"; example declared` |
| `response.200[application/json].data[].label` | no | `type="string"; example declared` |
| `response.200[application/json].data[].sportId` | no | `type="integer"; example declared` |
| `response.200[application/json].data[].eventsByType` | no | `type="object"; additionalProperties=<schema>` |
| `response.200[application/json].data[].eventsByType.*` | — | `type="integer"` |

## GET /fixture/active · getActiveFixtures

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.leagueId` | yes | `type="integer"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="array"` |
| `response.200[application/json].data[]` | — | `#/components/schemas/Fixture` |

## GET /fixture/status · getFixtureStatus

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.sportXEventIds` | yes | `type="array"` |
| `query.sportXEventIds[]` | — | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"; additionalProperties=<schema>` |
| `response.200[application/json].data.*` | — | `type="object"` |
| `response.200[application/json].data.*.status` | no | `type="integer"` |
| `response.200[application/json].data.*.externalEventId` | no | `type="string"` |
| `response.400` | — | `nessuna content dichiarata` |

## GET /search · searchEvents

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.query` | yes | `type="string"; minLength=3; maxLength=100` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="array"` |
| `response.200[application/json].data[]` | — | `type="object"; required=["gameTime","teamOneName","teamTwoName","providerEventId","type","eventId","chainVersion","league"]` |
| `response.200[application/json].data[].gameTime` | yes | `type="string"` |
| `response.200[application/json].data[].teamOneName` | yes | `type="string"` |
| `response.200[application/json].data[].teamTwoName` | yes | `type="string"` |
| `response.200[application/json].data[].providerEventId` | yes | `type="string"` |
| `response.200[application/json].data[].provider` | no | `type="string"` |
| `response.200[application/json].data[].type` | yes | `type="array"` |
| `response.200[application/json].data[].type[]` | — | `type="integer"` |
| `response.200[application/json].data[].eventId` | yes | `type="string"` |
| `response.200[application/json].data[].chainVersion` | yes | `type="string"` |
| `response.200[application/json].data[].league` | yes | `type="object"; required=["leagueId","sportId","label"]` |
| `response.200[application/json].data[].league.leagueId` | yes | `type="integer"` |
| `response.200[application/json].data[].league.sportId` | yes | `type="integer"` |
| `response.200[application/json].data[].league.label` | yes | `type="string"` |
| `response.400` | — | `nessuna content dichiarata` |

## GET /live-scores · getLiveScores

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.sportXEventIds` | yes | `type="array"` |
| `query.sportXEventIds[]` | — | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="array"` |
| `response.200[application/json].data[]` | — | `#/components/schemas/LiveScore` |

## GET /markets/active · getActiveMarkets

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.onlyMainLine` | no | `type="boolean"` |
| `query.eventId` | no | `type="string"` |
| `query.leagueId` | no | `type="integer"` |
| `query.sportIds` | no | `type="array"` |
| `query.sportIds[]` | — | `type="integer"` |
| `query.liveOnly` | no | `type="boolean"` |
| `query.betGroup` | no | `type="string"` |
| `query.type` | no | `type="array"` |
| `query.type[]` | — | `type="integer"` |
| `query.paginationKey` | no | `type="string"` |
| `query.pageSize` | no | `type="integer"` |
| `query.gameTime` | no | `type="integer"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.markets` | no | `type="array"` |
| `response.200[application/json].data.markets[]` | — | `#/components/schemas/Market` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |

## GET /markets/find · findMarkets

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.marketHashes` | yes | `type="array"` |
| `query.marketHashes[]` | — | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="array"` |
| `response.200[application/json].data[]` | — | `#/components/schemas/Market` |
| `response.400[application/json]` | — | `type="object"` |
| `response.400[application/json].status` | no | `type="string"` |
| `response.400[application/json].errorCode` | no | `type="string"` |

## GET /markets/popular · getPopularMarkets

Security operazione: `NON DICHIARATA`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="array"` |
| `response.200[application/json].data[]` | — | `#/components/schemas/Market` |

## GET /metadata/obv3 · getMetadataObv3

Security operazione: `[]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/MetadataObv3` |
| `response.404` | — | `nessuna content dichiarata` |
| `response.500` | — | `nessuna content dichiarata` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |
