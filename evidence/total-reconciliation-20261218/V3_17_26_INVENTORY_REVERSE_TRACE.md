# CW-INV3 — controllo inverso V3-17–26

Base main 8e0814ad2b0eba6c7163de25e9c28dea3fe97648. [120 righe fonte](V3_17_26_INVENTORY_REVERSE_TRACE.csv), 16 join REST esatti e 96 simboli nel pin SDK. Con le due tranche precedenti risultano 367 righe delle 26 schede V3 (58 + 189 + 120), non 367 funzioni uniche e non 137 gruppi di governo #88. I nomi in C sono riscontri, non garanzie di disponibilità.

| Scheda | Requisito da non perdere e destinazione candidata |
|---|---|
| V3-17 | Linux/Windows/Docker come profili distinti, riavvio nativo per ciascun profilo dichiarato, zero duplicati, restore locale ≤60s. U-98-INSTALL/U-98-HOST-RECOVERY; un host Linux non prova Windows/Docker, benchmark locale non prova H24. |
| V3-18 | 3 × 1000 osservazioni locali ammissibili per caso, warm-up e diff upstream, zero falsi PASS. HARD-FINAL per audit e rollback allo SHA preciso; ripetere una prova autentica non autorizza una prima esecuzione. |
| V3-19 | Identità e registro wallet multi-agent con zero transiti tenant/doppie registrazioni al replay; profili legati a soggetti autorizzati. U-98-ADMIN/MP-LEDGER-ATTR; fixture non autorizzano creare agenti o wallet. |
| V3-20 | Link, import wallet, rotazione e deposito distinti; annullo/scadenza in fixture e nessun segreto nei log. U-98-ADMIN/MP-SIMMER-OPTIONAL per confini; mutazioni provider riservate, non una declinazione dell’import mercati. |
| V3-21 | Review intenti/approvazioni separata dalla firma; verifiche negative su rete/dominio errati, zero firme o invii reali. U-98-ADMIN/HARD-FINAL senza ampliare scope; non sono tool di firma generica. |
| V3-22 | Letture di wallet, P&L e reward con unità e provenienza per vista; lo stato reward non è claim/payout. FU-98-B7-PROJECTION/MP-LEDGER; account e scope da provare separatamente. |
| V3-23 | RISOLTO/VOID/AMBIGUO distinti, zero duplicati e rollback senza reinvio; payout virtuale, redemption e auto-redemption restano distinti. C111-RESTORE per osservazione/continuità; nessun riscatto reale o autorizzazione da fixture. |
| V3-24 | Combo: attribuzione di ciascuna gamba, preview senza delta, zero atomicità dedotta. FU-98-B7-PROJECTION per sole letture ammissibili, eventuale esecuzione da qualificare con contratto separato. Non è RFQ SX o dutching. |
| V3-25 | Modalità per venue senza conversioni LIVE o fallback; Kalshi diretto, Demo, via Simmer e tokenizzato distinti; SDK Hyperliquid e catalogo HIP-4 via Simmer non equivalenti. C111-AVAIL, R104/R104-WS/R104-DEMO dove applicabili. |
| V3-26 | Gateway vincolato, rifiuto scaduto/replay e una ricevuta per intento in sandbox autorizzata. FU-98-B7, U-98-ADMIN e HARD-FINAL; non è il manuale della scheda omonima #88. |

Completato il passaggio inverso sulle fonti V3, non la verifica bidirezionale complessiva: rimangono il lato canonico #88, controllo delle decisioni successive e revisione indipendente. Nessun test nuovo, nessuna promozione operativa.
