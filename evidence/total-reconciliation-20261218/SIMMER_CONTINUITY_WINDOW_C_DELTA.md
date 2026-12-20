# Finestra C #111 – confronto documentale

Fonte: [rapporto della finestra C](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/111#issuecomment-7885071584), 20 dicembre 10:30–10:33Z, main `8e0814a`. Report acquisito, non rieseguito.

- Avviso riportato HTTP 200 alle 10:31:00Z; 992 byte, digest pubblicato `05bc2e32…518b`, identico byte per byte a B. Nessuna fine della sospensione attestata.
- Suite riferita: 13 PASS, 0 FAIL, 0 BLOCKED, 1 NOT_VERIFIABLE (RO-HIST-03), 0 NOT_RUN; parità REST/SDK/MCP riferita per RO-PAR-01…04. Non equivale a gate HARD REAL corrente (0/24 rieseguiti).
- Sonda riportata `continuity-C-20261220T103031Z.json` e suite `ro-C-20261220T1032Z`; health HTTP 200. Impostazioni account riportate invariate `sdk_real_trading_enabled=false`, `trading_paused=true`. Campione aggregato SIM 90/100 tradeable, 67/100 fresh; Polymarket via Simmer 57/100 e 57/100 (97/100 e 97/100 in B); Kalshi via Simmer 700 record dichiarati, 100/100 e 74/100. Campioni dinamici, non prova del trattamento di un ordine né disponibilità di provider diretti.
- Portafoglio SIM riportato saldo 10.000, P&L SIM 0, exposure 0, conteggio 2 a fronte di 0 posizioni attive; il rapporto attribuisce lo scarto a residui dust, non è un nuovo collaudo di chiusura. RO-RECON-01 riferito PASS (0 posizioni attive, 0 mercati senza trade). P&L esteso e timestamp risultano null, stato per fonte stale; A/B non rilevarono questi campi.
- Quattro righe storiche, ultimo timestamp invariato `2026-12-13T10:12:48Z`; A/B non conservarono gli ID. Il digest ridotto riportato in C (`0425f150…a824`) è una base da C, non dimostra continuità A→B→C per singola operazione.
- Nessuna scrittura SIM o LIVE e nessuna attestazione di accettazione ordini SIM post-pausa, cashout o recupero fondi. E non schedulata nel rapporto; il 15 gennaio è un aggiornamento atteso, non un riavvio.
