# Portabilità universale · piano aperto oltre R21

Mandato del proprietario, 5 dicembre 2026: [MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7434501709).
Baseline R20, merge sviluppo `46d01ef2939a5833b62c0965190d9325471de623`.
Non si riscrivono i registri storici. Ogni tranche deve aggiornare l'overlay
operativo e collegare fonte, funzione esposta, prova e limitazione alla PR/commit.
R21 prepara i 24 collaudi, resta aperta per la fase autentica e non ferma il
lavoro offline. Questa è la sequenza **iniziale**, non un tetto né un conteggio
di funzioni implementate.

| Lavoro | Perimetro e gate offline |
| --- | --- |
| R22 · Inventario operativo riconciliato | F01/F09 e 505 chiavi: 367 inventario (88 REST, 223 SDK, 56 altre), 137 MCP, un supplemento. Confrontare fonti, piani Free/Pro/Elite, wallet gestito/privato/dedicato, contratti WebSocket ed eventi. Ogni capacità ha un percorso eseguibile o una motivazione tracciabile; nessun PASS da schema/mock. |
| R23 · Ledger e portabilità dati | F02/F03: contratto di persistenza, SQLite e PostgreSQL, idempotenza e scrittore esclusivo per ledger. Migrazione e backup/restore lossless con invarianti per agente/strategia, ricevute, storico, saldo e riservato. Ripartenza in pausa finché gli esiti ambigui non sono riconciliati. |
| R24 · Gateway e confini di accesso | F09: STDIO e Streamable HTTP, profilo privato HTTPS/TLS, OAuth, discovery e schemi I/O, READ/SIM/LIVE distinti, rate limit, revoca e correlazione end-to-end fra client. Nessun bypass, default negato per SIM/LIVE. |
| R25 · Adattatore Sites e profili client | F09: Worker JS e pacchetto installabile privato offline secondo specifiche, nessuna risposta fittizia o contabilità duplicata. ChatGPT (Plus/Pro/Business/Enterprise-Edu, Sites/connettore/tunnel distinguibili), OpenClaw, Claude, Codex, Hermes e client standard. I limiti dei client si registrano per versione; nessuna installazione. |
| R26 · Installazione riproducibile | Linux/Ubuntu, Windows e Docker/Compose: installatori, backup, migrazioni, health/readiness, monitoraggio, start/stop, percorsi configurabili e rollback. Variabili e mount di esempio senza segreti. |
| R27 · Profili hosting intercambiabili | Configurazioni e guide offline Render, Railway, Fly.io, Koyeb, DigitalOcean, PrimeClaws e altri host compatibili. Matrice datata dai documenti ufficiali: storage, processi/H24, risorse, regioni, ingress privato, TLS, limiti e costi effettivi. Preparazione non equivale a piano acquistato, deploy o SLA. |
| R28 · Operazioni SIM e piani | F01/F04/F05/F06: BUY/SELL YES/NO, stake, ordini singoli e batch, parziali, cashout totale/parziale, riconciliazione e scope; collegamento reale solo dove supportato, test autentico solo con consenso specifico. Fee/slippage espliciti, nessuna promessa di atomicità o reinvio. |
| R29 · Strategia e segnali H24 | F03/F07/F08: Correct Score, Dutching maximin/dinamico, fee/slippage, stop/take-profit, uscite temporali PRE-MATCH/LIVE, movimenti rapidi, coperture, capitale condiviso, riciclo e wallet. Posizioni/venue/account non autorizzati rimangono senza dispatch. Nessun motore o ledger distinto per client. |
| R30+ · Convergenza e certificazione | Eventi, webhook e WebSocket supportati; portabilità, crash, timeout, restore, concorrenza, revoca, esecuzione H24 e parità provider. Conservare FAST, HARD, REGRESSION, le dieci HARD, corpora e 24 HARD_REAL_MCP. Estendere finché restano lacune risolvibili; riprendere R21 autentica sul candidato finale con permessi verificati. |

La partizione può cambiare per dipendenze o difetti, senza riduzione del
perimetro. La base operativa è il [registro F01–F09](../MASTER_GAP_REGISTER_FOLLOWUP.md),
tutte aperte alla preparazione R21. I documenti di chiusura includono manuale
universale, Sites, Render, Railway, VPS Linux/Windows, Docker e migrazione/recovery,
matrici capacità/piani/client/hosting, comparazione costi/limiti, collaudi
e dossier per SHA. Per ogni integrazione, distinguere IMPLEMENTED_LOCAL,
FIXTURE_ONLY, PARTIAL, BLOCKED e prova autentica con fonte/riscontro.

**Limiti:** preparazione offline, niente spese, esposizione, installazioni
esterne, modifica dei permessi o mutazioni finanziarie senza approvazione
specifica. LIVE OFF.
