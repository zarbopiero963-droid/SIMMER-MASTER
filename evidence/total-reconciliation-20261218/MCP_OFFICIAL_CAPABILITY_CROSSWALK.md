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
| get_fleet_summary | sm_fleet_summary registra il contratto ma il dispatcher locale nega anche con ledger fixture; nessuna aggregazione autenticata multiagente. Solo il tool distinto sm_sim_fleet_accounting usa il ledger fixture (main agents.py:39–51) | FU-98-B7/FU-98-A |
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

## Intero pacchetto nativo pin: 24 nomi, non 19 e non 26

Riconciliazione statica su main `8e0814a`, dal [manifest pin 3.5.13](../provider-coverage-20261209/SDK_MCP_INVENTORY_249.tsv). Le 26 righe MCP del manifest comprendono **19 strumenti a dichiarazione fissa**, **5 generati condizionalmente**, più **2 voci di trasporto** (STDIO e Streamable HTTP). I 19 fissi coincidono per nome con la tabella precedente. STDIO è una configurazione del trasporto, non un tool; Streamable HTTP stock del provider non è provato dal profilo del progetto. Né presenza statica né conteggio qualificano la versione installata 3.5.14, la discovery per ogni grant o l'entitlement odierno.

| Voce aggiuntiva nel pin | Implementazione del progetto | Classificazione e prossimo riscontro |
|---|---|---|
| `simmer_preflight` | `universal.mjs:60–61,132` offre un binding CLI al wrapper nativo e proietta `native_status`, `ok_to_trade`, `native_blockers`, stato di pausa/SDK e mercato. Alias storico Python `sm_agent_status` è identità, non preflight. | Incompleto per policy; non prova autorizzazione di scrittura o fill. Verificare evidenze dei singoli campi senza lanciare effetti; FU-98-B7-PROJECTION/FU-98-A. |
| `simmer_simmer` | Alias storico `sm_capabilities` espone descrizione locale; nessun binding nativo equivalente nello schema del gateway. | Non equiparare discovery/snapshot locale a generazione skill; FU-98-B7. |
| `simmer_simmer_briefing` | Alias storico `sm_briefing` è base discoverable ma policy blocca l'egress per possibili effetti. Distinto da `simmer_get_briefing` fisso nei conteggi. | CONTRACT_ONLY/deny, non rifiuto del provider né prova dell'esatto comportamento della skill generata; FU-98-B7. |
| `simmer_simmer_mcp_setup` | Riferimento legacy a `sm_capabilities`; non prova setup OAuth remoto, configurazione cliente o installazione. | U-98-INSTALL e HRM-05; niente installazione o modifiche da questa PR. |
| `simmer_simmer_wallet_setup` | Il riferimento legacy `sm_wallet_setup_guide` non è un tool runtime nel registro C. Le review wallet/documentazione non collegano né firmano. | Non esposto come setup operativo; nessun accesso/firma, licenza o entitlement dedotti. FU-98-B7 e matrice owner. |

## Corrispondenza tra i registri C e traccia dei dispatch

Join per ID: **131/131 univoci e corrispondenti**. Questo è un controllo strutturale, non la dimostrazione di 131 chiamate. Ricontati i valori della colonna `stato`:

| Superficie | Righe | Classi statiche |
|---|---:|---|
| Gateway Python | 97 | 31 CALLABLE + 1 CALLABLE_CONDITIONAL (close SIM), 47 CONTRACT_ONLY, 14 OFFLINE_ONLY, 3 PREVIEW_ONLY, 1 FIXTURE_ONLY |
| Server HTTP privato di fixture | 1 | FIXTURE_ONLY; non include autenticazione reale |
| Bridge Node CLI | 30 | CALLABLE nell'interfaccia CLI; comprende preview, routing locale e soltanto alcuni trasporti protetti. Nessun `tools/list` nativo Node. |
| Server MCP PAPER | 3 | OFFLINE_ONLY, estranei alla certificazione provider |

`CALLABLE` nel gateway è una classificazione statica, non prova dei diritti effettivi sul conto; nel bridge denota un comando invocabile, non provider egress per tutte le 30 righe. Nel [registro C](C_MCP_UNIVERSAL_TOOLS.csv), discovery, invocazione e certificazione sono da leggere per superficie e profilo, non come una frazione unica. L'harness ha 16 osservazioni offline (7 esiti parziali e 9 negativi attesi), **zero nuove prove autentiche**. Le lacune di campo e di autorizzazione conservano le schede E già previste; nessuna nuova PR giustificata dal solo cambio di denominatore.
