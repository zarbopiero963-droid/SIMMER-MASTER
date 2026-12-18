# Riconciliazione totale del progetto — 18/12/2026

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
| E | Piano delle PR residue | [E_MASTER_PR_EXECUTION_PLAN.csv](E_MASTER_PR_EXECUTION_PLAN.csv) | [MASTER_REMAINING_PR_ROADMAP.md](../../MASTER_REMAINING_PR_ROADMAP.md), [MASTER_GAP_REGISTER_FOLLOWUP.md](../../MASTER_GAP_REGISTER_FOLLOWUP.md) |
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
| Documentazione ufficiale Simmer | 92 fonti. 90 sono standalone con hash dell'artefatto uguale all'originale; 2 sono solo nel bundle. L'indice live coincide con le 92 URL. | VERIFIED, 18/12 ~08:00Z |
| Contenuto dei documenti live rispetto agli acquisiti | 90/90 identici, salvo il frontmatter Mintlify aggiunto. `llms-full.txt` è identico. | VERIFIED |
| OpenAPI | 82 path, 88 operazioni (52 GET, 26 POST, 7 DELETE, 3 PATCH), 82 schemi. Il live è identico byte per byte a `docs_acquired/openapi.md`. | VERIFIED |
| Revisione sezione per sezione delle 92 fonti | 0/92 completate in questa riconciliazione: è stato verificato che i contenuti sono identici, non la semantica | NOT_RUN |
| GitHub | 111 numeri: 11 issue aperte; 100 PR (97 integrate, 2 chiuse senza merge, 1 aperta); 674 commenti; 5 commenti inline; 2 review; 77 workflow; 103 rami; 0 milestone; 0 release; wiki disabilitata | VERIFIED (enumerazione) |
| Lettura del contenuto dei commenti | Lette in modo strutturato le issue #2, #77, #97, #98 e #101–#104 e le sezioni FU-98. I 674 commenti non sono stati letti integralmente uno per uno. | PARTIAL |
| Rami con lavoro non integrato | 2 (`audit/independent-reconciliation-2026-12-13`, 41 commit; `audit/sim-reconciliation-candidate`, 5 commit) | VERIFIED |
| Strumenti MCP del gateway Python | 98 unici (86 da 12 pack, 12 inline): 39 CALLABLE (37 letture provider, 2 scritture SIM con gate), 40 CONTRACT_ONLY (review o diniego senza chiamata), 15 OFFLINE_ONLY, 3 PREVIEW_ONLY, 1 FIXTURE_ONLY | VERIFIED (analisi statica) |
| Bridge Node `agent37-sim-chat` | 27 handler invocabili (12 local, 8 MCP nativi in lettura, 7 REST GET), nessun POST invocabile. Profilo SIM esplicito a ogni chiamata; LIVE restituisce `LIVE_DISABLED`. | VERIFIED (analisi statica) |
| Operazioni OpenAPI con uno strumento MCP omonimo | 52/88. Di queste, 17 CALLABLE, 33 CONTRACT_ONLY, 1 PREVIEW_ONLY, 1 OFFLINE_ONLY. Altre 23 sono citate nel codice senza strumento omonimo; 13 non hanno né codice né strumento. | DERIVED (euristica, da rivedere) |
| HARD REAL (24 gate) | Storico: 9 PASS, 2 BLOCKED, 13 NOT_RUN, su SHA candidati del 9/12. Su `main` 4c476ff: 0/24 rieseguiti. | VERIFIED |
| Certificazione del provider (finestra A, 18/12) | READ_ONLY: PASS 13, FAIL 0, NOT_VERIFIABLE 1 (RO-HIST-03). SIM_WRITE: non eseguita. | VERIFIED |
| PR residue (ricalcolate da zero dopo il merge di #110) | 20 righe nel piano E: 9 tecniche obbligatorie (A), 5 di certificazione (B), 1 opzionale (C), 1 commerciale sospesa (D, conta 0), 4 dipendenti da fattori esterni (E). Totale unico minimo: **≥19**, perché 6 righe sono "≥1" e FU-98-B7 apre una scheda per ogni operazione non ancora quantificata. | DERIVED |

## Percentuali (§24)

Ogni percentuale riporta numeratore, denominatore e fonte. Se il denominatore non è completo, la percentuale è dichiarata non determinabile (ND).

| # | Indicatore | Num./Den. | Valore | Fonte e note |
|---|---|---|---|---|
| 1 | Fonti ufficiali acquisite rispetto all'indice live | 92/92 | 100% | `docs_live/compare` del 18/12. Riguarda l'acquisizione, non la revisione. |
| 2 | Fonti revisionate sezione per sezione | 0/92 | 0% | `MASTER_DOCUMENT_SOURCES.csv`: tutte `SECTION_BY_SECTION_REVIEW_REQUIRED` |
| 3 | Operazioni OpenAPI con strumento MCP omonimo | 52/88 | 59,1% | Registro B, euristica sul nome |
| 4 | Operazioni OpenAPI invocabili verso il provider tramite MCP | 17/88 | 19,3% | Registro B. Non è certificazione. |
| 5 | Strumenti MCP Python che chiamano il provider | 39/98 | 39,8% | Registro C |
| 6 | Strumenti MCP con `tools/call` autentico in questa riconciliazione | 0/125 | 0% | Registro C (98 Python + 27 Node) |
| 7 | Gate HARD REAL sullo SHA corrente | 0/24 | 0% | HARD_REAL_24_REVERIFICATION.csv |
| 8 | Gate HARD REAL storici PASS | 9/24 | 37,5% | Su SHA storici. Non è lo stato attuale. |
| 9 | Casi READ_ONLY autentici PASS sullo SHA corrente | 13/14 | 92,9% | Finestra A, `ro-A-20261218T075001Z` |
| 10 | Casi SIM_WRITE autentici sullo SHA corrente | 0/10 | 0% | Nessuna autorizzazione nuova |
| 11 | Criteri #102 soddisfatti | ND | ND | Manca la verifica criterio per criterio sullo SHA finale. I criteri 13 e 15 richiedono la 102-C. |
| 12 | Compatibilità ChatGPT / Claude certificata | 0/2 | 0% | HRM-05 NOT_RUN; nessun test di un client reale |
| 13 | Finestre di continuità osservate | 1/5 | 20% | Solo la A; B–E PENDING |
| 14 | Completamento del piano PR residuo | ND | ND | Il denominatore è un minimo (≥19), non un totale |
| 15 | Avanzamento complessivo del progetto | ND | ND | Mancano denominatori completi (registry #98, schede B7) |
| 16 | Revisioni indipendenti della riconciliazione approvate | 0/5 | 0% | Revisioni A–E da eseguire su questa PR |

## Limiti noti di questa riconciliazione

1. Le classi del registro B sono derivate per nome dello strumento e per citazione del path nel codice. La parità di parametri e campi, operazione per operazione, resta da verificare (revisione C, FU-98-B7).
2. Le annotazioni MCP (`readOnlyHint` ecc.) non stanno nei pack: vengono dal registry a runtime. Non sono state lette da `tools/list` reale.
3. Polymarket, Kalshi e la specifica MCP live non sono stati confrontati in questa tornata: §8 è PARTIAL.
4. Classificazione della documentazione interna (§9): non eseguita, NOT_RUN.
