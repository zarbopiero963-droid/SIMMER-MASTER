# E-BOUND1 — Confini dei provider e casi di accettazione

Base esaminata: `main@8e0814ad2b0eba6c7163de25e9c28dea3fe97648`, mandato #113 e contratti #103/#104. Il [DAG candidato](E_EXECUTION_DAG_CANDIDATE.csv) è la proposta corrente; il [piano precedente](E_MASTER_PR_EXECUTION_PLAN.csv) resta evidenza storica, non una seconda sequenza da eseguire. L’assenso del 20/12 vale per il perimetro invariato di `0154855`; correzioni, review e CI restano prerequisiti. Non si aggiungono PR in questa tranche.

## E-01: ownership primaria, non doppia implementazione

| Unità | Include | Esclude | Output riusato |
|---|---|---|---|
| C111-INDEP | REST pubblico Polymarket diretto, catalogo, identificativi, snapshot del book e storico accessibile | Socket, replay, matching PAPER, routing via Simmer e ordini | Binding pubblico e snapshot per POLY-WS-PAPER |
| POLY-WS-PAPER | Socket Market/Sports dove qualificati, normalizzazione, recovery e riconciliazione con REST; alimentazione PAPER/esposizione di sola lettura | Secondo adattatore REST o implementazione duplicata del motore PAPER; produzione, ordini e fallback | Riusa C111-INDEP, R103-RECOVERY, C111-OWNSIM |
| R104 | Letture REST dirette Kalshi, profili/identità, separazione produzione/Demo; SDK di lettura soltanto dove documentato e pertinente | Sottoscrizioni, scritture, liquidazione tokenizzata, esecuzione via Simmer | Identificativi, catalogo e snapshot per R104-WS e R104-DEMO |
| R104-WS | Connessioni e sottoscrizioni dirette, permessi, delta/gap/checkpoint, provenienza; profili distinti | Ordini Demo, implementazione REST, servizi Solana | Fonte eventi diretta riusata da R104-DEMO |
| R104-DEMO | Ciclo applicativo Demo consentito, binding MCP e qualifica; nessun invio finché non autorizzato | Secondo catalogo REST/secondo collector; produzione; tokenizzazione | Gate Demo a monte degli esatti, non evidenza che siano offerti |
| R104-EXACT-DUTCH / R104-TOKEN-LEGACY | Esatti Demo e dutching per leg in una corsia; continuità DFlow/Solana separata e condizionale nell'altra | Nessuna dipendenza dal tokenizzato per il Demo; nessuna disponibilità degli esatti dedotta dal catalogo generico | Evidenze per mercato, ambiente e capacità |

## E-03: scenario #113 su VPS pulita

1. Installazione da clone pulito su VPS Linux supportata, senza OpenClaw/Agent37, account, chiave o SDK Simmer nel profilo comune. Bloccare e osservare l'egress verso Simmer; registrare versione, SHA e inventario delle componenti senza segreti.
2. Da MCP collegato per la sola inizializzazione, scegliere un mercato pubblicamente disponibile da una fonte diretta, verificare book e freschezza. Nell'ambiente PAPER avviare due strategie sullo stesso esito e con parametri coincidenti, ma intenti distinti. Eseguire un cashout parziale **solo PAPER** della prima. Controllare che le quote della seconda e le eventuali quote manuali non cambino.
3. Chiudere i client e riavviare il processo. Verificare che posizioni, quote, ordini, saldi, journal, parziale e attribuzione siano ricostruiti esattamente; zero ordini esterni, zero tentativi verso Simmer a plugin spento. Provare crash fra journal e conferma locale, senza ripetere l'intento ricostruito.
4. Ripetere con l'adattatore Simmer abilitato ma indisponibile (timeout o fault controllato), segnalando la corsia degradata senza interrompere quelle indipendenti e senza sostituzione di fonte. Il controllo di indisponibilità modellato non certifica l'effettiva disponibilità del provider.
5. Eseguire soak isolato di almeno 24 ore senza client AI, con protocollo, soglie e limiti di risorse registrati prima, e risultati separati da ogni prova autentica del provider. HARD-FINAL coordina il caso; installazione, ledger, scheduler e collector portano le rispettive prove, non una nuova unità duplicata.

## E-03: scenario #103 H24 senza chat

