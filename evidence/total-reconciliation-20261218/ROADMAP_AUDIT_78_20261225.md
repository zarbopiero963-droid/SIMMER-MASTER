# Riconciliazione tecnica delle 78 unità — 25/12/2026

Mandato del proprietario del 25/12/2026. Base: `main`
`c7a0936b1fdf7ab4caed588a8765b3851bb5ad12`. Dettaglio per unità:
[matrice CSV](ROADMAP_AUDIT_78_20261225.csv). Piano di riferimento, non modificato:
[DAG approvato](E_EXECUTION_DAG_APPROVED.csv).

Questo documento **non cambia** unità, conteggi, requisiti o priorità e non
certifica nulla. LIVE OFF, MAINNET WRITE OFF, budget reale €0.

## 1. Esito

- **Il conteggio è confermato dal DAG:** 78 principali, 42 integrate, 36 residue;
  19 condizionali, di cui 11 perseguibili e 8 sospese. `COMM-89` è esclusa.
- **«Integrata» non significa «operativa».** Delle 42 integrate, 31 soddisfano
  tutti i criteri esaminati e 11 hanno almeno una lacuna.
- **Oggi il motore autonomo H24 non esiste come programma avviabile.** Regole,
  scheduler, simulatore, contabilità e feed ci sono e hanno test, ma non sono
  collegati fra loro.
- **Nessuna scommessa parte da sola**, né reale né virtuale. È coerente con i
  vincoli attuali.
- **Il collegamento PAPER con dati pubblici autentici si può sviluppare ora:** non
  servono chiavi, spese o ordini esterni. Rientra in `Q4`, già in roadmap.

## 2. Metodo e limiti

- Lettura del DAG, delle issue #88, #97, #101, #103, #113, #115, #181, del codice
  e dei test; grafo degli import dai programmi avviabili; prove sintetiche.
- Ogni criterio vale 1 se è su `main` con un test o ha una prova autentica, 0,5 se
  è parziale, 0 se manca o non è stato provato. La percentuale è la media.
- **La percentuale misura i criteri elencati, non lavoro, ore o affidabilità.** I
  criteri sono una sintesi dell'autore e non hanno tutti lo stesso peso.
- Le prove autentiche sono riportate dalle issue, non ripetute in questo audit.
- La copertura delle API è un conteggio di operazioni, non una parità di campi.

## 3. Motore autonomo

| Funzione | Stato | Evidenza |
|---|---|---|
| Condizioni AND/OR/NOT | presenti, non collegate all'esecuzione | `strategy_rules.py`; campi: denaro, lettera, due quantità, spread |
| Configurazione delle strategie | presente, linguaggio separato | `strategy_config.py`: 4 campi, nessun OR/NOT |
| Persistenza e versioni | presente | bozze, revisioni, audit, backup |
| Backtest | presente | dati storici reali da fornire |
| Scheduler | presente, solo dati sintetici | `strategy_cycle.py` accetta soltanto `local/FIXTURE` |
| Esecuzione automatica PAPER con dati autentici | **assente** | nessun programma avviabile raggiunge `strategy_runtime` |
| Ciclo degli ordini simulati | presente | ordini, parziali, annullamenti, regolamento |
| Stop loss, take profit, cashout | presenti in libreria | `risk/paper_exit.py` |
| Hedging | **assente** | nessun modulo; il registro #88 lo assegna a `R1`/`T1` e ai gate `Q` |
| Strategie simultanee | contabilità sì, motore **no** | prova C |
| Budget ed esposizione per strategia | **non applicati dal motore** | prova B |
| Liquidità | profondità del book applicata | nel simulatore |
| Ordini duplicati | protezione presente | stessa richiesta, stessa ricevuta |
| Kill switch | presente per SIM e PAPER, separati | manca un comando unico |
| Crash recovery | presente | riavvio dopo commit interrotto |
| Riconnessione | presente per Polymarket e SX Toronto | Kalshi: solo fixture |
| Indipendenza dai client AI | per costruzione, **mai provata per 24 ore** | nessun servizio permanente |
| Gestione via MCP | bozze, replay e report | mancano avvio e arresto operativi |
| Notifiche | solo consultazione | nessun recapito |

### Prove sintetiche su `PaperRuntime`

| | Prova | Esito |
|---|---|---|
| A | ingresso solo con prezzo 1,00 o più, offerta a 0,50 | acquisto **eseguito**: la condizione non viene valutata |
| B | budget 1 e massimo 1 posizione, due acquisti da 3 | **eseguiti entrambi** |
| C | seconda strategia sullo stesso esito | **rifiutata**, mentre #101 e #113 la richiedono |

Il modulo dichiara di essere «fixture-only»: la decisione spetta a chi lo chiama. Le
prove mostrano che quel chiamante non è ancora stato scritto. Non c'è rischio
finanziario, perché il modulo non ha accesso alla rete.

## 4. Provider

