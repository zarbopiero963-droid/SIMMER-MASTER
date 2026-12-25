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
  è parziale, 0 se manca o non è stato provato. La percentuale è la media,
  arrotondata all'intero (il mezzo punto va all'intero superiore).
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
| Trailing stop | **assente** | richiesto dalla #101 (RB19) |
| Hedging | **assente** | nessun modulo; il registro #88 lo assegna a `R1`/`T1` e ai gate `Q` |
| Strategie simultanee | su esiti diversi sì; sullo **stesso esito no**, finché la prima ha una posizione | prova C |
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

Lo stesso scollegamento riguarda `sim_reconciliation`, `sx_single_journal`,
`kalshi_ws`, `market_comparison` e `attribution`: hanno test, ma nessun modulo di
`src/` li importa.

## 4. Provider

| Provider | Letture | Ordini | Prove autentiche | Manca |
|---|---|---|---|---|
| SX Bet Toronto | 30 GET su 38 ufficiali come strumenti MCP, più realtime | nessun invio; giornale e riconciliazione su fixture | 12/12 letture pubbliche; letture conto | creazione, annullamento, firma testnet |
| SX Bet Mainnet | 12 strumenti pubblici, 5 sul conto | nessuno | pubbliche sì; conto via REST 8/8, via MCP NOT_RUN | contratto, riconciliazione, collegamento disabilitato |
| Simmer | portafoglio, storico, mercati | percorsi solo SIM, protetti e chiusi senza mandato | letture sì; `SIM_WRITE` NOT_RUN | ciclo 102-C; venue reali |
| Kalshi Demo | 8 GET pubbliche in libreria, nessun programma avviabile | nessuno | una GET pubblica | account Demo, WebSocket, ordini |
| Kalshi Production | 8 GET pubbliche, più saldo | nessuno | pubbliche sì; saldo via REST, via MCP NOT_RUN | contratto, riconciliazione, collegamento disabilitato |
| Polymarket | 6 letture pubbliche, posizioni, WebSocket | solo PAPER locale | pubbliche e feed | strategia sul feed; contratto diretto |

Operazioni nelle specifiche ufficiali: SX Bet 60 (38 GET), Kalshi 149 (96 GET,
versione 3.42.0), Simmer 88. Non tutte rientrano nel perimetro approvato.

### LIVE-GUARD, EX, RC e WIRE

- **Presente:** blocco delle variabili e dei percorsi finanziari, grant locali con
  revoca, kill switch SIM, identità separate per ambiente. La riconciliazione SIM è
  una libreria provata, non ancora richiamata da un programma.
- **Manca:** protezione comune ai quattro provider, contratti d'ordine Production,
  riconciliazione Production, adattatori disabilitati con prova di blocco.
- **Sviluppabile senza chiavi:** contratti, casi noti e dinieghi, tutto offline.
- **Intervento separato:** qualunque firma, credenziale operativa, prova con fondi o
  attivazione. Richiede un progetto e un mandato distinti.

## 5. Unità residue

| Che cosa serve | Unità |
|---|---|
| **Sviluppo offline avviabile ora** | `P1`: tutte le dipendenze sono integrate |
| **Sviluppo offline, dopo le dipendenze** | `LIVE-GUARD` (attende `P2`); poi i rami `EX`, `RC` e `WIRE`: SX attende `L1`, Simmer `102-C`, `FU-98-B1`, `B3` e `B4`, Kalshi `R104-DEMO`, Polymarket `Q4`; `MC88-MANUAL` attende `HARD-FINAL`, sospesa |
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
  `RFQ-SX-R`, `RFQ-KA-R`, `RFQ-PO-R`. `FU-98-B2`, `SIMMER-SETTINGS-WRITE` e
  `SIMMER-IMPORT-WRITE` hanno le dipendenze integrate e attendono una decisione o un
  mandato; le altre attendono i rispettivi prerequisiti.
- **Sospese (8):** `WAL-SX`, `WAL-SM`, `WAL-KA`, `WAL-PO`, `R104-TOKEN-LEGACY`,
  `SX-ACCOUNT-EXTRAS`, `OPT-AUDIT-BRANCH`, `FU-AGENTS-02`.