- Prima dell'inizio fissare per ciascun provider/feed/ambiente durata minima di **24 ore continuative**, mercati e fasce attesi, budget risorse e soglie numeriche di latenza, freschezza, gap, ritardo di riconnessione e frequenza di campionamento, motivate rispetto al contratto e al carico. Nessuna soglia nota per un feed va implicitamente estesa ad altri. Se le soglie o la copertura non sono fissate prima, esito NOT_RUN, non PASS.
- Evidenza per feed: finestre in UTC, timestamp upstream/ricezione/pubblicazione, connessioni e attività distinte, snapshot iniziale, hash/versione o limite di confronto, lacune e riconnessioni, rivisita REST, risorse e buchi di osservazione. Test attesi: nessun intento d’esecuzione autorizzato sulla base di un book obsoleto; nessun writer doppio; gap non recuperabile esposto come degradato, non trasformato in buchi invisibili.
- I candidati al primo ciclo sono SX-V3-REALTIME → SX-TORONTO-CERT per SX, R104-WS → R104-DEMO per il profilo Demo Kalshi e POLY-WS-PAPER per pubblico Polymarket. La finestra Simmer è distinta e subordinata alla disponibilità delle superfici qualificate; nessuna duplicazione dei controlli storici #111. Ogni corsia autentica necessita autorizzazione pertinente e disponibilità. Il test locale R103/R103-RECOVERY non è una prova H24 di tutti i feed.
- Separare con una matrice canale × MCP/REST/SDK/dashboard/strategie: snapshot, stream se previsto, freshness, dato obsoleto, riavvio e risultato. La raccolta avviene a chat disconnesse; la verifica di lettura dei client avviene prima e dopo o su lato server. Nessun requisito di push verso una chat disconnessa.
- Nessun test eseguito in #114. Completano E-03/F-03 ancora la codifica nel DAG degli archi RFQ per ruolo, le condizioni Safe e la verifica separata dei client reali. Nessun rischio presentato come exploit e nessuna operazione di rete mutativa.

### #113 M06 — trade pubblici e risoluzioni