| Provider | Letture | Ordini | Prove autentiche | Manca |
|---|---|---|---|---|
| SX Bet Toronto | 28 GET su 38 ufficiali, più realtime | nessun invio; giornale e riconciliazione su fixture | 12/12 letture pubbliche; letture conto | creazione, annullamento, firma testnet |
| SX Bet Mainnet | 12 strumenti pubblici, 5 sul conto | nessuno | pubbliche sì; conto via REST 8/8, via MCP NOT_RUN | contratto, riconciliazione, collegamento disabilitato |
| Simmer | portafoglio, storico, mercati | percorsi solo SIM, protetti e chiusi senza mandato | letture sì; `SIM_WRITE` NOT_RUN | ciclo 102-C; venue reali |
| Kalshi Demo | 8 GET pubbliche | nessuno | una GET pubblica | account Demo, WebSocket, ordini |
| Kalshi Production | 8 GET pubbliche, più saldo | nessuno | pubbliche sì; saldo via REST, via MCP NOT_RUN | contratto, riconciliazione, collegamento disabilitato |
| Polymarket | 6 letture pubbliche, posizioni, WebSocket | solo PAPER locale | pubbliche e feed | strategia sul feed; contratto diretto |

Operazioni nelle specifiche ufficiali: SX Bet 60 (38 GET), Kalshi 149 (96 GET,
versione 3.42.0), Simmer 88. Non tutte rientrano nel perimetro approvato.

### LIVE-GUARD, EX, RC e WIRE

- **Presente:** blocco delle variabili e dei percorsi finanziari, grant locali con
  revoca, kill switch SIM, riconciliazione SIM, identità separate per ambiente.
- **Manca:** protezione comune ai quattro provider, contratti d'ordine Production,
  riconciliazione Production, adattatori disabilitati con prova di blocco.
- **Sviluppabile senza chiavi:** contratti, casi noti e dinieghi, tutto offline.
- **Intervento separato:** qualunque firma, credenziale operativa, prova con fondi o
  attivazione. Richiede un progetto e un mandato distinti.

## 5. Unità residue

| Che cosa serve | Unità |
|---|---|
| **Sviluppo offline possibile** | `P1`, `LIVE-GUARD`, `EX-SX`, `RC-SX`, `EX-KA`, `RC-KA`, `EX-PO`, `RC-PO`, `RC-SM`, `WIRE-*`, `MC88-MANUAL`, nel rispetto delle dipendenze |
| **Sviluppo e collaudo in simulazione** | `Q4`, `PRODUCT-SETUP` |
| **Sviluppo più prova separata** | `P2`, `PRODUCT-OPS`, `R104-DEMO`, `R104-EXACT-DUTCH`, `EX-SM` |
| **Login del proprietario** | `HRM-05`, `Q5`, `SX-TORONTO-CERT` |
| **Mandato per ordini virtuali** | `L1`, `Q1`, `102-C`, `FU-98-B1`, `FU-98-B3`, `FU-98-B4`, `FU-98-B5+B6`, `DEMO-SIM-RELEASE`, `Q2`, `Q3` |
| **Dipende dal provider** | `C111-RESTORE`; supporto LIMIT e annullamento SIM |
| **Sospesa** | `HARD-FINAL` (#152) |

Unità integrate con lacune: `MP-LEDGER`, `MP-LEDGER-ATTR`, `U-98-INSTALL`,
`U-98-HOST-RECOVERY`, `U-98-ADMIN`, `R103`, `R101`, `R101-RUNTIME`, `R104-WS`, `R1`,
`M1`. Le lacune si chiudono nelle unità residue indicate nella matrice: **nessuna
nuova unità e nessuna retrocessione automatica**. L'eventuale correzione dello stato
nel DAG è una decisione distinta.

### Condizionali

- **Perseguibili (11), nessuna iniziata:** `FU-98-B2`, `L2`, `SIMMER-SETTINGS-WRITE`,
  `SIMMER-IMPORT-WRITE`, `QUAL-SX-R`, `QUAL-SM-R`, `QUAL-KA-R`, `QUAL-PO-R`,
  `RFQ-SX-R`, `RFQ-KA-R`, `RFQ-PO-R`. Tutte attendono i rispettivi prerequisiti.
- **Sospese (8):** `WAL-SX`, `WAL-SM`, `WAL-KA`, `WAL-PO`, `R104-TOKEN-LEGACY`,
  `SX-ACCOUNT-EXTRAS`, `OPT-AUDIT-BRANCH`, `FU-AGENTS-02`.

## 6. Ordine proposto

L'ordine già confermato resta valido: `P2`, `PRODUCT-SETUP`, `HRM-05`. Mentre queste
attendono prove sulla VPS o un login, si propone `Q4` in tre PR:

1. **Motore PAPER corretto:** le regole AND/OR/NOT decidono ingressi e uscite;
   budget e posizioni massime applicati; più strategie sullo stesso esito.
2. **Programma avviabile:** feed pubblico Polymarket, strategie, fill locali,
   riavvio e arresto; nessuna chiave e nessun ordine esterno.
3. **Gestione via MCP:** avvio, arresto, stato e report con permessi revocabili.

Poi 24 ore sulla VPS a client scollegati, con soglie fissate prima.

## 7. Limiti di questo audit

- Nessuna nuova chiamata autenticata, nessuna prova sulla VPS, Windows non provato.
- La parità campo per campo con le API ufficiali resta NOT_RUN.
- Le PR stimate nella matrice sono stime, non impegni.
