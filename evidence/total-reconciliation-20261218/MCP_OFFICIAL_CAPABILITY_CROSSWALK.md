# Guida MCP ufficiale: capacità nominate e differenze del gateway

Fonte: [guida MCP Simmer](https://docs.simmer.markets/plugins/mcp-tools), snapshot `docs/llms-full.txt:2967–3122`. Sono **19 nomi nella guida**, da non confondere con il registro dell'installazione nativa 3.5.13 o con le 88 operazioni OpenAPI. Il piano indicato in guida per strumenti autenticati è una condizione documentale, non una conferma del piano dell'account. Controllo statico su `8e0814a`, nessuna mutazione. Le colonne esprimono copertura, non autorizzazione né certificazione.

| Tool ufficiale | SIMMER-MASTER e lacuna dimostrata | PR proposta |
|---|---|---|
| list_skills | Node riferimento keyless; Python sm_skill_catalog proietta feed, non restituisce la stessa lista/shape | FU-98-B7-PROJECTION/FU-98-A |
| get_skill_docs | Node bundle con limite; sm_skill_details solo contratto, non recupero integrale provider | FU-98-B7 |
| troubleshoot_error | Diagnostica locale, non parità con servizio remoto; remote NOT_RUN | FU-98-B7 |
| simmer_browse_markets | Bridge pubblico limitato; sm_market_catalog autenticato non è il medesimo catalogo/contratto | FU-98-B7/C111-INDEP |
| simmer_get_leaderboard | Bridge e sm_leaderboards/proiezioni scoped; metriche filtrate/senza identità, non stessi campi | FU-98-B7-PROJECTION |
| simmer_register_agent | sm_post_agents_register solo contratto; nessuna creazione/credenziale autorizzata | FU-98-B7, esecuzione separatamente autorizzata |
| get_portfolio | sm_portfolio e Node protetti, normalizzazione e scope SIM; non restituisce le viste complete per venue | FU-98-B7-PROJECTION |
| get_positions | sm_positions e Node protetti; source/venue/status non equivalenti, pagina locale | FU-98-B7-PROJECTION |
| get_expiring_positions | sm_positions_expiring usa derivazione locale, non prova dell'endpoint nativo | FU-98-B7/FU-98-A |
| get_fleet_summary | sm_fleet_summary fixture, non aggregazione autenticata multiagente | FU-98-B7/FU-98-A |
| simmer_get_briefing | sm_briefing bloccato per effetti documentati anche su GET; non bypassare con credenziali | FU-98-B7, effetti distinti |
| simmer_get_markets | Bridge e sm_market_catalog raggiungono una vista limitata, vedere filtri/campi in OPENAPI_FIELD_GAPS | FU-98-B7-PROJECTION |
| simmer_get_market_context | sm_get_context_market_id solo contratto, GET con possibili effetti e posizioni multivenue | FU-98-B7, effetti distinti |
| simmer_trade | sm_sim_order/close condizionali; alias Node non è un handler nativo. Nessuna prova SIM_WRITE in questa PR | 102-C/DEMO-SIM-RELEASE |
| simmer_cancel_order | sm_delete_orders_order_id solo anteprima fixture, nessuna cancellazione autentica | FU-98-B4 |
| init_experiment | Review locale; non conferisce accesso alle mutazioni file/git descritte dalla guida | R101 |
| run_experiment | Review locale, non esecuzione/commit esperimento nativo | R101 |
| log_experiment | Review locale, non scrittura del log/rollback ufficiale | R101 |
| backtest_experiment | sm_backtest_report su fonte locale, non replay della configurazione storica nativa | C111-OWNSIM/R101 |

## Chiamate offline: esito e diagnosi

Le 16 osservazioni esistenti sono ora etichettate nel CSV, senza promozioni. Le 9 negative sono conformi a quanto atteso: 3 input invalidi, 3 strumenti non concessi dal profilo, 2 fixture upstream malformate, 1 rotta con effetti bloccata. I due reject di schema richiedono venue, trader_type, total_count e righe trader_id/is_agent; a parità di argomenti, fixture corretta restituisce partial. Nessun errore negativo prova un rifiuto provider o un difetto runtime.

Lacuna **statica**, non esito di queste chiamate: `integrations/agent37-sim-chat/universal.mjs:121–149` controlla chiavi ammesse/obbligatorie/oneOf ma non applica uniformemente enum/tipi/range o schema output dichiarato; alcuni handler validano in proprio. Conseguenza: non certificare gli schemi per gli altri handler per analogia. FU-98-B7 per registry/contratti, FU-98-A per suite negativa e positiva per binding.