### Le 11 unità integrate con lacune: dove si chiude ciascuna

Assegnazione chiesta dal proprietario il 25/12/2026. Non cambia il DAG né il
numero delle unità. Una lacuna è chiusa solo con la prova indicata, non con il
solo merge.

| Unità | Lacuna | Unità residua | Quando | Prova di chiusura |
|---|---|---|---|---|
| R101-RUNTIME | condizioni, importo, budget e posizioni non applicati | Q4 | PR 1 | regressioni offline, poi collaudo 24 ore |
| R101-RUNTIME | seconda strategia sullo stesso esito rifiutata | Q4 | PR 1 | due strategie sullo stesso esito con conti separati |
| R101-RUNTIME | nessun programma avviabile | Q4 | PR 2 | avvio e riavvio sulla VPS |
| R101 | quattro campi, senza OR/NOT, linguaggio diverso da R1 | Q4 | PR 1 il motore, PR 3 la gestione | strategia R1 creata, modificata e avviata da MCP |
| R1 | campi limitati a prezzo, quantità e spread | Q4 | PR 2 | campi nuovi solo se presenti in un feed autentico |
| MP-LEDGER-ATTR | attribuzione usata solo a posteriori | Q4 | PR 1 e 2 | conti per strategia riconciliati durante l'esecuzione |
| R103 | adattatori non collegati a un collector comune | Q4 | PR 2 | feed di almeno due provider nello stesso programma |
| R103 | avvisi non recapitati | PRODUCT-OPS | dopo Q4 PR 3 | avviso ricevuto fuori dal programma |
| M1 | avvio e gestione H24 non collegati | Q4 | PR 3 | avvio, sospensione e arresto da MCP |
| M1 | notifiche solo in consultazione | PRODUCT-OPS | dopo Q4 PR 3 | come per R103 |
| R104-WS | connessione reale assente nel modulo | R104-DEMO | claim separato | connessione alla Demo con credenziali Demo |
| MP-LEDGER | PostgreSQL non disponibile per il ledger comune | PRODUCT-OPS | da pianificare | backup, ripristino e migrazione reversibile |
| U-98-INSTALL | servizio systemd solo per replay e gateway | PRODUCT-SETUP | con Q4 PR 2 | installazione del motore da VPS pulita |
| U-98-HOST-RECOVERY | prova da ripetere sul pacchetto attuale | PRODUCT-SETUP | prossimo bundle | installazione, ripristino e singolo writer |
| U-98-ADMIN | pannello locale, dati di salute se collegati | PRODUCT-OPS | con Q4 PR 3 | stato reale del motore nel pannello |

## 6. Ordine approvato

L'ordine già confermato resta valido: `P2`, `PRODUCT-SETUP`, `HRM-05`. Mentre queste
attendono prove sulla VPS o un login, si procede con `Q4` in tre PR, approvate dal
proprietario il 25/12/2026 senza nuove unità:

1. **Motore PAPER corretto:** le regole AND/OR/NOT decidono ingressi e uscite;
   budget e posizioni massime applicati; più strategie sullo stesso esito.
2. **Programma avviabile:** feed pubblici autentici, struttura multiprovider,
   strategie, fill locali, riavvio e arresto; nessuna chiave e nessun ordine esterno.
3. **Gestione via MCP:** avvio, arresto, stato e report con permessi revocabili.

Poi 24 ore sulla VPS a client scollegati, con soglie fissate prima.

## 7. Limiti di questo audit

La differenza fra roadmap e prodotto finale è nel documento separato
[Roadmap e prodotto finale](ROADMAP_VS_PRODUCT_20261225.md).

- Nessuna nuova chiamata autenticata, nessuna prova sulla VPS, Windows non provato.
- La parità campo per campo con le API ufficiali resta NOT_RUN.
- Le PR stimate nella matrice sono una stima grezza, non un impegno. Per le 36
  residue sommano a 34–43, ma solo 8–9 riguardano unità lavorabili ora senza nuovi
  mandati (`P1`, `P2`, `Q4`, `PRODUCT-SETUP`, `PRODUCT-OPS`). Le altre 26–34 attendono
  dipendenze, mandati, login o provider, e alcune potrebbero non essere realizzabili.
