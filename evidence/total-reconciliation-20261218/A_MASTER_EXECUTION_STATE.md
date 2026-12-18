# A · MASTER EXECUTION STATE

Punto unico di ripartenza richiesto in [#97](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/97). Data: 2026-12-18. Base: `main` @ `16da2ce`.
I fatti sono marcati VERIFIED (osservati, con fonte), DERIVED (calcolati dai registri) o PENDING.

## 1. Vincoli in vigore (owner)

- LIVE OFF, piano Free, budget reale 0 €.
- Nessuna scrittura SIM senza una **nuova** autorizzazione SIM_WRITE firmata dall'owner: `sw-20261217-01` non è riutilizzabile.
- Nessuna modifica ad AGENTS.md, ai contratti API, alle impostazioni dell'account o alle posizioni preesistenti (inclusi i 2 residui dust).
- La 102-C non è iniziata e richiede l'autorizzazione dell'owner.

## 2. Stato per area

| Area | Stato | Evidenza | Prossima azione |
|---|---|---|---|
| Ciclo ordini SIM (#102) | 102-A, 102-B (#109) e 102-B-FU (#110, merge `16da2ce`) integrate. Follow-up FU-102-JD aperto: difetto pre-esistente in cui un tentativo AMBIGUOUS viene riportato come RIFIUTATO quando il journal è in sola ispezione. | VERIFIED: revisione indipendente su #110 | FU-102-JD (lavoro offline, con autorizzazione dell'owner); poi 102-C solo con una nuova autorizzazione SIM_WRITE |
| Continuità del provider (#111) | Avviso del 18/12 registrato. Finestra A eseguita: READ_ONLY 13 PASS / 1 NOT_VERIFIABLE; sonda GET. | VERIFIED: #111 | Finestra B dopo il 19/12 12:00 UTC; finestra C dal 20/12 |
| Documentazione ufficiale | 92/92 fonti invariate; OpenAPI identico | VERIFIED: README §23 | Revisione sezione per sezione (0/92) |
| MCP universale (#98) | 98 strumenti Python, 27 handler Node. Nessun registry canonico unico REST/SDK/MCP. | VERIFIED: registro C | FU-98-B7, poi FU-98-A |
| Parità REST/SDK/MCP | 52/88 operazioni con strumento omonimo, 17 invocabili | DERIVED: registro B | Verifica di parametri e campi per operazione |
| HARD REAL | 9/24 storici, 0/24 sullo SHA corrente | VERIFIED | HARD-FINAL sul candidato finale |
| Client ChatGPT / Claude (#77) | HRM-05 NOT_RUN | VERIFIED: HARD_REAL_24_QUALIFICATION | U-98-INSTALL, poi collaudo con un client reale |
| Strategie (#101), real-time (#103), Kalshi (#104) | Specifiche aperte, PR non quantificate | VERIFIED: corpo delle issue | Pianificazione a valle di FU-98-B7 |
| Commerciale (#89) | In attesa della risposta di Simmer e della decisione dell'owner | VERIFIED | Nessuna |
| Infrastruttura Agent37 | Checkout `4c476ff`; simmer-sdk 0.27.3; simmer-mcp 3.5.14 (24 tool) | VERIFIED (finestra A) | Nessuna modifica senza autorizzazione |

## 3. Ordine di esecuzione

L'ordine segue il piano E e richiede, per ogni passo, le autorizzazioni indicate:

1. PR-DOC-RECON
2. FU-102-JD
3. FU-98-B7
4. C111-INDEP
5. FU-98-A
6. U-98-INSTALL
7. HRM-05
8. 102-C
9. FU-98-B1…B6
10. R103 / R104 / R101
11. C111-OWNSIM
12. HARD-FINAL
13. DEMO-SIM-RELEASE

## 4. Decisioni riservate all'owner

- Nuova autorizzazione SIM_WRITE per 102-C e per le FU-98-B. Va valutata dopo la finestra B: lo stato della venue `sim` dopo la sospensione non è ancora verificato.
- Destinazione dei rami non integrati (`audit/independent-reconciliation-2026-12-13`, `audit/sim-reconciliation-candidate`).
- Attivazione LIVE: nessuna ambiguità residua. AGENTS.md §10 e §13 ammettono la progettazione del flusso di attivazione richiesto dalla #98, con LIVE OFF per default e abilitazione solo con un consenso separato ed esplicito dell'amministratore. Il vincolo corrente è LIVE OFF.
- Autorizzazione operativa VPS (porte, TLS, deploy) per U-98-INSTALL.
