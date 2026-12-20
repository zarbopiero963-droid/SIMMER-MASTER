# #113 M01/M02 — dipendenze, riuso, compatibilità

Analisi statica di `main` al commit base della #114. Modello di lavoro, non modifica a runtime, non ADR finale.

| Confine | Codice verificato | Riuso proposto / prova residua |
|---|---|---|
| Installazione/SDK | `pyproject.toml:10–16`; `adapters/sdk_read.py:226`; `execution/sdk_sim_probe.py:27` | SDK Simmer non è una dipendenza base dichiarata. Adapter opzionale: riuso dei wrapper nel solo contesto Simmer. Prova di boot su VPS pulita senza segreti, di assenza rete Simmer e di recovery non eseguita. |
| Identità e credenziali | `credentials.py:64`, `policy.py:9` | Rendere indipendente il percorso di avvio e isolare rete/segreti per provider e ambiente. Non riusare identità o token oltre il confine. |
| Dati/catalogo | `rest_reads.py`, `catalog.py`, `portfolio.py`, `sim_catalog_scope.py`, `sim_history_collector.py` | Isolare origine, adapter, shape e identità Simmer; modello interno preserva ID sorgente, semantica, timestamp e valuta. Senza fallback implicito. |
| MCP e HTTP | `mcp_stdio.py:493,1045`, `mcp/http.py:14,42,122,183–185` | Riuso guard, schema, scope e dispatch con adapter iniettato; route fixture e origini Simmer non generalizzabili. Stateless non dimostra conformità alla nuova revisione. |
| Bridge e collector | `integrations/agent37-sim-chat/{extended,native-reference,account-pause,public-stream,polymarket-reference}.mjs`, `sim_catalog_polymarket_book.py`, `markets/combos.py` | Bridge Simmer da mantenere opzionale; letture Polymarket già esistono senza provare un adapter completo. Adattare stream a snapshot, epoch e gap, separare auth dei flussi ordini. |
| Kalshi | `venues/kalshi.py:8,25`, `venues/contract_matrix.py` | Riutilizzabili come fixture/analisi del contratto, non come client diretto. Adapter diretto e test pubblici/DEMO da implementare o pianificare, non in questa PR. |
| PAPER | `execution/paper.py:105,112,264`, `paper_mcp_stdio.py` | Motore locale riusabile con adattamenti di fonte e tenant/intent. MCP PAPER offre ispezione; non dedurre scrittura operativa né fill provider. |
| Ledger | `storage/{profile,journal,portable_journal,portable_accounting}.py`, `risk/writer_fence.py` | Riuso delle invarianti; adattare namespace, migrazioni e rollback per provider/ambiente/account/strategia/intento. Certificazioni SIM non migrabili per analogia. |
| Execution/recovery | `sim_reconciliation.py`, `execution/sim_order.py` | Tenere ricevute, storico, timeout e errori specifici dietro adapter Simmer. Riutilizzare idempotenza e no retry su ignoto, non il contratto di un provider per un altro. |
| Rischio/eventi/replay | `events/{feed,alerts,webhooks}.py`, `replay/{tapes,experiments,backtest}.py`, `ops/` | Riutilizzare primitive offline con provenienza/no-lookahead, non considerare fixture come WS/webhook provider. Separare broker, scheduler e collector. |
| Deploy | `Dockerfile:9–10`, `ops/simmer-master.service:13–14`, `ops/atlas.service:11–21` | Contenitore/service attuali orientati al replay offline; Atlas è QA separato. Adattare a modalità autonome e provare installazione pulita, restart e isolamento con Simmer indisponibile. |

## M02 · Fonti correnti (documentazione, non prove provider)

