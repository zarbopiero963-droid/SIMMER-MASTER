# A · MASTER EXECUTION STATE

Punto unico di ripartenza richiesto in [#97](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97). Data: 2026-12-18. Base: `main` @ `16da2ce`.
I fatti sono marcati VERIFIED (osservati, con fonte), DERIVED (calcolati dai registri) o PENDING.

## Quadro corrente DOC-FUNCTIONAL (20/12 UTC)

La tabella storica del 18/12 sotto conserva le condizioni di partenza, non descrive lo stato della #114. Base del confronto corrente: `8e0814ad2b0eba6c7163de25e9c28dea3fe97648`.

- **Documentazione e API**: 92 schede fonte con note; 88 disposizioni OpenAPI (OA-4 + OA-5), inclusi i limiti di tipizzazione OA-1. Queste misure non sono attestazioni end-to-end. [E-COV4](E_GUIDE_CAPABILITY_BOUNDARIES.md) esplicita capacità fuori dalle rotte, ritiri e piano; le 87 ancore storiche REVIEW_REQUIRED non sono contate come nuove funzioni.
- **MCP**: 67/88 collegamenti nominali, 24/88 classificazioni CALLABLE statiche; non equivalgono a parità o esecuzione autentica. 30 operazioni CLI Node fuori dal denominatore MCP.
- **Continuità #111**: la [matrice D](EXTERNAL_DEPENDENCIES_PROVIDER_CONTINUITY_MATRIX.md) e CONT-B1 riportano B; [C è documentata a parte](SIMMER_CONTINUITY_WINDOW_C_DELTA.md), solo come lettura riportata non rieseguita. Nessun HARD REAL promosso.
- **Roadmap**: [vista candidata E](E_EXECUTION_DAG_CANDIDATE.md), 41 (29 base, 12 esterne), sette condizionali fuori dal totale e #89 separata. Dopo merge, CI verde su `main` e rapporto con confronto a `0154855`, si procede una PR alla volta solo nel perimetro invariato già approvato. Le variazioni sostanziali richiedono un nuovo assenso. Si applica la [decisione del 20/12](E_OWNER_DECISION_20261220.md).
- **Chiusura**: non ancora candidata al merge. Consolidare la checklist del mandato con riscontri e limiti espliciti, verificare delta GitHub e diff documentale, quindi review A–F e CI sullo SHA finale.

## 1. Vincoli in vigore (owner)

- LIVE OFF, piano Free, budget reale 0 €.
- Nessuna scrittura SIM senza una **nuova** autorizzazione SIM_WRITE firmata dall'owner: `sw-20261217-01` non è riutilizzabile.
- Nessuna modifica ad AGENTS.md, ai contratti API, alle impostazioni dell'account o alle posizioni preesistenti (inclusi i 2 residui dust).
- La 102-C non è iniziata e richiede l'autorizzazione dell'owner.

## 2. Stato storico per area al 18/12 (non operativo)

| Area | Stato | Evidenza | Prossima azione |
|---|---|---|---|
| Ciclo ordini SIM (#102) | 102-A, 102-B (#109) e 102-B-FU (#110, merge `16da2ce`) integrate. Follow-up FU-102-JD aperto: difetto pre-esistente in cui un tentativo AMBIGUOUS viene riportato come RIFIUTATO quando il journal è in sola ispezione. | VERIFIED: revisione indipendente su #110 | FU-102-JD (lavoro offline, con autorizzazione dell'owner); poi 102-C solo con una nuova autorizzazione SIM_WRITE |
| Continuità del provider (#111) | Avviso del 18/12 registrato. Finestra A eseguita: READ_ONLY 13 PASS / 1 NOT_VERIFIABLE; sonda GET. | VERIFIED: #111 | Finestra B dopo il 19/12 12:00 UTC; finestra C dal 20/12 |
| Documentazione ufficiale | 92/92 fonti invariate; OpenAPI identico | VERIFIED: README §23 | Revisione sezione per sezione (0/92) |
| MCP universale (#98) | 98 strumenti Python (più 3 del server PAPER), 30 handler Node. Nessun registry canonico unico REST/SDK/MCP. | VERIFIED: registro C | FU-98-A (sequenza owner), poi FU-98-B7 |
| Parità REST/SDK/MCP | 67/88 operazioni coperte da uno strumento MCP, 24 invocabili verso il provider | DERIVED: registro B | Verifica di parametri e campi per operazione |
| HARD REAL | 9/24 storici, 0/24 sullo SHA corrente | VERIFIED | HARD-FINAL sul candidato finale |
| Client ChatGPT / Claude (#77) | HRM-05 NOT_RUN | VERIFIED: HARD_REAL_24_QUALIFICATION | U-98-INSTALL, poi collaudo con un client reale |
| Strategie (#101), real-time (#103), Kalshi (#104) | Specifiche aperte, PR non quantificate | VERIFIED: corpo delle issue | R103 e R101 secondo §3 (dopo FU-98-B1…B6); R104 dopo FU-98-B7 (proposta) |
| Commerciale (#89) | In attesa della risposta di Simmer e della decisione dell'owner | VERIFIED | Nessuna |
| Infrastruttura Agent37 | Checkout `4c476ff`; simmer-sdk 0.27.3; simmer-mcp 3.5.14 (24 tool). Disco: PENDING (ultimo dato registrato circa 95%, #97). | VERIFIED (finestra A), disco non riletto | Nessuna modifica senza autorizzazione |
| Roadmap #2 e riconciliazione #97 (26 schede, 21 RE, 137 gruppi, 367 elementi) | Non riconciliati in questa tornata; F01–F09 e schede R22–R30+ mappate in [E_MAPPING.md](E_MAPPING.md) | PENDING | Mappatura delle 26 schede e delle 21 RE sul piano E |
| Vincoli dichiarati dal supporto Simmer (15/12) | `trading_paused` non ferma le operazioni SIM (serve un kill switch locale); limiti Free 50 BUY al giorno e cooldown di 120 s; Dutching non nativo | VERIFIED: [#88, commento 7736936697](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7736936697) (dichiarazioni del provider, non test) | Applicarli a 102-C, FU-98-B1/B2 e DEMO-SIM-RELEASE |

## 3. Ordine storico del 17/12 (riferimento, non piano aggiornato)

Questo ordine segue la **sequenza dell'owner del 17/12** ([#88, commento 7812219822](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7812219822)): #102 → FU-98-A → FU-98-B1…B6 → #101. È integrato solo con le dipendenze dichiarate nelle issue e con le voci che quella sequenza non elencava. Resta un riferimento storico e non coincide con la proposta multiprovider del [piano E](E_MASTER_PR_EXECUTION_PLAN.csv).

Rispetto alla sequenza del 17/12 ci sono due scostamenti, entrambi dichiarati:
- FU-102-JD è inserita nel blocco #102, prima della 102-C;
- R103 precede R101, perché #103 si dichiara dipendenza del motore delle strategie #101.

Nella sequenza storica del 17/12 le voci successive a #101 erano una proposta. Per l'ordine corrente vale il DAG e l’[assenso del 20/12](E_OWNER_DECISION_20261220.md).

1. PR-DOC-RECON (questa PR)
2. FU-102-JD
3. 102-C (bloccata finché non arriva una nuova autorizzazione SIM_WRITE e non è verificata la finestra B)
4. FU-98-A
5. FU-98-B1
6. FU-98-B2 (condizionale)
7. FU-98-B3
8. FU-98-B4
9. FU-98-B5+B6
10. R103
11. R101
12. FU-98-B7 (proposta)
13. C111-AVAIL (proposta)
14. C111-INDEP (proposta)
15. U-98-INSTALL (proposta)
16. HRM-05 (proposta)
17. R104 (proposta)
18. C111-OWNSIM (proposta)
19. C111-RESTORE (proposta)
20. HARD-FINAL
21. DEMO-SIM-RELEASE

Fuori dal minimo: OPT-AUDIT-BRANCH e FU-AGENTS-02 (opzionali o condizionali); COMM-89 (sospesa).

## 4. Decisioni riservate al 18/12 (storico; vedere il 20/12 per gli esiti)

- Nuova autorizzazione SIM_WRITE per 102-C e per le FU-98-B. Va valutata dopo la finestra B: lo stato della venue `sim` dopo la sospensione non è ancora verificato.
- Destinazione dei rami non integrati (`audit/independent-reconciliation-2026-12-13`, `audit/sim-reconciliation-candidate`).
- Attivazione LIVE: l'**abilitazione** resta una decisione dell'owner; la **progettazione** è già ammessa. Nessuna ambiguità residua. AGENTS.md §10 e §13 ammettono la progettazione del flusso di attivazione richiesto dalla #98, con LIVE OFF per default e abilitazione solo con un consenso separato ed esplicito dell'amministratore. Il vincolo corrente è LIVE OFF.
- Autorizzazione operativa VPS (porte, TLS, deploy) per U-98-INSTALL.
- Approvazione delle voci 12–19 della sequenza proposta (§3).
- Se la 102-C resta bloccata, decidere se procedere con FU-98-A, che non dipende dalla 102-C, rispettando la regola di una PR alla volta.

## 5. #113 — Sequenza proposta, non approvata

Tutte le 18 attività sono pianificate e tracciate in [E_MAPPING](E_MAPPING.md#migrazione-multiprovider-113-proposta), non implementate da questa PR. Il progetto deve avviarsi senza account, chiavi, servizio o librerie Simmer né OpenClaw. Conserva le integrazioni preesistenti e la provenienza delle evidenze. #111 governa la cronologia della continuità.

1. Audit funzionale documentale, più FU-102-JD in una PR offline separata prima della 102-C (solo pianificata).
2. Confini multiprovider, registry e adattatore Simmer opzionale; adattatori diretti e collector con dati autentici pubblici.
3. Ledger isolato → simulazione proprietaria → replay e strategie locali → installazione autonoma, certificazioni MCP e prove dei client.
4. 102-C e prove Simmer esterne appena ricorrono disponibilità, evidenza e autorizzazioni specifiche; non bloccano i componenti indipendenti. Gate finale e demo del provider conservano perimetri distinti.

Scenario conclusivo #113: VPS pulita, Simmer disattivato (poi indisponibile), mercato e book diretti, due strategie simulate sullo stesso esito, cashout parziale, riavvio e recupero dei saldi/ordini attribuiti. Nessun ordine esterno. Collaudo di 24 ore con soglie dichiarate prima della prova; nessun PASS anticipato.

## DOC-FUNCTIONAL

La PR #114 è autorizzata per i soli documenti. Base 8e0814a; stato e residui nel [dossier DOC-FUNCTIONAL](DOC_FUNCTIONAL.md). M01/M02 statici e verifiche runtime distinte; nessuna promozione di gate autentici.

### Delta supporto 19/12

[SUP-1…6 e criteri](SIMMER_SUPPORT_20261219_DELTA.md): fonte attribuita al provider tramite #88, non prova runtime. Conservare limiti per venue e stati HARD REAL esistenti. Nessuna operazione o nuova autorizzazione.
