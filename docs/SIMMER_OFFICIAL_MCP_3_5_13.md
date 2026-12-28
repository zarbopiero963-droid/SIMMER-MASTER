# SIMMER MASTER × MCP ufficiale Simmer 3.5.13

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Baseline SIMMER MASTER [20966ae](https://github.com/zarbopiero963-droid/SIMMER-MASTER/commit/20966ae13deba7a165a4e8651e62724f50461216). Riferimento: pacchetto ufficiale installato su Agent37, sorgente [fe049c2a…](https://github.com/SpartanLabsXyz/simmer-sdk/tree/fe049c2a6318bac4bbe36265cf4d05936d0d3c25/mcp), inventory MCP inizialmente acquisito col profilo autenticato, riprodotto offline con credenziale fittizia. **24/24 strumenti mappati**, 10 visibili anche in modalità keyless, 24 schemi di input, nessuno schema di output nativo pubblicato dal server. Questo è il perimetro del pacchetto/ambiente osservato, non tutte le skill installabili o tutte le API REST.

| Categoria esclusiva nel perimetro | N. |
| --- | ---: |
| Chiamata diretta MCP nel runtime di SIMMER MASTER | 0 |
| Chiamata diretta MCP solo in qualifica isolata (preflight) | 1 |
| Delega SDK nel runtime con profilo opt-in | 3 |
| REST ufficiale equivalente come primitiva, con differenze di applicazione | 2 |
| Funzione locale analoga, ma non equivalente | 5 |
| Incompatibile con contratto operativo/sicurezza attuali | 6 |
| Non integrata | 7 |
| Doppione completo di uno strumento dimostrato e rimosso | 0 |
| **Totale** | **24** |

Le deleghe SDK di questa tabella riguardano il catalogo, il portafoglio e le posizioni SIM attive. Lo storico prezzi e il registro SIM filtrato ora delegato a `get_trades` sono integrazioni SDK del progetto, ma non corrispondono a strumenti dei 24 osservati nel MCP 3.5.13; non sono sommati. Le quattro ridondanze rimosse a livello di singola responsabilità non sono tre strumenti MCP rimossi. I confronti sono per responsabilità e non attestano parità identica di schema, venue, fase o permessi. L'annotazione read-only viene misurata ma non usata come autorizzazione: briefing e context possono restare esclusi. La CI e le prove offline non attestano ordini o account.

| Strumento ufficiale | Decisione | Superficie SIMMER MASTER | Differenza decisiva |
| --- | --- | --- | --- |
| `list_skills` | non integrata | `sm_skill_catalog` | L'elenco dei bundle locali non è il catalogo REST degli skill; nessuna parità tra i due inventari. |
| `get_skill_docs` | non integrata | `sm_skill_details` | Tool locale bloccato; il nativo restituisce l'intero SKILL.md, non una scheda con proiezione. |
| `troubleshoot_error` | incompatibile | `sm_post_troubleshoot` | La soluzione del MCP può consultare una diagnostica remota; il progetto usa solo il classificatore locale, senza inviare errori del conto né attivare x402. |
| `simmer_browse_markets` | non integrata | `sm_market_catalog` | Il browse nativo keyless usa /api/markets; il catalogo applicativo autenticato usa /api/sdk/markets e tiene i filtri di pagina. |
| `simmer_get_leaderboard` | rest | `sm_leaderboards` | In comune GET /api/leaderboard/all; la risposta del progetto è proiettata e non è il testo JSON nativo. |
| `simmer_register_agent` | incompatibile | `sm_post_agents_register` | Registrazione provider e restituzione chiave fuori mandato; lo strumento del progetto è review-only o negato. |
| `simmer_simmer` | non integrata | — | Guida/skill bundled del MCP, non un handler runtime SIMMER MASTER. |
| `simmer_simmer_briefing` | non integrata | `sm_briefing` | Documento skill distinto dalla query imperativa get_briefing. |
| `simmer_simmer_mcp_setup` | non integrata | — | Guida installazione nativa non incorporata nel runtime del progetto. |
| `simmer_simmer_wallet_setup` | non integrata | — | Guida setup wallet; non equivale alle review proprietarie e non autorizza setup. |
| `init_experiment` | solo locale | `sm_experiment_init` | Workdir e inizializzazione nativi non equivalgono agli esperimenti locali con policy e tape. |
| `run_experiment` | incompatibile | `sm_experiment_run` | Runner nativo può eseguire skill; il progetto non delega esecuzioni arbitrarie o operazioni remote. |
| `log_experiment` | solo locale | `sm_experiment_log` | Logging locale separato dal logging nativo, schema e destinazione non equivalenti. |
| `backtest_experiment` | solo locale | `sm_backtest_report` | Replay proprietario con tape, pricing e contabilità propri, non sostituito dal backtest della skill. |
| `simmer_trade` | rest | `sm_sim_order, sm_sim_close_position` | REST Trade condiviso. Nessun uso MCP diretto: il nativo non inoltra idempotency_key, gestisce la venue diversamente e non attesta la pausa. |
| `simmer_get_briefing` | incompatibile | `sm_briefing` | Il GET può avere effetti secondo il contratto di applicazione; il profilo read-only di progetto ne vieta l'uso provider. La fixture non certifica equivalenza. |
| `simmer_get_markets` | sdk | `sm_market_catalog, sm_sim_catalog_page` | SDK diretto con profilo opt-in e subset esplicito; REST fallback solo per shape selezionato prima, non dopo errore. Offset/proiezione restano locali. |
| `simmer_get_market_context` | incompatibile | `sm_get_context_market_id` | Nessun GET autenticato nel profilo a zero effetti; include possibile raccomandazione e scope all di default. |
| `simmer_cancel_order` | incompatibile | `sm_delete_orders_order_id` | Richiede LIVE lato MCP. SIMMER MASTER offre solo anteprima/fixture o review; nessuna cancellazione inviata. |
| `get_portfolio` | sdk | `sm_portfolio` | SDK del progetto invocato con venue SIM; il tool MCP ufficiale non ha argomento venue e restituisce anche bucket non-SIM. |
| `get_positions` | sdk | `sm_positions` | Delega SDK nel profilo opt-in; `status=active` resta sul wire REST e la risposta grezza è convalidata dalla proiezione del progetto. Il MCP nativo espone venue, non status. |
| `get_expiring_positions` | solo locale | `sm_positions_expiring` | Il nativo legge /positions/expiring senza venue; il progetto deriva una finestra da posizioni SIM già circoscritte. |
| `get_fleet_summary` | solo locale | `sm_fleet_summary` | Fleet REST nativa sull'intero account; nel progetto la sintesi esposta è fixture/proiezione con ambito separato, non parità provider. |
| `simmer_preflight` | uso qualificazione | `sm_sim_order` | Il tool ufficiale è stato chiamato direttamente in sessione isolata, non dal runtime del progetto. ok_to_trade non verifica pausa e non equivale a permesso di invio. |

Il [registro leggibile dalle macchine](SIMMER_OFFICIAL_MCP_3_5_13.json) conserva per ogni strumento riferimenti di sorgente/handler nativi e di progetto, visibilità, annotazione e test da rieseguire. Le righe native si riferiscono ai file `dist/` nel pacchetto fissato; quelle di progetto sono relative a `src/simmer_master/` salvo `audit/`.

## Scritture: decisioni che la matrice non deve nascondere

- **BUY, SELL, cashout**: [Trade REST](https://docs.simmer.markets/api-reference/sdk-trade/trade) è già la primitiva usata per gli ordini SIM e per il SELL parziale/totale composto dal progetto. Il MCP 3.5.13 non trasmette l'idempotency key e può convertire un input LIVE non abilitato in anteprima SIM. Non sostituire l'isolamento esplicito, il claim durevole o le prove di fill con `ok_to_trade` o `success`.
- **Batch vs singole**: [Batch Trades REST](https://docs.simmer.markets/api-reference/batch-trades) documenta invio concorrente, senza rollback atomico, e risultati separati. La sequenza singola del progetto mantiene l'intento durevole e la chiave per ordine e non reinvia automaticamente esiti incerti; non offre comunque rollback di una gamba già eseguita. La documentazione batch non dimostra lo stesso contratto SELL, idempotenza e correlazione di tutte le leg. `sm_sim_batch` resta fixture: nessun POST, nessuna nuova esposizione. Test locali: stato mancante, rifiuto, esecuzione parziale, ID duplicati, preview idempotente.
- **Dutching e SL/TP**: allocazione strategica, review quote e osservazioni locali si mantengono. Le [impostazioni di rischio](https://docs.simmer.markets/api/overview#settings) possono attivare uscite sul server: non delegare la logica di uscita a un monitor esecutivo solo perché entrambe le interfacce usano gli stessi termini. Nessun monitor attivato né ordine.
- **G19–G24**: la matrice degli strumenti è completa, la revisione del percorso completo non lo è. Restano aperti i sottoflussi non equivalenti di mercati/book e wallet/settlement, il batch operativo, le prove di webhook/replay, checkpoint/H24 e la parità CLI/REST/MCP. Nessun nuovo gate HARD REAL.

## Riproduzione

```bash
node audit/sim_mcp_inventory_parity.mjs /percorso/node_modules/simmer-mcp
node audit/sim_native_mcp_parity.mjs /percorso/node_modules/simmer-mcp
```

La prima prova avvia il server ufficiale per `initialize` e `tools/list` con rete e avvio di altri processi disabilitati **nel server** e nessuna chiave reale. Confronta 24 nomi, subset keyless, annotazioni e proprietà critiche degli schemi. La seconda usa fixture in memoria per i comportamenti di preflight e trade. Non esegue richieste Simmer.