- [Polymarket dati realtime](https://docs.polymarket.com/market-data/realtime-data), [migrazione Data API V2](https://docs.polymarket.com/migrate/data-api-v1-to-v2): la versione identifica sottoscrizioni e famiglia di `assetId`; distinguere token CTF e posizione V2. Epoch/cursore opzionali, gap richiede nuovo snapshot, non replay cieco. Per M06/M09 preservare origine e decimal strings; non equiparare ai collector CLOB/Sports preesistenti.
- [Kalshi DEMO](https://docs.kalshi.com/getting_started/demo_env), [REST pubblico](https://docs.kalshi.com/getting_started/quick_start_market_data), [WS order book](https://docs.kalshi.com/websockets/orderbook-updates): collocare endpoint/chiavi DEMO separati, distinguere REST pubblico da WS autenticato e prodotti mediati DFlow/Solana. Sequenze, nomi simboli e prezzo autentico non trasferibili come garanzia tra ambienti.
- [MCP 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/), [compatibilità legacy Python](https://py.sdk.modelcontextprotocol.io/run/legacy-clients/): verificare versione negoziata, routing HTTP `Mcp-Method`/`Mcp-Name`, rifiuto mismatch, TTL/cacheScope e auth per profilo. La modalità legacy conserva initialize/session negotiation. Pin `mcp==1.29.0` e flag stateless non certificano protocollo corrente.
- Le difformità Simmer sono ancorate nei [registri delle 92 fonti](SIMMER_SOURCE_FUNCTIONAL_REVIEW.csv), [delle 88 operazioni](B_PROVIDER_OPERATIONS.csv) e [delle superfici runtime](MCP_FUNCTIONAL_TRACE.csv). Resta non osservata la prova operativa M01 su VPS pulita.

## Documentazione interna: casi semanticamente verificati

- `ARCHITECTURE.md` Flusso/Gate: corretto nel percorso Simmer/V2, incompleto rispetto a #113. Conservare il contesto, non sovrascrivere evidenza storica.
- `PROJECT_STATE.md:1–18`: propone V3/V3.1 e deploy non attivo; per stato corrente prevalgono #88/#97 e A.
- `MASTER_ROADMAP.md`: develop e Pro sono riferimenti storici; piano attivo Free, main e nessun acquisto. `MASTER_REMAINING_PR_ROADMAP.md:58–66`: R01–R21 non sommano aritmeticamente a E.
- `docs/PAPER_MCP_INSPECTION.md:4`: sola ispezione è coerente con entry point; `execution/paper.py:264` è capacità interna, non tool di scrittura MCP.
- `integrations/agent37-sim-chat/README.md:41`: API documentata 88, schema server 344 non conferisce diritto; 24 tool nativi 3.5.13 e 248 dichiarazioni SDK non sono i 97 tool del gateway. 3.5.14 è versione riportata nella finestra storica, non prova del checkout.
- `docs/OPERATING_MODE_BOUNDARIES.md:21–43` conserva LIVE OFF; #113 abilita la progettazione, non l'operatività. La frase ampia di #111 sul diretto va limitata: letture Polymarket locali esistono, un adapter autenticato/completo non è provato.

L'inventario dei 340 file usa classe, hash, titoli e flag come **triage**; né i flag né il numero di heading attestano una lettura semantica integrale. I documenti macchina (contratti JSON, registri CSV, manifest, config) sono una superficie separata; restano immutati.

## Tranche 4 · dipendenze sottili per piano di estrazione

| Componente / prova statica | Classificazione | Accettazione futura e PR proposta |
|---|---|---|
| `rest_reads.py:61–105,319,364–398`, `policy.py:9,134–173`: host, budget, identity e shape sono specifici; l'iniezione transport riduce accoppiamento dei test ma non rende variabile la policy provider. | Da rendere indipendente al confine, client Simmer riutilizzabile solo nell'adapter | MP-CORE + MP-SIMMER-OPTIONAL: boot e health locale con DNS Simmer indisponibile; nessuna sostituzione di host/fallback. |
| `mcp/http.py:354–389`: grant locale necessario, adapter Simmer creato solo con opt-in; catalogo/feed pubblici select scope possono pretendere opt-in, quindi HTTP genericamente avviabile non dimostra tutte le tool route autonome. `mcp_stdio.py:1045+`: opzioni intent/strategy grant e archive sono distinte. | Riutilizzabile con adattamenti | MP-SIMMER-OPTIONAL/U-98-INSTALL: smoke dei profili senza credenziali e inventory scope per provider; no affidamento su bridge attivo. |
| `storage/profile.py:14–53`: hash incorpora modo/venue/agent e rifiuta LIVE runtime; la chiave non enumera famiglia di provider o ambiente in modo indipendente. `portable_journal.py:75,96,114` cattura/verifica/ripristina per inspection, non migrazione attiva di ordini. | Primitiva riusabile con adattamenti; namespace/migrazione da rendere indipendenti | MP-LEDGER/U-98-HOST-RECOVERY: collisioni, replay dopo crash, restore non esecutivo e mancata riattivazione cross-provider. Non ampliare autorizzazioni. |
| `storage/sim_accounting_receipts.py:18,58,100,119` separa fixture/operazione e indicizza ricevute; `strategy_jobs.py:47,135–142,222–254` impiega holds e settlements SIM. | Riuso delle invarianti, persistence schema da adattare | MP-LEDGER/R101: identità/valuta/fill scoped, contabilità per fonte comprovata; prova che una ricevuta di un provider non estingue un ordine di un altro. |
| `execution/paper.py:45–72,105` snapshot e book verificabili; `paper_mcp_stdio.py` proiezione di sola consultazione; `ops/replay_worker.py:49,89,140` esegue replay su manifest. | Riuso delle primitive offline; integrazione runtime autonoma da implementare | C111-OWNSIM/R101: prova offline deterministica e feed sconnesso, non prova di prezzi o esecuzioni reali. |
| `integrations/agent37-sim-chat/polymarket-reference.mjs:25,71,100` Gamma ricerca/direct read; `public-stream.mjs` WS pubblico e cache; `native-reference.mjs:131–145` processo SDK/stdio specifico al provider. | Polymarket read riusabile con adattamenti; bridge Simmer resta opzionale | C111-INDEP/R103/R103-RECOVERY: chiarire compatibilità delle fonti rispetto alla nuova revisione documentata, separare staleness/cache/sottoscrizioni. |
| `venues/kalshi.py:8,25` esamina quote fixture, non istanzia client diretto. `venues/hyperliquid.py:70` è distinto da adapter Kalshi e non prova ordine provider. | Riuso come contratto test; adapter Kalshi da implementare | R104: provider diretto con modalità/URL separati, fixture e sola lettura pubblica prima dei gate separati. |
