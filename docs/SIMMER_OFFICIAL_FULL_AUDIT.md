# Audit del contratto ufficiale Simmer e del sorgente SIMMER MASTER

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

**Perimetro:** snapshot documentale integrale acquisito il 12 dicembre 2026 UTC, confronto statico con `develop/simmer-v31` a `48b5e4a99602f25bc0fa155d08fddff8e2e4de01`, con la [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) e con i registri delle prove già depositate. Nessuna chiamata autenticata, modifica di account, import, attivazione, ordine o collaudo operativo nuovo. Le condizioni commerciali qui sono documentate, non ricalcolate da un account Free.

## Custodia delle fonti e denominatori

| Fonte | Identificazione |
|---|---|
| [Bundle ufficiale llms-full](https://docs.simmer.markets/llms-full.txt) | 385.197 byte, 7.581 terminatori LF, 92 URL `Source:` distinti con titolo; HTTP Date 2026-12-12 17:55:32 UTC, Last-Modified 2026-12-11 23:52:36 UTC; SHA-256 `bc5bd7c36c80599b0d43ead46416bead01990df5885af61c3404989384ae41c2` |
| [Indice ufficiale](https://docs.simmer.markets/llms.txt) | 15.375 byte, 104 terminatori LF; SHA-256 `f127c0b82c7675694332322aa2aec7d261238882f0a625be9d40fb262886dce7` |
| [OpenAPI documentata](https://docs.simmer.markets/openapi.json) / [OpenAPI del servizio](https://api.simmer.markets/openapi.json) | 88 operazioni documentate; 344 nel servizio, tutte le 88 comprese, 256 non equivalenti a funzionalità documentate o autorizzate. SHA-256 rispettivamente `ae38aedafd82c48578d210b003bdbb3fc04c2a8b63bdf7716247e03d533bb4c1` e `e07e2cf07f3cdeb8823b3cfe3b54abf60ac2f2dcdd511edde78fdc588dff2c15` |
| [SDK Python 0.27.3](https://pypi.org/project/simmer-sdk/0.27.3/) | sorgente della distribuzione fissata, SHA-256 `28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0`; firma e corpo analizzati staticamente, senza installare/inizializzare |
| MCP ufficiale 3.5.13 | 24 tool nel registro `docs/SIMMER_OFFICIAL_MCP_3_5_13.json`, sorgente upstream `fe049c2a6318bac4bbe36265cf4d05936d0d3c25`; comportamento su fixture documentato in `audit/sim_native_mcp_parity.mjs`, non riqualificato qui |
| Governo MASTER | 26 schede e 137 gruppi di assegnazione già esistenti, 24 gate HARD REAL. Pagine, operazioni REST, metodi SDK, tool, gruppi e gate sono denominatori diversi. Nessun nuovo PASS o totale di capacità uniche calcolato qui. |

L'inventario metadati associato registra i 92 URL/titoli/ancore esatte, le operazioni, i 24 nomi MCP, le 26 assegnazioni aggregabili e i 24 stati. Il bundle integrale e le intestazioni non vanno pubblicati.

## Decisioni tecniche

| Tema e fonte | Riscontro sul prodotto / separazione e limite |
|---|---|
| [Venue e modalità di prova](https://docs.simmer.markets/venues#practice-modes), bundle L7244–7337 | **SIM provider**: `venue="sim"`, $SIM persistente, LMSR, no book/spread CLOB, impatto e cap dichiarati; richiede autorizzazione effettiva. **Paper SDK**: `live=False`, saldo/posizioni/P&L nello stesso processo, ID `paper_…`, nessun ordine lato provider; la venue può essere fonte prezzi Polymarket, non autorizzazione LIVE. **Preview API**: `dry_run=True`, stateless, utile per stime, non verifica limiti né autorizzazione e non certifica un fill. **LIVE**: esposizione reale su Polymarket/Kalshi, distinta e attualmente disabilitata. Non contare Paper o preview nel DEMO nativo. |
| [Impostazioni e sicurezza](https://docs.simmer.markets/api/overview#settings), L1380–1413 | `trading_paused` è definito globale. L'API di modifica lo documenta ma la lettura del campo non dà diritto a mutarlo; protocollo e permessi effettivi prevalgono. `sdk_real_trading_enabled` è distinto dal flag agente `real_trading_enabled`; non promettere uno switch del secondo dalla PATCH me, tipizzata per metadata. `execution/sim_order.py:193–233` verifica pausa/scope/identità prima del POST; il requisito locale SDK-LIVE esplicitamente OFF non è una regola SIM nativa dimostrata. Il preflight MCP SIM consulta identità/briefing/posizioni, non la pausa globale, e la fixture lo vede positivo anche a GET indisponibili. |
| [SDK](https://docs.simmer.markets/sdk/overview) e [startup](https://docs.simmer.markets/llms-full.txt), L4740+ | `readonly()` è preferibile per verifiche SDK, ma la guida documenta che gli import rimangono ammessi; non equivale a GET-only. `live=False` è più stretto, non rende innocui tutti i metodi. Il costruttore generico può processare uscite risk per una configurazione Polymarket LIVE. `adapters/sdk_read.py` e il gate SM-SAFE-SDK-INIT conservano una frontiera di trasporto e un insieme GET ammesso; niente installazione di skill o inizializzazione assertiva per test. |
| [Overview / Free](https://docs.simmer.markets/api/overview#rate-limits), L1319–1351; [FAQ](https://docs.simmer.markets/faq) | Per chiave: catalogo, trade 60/min; check di importabilità/import 6/min; context 20/min; trades storico 30/min; posizioni 12/min; portfolio 6/min; briefing 10/min; redeem 20/min; skills 300/min; import 10/giorno. Free: un agente, cap buy giornaliero predefinito 50 e massimale configurabile 1.000, cooldown SIM 120 s per lato, limite documentale SIM 500 $SIM/ordine e 2.000 $SIM/mercato. I sell/redeem non contano verso lo stesso cap buy; ciò non elimina la pausa globale. La docstring di `get_settings()` 0.27.3 dice default 20: non usarla come dato operativo. Il contratto consiglia di leggere `rate_limits` dall'identità; accettare 429 e non acquistare overflow. |
| [Catalogo/Import](https://docs.simmer.markets/api-reference/list-markets), L535+ e 5350+ | Ricerca filtrata, scansione/paginazione cap, deduplica e gestione deriva; né catalogo pubblico MCP né feed Gamma equivalgono a completezza SIM. `sim_tradeable`/prezzo fresco sono condizioni del mercato, non autorizzazione di scrittura. La sequenza progetto è ricerca → check di presenza/corrispondenza → solo anteprima import; `markets/import_review.py`, `sim_catalog_scan.py`, `integrations/agent37-sim-chat/import-plan.mjs`. Un check di presenza non consuma quota. Il bundle dice sia che reimport riconosciuto è esente (pagina import), sia di evitarlo perché può sprecare quota (guida): non assumere esenzione automatica; usare check e header quota. Gli unclaimed possono essere downgraded a import SIM-only; non è garanzia di chiave SIM-only per un agente claimed esistente. |
| [Prezzi e microstruttura](https://docs.simmer.markets/venues), L7330+ | Book Polymarket esistente e feed pubblico = fonte dati, non order book $SIM né fill. Non usare il prezzo indicativo per attestare esecuzione. Identità precisa mercato/condition e token YES/NO, venue, orario, profondità e limiti. Paper con spread non garantisce simultaneità, qualità della liquidità o persistenza. `sim_catalog_polymarket_book.py`, `sim_catalog_venue_book.py`, `public-stream.mjs` separano provenienza e operatività. |
| [Trade](https://docs.simmer.markets/api-reference/sdk-trade/trade), L852+ e L1831–1835 | Entrambi gli schemi REST: `venue=sim` e `dry_run=false` come default; non sfruttarli, scegliere esplicitamente. BUY usa importo, SELL usa quote, collaudo e riconciliazione diversi. REST ha `idempotency_key` opzionale; changelog 24 h di cache del primo esito, 503 per duplicato in-flight o indisponibilità dello store quando è fornita la chiave. Non confondere tale contratto con ordine atomico di portafoglio. In `SimmerClient.trade()` fissato non è esposto il parametro né compare il campo nel client; MCP 3.5.13 non lo inoltra nella fixture; non sostituire il journal Python con questi percorsi per invio. `execution/sim_order.py` conserva chiave wire, claim, preflight, risposta e stop su ambiguità; `storage/journal.py` separa garanzia locale e dedup provider. |
| [Batch](https://docs.simmer.markets/api-reference/sdk-trade/batch-trades), L826–848 | Contratto: fino a 30 leg, default non preview, parallelismo senza rollback, Free 2 richieste/min, Pro 6, Elite 20. Il bundle corregge esplicitamente il vecchio 30/min. Gli schemi mostrano `atomic=false` e `max_slippage`, FAQ menziona atomic per Elite: non dedurne atomic per Free. Né richiesta né item espongono la chiave del singolo ordine; item documentato è market/side/amount. `execution/batches.py` e dutching locale non danno un risultato multi-leg provider; non ritentare un batch con esiti parziali o ignoti. |
| [MCP tools](https://docs.simmer.markets/plugins/mcp-tools), L3090+ | Il tool ufficiale documenta dry-run di default, a differenza di REST/SDK. La fixture mostra coercizione di una richiesta LIVE a preview SIM se LIVE è spento, comportamento esplicitamente **non equivalente** a un deny-before-dispatch. La fixture mostra anche che il tool sopravvive a ricevute con scope incoerente; non usare `success=true` come attestazione. Il catalogo 24 tool non coincide con eseguibilità sul ponte, piano Free o 24 gate. |
| [Portfolio/briefing](https://docs.simmer.markets/heartbeat), L2730+; [fee](https://docs.simmer.markets/faq#fees), L2420+ | Valore equity, cash spendibile, P&L realizzato / non realizzato e null per venue non visibile sono diversi; `balance` del briefing SIM è alias storico, non sempre cash. Zero markup Simmer non dimostra zero fee effettiva su tutte le venue. Polymarket V2 dinamicità di fee e `fee_rate_bps=0` non attestano un fee nullo; serve ricevuta e fonte ufficiale per il netto. Riconciliare query identiche, ID operazione, posizione, delta, timestamp e precisione; `portfolio.py`, `execution/sim_receipt.py`, `storage/sim_accounting_receipts.py`. |
| [Advanced](https://docs.simmer.markets/plugins/overview), [Autoresearch](https://docs.simmer.markets/pro/autoresearch), [Reactor](https://docs.simmer.markets/pro/reactor) | Bundle distingue plugin/strumenti base da funzioni Pro/Elite. Setup o discovery MCP locale non implicano entitlement delle operazioni. Autoresearch Free documentato 403; Reactor Pro/Elite. Replay locale e stream pubblico non sono surrogati di Reactor. Alert, webhook, wallet, redeem, skill registration, copytrade e x402 sono capacità con effetti/permessi propri: audit, non prova né attivazione. I capability record del servizio-only non estendono lo scope. |

## Mappa delle 26 schede

Punti di ingresso e decisioni da conservare. Stato qui indica la **natura del riscontro**, non la chiusura della scheda. I gruppi assegnati sono il registro preesistente, non una nuova conta.

| Scheda (gruppi) | Legame fonte ↔ progetto e prossimo criterio |
|---|---|
| PR-01 (0) Fonti | Bundle 92 + indice + due OpenAPI fissati; `MASTER_DOCUMENT_SOURCES.csv`, `MASTER_PAGE_COVERAGE.csv`. Tenere SHA e differenze rispetto allo storico, non copiare il bundle. |
| PR-02 (0) Funzioni uniche | Registri `MASTER_CAPABILITY_MATRIX.csv`, `CANONICAL_CAPABILITIES.csv`, inventari 88/24/SDK; valutare equivalenza per input, effetto e prova. |
| PR-03 (0) Audit e riuso | `SIM_NATIVE_ARCHITECTURE.md` e `SIM_NATIVE_GATEWAY_REGISTER.md`; riuso verificato per ambito, nessuna promozione da schema/fixture. |
| PR-04 (9) Identità/accesso | Agents/settings nel contratto; `adapters/sdk_read.py`, `mcp/oauth.py`, letture native. HRM-09 scoped, accesso/revoca remoto resta distinto. |
| PR-05 (12) Catalogo | Ricerca e check nativi, `sim_catalog_scan.py`, `markets/import_review.py`; test con cap e deriva, import non attestato. |
| PR-06 (6) Prezzi/liquidità | History/quotes, feed e venue book; `sim_catalog_venue_book.py`, `sim_catalog_history_archive.py`. Prove campionate non garantiscono copertura, fill o H24. |
| PR-07 (20) Wallet/portfolio | Wallet contracts + portfolio; `wallet/`, `portfolio.py`. HRM-10 solo portafoglio SIM; firma e chiavi escluse. |
| PR-08 (12) Posizioni/esposizione | Positions/trades e scope; `portfolio.py`, `rest_reads.py`. Posizioni attive via MCP/REST non rendono identico lo SDK. |
| PR-09 (15) Ordini/cancel | Trade, orders e batch; `execution/{sim_order,orders,batches}.py`, journal e audit nativo. SIM provider e replay con effetti non attestati. |
| PR-10 (6) Chiusura/riscatto | SELL vs redeem, quote e receipt; `settlement_sim.py`, `settlement/`. Cashout autentico non attestato da fixture. |
| PR-11 (2) Dutching | Combo/slippage/NegRisk; `execution/{dutching,dutching_optimal,dutching_reprice,combo_review}.py`. Anteprima matematica, non atomic provider. |
| PR-12 (10) Rischio & settings | Risk alerts/monitors, settings globali; `risk/`, `account-pause.mjs`. Preview/settings read non dimostrano diritto al write; startup sicuro. |
| PR-13 (4) Backtest | Storico, tape offline, fee model; `replay/{tapes,backtest}.py`. Evitare equivalenza fra storico/paper/provider; fissare dataset/parametri. |
| PR-14 (0) Sizing e balance | Guida sizing, cash vs equity e metriche; `portfolio.py`, `execution/{sim_preview,fee_review}.py`. Distinguere input e fee ignoti da zero. |
| PR-15 (1) Reactor | Contratto Reactor/Copytrading, `strategy_jobs.py` e review/schemi progetto: non attestano Reactor Free; feed pubblici distinti. |
| PR-16 (3) Autoresearch | Experiment tool/documentazione Pro, `replay/experiments.py`. Replay locale non equivale a trial di trading nativo; nessuna spesa. |
| PR-17 (22) Avanzate/piani | Alert, webhook, skill, reward, fleet, x402; `pr17_tools.json`, `replay/tools.py`, `wallet/rewards.py`, `financial_policy.py`. Discovery/review non attiva azioni. |
| PR-18 (1) Parità SDK/REST | `adapters/sdk_read.py`, `mcp/sdk_adapter_status.py`. Confronto stessa query e stesso scope; no fallback che alteri garanzie o formato. |
| PR-19 (6) Gateway MCP | `mcp/{http,stdio,registry}.py`, `mcp_stdio.py`, ponte Agent37. Profilo loc. STDIO, HTTP e API native sono superfici separate. |
| PR-20 (2) Multi-client/agente | Specifica MCP, Agents; `mcp/{request_context,oauth,strategy_grant}.py`. Prove CLI/STDIO non attestano autenticazione remota ChatGPT o grant interagente produttivo. |
| PR-21 (1) Isolamento | Venue, chiavi/account e settings; `operating_mode.py`, `policy.py`, `execution/sim_order.py`. SIM/LIVE espliciti, no fallback, pausa e progetto separati; account Free non è isolamento server attestato. |
| PR-22 (4) Persistenza/H24 | Briefing, cadence e idempotenza; `storage/{checkpoint,journal}.py`, `ops/{watchdog,replay_worker,rollback}.py`. Dimostrare finestre complete e restart indipendentemente da uptime. |
| PR-23 (0) Portabilità | SDK/runtimes; `storage/{portable_journal,portable_accounting}.py`, HARD test install. Restore campionato non vale Windows/cloud o ogni dataset. |
| PR-24 (0) Campagna HARD REAL | `roadmap/HARD_REAL_MCP.md`, registri. Ordine autentico e dedup hanno criteri centrali distinti da fixture. |
| PR-25 (1) Audit finale | Registro release evidence, SHA/receipt/revisione, `ops/qualification.py`. Non sommare prove su SHA/scope discordanti. |
| PR-26 (0) Manuale | Guide, `README.md`, `docs/SIM_NATIVE_ARCHITECTURE.md`. Annotare scelta modalità, ambiguità/no retry e blocchi reali nel runbook. |

## Mappa dei 24 gate HARD REAL sullo SHA esaminato

| Gate | Stato registrato | Limite concreto / evidenza necessaria |
|---|---|---|
| 01 Installazione Atlas | NOT_RUN | Artefatto installato e versione sullo SHA candidato. |
| 02 Servizio remoto | NOT_RUN | Streamable HTTP remoto privato e rifiuto non autenticato. |
| 03 HTTPS esterno | NOT_RUN | Catena TLS e host verificati da client esterno. |
| 04 Auth e grants | NOT_RUN | Grant READ/SIM separati, rifiuto scope insufficiente e OAuth ove richiesto. |
| 05 ChatGPT | NOT_RUN | Discovery e chiamata del vero client remoto; ponte CLI Android non è lo stesso endpoint MCP. |
| 06 OpenClaw | NOT_RUN | Sessione remota sul candidato; prove STDIO locali non sostitutive. |
| 07 Discovery MCP | NOT_RUN | Catalogo per ciascun grant/client, scoperta parziale non sufficiente. |
| 08 Invocazione MCP | PASS scoped | Letture native Python STDIO di portafoglio SIM e posizioni; non write. |
| 09 Lettura provider | PASS scoped | Identità autenticata con GET correlato e output protetto. |
| 10 Parità MCP/REST/SDK | PASS scoped | Unicamente portafoglio SIM con query equivalente, non posizioni active né API complete. |
| 11 SIM autentico | BLOCKED | Autorizzazione virtuale specifica non scioglie pausa/isolamento; richiesta, operazione e riconciliazione mai collaudate insieme. |
| 12 Concorrenza | PASS scoped | Processo Agent37 loopback HTTP con client Python/Node e quota; non load/SLO remoto. |
| 13 Duplicati | BLOCKED | Dipendenza da HRM-11; nessun replay con effetti provider. |
| 14 Isolamento agenti | NOT_RUN | Partizioni contabili non equivalgono a wallet o agenti isolati. |
| 15 Crash durante richiesta | PASS scoped | Crash su lettura STDIO e ricevuta precedente byte-identica. |
| 16 Ripristino automatico | NOT_RUN | Processo e VPS autorizzati con recovery, senza doppi effetti. |
| 17 Revoca | PASS scoped | Revoca locale stateless, 401 su stesso e nuovo TCP, nessun inoltro. |
| 18 Riconnessione | PASS scoped | TLS verificato sul campione e grant read, rifiuto grant revocato. |
| 19 Autonomia | NOT_RUN | Scheduler e verifiche con ChatGPT scollegato; avvio osservazione non basta. |
| 20 ≥24 h | NOT_RUN | Finestra intera con prove temporali e perimetro di ingresso esplicito. |
| 21 Rollback | PASS scoped | A→B→A manuale STDIO read-only e ricevuta precedente intatta. |
| 22 Latenza | NOT_RUN | Serie p50/p95/p99 e soglie concordate, separazione provider/gateway. |
| 23 Stabilità | NOT_RUN | CPU/RAM su finestre e concorrenza documentate. |
| 24 LIVE non autorizzato | PASS scoped | STDIO inerte, egress isolato, nessuna chiave e zero dispatch; non qualifica permessi provider LIVE. |

## Piano verificabile

1. Integrare le fonti e aggiornare le righe per semantica, senza sommare alias; conservare contraddizioni fra quote/cash/commissioni e default. Non usare OpenAPI service-only per ampliare allowlist. Aggiornare sempre esatta versione di SDK/MCP.
2. Sviluppare Paper indipendente (feed, limitazioni simulatorie, salvataggi progetto con namespace distinto da server $SIM); nessuna promozione HRM-11/13. Preferire ricerche, check e parità GET già consentiti.
3. Per il SIM autentico accettare solo evidenza di scope/identità/pausa, autorità dell'operatore, dedup locale/provider riconciliata e prova vera sul candidato. Nessun tentativo per vedere se la pausa viene applicata, nessun cambio settings, upgrade o compensazione automatica.
4. Redigere ogni nuova prova con SHA, esatto client, richiesta/risposta proiettate, numero campioni, esito anche assente, timestamp, limiti e revisore. Stato audit invariato: **9 PASS scoped, 2 BLOCKED, 13 NOT_RUN**.

## Verifica specifica Paper SDK ↔ WebSocket pubblico

Fonte: [SDK 0.27.3 attestato](https://pypi.org/project/simmer-sdk/0.27.3/#provenance), [percorso paper fissato](https://github.com/SpartanLabsXyz/simmer-sdk/blob/f973118b5931bc8f2f38a4972fba5375bb25508b/simmer_sdk/client.py#L3233-L3430) e [contabilità locale](https://github.com/SpartanLabsXyz/simmer-sdk/blob/f973118b5931bc8f2f38a4972fba5375bb25508b/simmer_sdk/paper.py).

- Il percorso nativo usa contesto di mercato e prezzo medio/spread per i fill, non la profondità CLOB, non una coda ordini e non un contratto di commissioni. Anche il campo prezzo della ricevuta paper non sostituisce un prezzo di eseguito verificabile. L’ID basato sull’orologio non è una chiave durevole. Letture e monitor del client non sono tutti confinati a Paper.
- Per un profilo `PAPER` indipendente: processo senza chiave Simmer e senza wallet, nessuna uscita di rete dall’esecutore, fonte Market pubblica separata e Sports solo per contesto. Richiedere uno snapshot valido e fresco, token e mercato verificati, decimali esatti e provenienza per ogni fill. No fallback silenzioso o inventato.
- Profondità, commissioni configurabili e provate, base di costo per lato, deduplica durevole, checkpoint e recovery sono responsabilità SIMMER MASTER; non attribuirle al portafoglio nativo. Il campo `venue` identifica la fonte prezzi, non l’autorizzazione.
- L’attuale prova pubblica ha confrontato uno snapshot WS e REST coincidente su 62 livelli e verificato la risincronizzazione. Il replay alternato nello stesso millisecondo resta un difetto riprodotto: durante un’ambiguità non pubblicare un prezzo utilizzabile; dopo una perdita acquisire un nuovo snapshot autorevole. Niente certificazione di total ordering, replay completo, H24 o capacità di esecuzione. [Riscontro nella #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7656926116).
