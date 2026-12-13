# SIMMER MASTER — riconciliazione indipendente (work-in-progress)

Data audit: 2026-12-13. Repository: `zarbopiero963-droid/SIMMER-MASTER`.

## Baseline e provenienza

- Main SHA: `5dcfd508e595b00db20ba1e5d8a0783732cf2298`.
- PR #96: open, base `5dcfd508e595b00db20ba1e5d8a0783732cf2298`, head `8bbe2df8a0a25425b5b749011d6b58517859c090`; non merged.
- `MASTER_CAPABILITY_MATRIX.csv` blob SHA: `901bcd7c871a275005acdfbd958d67e2d2f4a3ec` (137 gruppi; tutti `LEGACY_GROUP_REQUIRES_REVIEW`).
- `MCP_EXTENSION_MATRIX.csv` blob SHA: `6411bed817498b3d9a349c616f20cc35361fe3a8` (367 righe inventory; mappate ai 137 gruppi provvisori).
- `MASTER_PROPOSAL_RESOLUTION.csv` blob SHA: `6a632827d99719122024ed73bd993374c54014a5` (33 candidati: {"EXCLUDED":11,"FOLD":3,"RETAIN_AS_DISTINCT":18,"PENDING":1}).
- `HARD_REAL_24_QUALIFICATION.csv` blob SHA: `1906146c0b494cddb981244f0160c14be54bca24` ({"NOT_RUN":13,"PASS":9,"BLOCKED":2}).
- Registro HARD REAL JSON blob SHA: `2266f024b4ee7b5865f472b4f9f90d6643bd84de`; 9/24 PASS, 13 NOT_RUN, 2 BLOCKED. I nove PASS sono limitati agli scope documentati e ai rispettivi SHA candidati storici.

## Revisione semantica dei 137 gruppi

È stato generato `CAPABILITY_RECONCILIATION.csv` con una riga per ciascun gruppo. Per ogni ID contiene: etichetta, baseline kind, card owner, stato legacy, numero di righe inventario, conteggio e valori distinti REST/SDK/MCP, test richiesti e riferimenti di delivery/evidenza, SHA delle fonti. I 33 gruppi identificati nelle tranche puntuali hanno uno stato di revisione riportato e il commento sorgente; gli altri 104 non compaiono nelle tre tranche puntuali dei commenti RE; alcuni hanno revisioni statiche separate (SDK semantic split, leaderboard, guida generale) elencate nella nuova colonna `other_static_semantic_review_refs`. Queste revisioni statiche non sono prove di implementazione o certificazione.

Stati nelle 33 righe CAP esaminate: `{"IMPLEMENTED":5,"PARTIAL":14,"MISSING":10,"NOT_APPLICABLE":4}`. In aggiunta, 2 candidati CAT supplementari sono stati valutati IMPLEMENTED nel solo ambito dichiarato (event discovery pubblico e book venue scoped); non appartengono ai 137 gruppi seed. Questi risultati appartengono a tre tranche selettive (catalogo/dati, rischio/eventi/settlement, account/ordini/settings), non sono un campione casuale e non si possono proiettare sul totale. Due candidati CAT aggiuntivi (event discovery pubblico e book venue scoped) sono distinti dai 137 seed e non vanno conteggiati automaticamente.

La matrice di partenza ha 116 FUNCTIONAL_CANDIDATE, 16 SUPPORT_ONLY, 5 CONTROL_PLANE; tutti i 137 sono ancora marcati `LEGACY_GROUP_REQUIRES_REVIEW` nella matrice canonica legacy; questo stato non incorpora le revisioni statiche separate né le tranche RE successive. Le 33 decisioni candidate sono {"EXCLUDED":11,"FOLD":3,"RETAIN_AS_DISTINCT":18,"PENDING":1}; le 18 voci RETAIN_AS_DISTINCT hanno tutte `included_in_final_total=NO` perché auxiliary/static/not authenticated in quella review. Quindi non aggiungo 18 funzionalità al denominatore. Resta da verificare ogni equivalenza semantica e includere eventuali capacità atomiche assenti.

## Registro RE-001…RE-021

È stato generato `RE_GAP_TO_DELIVERABLE.csv` con le 21 schede, ciascuna con gap, file/contratti, una sola card primaria, stato, criteri di accettazione, commento sorgente, SHA main e SHA candidato. Le card PR-xx sono unità di lavoro, NON numeri di PR GitHub. #96 è l'unica PR aperta e copre una parte dei percorsi preview/preflight; non chiude i gap operativi. Nessuna nuova PR viene aperta in parallelo.

## Sette indicatori richiesti — stato verificabile

