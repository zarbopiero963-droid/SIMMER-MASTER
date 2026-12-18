# Registro di avanzamento (§27)

Aggiornato a ogni blocco. Una nuova sessione riparte dall'ultima riga: legge "Prossima attività" e verifica lo SHA di `main`.

| UTC | SHA main | Fase | Completato | Evidenze | Blocker / decisioni | Prossima attività |
|---|---|---|---|---|---|---|
| 2026-12-18 07:48 | 4c476ff | Avviso del provider | Avviso Simmer acquisito (pagina SPA renderizzata) | #111; testo SHA-256 `e67b9124…c1fb06` | — | Finestra A |
| 2026-12-18 07:52 | 4c476ff | Finestra A | Certificazione READ_ONLY e sonda di continuità su Agent37 | #111; `ro-A-20261218T075001Z`; `continuity-A-20261218T075152Z.json` | — | Finestre B (19/12 12:30Z) e C (20/12 10:30Z) programmate |
| 2026-12-18 08:00 | 4c476ff | Documentazione ufficiale | 92/92 fonti live confrontate; OpenAPI identico; SDK 0.27.3 e MCP 3.5.14 sono le versioni più recenti | README §23 | — | Revisione sezione per sezione (0/92) |
| 2026-12-18 08:02 | 4c476ff | PR #110 | F1/F2 corretti in `93a0285`; CI verde; revisione indipendente avviata | #110 | merge solo con revisione APPROVABILE | Esito della revisione |
| 2026-12-18 08:05 | 4c476ff | Censimento GitHub | 111 numeri, 674 commenti, 103 rami, 2 rami non integrati | GITHUB_CENSUS.csv | contenuto dei commenti letto solo in parte | Lettura mirata dei commenti di #88 |
| 2026-12-18 08:10 | 4c476ff | Censimento MCP e API | Registri B e C; riverifica HARD REAL; registri D ed E; stato A | questa cartella | classi del registro B euristiche | Revisioni indipendenti A–E su questa PR |
| 2026-12-18 08:20 | 16da2ce | PR #110 | Revisione APPROVABILE su `93a0285` (commento 7834451796); merge squash `16da2ce` | #110 | Finding 1 (MEDIA, pre-esistente) e 2 (lacuna di test) diventano FU-102-JD; non corretti in #110 per non ampliare il perimetro | CI post-merge; PR documentale; revisioni A–E |