- **C111-INDEP (REST)**: aggiungere ai criteri catalogo/book la lettura pubblica dei trade e delle risoluzioni documentate. La [migrazione ufficiale Data API](https://docs.polymarket.com/migrate/data-api-v1-to-v2) mappa i trade su `GET /v2/trades` e documenta `GET /v2/resolutions`. Accettazione futura: paginare con cursore opaco dove previsto, conservare timestamp/identità condition ed esito del record con provenienza, distinguere risultato vuoto, ignoto e assenza di accesso; coprire mercato aperto, chiuso non ancora risolto e risoluzione confermata. Una quotazione finale non prova risoluzione, né una risoluzione prova riscatto. Escludere estratti privati e API CLOB autenticate.
- **POLY-WS-PAPER (WS)**: il [canale Market ufficiale](https://docs.polymarket.com/api-reference/wss/market) separa `last_trade_price` e `market_resolved`; la risoluzione richiede opt-in documentato. Accettazione futura: verificare contratto e identità del segmento sottoscritto, correlare con Data API v2 quando le chiavi lo consentono e conservare discrepanze o assenze senza inventare contratti. Dopo interruzione, ricostruire book e stato tramite REST dove supportato; non dedurre trade mancanti da differenze del book o risultati da chiusura. Paper conserva lineage e rimane indipendente da scritture esterne.
- Fonti pubbliche lette; disponibilità reale, completa corrispondenza tra le superfici e recupero non provati in questo audit: NOT_RUN. Nessuna nuova unità E, ordine o call provider.

### #113 M11/M12 — accettazione PAPER per unità

- **MP-LEDGER / MP-LEDGER-ATTR**: portafogli segregati con saldo iniziale configurabile, riserve disponibili e per ordine, attribuzione per posizione/strategia, persistenza e verifica di conservazione dopo recovery, cancellazione, fee e settlement.
- **C111-OWNSIM (M11 + matching M12)**: matrice BUY/SELL × MARKET/LIMIT × fill intero/parziale/nessun fill e ordini aperti; race fill/cancel in entrambe le sequenze e a pari tempo, risultato terminale unico e coerente, nessun overfill né riutilizzo dello stesso volume. Book immutabile nella fonte, consumo virtuale separato per profilo di simulazione; dichiarare modello di profondità, queue, liquidità non osservabile, latenza, slippage e commissioni. Riconciliare cashout parziale/totale e settlement: resolved/void/ambiguo separati, non usare ultimo prezzo come risultato.
- **R101-RUNTIME (M12)**: concorrere monitor locale, STOP e target sulla stessa posizione insieme a un cashout manuale; attribuire solo le quote residue e un esito per intento, preservare idempotenza e per-leg per batch/dutching anche con rifiuti parziali. Sospensione impedisce nuovo matching su book stantio; risoluzione conduce alla riconciliazione/settlement locale, non a nuovi trade. Nei casi ambigui leggere prima di riprendere, senza reinvii ciechi. Provider native distinti; nessun ordine automatico autorizzato.
- Prove proposte per unità futura, nessun PASS assegnato dall'audit.

## M17 — Accettazione della VPS come servizio autonomo

Fonte: [#113, M17](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113). Responsabile primario `U-98-INSTALL`; prova integrata `HARD-FINAL`. Sono output del perimetro approvato, non nuove unità né autorizzazioni operative.

| Capacità | Unità e prova minima |
|---|---|
| Linux pulito, segreti, autenticazione, avvio e supervisione | U-98-INSTALL: provisioning ripetibile, riavvio del supervisore e nessun dato sensibile nei log; nessuna dipendenza obbligatoria da Agent37 o OpenClaw. |
| Aggiornamento, rollback, ripartenza senza chat | U-98-HOST-RECOVERY: con i client AI scollegati provare un aggiornamento riproducibile fra due versioni supportate, verifica della migrazione e della compatibilità dei dati persistenti, poi rollback controllato da backup e avvio senza chat. Riconciliare checkpoint e contabilità con il riferimento pre-aggiornamento; verificare un solo writer. [HRM-21](HARD_REAL_24_CURRENT_CANDIDATE_CROSSWALK.csv) conserva il deploy/restore A→B→A in sola lettura locale; HARD-FINAL ripete lo scenario sul candidato. |
| Dashboard | U-98-ADMIN: mostra salute dei servizi, freschezza dei feed e ripartenze con accesso per ruolo; HARD-FINAL confronta stato esposto e processi. |
| Alert | R103 e R103-RECOVERY: alert per dati obsoleti o servizio giù e relativo recupero; test di recapito, deduplica e indipendenza dalla chat. |
| Report ed export | U-98-ADMIN per accesso ed export amministrativo, MP-LEDGER-ATTR per la fonte attribuita: report per profilo/provider, export con totali e provenienza riconciliati al ledger, senza segreti. HARD-FINAL verifica report ed export sulla VPS ripristinata. |

Criteri documentali; esiti operativi NOT_RUN.

## 102-C — Continuità prima di ogni autorizzazione di scrittura

Pre-gate operativo, non nuova PR: verificare le evidenze B e C di [#111](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/111) e la riga `D-SIM-WRITE` della [matrice D](D_PROVIDER_CONTINUITY.csv). B/C attestano soltanto le osservazioni di lettura riportate per quelle finestre, non accettazione ordini, sicurezza di un nuovo run o continuità corrente. Nessun grant deriva da queste letture. Prima di ogni nuovo run 102-C, eseguire un preflight READ_ONLY autentico nella sessione attiva e verificarne la freschezza e coerenza per lo storico ufficiale, `sim_tradeable` e prezzi SIM del perimetro scelto. Dato mancante, stale, incoerente o ricostruito: 102-C BLOCKED e nessun invio. Non si schedulano né si duplicano le finestre storiche dalla #114. Restano necessari l’ambiente virtuale, la nuova autorizzazione specifica e le protezioni della suite.

## M15 — Verifica indipendente delle strategie

Fonti: [#113, M15](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113) e [#101](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/101). R101 prova la configurazione ed il ciclo delle tre modalità, con valori ammessi e transizioni consentite/negate, senza attivazione implicita. R101-RUNTIME/MP-LEDGER-ATTR verificano su PAPER che due strategie con gli stessi parametri sullo stesso mercato conservino ID, budget, attribuzione, limiti, indicatori, condizioni di ingresso/uscita e risultati distinti. Un’uscita oltre le quote proprie è negata; sospensione e rimozione non liquidano posizioni. Confrontare contabilità e statistiche prima/dopo, comprese quote manuali invariate; nessuna promozione da prova PAPER a provider. Nessuna nuova PR.

## M01–M18 — Disposizione delle clausole trasversali

Fonte primaria: [#113](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113). Gli esiti futuri sotto sono criteri, non PASS o nuove unità. Le assegnazioni principali restano nella [matrice E](E_REQUIREMENT_PRIMARY_ASSIGNMENT.csv).

| Clausole | Unità e riscontro |
|---|---|
| M01/M02 | DOC-FUNCTIONAL: pin main e versioni installate solo dove attestabili; [inventario M01/M02](M01_M02_PROVIDER_BOUNDARIES.md), registri A–E e diff campo per campo. Avvio, configurazione, segreti, rete, modelli, DB, ordini, strategie, MCP, test/CI e installazione classificati per riuso/adattamento/isolamento/sostituzione/nuovo; runtime non rieseguito resta distinto. |
| M03/M04 | MP-CORE + C111-AVAIL: ADR alternative, migrazione reversibile di ricevute, storico e identità originali; gate non trasferibili. Verificare che dati, esecuzione, portfolio, riconciliazione e simulazione siano separati; matrice per provider/ambiente/capacità con versione, autorizzazioni, limiti, stato e ultima verifica; prove distinte per assente, negato, sospeso e ignoto. |
| M05 | MP-SIMMER-OPTIONAL: prove di avvio e comportamento con REST/SDK/MCP Simmer opzionali e poi assenti o indisponibili; core funzionante senza account, piano Pro, credenziali o rete Simmer. Non rimuovere i percorsi esistenti. |
| M06/M07 | C111-INDEP e POLY-WS-PAPER accettano eventi, mercati, outcome/token, quote, storico, profondità, transazioni pubbliche e risoluzioni dove disponibili. Wallet, CLOB privato, relayer e Builder restano dipendenze documentate, non prerequisiti dei dati pubblici. R104 + R104-WS + R104-DEMO conservano endpoint, profili, credenziali, identità ed evidenze distinti tra pubblico, Demo e produzione; provare disponibilità e permessi prima di prove autenticate, nessuna abilitazione LIVE. |
| M08 | MP-CORE: test normalizzazione e round-trip di identità originali, esito, valuta, tick, precisione, scadenza e condizioni di risoluzione. Mercati omonimi con regole diverse o dubbie non diventano equivalenti e non attivano confronti automatici. |
| M09 | R103 e R103-RECOVERY: WS, webhook e polling separati; sottoscrizioni dinamiche, snapshot, delta, cursori, deduplica, replay, lacune, reconnect e staleness. Misurare latenza, ritardi e perdita separatamente; con dati insufficienti non decidere ordini. H24 senza client AI collegati. |
| M10 | MP-LEDGER e MP-LEDGER-ATTR: prove SQLite/PostgreSQL di segregazione provider/ambiente/account/portfolio/strategia/intento, saldo libero e impegnato, esposizione, quote, movimenti, fee, rounding e P&L lordo/netto realizzato/non realizzato. Backup/ripristino con migrazione reversibile e uguaglianza contabile. |
| M11/M12 | C111-OWNSIM, MP-LEDGER-ATTR e R101-RUNTIME: matching PAPER, esecuzioni/cancel concorrenti, riuso per cashout e settlement, uscite concorrenti, limiti del modello di book, parziali, batch/dutching per gamba, stop/take e monitor locali distinti da quelli provider. Criteri dettagliati nel DAG e nelle righe M11/M12. |
| M13/M14/M15 | R101-BACKTEST, MP-LEDGER-ATTR e R101/R101-RUNTIME: test a esito noto, attribuzione/idempotenza/recovery e ciclo strategie isolato. Si applicano i criteri dettagliati nelle righe e sezioni dedicate. |
| M16 | FU-98-B7 e FU-98-A: per capacità ammessa REST/SDK/MCP, schema, permessi, errori, disponibilità, fonte e freshness; transcript initialize, tools/list con cursori/paginazione e tools/call con caso positivo e deny. HRM-05 tiene separate versioni e qualifiche ChatGPT/Claude; voce nel registry non è esecuzione. |
| M17 | U-98-INSTALL con U-98-HOST-RECOVERY/U-98-ADMIN, R103 e MP-LEDGER-ATTR: criteri della sezione M17 sopra, HARD-FINAL sul candidato. |
| M18 | MP-CORE e U-98-ADMIN: per provider documentare restrizioni territoriali, disponibilità, permessi, firma e custodia, commissioni e limiti. Nelle prove di confine, profilo non idoneo/mandato assente negati, arresto automazioni verificabile dal proprietario, modalità e ambienti isolati, nessun trasferimento/fallback automatico di ordini, fondi o posizioni. Le prove proprietarie o esterne sono assegnate ai gate del rispettivo provider, non autorizzate da questa matrice. |