| Indicatore | Esito audit | Motivo |
|---|---|---|
| 1. Funzionalità uniche totali | **NON DETERMINABILE** | 137 gruppi seed non validati semanticamente; 104/137 non riesaminati in tranche puntuali; candidati supplementari e sotto-azioni da riconciliare. |
| 2. Completamente implementate | **NON DETERMINABILE** | Le 33 tranche sono solo una parte e mescolano stato locale, integrazione e prova; 104 gruppi senza stato aggiornato. |
| 3. Parzialmente implementate | **NON DETERMINABILE** | Stessa ragione; le tranche riportano 14 PARTIAL solo nel perimetro esaminato. |
| 4. Non implementate | **NON DETERMINABILE** | Le tranche riportano 10 MISSING nel perimetro esaminato; non coprono i restanti gruppi. |
| 5. Limitate dal provider | **NON DETERMINABILE** | Il registro non separa in modo completo entitlement piano, limite tecnico, assenza contratto e non applicabilità. |
| 6. Percentuale software completato | **NON DETERMINABILE** | Denominatore e classificazione globale non sono stabili. Non calcolare 5/33 come percentuale del progetto. |
| 7. PR residue definitive | **NON DETERMINABILE** | 92 PR storiche/correnti: 89 merged, 2 chiuse senza merge, 1 aperta (#96). Questo conteggio non dice quante PR nuove servono; 21 RE sono gap, non PR. |

## Conteggio parziale delle tranche (non globale)

Tra le 33 capacità CAP selezionate: 5 IMPLEMENTED (una esplicitamente locale), 14 PARTIAL, 10 MISSING, 4 NOT_APPLICABLE nel perimetro Piero SIM. Denominatore tranche = 33; applicabili = 29; nessuna percentuale globale derivata. I 2 CAT supplementari sono valutati a parte.

## Discrepanze CI

- PR #96 run `49107806271`: log CI ufficiale `200 tests, 2 skipped`; non va sommato alla suite mirata 36 PASS/1 skip riportata nelle tranche. La suite RE-010 citata in altra tranche (50/3 e 52/3) è anch'essa distinta. Senza stesso comando, file, SHA e run ID non sono confrontabili.
- 9/24 HARD REAL è un conteggio del registro storico, non un contatore di capacità implementate e non va trasferito al main corrente senza riqualificazione esatta.

## Decisione di audit

Non è ancora possibile dichiarare chiuso il progetto né quantificare le PR residue. Il primo deliverable è una baseline di lavoro riproducibile, con 137 gruppi, 33 revisioni selettive, 104 non revisionati e 21 gap tracciati. La fase successiva è esaminare i 104 gruppi restanti e le equivalenze uno-a-molti, poi assegnare i deliverable alle card e solo allora consolidare il numero di PR nuove. Nessun merge, nessuna scrittura SIM/account, LIVE OFF, Free, €0, #89 commerciale separata, FUTODDS intatto.


## Nuova tranche: audit collisioni e gruppi eterogenei

Il controllo incrociato deterministico di `MCP_EXTENSION_MATRIX.csv` (main blob `6411bed817498b3d9a349c616f20cc35361fe3a8`) trova **23 riferimenti REST** e **8 riferimenti SDK** assegnati a più ID canonici; nessuna collisione di nome tool MCP. Queste collisioni non sono tutte duplicati: possono essere crosswalk errato, workflow composto o alias. Sono registrate in `CROSSWALK_COLLISION_AUDIT.csv` e classificate senza forzare merge automatici.

Tre gruppi presentano eterogeneità ad alta confidenza:
- `CAP-BACKTEST-REPORT`: 61 righe = **59 NATIVA_SDK + 1 tool MCP + 1 COMPOSITA**. Comprende replay engine, store storico, SimState, PaperPortfolio, fee model, regime/volatility gate, skill config e server replay locale. La funzione `simmer_sdk/backtest/replay/server.py:create_app` registra 18 route locali di replay: non è una prova che la feature backtest possieda 18 endpoint provider.
- `CAP-PORTFOLIO`: 13 righe = 2 NATIVA + 10 NATIVA_SDK + 1 COMPOSITA. Le 10 SDK includono `get_portfolio` e 9 helper `polymarket_fees.py`: questi helper non sono nove endpoint portfolio.
- `CAP-AGENT-STATUS`: 6 righe mescolano GET agente, `get_settings`, `from_env`, `preflight`, versione SDK e tool MCP. Identità agente, impostazioni utente, supporto client e workflow preflight devono essere separati.

Le 23 collisioni REST includono 18 riferimenti associati anche al replay server locale. Escludendo il catch-all di `CAP-BACKTEST-REPORT`, restano 9 route condivise tra gruppi; 7 altri helper SDK restano condivisi dopo aver escluso il catch-all `create_app` (8 collisioni SDK totali, di cui una è quel server replay locale). Esempi: `GET /markets/{market_id}` associato anche a cancel-market-orders (probabile crosswalk errato); `GET /user/settings` associato ad Agent Status; `GET /briefing` associato a preflight e wallet import; `prepare_real_trade` associato al trade; `link_wallet` associato a challenge e link. Sono candidati da risolvere, non duplicati da sommare.

File findings: `SEMANTIC_GROUP_FINDINGS.csv`. Il denominatore resta NON DETERMINABILE: questo audit dimostra che la matrice corrente necessita di correzioni semantiche prima di essere usata per il totale.


## Verifica destinazioni PR e promozione a main

Ho verificato i metadati GitHub delle PR roadmap: **R01–R34 (#55–#87, #90–#91) sono state merge-ate su `develop/simmer-v31`, non direttamente su main**. La promozione è avvenuta con **PR #95**, base `main`, head `develop/simmer-v31`, merge commit `5dcfd508e595b00db20ba1e5d8a0783732cf2298`, che coincide con la baseline main usata in questo audit. Quindi R01–R34 sono effettivamente presenti nella baseline main attraverso #95, ma la catena di integrazione va documentata: non dire che ciascuna PR roadmap è stata direttamente merge-ata su main.

PR #92 ha base `master` e non è parte della catena di promozione main. PR #93 e #94 sono state merge-ate in `develop/simmer-v31`; le loro modifiche sono state poi promosse da #95. PR #96 resta aperta, base `main`, non merged.

È stato creato `PR_INTEGRATION_CHAIN.csv` con i 34 pacchetti R01–R34, i merge commit su develop e il collegamento alla promozione #95. La matrice RE ora associa ciascuna lacuna alla PR storica primaria pertinente quando la corrispondenza è supportata; RE-008 resta senza PR storica primaria dimostrata e deve essere tracciata sul codice prima di assegnare un numero. Le PR storiche sono deliverable già integrati, non PR residue automaticamente.


## RE-008: codice locale presente, esecuzione provider non dimostrata

Ho letto `src/simmer_master/strategy_jobs.py` su main: blob SHA `29ca4c3409b841fe905d2e8139c83c43088adb4e`. La classe `StrategyJobs` è un ledger/scheduler locale; la docstring dichiara esplicitamente che non esegue ordini. `schedule()` accetta `venue="sim"` ma crea un intento e una riserva locale; `record_fixture_settlement()` dichiara che la ricevuta è una fixture, non una ricevuta reale né un refresh del saldo. Quindi RE-008 non è "codice assente": software locale presente, operatività automatica provider SIM NOT_RUN. Master card primaria PR-15 (Reactor); non ho identificato con certezza una PR GitHub storica primaria per il file, quindi non ne invento una.


## Riconciliazione delle revisioni semantiche preesistenti

La review non parte da zero: ho letto anche i registri semantici già presenti su main.
- `SDK_SEMANTIC_SPLIT_REVIEW.csv` blob `bf4776874ac4afa5b6553e74a888e61d1bfe4117`: 23 record, tutti `STATIC_NOT_AUTHENTIC_THIS_REVIEW`. Include 7 candidati semantici nuovi, diverse attach/alias/support-only e un record esplicito `RESIDUAL-REPORT-GROUP` che lascia irrisolto il resto di `CAP-BACKTEST-REPORT`.
- `MASTER_SEMANTIC_LEADERBOARDS_AND_PREVIEW.csv` blob `90f327824b3c39d37f3eca423a6f72055d0d50ec`: 5 decisioni, che distinguono leaderboard combinata, SDK agents, venue leaderboard, trade dry-run e PaperPortfolio locale.
- `GENERAL_GUIDE_ORIGINAL_21_SEMANTIC_REVIEW.csv` blob `1e327d307348c18de7f086d0443b9c3cf0721e97`: 21 proposte (9 retain, 9 exclude, 2 fold, 1 pending).
- `GENERAL_GUIDE_ADDED_3_SEMANTIC_REVIEW.csv` blob `e903a25891d4fcfe134e927b57e9a5404eb8b01d`: 3 aggiunte (2 exclude, 1 fold).

Le 33 righe di `MASTER_PROPOSAL_RESOLUTION.csv` convergono questi 21 + 3 candidati guida e i candidati SDK supplementari; non sono 33 nuove feature già certificate. La colonna `other_static_semantic_review_refs` nella matrice di audit collega ogni gruppo alle revisioni statiche pertinenti. I riferimenti statici restano separati dalle prove autentiche e non cambiano il fatto che il registro canonico legacy mantenga 137 gruppi provvisori.


## Riconciliazione dei registri legacy e dei loro SHA

Ho confrontato i registri preesistenti. Non vanno fusi in un unico conteggio senza tenere conto della baseline:
- `MASTER_RECONCILIATION_REPORT.md` e `MASTER_CERTIFICATION_MATRIX.csv` sono riferiti a `5f618579e6e2670e592dca27076f9e8cb75700db`; la matrice certificazioni ha 24/24 NOT_RUN.
- `HARD_REAL_24_QUALIFICATION.csv` registra 9 PASS, 13 NOT_RUN, 2 BLOCKED; il JSON `HARD_REAL_CERTIFICATION_REGISTER.json` riassume 9/24 PASS, ma i nove gate hanno più candidate SHA e scope ristretti. Il vecchio 24/24 NOT_RUN è una fotografia precedente, non un aggiornamento di questo registro.
- `MASTER_REMAINING_PR_ROADMAP.md` contiene 21 PR pianificate per la baseline 5f618; dichiara espressamente che non è il conteggio di PR aperte e non è un limite. Le R01–R34 successive sono state promosse a main via #95; quindi le 21 pianificate non sono le PR residue attuali.
- `MASTER_GAP_REGISTER.csv` contiene 28 righe sullo stesso vecchio SHA, con 20 CANDIDATE_SCOPE_REVIEWED e 8 stati distinti di fix/parzialità/blocco/cleanup. `MASTER_GAP_REGISTER_FOLLOWUP.md` riporta F01–F09 aperte su una base R11; queste voci vanno riconciliate con R12–R34 e RE-001…RE-021 prima di riutilizzare il loro stato.
- `MASTER_TEST_COVERAGE.csv` contiene 21 righe di suite, tutte sulla baseline 5f618; sono giudizi di copertura, non conteggi di esecuzioni o certificazioni provider.

La tabella completa è in `REGISTRY_SNAPSHOT_RECONCILIATION.csv`. Questo spiega perché i registri legacy riportano numeri diversi: sono fotografie e perimetri diversi, non un singolo stato corrente. Il valore operativo attuale dei sette indicatori rimane da ricalcolare sullo stesso SHA e sulla stessa matrice semantica.


## Convergenza dei gap storici F01–F09 con RE-001…RE-021

Ho aggiunto `F_GAP_TO_RE_CONVERGENCE.csv`: nove famiglie F01–F09 sono collegate alle RE pertinenti, alle card storiche e allo stato ereditato. Il collegamento è marcato `PROPOSED_RELATED_GAPS_NOT_FINAL_DEDUP`: una famiglia F può includere più RE e una RE può contribuire a più famiglie. Non sommare 9 + 21 e non convertirle in 30 PR. La matrice serve a deduplicare il lavoro prima di progettare nuove PR; la relazione finale richiede verifica dei criteri e delle prove sullo SHA corrente.


## Addendum — collaudo funzionale nativo MCP Agent37, 13/12/2026 14:34 CET

### Endpoint, versione e handshake

- Istanza Agent37 autorizzata `d11aw1y8t6`; lease read-only valida fino a `2026-12-14T11:51:21.278Z` (12:51 CET). Il servizio MCP non espone un endpoint HTTP pubblico: il trasporto effettivo è **STDIO locale**, avviato tramite il launcher autorizzato `/home/node/simmer-mcp-supervisor/lease.mjs`.
- Client: `@modelcontextprotocol/sdk` `Client` + `StdioClientTransport`; server ufficiale `simmer-mcp` 3.5.13; entrypoint SHA-256 `5864b42afbf7054a4c50b265a72214d4fb9fd8caaa2809520f275c22fd62f604`; digest dist SHA-256 `4d23a32c178d3e6c802feeca3f0c4b7355f63946b0377448ef7a6c1d1135bda1`. Protocol version `2025-11-25` (cross-check del launcher/documentazione registrato nel commento #88 7671642726).
- `initialize`: PASS, server/version coerenti. `tools/list`: PASS, 24/24 strumenti, 24 schemi input, nessun `nextCursor`; inventario completo. Il server non pubblica schemi output nativi. Riferimenti handshake/list: `733c5a6d-08f7-405e-8fcb-092b1b1fff22`, inventario `b3da3cf6-3b52-46cf-844e-d47bd7fdeb89`.
- È una vera chiamata MCP: il launcher crea il client MCP e invoca `connect` e `callTool` su STDIO. Non è un client REST sostitutivo. Il server ufficiale usa REST come backend provider, come previsto dal suo contratto. Eccezione da dichiarare: per `get_portfolio`, il supervisor intercetta la GET nativa non scoped e la inoltra al percorso fisso `GET /api/sdk/portfolio?venue=sim`; quindi la chiamata è MCP autentica ma non dimostra la semantica nativa non scoped del tool.

### Matrice 24 strumenti

Creato `MCP_NATIVE_TOOL_MATRIX.csv`, una riga per tool con disponibilità, invocabilità, risultato atteso/osservato, stato, scope, request_ref, SHA pacchetto, trasporto e prova. Esito della tranche: **10 PASS**, **1 FAIL**, **12 BLOCKED**, **1 NOT_RUN**. Non sono 24 certificazioni.

- Tre letture Piero SIM autentiche: `get_portfolio` (identità verificata, bucket SIM e saldo presenti, con rewrite scoped sopra descritto), `get_positions` (identità verificata, 0 posizioni), `simmer_get_markets` (5 mercati, venue SIM, nessuna quota eseguibile certificata).
- Due letture pubbliche: leaderboard PASS; browse **FAIL di conformità limite**: richiesti 5, restituiti 8 (`provider_limit_exceeded=true`). Un precedente riscontro indipendente aveva 13/5: anomalia provider riprodotta, non corretta dal launcher.
- Sei riferimenti documentali locali PASS (skill catalog/docs e quattro guide); nessun accesso account.
- 12 strumenti restanti eseguiti soltanto con fixture isolate: NATIVE_ERROR e blocco di rete/processo; nessun account access, nessuna esecuzione remota. Include trade, cancel, register, autoresearch, briefing/context, expiring positions, fleet e preflight. `troubleshoot_error`: fixture offline ha risposto, ma la chiamata diagnostica pubblica non è stata ripetuta in questa tranche; resta NOT_RUN qui (la precedente HTTP 200 pubblica è nel commento #88 7671936779).

### Errori, timeout, sessioni e recovery

- Fixture: 13/14 NATIVE_ERROR, 1/14 NATIVE_RESPONSE_OFFLINE; tutte con `account_accessed=false` e `remote_execution=false`. Gli HTTP/PROCESS riportati sono tentativi bloccati dal guard, non richieste provider eseguite.
- Sessione: ogni azione apre una sessione STDIO nuova. Dopo il lotto fixture, nuovo `tools/list` e nuovo `get_positions` sono riusciti con request_ref nuovi (`db66bc0d-0afc-46fa-a65f-a9cf2046bc3a`, `25beaa1b-e5a0-4fcb-8eff-76f6e8bd9e9e`): **fresh-session recovery PASS**. Recovery della stessa sessione dopo errore e timeout MCP nativo: NOT_RUN.
- Timeout provider nei test offline PR #96: PASS per `test_timeout_and_abrupt_exit_do_not_redispatch_in_new_process`, `test_auth_rate_limit_and_timeout_fence_both_sides_across_processes`, `test_concurrent_duplicate_and_timeout_cannot_retry`, `test_timeout_remains_consumed_and_cannot_repeat_after_restart`. Non equivale a timeout di trasporto MCP live.

### PR #96 e CI alla fonte

- #96 resta aperta, non merged, base main `5dcfd508e595b00db20ba1e5d8a0783732cf2298`, head `8bbe2df8a0a25425b5b749011d6b58517859c090`, 17 commit ahead / 0 behind, 35 file modificati. Nessun nuovo SHA dalla precedente revisione.
- GitHub Actions run `49107806271`, job `151060371943`, completed/success. Log alla fonte: Node **69/69 PASS, 0 fail, 0 skip**; Python **200 test, 2 skip**. Skip: letture SDK che richiedono SDK fissato; hook SDK che richiede verifica separata SDK 0.27.3. Le suite 36/1 citate in altra tranche sono una misura distinta e non vengono sommate.
- Il diff mantiene un rilievo già comunicato: `accountPause(..., previewOnly=false, authorized=true)` ha default permissivo; il test fixture chiama il helper con setter mock senza passare `authorized:true`. Il dispatcher pubblico `planAccountPause` resta preview-only e i test provano un solo GET/no PATCH. Il rischio è nel helper esportato, non prova di PATCH pubblico; hardening fail-closed ancora non presente nello SHA #96.
- Rerun locale FAST/HARD su SHA #96: NOT_RUN. Il checkout Agent37 disponibile non è il commit esatto (HEAD `e33609a3471047ff39118e86f6f0f5cd1bdae54f`); disco Agent37 al 95% con 414 MB liberi. Non clono né installo dipendenze su disco critico. CI GitHub è la prova per questo SHA; non dichiaro una mia esecuzione locale.

### Nove aree protette e funzionalità finanziarie

| Area | Stato corrente verificabile | Lacuna |
|---|---|---|
| SDK protetto (SDK 0.27.3) | PARTIAL / NOT_CERTIFIED | Guard/probe e test fixture presenti; due skip CI impediscono certificazione dell'hook/letture SDK reali. |
| MCP nativo | PARTIAL | 24 tool scoperti; 3 letture Piero SIM autentiche e 6 documenti locali; browse oltre limite; 12 tool solo fixture/blocked; nessuna prova ChatGPT nativa. |
| Cashout totale | PARTIAL | Check quantità offline; residuo/fee/payout provider e settlement integrale non qualificati. |
| Batch SIM | NOT_RUN autentico | Fixture e contratto non provano esecuzione multi-gamba; nessuna atomicità presunta. |
| Dutching | PARTIAL offline | Allocazione/test locali; nessuna prova di batch SIM autentico o ordini. |
| SL/TP | NOT_RUN | Nessun monitor esecutivo attivato o uscita SIM provata. |
| Strategie SIM | PARTIAL locale | Scheduler/intent ledger locale; non esegue ordini e non certifica strategie operative provider. |
| Idempotenza server | NOT_PROVEN | Journal locale e no-replay dopo esito ambiguo; idempotenza provider/server non dimostrata. |
| Contabilità integrale | PARTIAL | REST BUY/SELL autentici e history osservata in evidenze precedenti; saldo esatto, fee, dust e settlement completo restano aperti. |

### Riconciliazione semantica e indicatori

- Main resta unico riferimento: `5dcfd508e595b00db20ba1e5d8a0783732cf2298`. `CANONICAL_CAPABILITIES.csv` blob `33495916ea5d50ff936c384b12ade9bebecb8726`: 137 gruppi, 116 FUNCTIONAL_CANDIDATE, 16 SUPPORT_ONLY, 5 CONTROL_PLANE; tutti i campi legacy riportano `NON_IMPLEMENTATA_V3` / `NOT_RUN`, non sono una misura aggiornata del runtime V2/V3 integrato.
- `FULL_COVERAGE_MATRIX.csv` blob `69d443ad144342a50b3625cb5457fbdb163eabc1`: 545 record totali, 367 INVENTORY. La revisione automatica dei riferimenti segnala **44/137 gruppi** con più di un riferimento REST/SDK/MCP: sono una coda di equivalenza semantica, non altrettante nuove feature. Creato `SEMANTIC_GROUP_REVIEW_QUEUE.csv` con 137 righe, conteggi e refs per decidere composto vs atomico; nessun gruppo viene promosso o fuso automaticamente.
- Registro HARD REAL JSON blob `2266f024b4ee7b5865f472b4f9f90d6643bd84de`: 9/24 PASS; stati `{"PASS":9}`. Nessun nuovo gate HARD REAL viene promosso da queste prove MCP o dalla CI offline.
- Sette indicatori globali: tutti **NON DETERMINABILI** fino alla chiusura della revisione semantica, stato implementazione su SHA main, prova provider/SDK e deduplicazione gap. Non usare 137, 367, 24 tool o 33 tranche come denominatore di completamento. PR residue: 92 PR esistenti (89 merged, 2 chiuse senza merge, 1 aperta #96) non equivalgono a PR nuove residue; R01–R34 sono promosse via #95; #92 non appartiene alla catena main. Il numero di PR nuove resta ND.
- #88/26 schede e #89 commerciale restano separati. Nessuna modifica a main, nessun merge, nessun ordine/cancel/register/PATCH, nessun wallet/deposito/upgrade. LIVE OFF, Free, €0, FUTODDS intatto.


### Nota di riconciliazione sul conteggio multi-riferimento

Il valore `44/137` riportato sopra è il risultato meccanico della scansione di `FULL_COVERAGE_MATRIX.csv` (367 righe INVENTORY) con split dei campi REST/SDK/MCP sul delimitatore `|` e rimozione dei placeholder. La stessa regola su `MCP_EXTENSION_MATRIX.csv` (367 righe) produce `43/137`. Il commento #88 7672553320 riporta `51/137`. Questi tre valori non sono conciliati: non si dichiara definitivo né 43, né 44, né 51 finché non viene fissata la regola di conteggio e verificata riga per riga la matrice canonica. La coda da 137 righe conserva i riferimenti per consentire il confronto. In particolare `CAP-BACKTEST-REPORT` ha 61 righe inventory: 59 riferimenti SDK, un riferimento MCP (`backtest_experiment`) e una riga ausiliaria `BACKTEST`; nel set INVENTORY non risultano riferimenti REST. La separazione semantica resta aperta: i 59 simboli SDK coprono comportamenti differenti e non costituiscono automaticamente una sola capacità atomica.


## Aggiornamento indipendente — tranche 13/12/2026, ore 15:19 CET

### Recount esatto delle matrici

Il nuovo [recount per ID di inventario](MATRIX_REFERENCE_RECOUNT.md) e la [matrice CSV riproducibile](MATRIX_REFERENCE_RECOUNT.csv) usano esclusivamente le 367 righe `INVENTORY` di main, raggruppate per `capability_canonica`, e classificano i riferimenti per prefisso ID esatto.

- FULL e MCP extension: 367/367 ID e 137/137 appartenenze identiche.
- 88 REST, 223 SDK, 26 MCP, 30 riferimenti ausiliari/altro.
- 68 gruppi con più di un riferimento primario; 52 gruppi con più di una superficie primaria.
- I conteggi 44/43 e il precedente 51 non sono riproducibili con questa regola. L'artefatto precedente `CAPABILITY_RECONCILIATION.csv` conta placeholder come `non dedotto` nei campi MCP/REST/SDK: ad esempio CAP-AGENT-WALLET-LIST è 1 REST + 1 SDK + 0 MCP, non 1/1/1. CAP-BACKTEST-REPORT è 0 REST + 59 SDK + 1 MCP + 1 BACKTEST ausiliario, non 4/61/3.
- La matrice 137-righe è stata corretta nel branch audit: `CAPABILITY_RECONCILIATION.csv` blob `617c9cad609e2eda68f3501afe2f01b8ecc1078e`, commit `4eaaf675154aa3b4cf459952baae5d7aa0aa3f6c`; ogni riga registra il blob del recount e il metodo `EXACT_INVENTORY_ID_PREFIX`. La versione precedente resta nella storia Git.
- Il denominatore 137 resta provvisorio: il recount dei riferimenti non certifica l'equivalenza semantica. Il report precedente continua a registrare 33 revisioni selettive e 104 gruppi senza revisione puntuale; i sette indicatori globali e le PR residue restano NON DETERMINABILI.

### PR #96 — fail-closed

- Head esatto: `cdcc4962b01738e3de2cea375b6f0f4ff10e9353`; base main `5dcfd508e595b00db20ba1e5d8a0783732cf2298`.
- `accountPause` ora ha default `previewOnly=true, authorized=false`; il percorso `planAccountPause` resta preview-only e non espone un setter.
- Il test verifica che un chiamante senza consenso non raggiunga il setter; le fixture mutative richiedono entrambi i flag espliciti.
- GitHub Actions run [49120894443](https://github.com/zarbopiero963-droid/SIMMER-MASTER/actions/runs/49120894443), job 151101715568: completed/success, Node 69 test, Python 200 test, 2 skip. Non è un merge; PR #96 resta aperta.
- Il rerun completo FAST/HARD sull'esatto checkout Agent37 non è stato eseguito: nessun checkout locale contiene questo SHA e il disco dell'host ha margine insufficiente per clonare/ricostruire il repository.

### SDK 0.27.3 — prove isolate

Ambiente: Agent37, package già presente in `/home/node/.simmer-sdk-qualification-21039ca/deps`, Python 3, nessuna installazione o rete.

- Versione metadata: 0.27.3.
- `simmer_sdk/client.py` SHA-256: `5afc42ba3976723ce79aaa25a1aa81d53579c3dacc3643f0cabcf1e0f34654c2`.
- `simmer_sdk/paper.py` SHA-256: `0e8ad95e05e0e80b4f1bfe69a01cbc668ac9af0b68cce29b13e8e9e2cf1de73b`.
- Suite `test_sdk_sim_guard`: 7/7 PASS, incluso `test_pinned_sdk_uses_both_exact_post_hooks_with_no_provider`; trasporto sostituito da fixture, socket di rete bloccati, nessuna credenziale provider.
- Fixture di lettura SDK: 4/4 PASS per portfolio GET, trade-history GET, positions GET e ramo PAPER locale senza chiamata provider.
- `SimmerClient.trade` non espone un parametro `idempotency_key`; la firma lo dimostra. `get_trades` accetta venue, limit, offset, market_id, since, until e include_failed, ma non un agent_id: il wrapper deve aggiungere l'identità già verificata. `get_positions` può restituire posizioni PAPER locali quando il client non è live e ha un paper portfolio; non equivale a una lettura provider.
- Il test repository `test_pinned_sdk_reads_use_same_scoped_rest_routes_in_fixtures` resta SKIP: richiede l'sdist con SHA pin `28890f...`, non presente nella cache. I 4 test fixture sopra sono distinti e non sostituiscono quel test esatto.
- Nessuna chiamata SDK mutativa è stata inviata al provider.

### Contabilità SIM autentica — letture successive, non certificazione

Letture solo GET tramite il bridge read-only Agent37, con identità Piero verificata e venue SIM. Evidenze Composio: history `log_uoV4hB1Ja_5i`, snapshot `log_eTe3XLHc-rmd`, pagina successiva `log_CoXHUsDEYBsz`.

- BUY e SELL esatti sono entrambi `OBSERVED_IN_HISTORY`; la pagina iniziale ha restituito 2 righe e la pagina offset 2 ha restituito 0.
- Il provider non ha restituito `total_reported`, `price`, `fee`, `proceeds` o `fill_status` per queste righe; `execution_certified=false`.
- Le quantità osservate sono 2.926165620680303 BUY e 2.9261572093963624 SELL; residuo aritmetico 0.0000084112839406. I campi `cost` differiscono di -0.0000028606733622, ma senza fee/prezzo/proceeds espliciti non è un P&L netto certificabile.
- Snapshot successivo: `atomic=false`, `execution_certified=false`, balance SIM 10000.0, P&L 0.0, position_count 2; la posizione per il mercato esatto è `NOT_OBSERVED`. Il conteggio di portafoglio non dimostra né chiusura né regolamento della posizione target.
- Esito contabile: evidenza autentica di due righe storia, ma riconciliazione integrale BLOCKED/PARTIAL. Non dichiarare chiusura, fee, profitto o saldo esatto.

### HARD REAL e vincoli

Il registro JSON su main (`2266f024b4ee7b5865f472b4f9f90d6643bd84de`) riporta 9/24 PASS, 13 NOT_RUN, 2 BLOCKED. I nove PASS hanno scope limitati e SHA candidati storici; non certificano scritture SIM, LIVE, ChatGPT nativo o il main corrente. Nessun nuovo PASS è attribuito.

Nessuna modifica a main, nessun merge, nessun ordine, cancellazione, registrazione agente, PATCH account, wallet, deposito, upgrade o deploy. #89 commerciale resta separata; LIVE OFF, Free, €0 e FUTODDS intatto.


### Rerun indipendente completo delle regressioni Node

- Sorgenti dei cinque file `*.test.mjs` prelevati dal branch PR #96, head `cdcc4962b01738e3de2cea375b6f0f4ff10e9353`.
- Comando: `node --test *.test.mjs` in directory temporanea, HOME vuota, nessuna credenziale, `fetch` e connessioni TCP/TLS bloccate tramite preload.
- Risultato: **69/69 PASS**, zero skip, zero fail. Log Agent37: `log_b_-WgQLp__9D`.
- Questo riproduce esattamente il totale Node del workflow, ma non sostituisce la CI ufficiale né la suite Python.

### Dettaglio CI Python e static audit

Run 49120894443:
- 200 test Python, 2 skip.
- Regressioni contabili/di lifecycle passate: `test_sim_ledger_reconciliation_oracle`, `test_sim_close_quantity_check`, `test_sim_fixture_lifecycle`, `test_sim_lifecycle`, `test_sim_provider_mcp_gate`, `pr07_portfolio_runtime_test`, `pr09_orders_test`.
- Il test `test_pinned_sdk_reads_use_same_scoped_rest_routes_in_fixtures` resta SKIP per sdist pinned assente. Il test SDK POST hook, anch'esso SKIP nel job, è stato eseguito separatamente con SDK 0.27.3 e ha superato la suite isolata 7/7.
- Static audit ufficiale: `Collegamenti alle schede monetarie: 12/12`; `PASS statico: 367/367 voci baseline, 545 righe totali, 26 PR`. Il suo output dichiara espressamente che non è PASS di implementazione, provider, test HARD o SIM.

### Stato HARD REAL verificato

Il CSV usa il campo `result`, non `status`: 9 PASS, 13 NOT_RUN, 2 BLOCKED (24 totali). Nessun gate è stato promosso da questa tranche.


### Coda dei 104 gruppi senza revisione puntuale

La coda [SEMANTIC_REVIEW_QUEUE.csv](SEMANTIC_REVIEW_QUEUE.csv) è stata generata dai 104 record con `review_state=NOT_REVIEWED_IN_RE_COMMENT_TRANCHES`; blob SHA `47f9e83436e559c08d64987819530b35a850d12d`. Ogni riga conserva owner card, riferimenti esatti, test richiesti, delivery/evidence refs, SHA codice e blob di origine. Ordinamento di triage meccanico, non priorità di rilascio:

- 30 gruppi multi-superficie REST/SDK/MCP;
- 16 con più riferimenti nella stessa superficie;
- 11 senza riferimenti primari REST/SDK/MCP;
- 47 con un solo riferimento primario.

Stati dei 33 gruppi già esaminati: 14 PARTIAL, 10 MISSING (inclusi i due sottostati specifici), 5 IMPLEMENTED (di cui uno solo locale), 4 NOT_APPLICABLE. Questi sono stati di revisione selettiva, non indicatori globali e non una percentuale di copertura. I sette indicatori definitivi e il numero di PR residue restano NON DETERMINABILI finché i 104 gruppi e tutte le 21 RE non sono chiusi con evidenze.


### Chiarimento: revisione RE vs revisione statica preesistente

`review_state=NOT_REVIEWED_IN_RE_COMMENT_TRANCHES` significa che il gruppo non ha una revisione puntuale nelle tranche di commenti RE; **non** significa che nessuna analisi statica esista. La coda aggiornata [SEMANTIC_REVIEW_QUEUE.csv](SEMANTIC_REVIEW_QUEUE.csv), blob `7c328de68f056fc6d6d5638ba1898a73c5f27d16`, ora conserva `other_static_semantic_review_refs` e il blob corrente della matrice per ogni gruppo.

La baseline `reconciliation-0010` documenta 258/258 metodi di test riesaminati sinteticamente, ma zero prove autentiche; la vista SDK copre 63 metodi SimmerClient e 160 altri simboli con classificazioni statiche e limiti di test. Il crosswalk collega solo 28/367 inventory, 62/137 canonical e 1 supplement a quella tranche: i collegamenti restano parziali, non equivalenza semantica globale.

Per `CAP-BACKTEST-REPORT`, 58/59 SDK symbols sono presenti nelle quattro `SDK_FAMILIES_0*.tsv` (35+8+10+5); il 59° `SimmerClient.get_paper_summary` è in `client-review.txt`. Il tool MCP `backtest_experiment` è un report locale offline, provato da PR14, non un backtest provider. L'analisi [CAP_BACKTEST_SPLIT_ANALYSIS.md](CAP_BACKTEST_SPLIT_ANALYSIS.md), blob `2a7db08c9fa4c00b097799c4e187b4dc00c3f35d`, propone otto figli e un alias escluso; stato SPLIT_CANDIDATE, REVIEW_REQUIRED. Nessuna promozione di PASS.

La matrice corrente è `CAPABILITY_RECONCILIATION.csv`, blob `617c9cad609e2eda68f3501afe2f01b8ecc1078e`; il conteggio meccanico è corretto, ma la revisione semantica dei gruppi e la riconciliazione delle 21 RE restano aperte.


### Limite della vista operativa 0010 e stato dei sette indicatori

La vista master preesistente 0010 (`master_operational_summary.json`, blob `108b9242d0ce525c6ab096c76b4aff9cbce43ac5`; README blob `bf07d37bed45c3e7355f21b8127371469da2fbc1`) è una traccia di evidenze, non una certificazione finale:
- 505 chiavi: 367 inventory, 137 canonical MCP, 1 operational supplement.
- 91 collegamenti con prove software esplicite parziali; 207 con un riferimento candidato da verificare a livello di asserzione; 207 unresolved.
- 0 prove autentiche registrate; `authentic_certification=NOT_RUN`.
- I 207 unresolved non sono automaticamente missing; i 91 collegamenti parziali non sono 91 feature globali; 0 authentic PASS non equivale a zero codice implementato.
- I 137 gruppi di `CAPABILITY_RECONCILIATION.csv` non vanno identificati automaticamente con i 137 canonical MCP keys senza crosswalk puntuale.

Stato onesto dei sette indicatori richiesti:

| Indicatore | Stato attuale |
|---|---|
| Gruppi unici | 137 provvisori; appartenenza ID riconciliata, semantica non chiusa |
| Implementate | NON DETERMINABILE a livello globale; 5 stati IMPLEMENTED solo nel sottoinsieme dei 33 gruppi RE esaminati, uno locale |
| Parziali | 14 nel sottoinsieme RE esaminato; 91 collegamenti software parziali nella vista 0010 sono un'altra unità di conteggio |
| Mancanti | NON DETERMINABILE; unresolved non equivale a missing |
| Limitate dal provider | NON DETERMINABILE; entitlement wallet/provider `NOT_ATTESTED` |
| Percentuale | NON DETERMINABILE; denominatore semantico e classificazione finale non stabilizzati |
| PR residue | NON DETERMINABILE; il master view e lo SDK test overlay dichiarano `remaining_pr_count=null` |

Non convertire queste unità eterogenee in una percentuale unica. Prima serve il crosswalk 137 gruppi ↔ 137 canonical MCP ↔ 367 inventory ↔ 26 schede ↔ 21 RE, con una sola unità e una sola regola per indicatore.
