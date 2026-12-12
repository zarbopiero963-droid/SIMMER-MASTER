# SIMMER R32 · Verifica del contratto delle letture private SIM

**Esito: analisi offline, nessun accesso account.** Il profilo Colab di sola verifica continua a non leggere credenziali e non effettua richieste. LIVE OFF.

| Rotta documentata | Autorizzazione e contratto | Decisione di ammissione |
|---|---|---|
| GET /api/sdk/agents/{agent_id}/sim-positions | Il provider documenta JWT con verifica di proprietà. Risposta tipizzata, con identità agente al livello superiore. Le righe di posizione non dichiarano un campo venue. | Non invocare col solo grant API-key di identità. Per un eventuale profilo distinto qualificare JWT con proprietà dell'agente, la semantica SIM della rotta e una proiezione redatta. Non dedurre la venue dal payload. |
| GET /api/sdk/agents/{agent_id}/sim-trades | Il provider documenta JWT con verifica di proprietà. Schema 200 vuoto nella copia ufficiale fissata. | Nessun PASS di schema o inoltro del body; mantenere chiuso finché autorizzazione e contratto sono qualificati. |
| GET /api/sdk/agents/{agent_id}/sim-resolved | Come sopra; percorso di consultazione, non di settlement. | Stessi gate; nessuna mutazione. |
| GET /api/sdk/agents/{agent_id}/cooldowns | Lo snapshot non esplicita nella descrizione la medesima prova di ownership; schema 200 vuoto. | Non dedurre autorizzazione dall’assenza di dichiarazione o dal fatto che sia una GET. |
| GET /api/sdk/agents/me | Letta in perimetro di sola identità; route distinta dal gruppo JWT. | Il match del pin di identità non costituisce accesso alle altre rotte e non dimostra l’assenza di attività LIVE sul provider. |

Fonti: snapshot OpenAPI versionato con SHA-256 `ae38aedafd82c48578d210b003bdbb3fc04c2a8b63bdf7716247e03d533bb4c1`. I test `tests/hard/test_private_sim_route_policy_contract.py` verificano lo snapshot e che le quattro rotte restino negate anche con i profili READ attivati. Per la prossima fase: prima qualificare il meccanismo ufficiale di proprietà e la disponibilità autorizzata del JWT in un ambiente privato; nessun token CI, nessun polling dei wallet, nessuna richiesta autentica senza i requisiti.

## Alternativa già implementata: posizione via chiave API

La [documentazione ufficiale Positions](https://docs.simmer.markets/api-reference/positions) distingue la GET SDK per l'agente e il filtro esplicito `venue=sim`; senza filtro la risposta può coprire più venue. Il gateway possiede già il percorso `sm_positions` → `PortfolioReads.positions` → `GET /api/sdk/positions?venue=sim&status=active`. Non aggiungere una seconda rotta.

- Profilo portfolio esplicito, vincolo identità e flag di trading del provider restano obbligatori; nessun fallback sul percorso JWT.
- Il trasporto rifiuta richiesta senza venue, venue reale, duplicati e filtri fuori lista. La proiezione rifiuta righe senza venue SIM esplicita, owner in conflitto con il pin e contratto non riconosciuto; non inoltra il body originale. L'owner può essere assente su questa rotta dedicata all'agente, non su un percorso che richieda owner per riga.
- Il nuovo test copre il confine del trasporto senza rete. Le prove portfolio esistenti sono fixture, non risposta autentica del provider. Non è stato eseguito accesso privato e non esiste qui una nuova attestazione schema o HARD_REAL_MCP.
