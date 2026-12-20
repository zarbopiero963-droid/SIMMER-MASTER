# Riconciliazione totale del progetto — 18/12/2026

> Per lo stato candidato di #114 consultare [l’indice di completezza corrente](DOC_FUNCTIONAL_COMPLETENESS_INDEX.md). Numeri e finestre nelle sezioni sottostanti appartengono allo snapshot storico originario; non usarli come quadro corrente.


Mandato: "MANDATO OPERATIVO UNIFICATO — SIMMER-MASTER TOTAL PROJECT RECONCILIATION" (owner, 18/12/2026).
Base: `main` @ `16da2ce` (merge della PR #110, 102-B-FU). L’analisi è stata condotta su `4c476ff`; #110 modifica solo journal, riconciliazione SIM e test, senza cambiare strumenti MCP né contratti.
Natura: **solo documentazione e registri**. Nessuna modifica a codice, contratti API, AGENTS.md, test, snapshot o evidenze storiche. LIVE OFF, piano Free, budget reale 0 €. Nessuna scrittura SIM.

Questa cartella non sostituisce i registri esistenti. Li collega e indica cosa resta da verificare. Prevalgono il [regolamento](../../AGENTS.md) e MASTER CONTROL [#88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88).

## Registri

| ID | Registro | File | Registri esistenti riusati |
|---|---|---|---|
| A | MASTER EXECUTION STATE (#97) | [A_MASTER_EXECUTION_STATE.md](A_MASTER_EXECUTION_STATE.md) | [PROJECT_STATE.md](../../PROJECT_STATE.md), [STATUS_SUMMARY.md](../../STATUS_SUMMARY.md) |
| B | Copertura delle 88 operazioni ufficiali Simmer | [B_PROVIDER_OPERATIONS.csv](B_PROVIDER_OPERATIONS.csv) | [FULL_COVERAGE_MATRIX.csv](../../FULL_COVERAGE_MATRIX.csv), [CANONICAL_CAPABILITIES.csv](../../CANONICAL_CAPABILITIES.csv) |
| C | Copertura del MCP universale | [C_MCP_UNIVERSAL_TOOLS.csv](C_MCP_UNIVERSAL_TOOLS.csv) | [MCP_137_QUALIFICATION.csv](../provider-coverage-20261209/MCP_137_QUALIFICATION.csv) |
| D | Continuità e disponibilità del provider | [D_PROVIDER_CONTINUITY.csv](D_PROVIDER_CONTINUITY.csv) | issue [#111](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/111) |
| E | Piano delle PR residue, con la mappatura F01–F09 e delle schede della roadmap | [E_MASTER_PR_EXECUTION_PLAN.csv](E_MASTER_PR_EXECUTION_PLAN.csv), [E_MAPPING.md](E_MAPPING.md) | [MASTER_REMAINING_PR_ROADMAP.md](../../MASTER_REMAINING_PR_ROADMAP.md), [MASTER_GAP_REGISTER_FOLLOWUP.md](../../MASTER_GAP_REGISTER_FOLLOWUP.md) |
| — | Censimento GitHub | [GITHUB_CENSUS.csv](GITHUB_CENSUS.csv) | — |
| — | Riverifica dei 24 gate HARD REAL | [HARD_REAL_24_REVERIFICATION.csv](HARD_REAL_24_REVERIFICATION.csv) | [HARD_REAL_24_QUALIFICATION.csv](../provider-coverage-20261209/HARD_REAL_24_QUALIFICATION.csv) |
| — | Registro di avanzamento | [PROGRESS_REGISTER.md](PROGRESS_REGISTER.md) | — |

Gli ID sono stabili:
- `B-<METODO>-<path>`;
- `C-PY-<tool>` e `C-NODE-<operazione>`;
- `D-*`, `GH-ISSUE-n` / `GH-PR-n`, `HRM-nn`;
- la colonna `id` del piano E.

## Resoconto numerico (§23)

| Area | Valore | Stato |
|---|---|---|
| Documentazione ufficiale Simmer | 92 fonti. 90 sono standalone con hash dell'artefatto uguale all'originale; 2 sono solo nel bundle (al 18/12 rispondono anche come pagine standalone, con contenuto uguale all'hash originale: follow-up di acquisizione). L'indice live coincide con le 92 URL. | VERIFIED, 18/12 ~08:00Z |
| Contenuto dei documenti live rispetto agli acquisiti | 90/90 identici, salvo il frontmatter Mintlify aggiunto. `llms-full.txt` è identico. | VERIFIED |
| OpenAPI | 82 path, 88 operazioni (52 GET, 26 POST, 7 DELETE, 3 PATCH), 82 schemi. Il documento live `https://docs.simmer.markets/openapi.json` è identico byte per byte a `docs_acquired/openapi.md` (sha256 `ae38aeda…`). La spec del server `https://api.simmer.markets/openapi.json` è un'altra (v0.1.0, 344 operazioni, superinsieme non documentato) e non si usa come contratto. | VERIFIED |
| Revisione sezione per sezione delle 92 fonti | 0/92 completate in questa riconciliazione: è stato verificato che i contenuti sono identici, non la semantica | NOT_RUN |
| GitHub (istantanea del 18/12 tra le 07:47Z e le 07:54Z, ricostruita dai commenti di #110; riga #110 aggiornata dopo il merge, ma con il conteggio commenti dello snapshot; #112 è questa PR, esclusa; oggi i rami sono 104) | 111 numeri: 11 issue aperte; 100 PR (98 integrate compresa #110, 2 chiuse senza merge); 674 commenti; 5 commenti inline; 2 review; 77 workflow; 103 rami; 0 milestone; 0 release; wiki disabilitata | VERIFIED (enumerazione) |
| Lettura del contenuto dei commenti | Lette in modo strutturato le issue #2, #77, #97, #98 e #101–#104 e le sezioni FU-98. I 674 commenti non sono stati letti integralmente uno per uno. | PARTIAL |
| Rami con lavoro non integrato (criterio: ramo senza PR integrata il cui contenuto non è su `main`. Esclusi gli 11 rami squash-merge con head uguale a quella della PR integrata, il ramo di #112 e i rami di #1 e #10, chiusi senza merge e superati; copia storica di #10 in `audit/ATLAS_RETTIFICA_PR02_PR08_STORICO.md`) | 2 (`audit/independent-reconciliation-2026-12-13`, 41 commit; `audit/sim-reconciliation-candidate`, 5 commit) | VERIFIED |
| Strumenti MCP Python | 98 unici: 86 da 12 pack, 11 inline in `mcp_stdio`, 1 (`sm_local_fixture_strategy_report`) nel server HTTP privato di fixture. Classi: 31 CALLABLE (30 letture provider, 1 scrittura SIM con gate) + 1 CALLABLE_CONDITIONAL (cashout registrato con il portfolio, ma negato senza adattatore SELL), 47 CONTRACT_ONLY (review o diniego senza chiamata, compreso `sm_briefing` per il recinto degli effetti), 14 OFFLINE_ONLY, 3 PREVIEW_ONLY, 2 FIXTURE_ONLY. Server PAPER separato (`simmer-master-paper-mcp`): 3 strumenti OFFLINE_ONLY. | VERIFIED (analisi statica, confermata dalla revisione C) |
| Bridge Node `agent37-sim-chat` | 30 handler invocabili: 13 local, 8 MCP nativi (4 letture autenticate, 2 pubbliche, 2 reference locali), 9 REST GET. Nessun POST invocabile. Profilo SIM esplicito a ogni chiamata; LIVE restituisce `LIVE_DISABLED`. | VERIFIED (analisi statica ed esecuzione offline, revisione C) |
| Copertura delle 88 operazioni OpenAPI | 52 hanno uno strumento omonimo (12 CALLABLE, 37 CONTRACT_ONLY, 1 FIXTURE_ONLY, 1 PREVIEW_ONLY, 1 OFFLINE_ONLY). Altre 15 sono coperte da strumenti non omonimi (colonna `strumento_non_omonimo`). Totale 67/88 con uno strumento. Stati finali: 24 CALLABLE, 40 CONTRACT_ONLY, 9 PARTIAL (solo riferimenti nel codice), 12 NOT_IMPLEMENTED, 1 FIXTURE_ONLY, 1 PREVIEW_ONLY, 1 OFFLINE_ONLY. | DERIVED (euristica rivista dalla revisione C) |
| HARD REAL (24 gate) | Storico: 9 PASS, 2 BLOCKED, 13 NOT_RUN, su SHA candidati del 9/12. Su `main` 4c476ff: 0/24 rieseguiti. | VERIFIED |
| Certificazione del provider (finestra A, 18/12) | READ_ONLY: PASS 13, FAIL 0, NOT_VERIFIABLE 1 (RO-HIST-03). SIM_WRITE: non eseguita. | VERIFIED |
| PR residue nello snapshot precedente a #113 | 24 righe nel piano E: 10 tecniche obbligatorie (A), 5 di certificazione (B), 6 dipendenti da fattori esterni (E), 2 opzionali o condizionali (C, fuori dal minimo), 1 commerciale sospesa (D, conta 0). Minimo obbligatorio: righe A+B+E = 21, di cui FU-98-B2 condizionale. Quindi **≥20** con certezza, compresa questa PR: **≥19 dopo il merge di #112**. Il valore è un minimo e non un totale: 8 righe sono "≥1" (7 PARZIALE più HARD-FINAL). | DERIVED |

## Percentuali (§24)

Ogni percentuale riporta numeratore, denominatore e fonte. Se il denominatore non è completo, la percentuale è dichiarata non determinabile (ND).

| # | Indicatore | Num./Den. | Valore | Fonte e note |
|---|---|---|---|---|
| 1 | Fonti ufficiali acquisite rispetto all'indice live | 92/92 | 100% | `docs_live/compare` del 18/12. Riguarda l'acquisizione, non la revisione. |
| 2 | Fonti revisionate sezione per sezione | 0/92 | 0% | `MASTER_DOCUMENT_SOURCES.csv`: tutte `SECTION_BY_SECTION_REVIEW_REQUIRED` |
| 3 | Operazioni OpenAPI coperte da uno strumento MCP (omonimo o non omonimo) | 67/88 | 76,1% | Registro B |
| 4 | Operazioni OpenAPI invocabili verso il provider tramite MCP | 24/88 | 27,3% | Registro B (12 omonime + 12 non omonime; comprende 3 strumenti solo HTTP con scope, di cui una sola osservazione weather, e 1 scrittura SIM con gate). Non è certificazione. |
| 5 | Strumenti MCP Python classificati verso provider (31 + 1 condizionale) | 32/98 | 32,7% | Registro C |
| 6 | Gateway Python con `tools/call` osservato in questa riconciliazione | 0/97 | 0% | Distinto da 0/32 strumenti Python classificati verso provider (statico, non autorizzazione); HTTP fixture 0/1 prove del profilo fixture; PAPER 0/3 prove MCP locali; CLI Node 0/30 invocazioni in questa tornata, `tools/call` N/A. Nessuna di queste frazioni annulla evidenze storiche. |
| 7 | Gate HARD REAL rieseguiti su `main` 4c476ff (prima di #110) o successivo | 0/24 | 0% | HARD_REAL_24_REVERIFICATION.csv |
| 8 | Gate HARD REAL storici PASS | 9/24 | 37,5% | Su SHA storici. Non è lo stato attuale. |
| 9 | Casi READ_ONLY autentici PASS su `main` 4c476ff (prima di #110) | 13/14 | 92,9% | Finestra A, `ro-A-20261218T075001Z`. Non rieseguita su 16da2ce. |
| 10 | Casi SIM_WRITE autentici sullo SHA corrente | 0/10 | 0% | Nessuna autorizzazione nuova |
| 11 | Criteri #102 soddisfatti | ND | ND | Manca la verifica criterio per criterio sullo SHA finale. I criteri 13 e 15 richiedono la 102-C. |
| 12 | Compatibilità ChatGPT / Claude certificata | 0/2 | 0% | HRM-05 NOT_RUN; nessun test di un client reale |
| 13 | Finestre di continuità osservate | 1/5 | 20% | Solo la A; B–E PENDING. Denominatore convenzionale: D è ricorrente, E condizionata. |
| 14 | Completamento del piano PR residuo | ND | ND | Proposta #113: minimo 24 inclusa questa PR (23 dopo); non è un totale definitivo |
| 15 | Avanzamento complessivo del progetto | ND | ND | Mancano denominatori completi (registry #98, schede B7) |
| 16 | Aree di revisione indipendente approvate sul commit finale | ND | ND | Su `f522fde`: 1/5. Su `a92173b`: 3/5 (A, D, E). Nessun verdetto finale esplicito osservato su 8ce6b00; occorre una nuova revisione sul candidato aggiornato. |

## Limiti noti di questa riconciliazione

1. Le classi del registro B derivano dal nome dello strumento, dalla citazione del path nel codice e dalla mappatura degli strumenti non omonimi, verificata dalla revisione C con lettura dei metodi di dispatch. La parità di parametri e campi, operazione per operazione, resta da verificare (revisione C, FU-98-B7).
2. Le annotazioni MCP (`readOnlyHint` ecc.) non stanno nei pack: vengono dal registry a runtime. Non sono state lette da `tools/list` reale.
3. Polymarket, Kalshi e la specifica MCP live non sono stati confrontati in questa tornata: §8 è PARTIAL.
4. Classificazione della documentazione interna (§9): non eseguita, NOT_RUN.
5. La colonna `parametri_doc` del registro B elenca solo i parametri path e query. La colonna `request_body` riporta lo schema del corpo (25 operazioni), ma il confronto campo per campo resta da fare (FU-98-B7).

## Subentro documentale: F1–F7

| Finding | Verdetto / gravità | Evidenza e correzione | Stato residuo |
|---|---|---|---|
| F1 | Confermato / alta | #113 assente su 8ce6b00; M01–M18 ora tracciate in E_MAPPING, con B/C/D mantenuti separati per contratto, superfici e continuità. | Migrazione non eseguita; piano da approvare. |
| F2 | Confermato / alta | 92 blocchi `Source:` nel bundle; tutti presenti nelle 99 URL del manifest (7 artefatti extra: OpenAPI, due indici/bundle, skill.md, un tarball MCP e due artefatti SDK). Le versioni storiche non sono automaticamente quelle installate. Registro B: 88/88 corrispondenze metodo/path/operationId e nomi dei parametri/riferimenti request; schema parametri, media/request e stato/shape di risposta registrati per ogni rotta. | 0/92 revisioni integrali e 0/88 verifiche di parità runtime campo per campo. Audit su sei rotte mirate, non equiparato a completezza. DOC-FUNCTIONAL/B7. |
| F3 | Confermato / alta | Snapshot GitHub conservato. Recuperati corpi di 12 issue, 305 commenti dalle issue richieste e timeline preliminare della #112; l'acquisizione non conta come lettura integrale. Confronti esterni mirati sotto. | DOC-FUNCTIONAL: paginazione globale, lettura individuale di commenti e PR, classificazione interna e 26 schede. |
| F4 | Confermato / media | 97 gateway Python + 1 fixture HTTP + 3 PAPER = 101 elementi di superfici MCP disgiunte; 30 operazioni CLI escluse dal denominatore MCP. Questi gruppi non vanno aggregati come capacità omogenee. | Discovery, call e attestazione per profilo, su client effettivo. |
| F5 | Confermato / media | `mcp_stdio.py:578–599`: tre tool condizionati da `streamable-http` e scope; `catalog.py:330+` e `rest_reads.py:87`: featured limitato a `category=weather`, output di osservazione non tipizzato come contratto provider. | 24/88 restano rotte raggiungibili staticamente secondo B, non 24 contratti completi. Nessun PASS autentico. |
| F6 | Confermato / media | Minimo storico 20 incluso #112. Proposta deduplicata #113: +4 unità minime, 24 incluso #112; criteri e dipendenze in E. | Approvazione del proprietario, ulteriori frazionamenti dopo audit. |
| F7 | Confermato / bassa | 10 file effettivi prima del subentro; D-O6 è già pubblicato in [#111](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/111#issuecomment-7835003060). Registro di avanzamento aggiornato senza ripetere l'operazione. | Il nuovo SHA richiede CI e revisione indipendente. |

### Specifica e prove: tenere separate le tre cose

- OpenAPI 3.1 acquisito: 88 operazioni (25 body, 47 con parametri, 87 risposte 200, 1 risposta 201, 70 risposte 422 dichiarate). Mancano `security` e `securitySchemes` strutturati: ciò **non** significa che le rotte siano anonime. Autenticazione, limiti, paginazione e failure mode non esplicitati nello schema richiedono riscontro nella prosa e nell'adapter. Non usare le 344 operazioni dello schema server non documentato come contratto.
- Controlli mirati: `POST /api/sdk/trade` dichiara `idempotency_key`, default venue SIM e `dry_run=false`; non prova idempotenza né autorizzazione. Batch dichiara opzioni `atomic` e `max_slippage`, ma il flusso ordinario è parallelo/non atomico, con entitlement da verificare. Distinguere GET settings, PATCH user settings (chiave o JWT secondo la prosa), POST settings (schema diverso, richiede `user_email`) e PATCH agent settings (JWT secondo la prosa; schema senza setter `real_trading_enabled`).
- [Polymarket dati realtime](https://docs.polymarket.com/market-data/realtime-data): controllare versione e tipo di `assetId`, snapshot/delta e recovery su epoca o gap; non assumere compatibilità con il collector installato. [Kalshi DEMO](https://docs.kalshi.com/getting_started/demo_env): endpoint REST/WS e credenziali separati dalla produzione, prezzi e comportamento non equivalenti. [MCP 2026-07-28](https://modelcontextprotocol.io/docs/2026-07-28/learn/versioning): documentare e verificare versione negoziata, compatibilità, routing e discovery a pagine nei client effettivi. Sono riscontri documentali, non collaudi.
- [#111](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/111) registra l'acquisizione dell'avviso e la finestra A storica. Le finestre B/C sono riportate come programmate dal precedente autore, ma non visibili tra le automazioni accessibili in questa sessione; nessuna duplicazione. Nessuna deduzione su disponibilità attuale di $SIM/Kalshi, nessuna chiamata di scrittura.
