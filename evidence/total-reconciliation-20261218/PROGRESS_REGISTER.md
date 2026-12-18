# Registro di avanzamento (§27)
Aggiornato a ogni blocco. Una nuova sessione riparte dall'ultima riga: legge "Prossima attività" e verifica lo SHA di `main`.
| UTC | SHA main | Fase | Completato | Evidenze | Blocker / decisioni | Prossima attività |
|---|---|---|---|---|---|---|
| 2026-12-18 07:48 | 4c476ff | Avviso del provider | Avviso Simmer acquisito (pagina SPA renderizzata) | #111; testo SHA-256 `e67b9124…c1fb06` | — | Finestra A |
| 2026-12-18 07:50 | 4c476ff | Censimento GitHub (snapshot 07:47–07:54Z, registrato alle 08:05) | 111 numeri, 674 commenti, 103 rami, 2 rami non integrati | GITHUB_CENSUS.csv | contenuto dei commenti letto solo in parte | Lettura mirata dei commenti di #88 |
| 2026-12-18 07:52 | 4c476ff | Finestra A | Certificazione READ_ONLY e sonda di continuità su Agent37 | #111; `ro-A-20261218T075001Z`; `continuity-A-20261218T075152Z.json` | — | Finestre B (19/12 12:30Z) e C (20/12 10:30Z) programmate |
| 2026-12-18 08:00 | 4c476ff | Documentazione ufficiale | 92/92 fonti live confrontate; OpenAPI identico; SDK 0.27.3 e MCP 3.5.14 sono le versioni più recenti | README §23 | — | Revisione sezione per sezione (0/92) |
| 2026-12-18 08:02 | 4c476ff | PR #110 | F1/F2 corretti in `93a0285`; CI verde; revisione indipendente avviata | #110 | merge solo con revisione APPROVABILE | Esito della revisione |
| 2026-12-18 08:10 | 4c476ff | Censimento MCP e API | Registri B e C; riverifica HARD REAL; registri D ed E; stato A | questa cartella | classi del registro B euristiche | Revisioni indipendenti A–E su questa PR |
| 2026-12-18 08:20 | 16da2ce | PR #110 | Revisione APPROVABILE su `93a0285` (commento 7834451796); merge squash `16da2ce` | #110 | Finding 1 (MEDIA, pre-esistente) e 2 (lacuna di test) diventano FU-102-JD; non corretti in #110 per non ampliare il perimetro | CI post-merge; PR documentale; revisioni A–E |
| 2026-12-18 08:30 | 16da2ce | Revisioni A–E su `f522fde` | B APPROVABILE; A, C, D, E NON APPROVABILI con blocker documentali in perimetro. Tutti corretti: ordine secondo la sequenza dell'owner del 17/12, classi C e B ricalcolate, bridge Node a 30 handler, server PAPER, HRM-11/13, D-PM-DIRECT, dipendenze e righe del piano E, mappatura F01–F09 | commenti delle revisioni su #112 | nessuno | Nuova revisione indipendente sul commit corretto |
| 2026-12-18 08:35 | 16da2ce | Revisione A–E su `a92173b` | A, D, E APPROVABILI; B e C NON APPROVABILI per N1 (`sm_briefing` bloccato dal recinto degli effetti). Corretti N1 e N2–N7 | commento 7834986434 | D-O6 da registrare in #111 | Nuova revisione sul commit corretto |
