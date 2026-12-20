# CLOSURE-2 · Lettura mirata dei 31 documenti precedentemente raggruppati

Fonte: main `8e0814ad2b0eba6c7163de25e9c28dea3fe97648`. Le 26 schede previsionali **V3** qui linkate non sono numeri di PR GitHub né le schede omonime del registro proprietari successivo. Si conservano requisiti e gate, non le dipendenze storiche quando il nuovo mandato li ha sostituiti. Questa tabella riconcilia la specifica, non promuove implementazioni né attesta che ogni scenario sia eseguibile.

| Scheda V3 | Unità candidate E coinvolte | Condizione da conservare |
|---|---|---|
| [PR01 · Policy/contratti](../../roadmap/pr_specs/PR01.md#L1-L43) | MP-CORE;FU-98-B7 | L39: Registry, valuta e scope; nessuna fixture abilita LIVE |
| [PR02 · REST + gateway MCP minimale STDIO e servizio Atlas H24 via GitHub](../../roadmap/pr_specs/PR02.md#L1-L64) | FU-98-A;R103;U-98-INSTALL | L60: Pipeline QA opzionale: Atlas/OpenClaw non dipendenze del motore; health/smoke non garantiscono H24 |
| [PR03 · SDK parity](../../roadmap/pr_specs/PR03.md#L1-L41) | FU-98-B7-PROJECTION;102-C | L37: SDK protetto distinto da stock; inizializzazione senza mutazioni e senza fallback |
| [PR04 · Catalogo mercati/sport/prezzi/storico/import](../../roadmap/pr_specs/PR04.md#L1-L79) | FU-98-B7-PROJECTION;C111-INDEP;R104 | L75: Identità, paginazione e disponibilità; anteprima import non equivale a import effettuato |
| [PR05 · Storage durabile/idempotenza/recovery](../../roadmap/pr_specs/PR05.md#L1-L46) | FU-102-JD;MP-LEDGER;R103-RECOVERY | L42: Esito indeterminato e ripristino senza reinvio; benchmark storico non attestato per nuova build |
| [PR06 · SIM provider preview e BUY/SELL + stake](../../roadmap/pr_specs/PR06.md#L1-L51) | 102-C | L47: Intento SIM esplicito, receipt distinta da ACK; prove non ereditate |
| [PR07 · Portafoglio/cashout/settlement](../../roadmap/pr_specs/PR07.md#L1-L76) | 102-C;MP-LEDGER-ATTR;C111-RESTORE | L72: Cashout parziale/totale e payout attribuiti; saldo esposto non chiude il dust |
| [PR08 · Correct Score/dutching componibile](../../roadmap/pr_specs/PR08.md#L1-L47) | R104-EXACT-DUTCH;FU-98-B2;R101-BACKTEST | L43: Esiti esaustivi e costo/fee; verifica esatti per venue, nessuna atomicità implicita |
| [PR09 · Ordini/TIF/batch](../../roadmap/pr_specs/PR09.md#L1-L56) | FU-98-B1;FU-98-B3;FU-98-B4 | L52: Leg, TIF, cancel singolo solo dove consentito; distinta prova batch |
| [PR10 · Rischio/SL-TP](../../roadmap/pr_specs/PR10.md#L1-L68) | FU-98-B5+B6;R101-RUNTIME | L64: Monitor e stop/take locali distinti; trigger non è fill |
| [PR11 · Alert/webhook/eventi/WS](../../roadmap/pr_specs/PR11.md#L1-L64) | R103;R103-RECOVERY;FU-98-B7 | L60: Semantica e provenienza per eventi; webhook e WS non scambiabili |
| [PR12 · Multi-agent/multi-strategy](../../roadmap/pr_specs/PR12.md#L1-L57) | MP-LEDGER-ATTR;R101-RUNTIME | L53: Contabilità per strategia non equivale ad agenti/wallet provider aggiuntivi |
| [PR13 · Policy comune per capacità finanziarie sottoposte a gate](../../roadmap/pr_specs/PR13.md#L1-L41) | MP-CORE;FU-98-B7 | L37: Modi e profili distinti, opt-in specifico e deny persistente |
| [PR14 · Toolkit locale/backtest/replay](../../roadmap/pr_specs/PR14.md#L1-L133) | R101-BACKTEST;C111-OWNSIM | L129: Replay puro, dati/fee e limiti di simulazione; servizio remoto Pro distinto |
| [PR15 · Consolidamento gateway MCP e STDIO](../../roadmap/pr_specs/PR15.md#L1-L45) | FU-98-B7;FU-98-A | L41: Contratti registry/STDIO e audit, discovery non equivale a chiamata |
| [PR16 · Streamable HTTP e client reali](../../roadmap/pr_specs/PR16.md#L1-L42) | U-98-INSTALL;FU-98-A;HRM-05 | L38: Trasporto, autenticazione e collaudo di ciascun client distinti |
| [PR17 · Operatività H24, Linux/Windows/Docker](../../roadmap/pr_specs/PR17.md#L1-L46) | U-98-HOST-RECOVERY;R103-RECOVERY | L42: Verifica nativa per piattaforma dichiarata; riavvio e prova di continuità distinti |
| [PR18 · Benchmark, audit indipendente e release evidence](../../roadmap/pr_specs/PR18.md#L1-L45) | HARD-FINAL | L41: Riferimenti al commit effettivo, drift e benchmark non convertiti in prova H24 |
| [PR19 · Identità/registro wallet multi-agent](../../roadmap/pr_specs/PR19.md#L1-L49) | MP-CORE;MP-LEDGER-ATTR | L45: Profilo e tenant; wallet separato lato Simmer subordinato al piano |
| [PR20 · Link, import, rotazione credenziali e deposit wallet](../../roadmap/pr_specs/PR20.md#L1-L68) | MP-CORE;SX-SAFE;FU-98-B7 | L64: Link/rotazione/trasferimenti restano azioni riservate, non assorbite da auth o fixture |
| [PR21 · Approvals, firme vincolate e revisione transazione](../../roadmap/pr_specs/PR21.md#L1-L68) | MP-CORE;SX-SAFE | L64: Revisioni policy e limiti di firma separati da broadcast; nessuna firma ora |
| [PR22 · Letture wallet, P&L e reward](../../roadmap/pr_specs/PR22.md#L1-L49) | FU-98-B7-PROJECTION;MP-LEDGER | L45: Letture P&L con unità e scope; niente claim/credito impliciti |
| [PR23 · Settlement verificabile, redemption e auto-redemption](../../roadmap/pr_specs/PR23.md#L1-L57) | C111-RESTORE;MP-LEDGER | L53: Settlement, stato e possibilità di riscatto separati; movimenti non autorizzati |
| [PR24 · Combo catalogo, preview e ciclo ordini condizionato](../../roadmap/pr_specs/PR24.md#L1-L54) | FU-98-B7-PROJECTION;SX-RFQ | L50: Combo/preview Simmer non prova RFQ SX bettor o esecuzione provider |
| [PR25 · Adattatori specifici venue, incluso Kalshi e Hyperliquid](../../roadmap/pr_specs/PR25.md#L1-L85) | C111-AVAIL;R104;FU-98-B7-PROJECTION | L81: Profili diretti e via Simmer distinti; Hyperliquid catalog-only |
| [PR26 · Gateway vincolato, revisione dell’intento e ricevute](../../roadmap/pr_specs/PR26.md#L1-L48) | FU-98-B7;102-C;HARD-FINAL | L44: Intento, grant, tracciatura e ricevuta: successo software non abilita la scrittura |
| [Indice V3](../../roadmap/pr_specs/README.md) | DOC-FUNCTIONAL | 26 schede previsionali, non 26 lavori residui. |
| [FAST](../../tests/fast/README.md) | HARD-FINAL | 40 è un conteggio PR26; i test policy/input e le fixture non provano il provider; zero eseguiti non è evidenza. |
| [HARD software](../../tests/hard/README.md) | HARD-FINAL | 49 è storico; notify locale può essere necessario; non confondere HARD con 24 HARD REAL. |
| [Integrazione](../../tests/integration/README.md) | FU-98-A; HARD-FINAL | Nessuna discovery standalone in questa directory; exact invocation/profilo e test SDK/REST/MCP locali distinti da auth e client reali. |
| [Regressione cumulativa](../../tests/regression/README.md) | HARD-FINAL | 174 run storiche non un totale corrente o un numero di casi unici; descrivere i prerequisiti e gli skip sul commit finale. |

I 31 documenti passano da GROUP_TRACE a TARGETED_TRACE nell'indice. Nessun altro documento viene promosso; template e mirror restano categorie separate. Prezzi/quote storici non sono entitlement corrente. I casi su Atlas del piano V3 non rendono Atlas una dipendenza del progetto multiprovider. Cinque guide/indici non costituiscono nuove capability. Nessun test eseguito in questa tranche.
