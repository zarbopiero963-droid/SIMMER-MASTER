# E-ASSIGN1 — variazioni del candidato 39 + 5

| Unità | Motivo della variazione | Accettazione futura |
|---|---|---|
| U-98-ADMIN, +1 base MCP | #98 richiede controllo operativo locale via pannello/MCP, distinto da login, catalogo e verifica MCP | Grant per ruolo, identità del client, account, agente, strategia, venue e strumento; diniego scope; conferma, audit e revoca immediata; LIVE OFF |
| MC88-MANUAL, +1 base documentale | #88 PR-26 richiede manuale di rilascio, distinto dalla scheda V3-26 di verifica e da installazione/backup | Utente indipendente riproduce installazione e recovery, verifica profili, limiti e funzionamento H24; riferimenti esatti a main senza promozione dei percorsi bloccati |
| SIMMER-SETTINGS-WRITE, +1 condizionale | POST/PATCH sono mutazioni, non proiezioni GET; distinti dai grant locali | Verifica ufficiale di supporto, titolo a eseguire, ambiente, impatto e possibilità di verifica/rollback; prove non mutative sinché non autorizzato; nessun LIVE o bypass |
| SIMMER-IMPORT-WRITE, +1 condizionale | Gli import ufficiali Simmer (incluso Kalshi) non sono discovery, registry o preview | Market/venue e limiti espliciti, distinguere preview da import, verifica esito e riconciliazione; nessun reinvio cieco |

Nessuna eliminazione. Tutte le unità richiedono approvazione roadmap; le due condizionali richiedono anche autorizzazione specifica e conferma provider. Nessuna autorizza LIVE. Il manuale è un deliverable di rilascio, non riconciliazione rinviata dalla #114.

M12 distingue cashout/matching in C111-OWNSIM da batch, dutching e monitor in R101-RUNTIME, senza replicare il motore. SX04: SX-V3-ORDER per il ciclo dell'ordine, SX-V3-READ per fonte tariffaria, MP-LEDGER/R101-BACKTEST per precisione e P&L lordo/netto. SX08: rilevazione di esatti SX a SX-V3-READ, eventuale dutching locale in M12 e non prioritario SX; nessuna disponibilità attestata. R104-EXACT-DUTCH rimane solo Kalshi.

Il candidato è 41 (29 base + 12 esterne), più 7 condizionali e COMM-89 non stimabile. La sequenza e i 13 traguardi sono ricalcolati, ma non definitivi: restano archi RFQ/client e verifica dei requisiti storici. Il n. 24 è la posizione proposta del gate SX-TORONTO-CERT, non un numero GitHub, una data o una promessa di Toronto completo su ChatGPT/Claude.
