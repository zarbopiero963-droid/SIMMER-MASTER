# OA-1 — controllo trasversale della traccia OpenAPI → B → note → C

Riconciliazione documentale sul [contratto archiviato in main](../../docs_acquired/openapi.md) (`8e0814ad2b0eba6c7163de25e9c28dea3fe97648`). Nessuna richiesta a Simmer e nessuna promozione di certificazione. Prova di integrità della matrice, non prova dell'implementazione.

| Controllo ripetuto dalla fonte | Esito |
|---|---:|
| Unione per metodo e path tra OpenAPI, B, note e C | 88/88 |
| Blocchi strutturali B identici sotto normalizzazione | 264/264 (88 × parametri, corpo, risposte) |
| Righe delle note raggiungibili e corrette per metodo/path | 88/88 (ammesso il prefisso abbreviato /api/sdk nelle tabelle) |
| Parametri di operazione | 106, con 28 descrizioni sulla voce parametro |
| Request body | 25; 155 occorrenze di proprietà |
| Successi con schema non vuoto / vuoto | 31 / 57 |
| Proprietà dei successi tipizzati | 579 occorrenze |
| Altri stati documentati | 70, tutti 422; 420 occorrenze di proprietà |
| Default di schema riferiti alle operazioni | 188 occorrenze; non sono default applicativi |
| Riferimenti a schema irrisolti / cicli riscontrati | 0 / 0 |
| Operazioni con security dichiarata direttamente | 0; non significa accesso anonimo |

Metodo riproducibile: iterare `paths` e la chiave metodo; unire B sul metodo maiuscolo e path, e gli altri CSV per ID B. Per B preservare per ogni parametro `[in,name,required ?? false,schema]`; per body `required` e media-type→schema; per risposta status→media-type→schema, con oggetto vuoto se manca lo schema. I blocchi B non catturano come campi strutturati descrizioni, esempi o le regole della prosa. Per contare proprietà e default discendere `properties`, `items`, `additionalProperties`, `anyOf`, `allOf`, `oneOf`, `prefixItems`, `not`, `contains` e risolvere i `$ref` interni a `components.schemas`; contare occorrenze per cammino, non proprietà uniche. Questo è un indice di copertura, non un validatore JSON Schema o una stima delle funzionalità.

Il [CSV](OPENAPI_TRANSVERSAL_SCHEMA_COVERAGE.csv) rende i denominatori scomponibili per rotta e collega [le note semantiche](OPENAPI_FIELD_GAPS.md). Le unioni sono coerenti, ma i **57 successi non tipizzati** devono continuare a distinguere prosa, proiezione e campo effettivamente attestato. Il solo 422 della specifica non esclude 401/403/429/5xx in produzione. La classificazione CALLABLE non conferma proiezione completa, autorizzazione, accesso da un client dato né esecuzione. Gli ID C sono riferimenti, non prove di transport. Prossimo: verificare riga per riga i confini semantici delle proiezioni e i contratti non raggiungibili; non duplicare ricerca di coverage strutturale.
