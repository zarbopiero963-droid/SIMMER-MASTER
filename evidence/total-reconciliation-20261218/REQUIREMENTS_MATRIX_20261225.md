# Matrice unica dei requisiti — riconciliazione consolidata

> **Aggiornamento del proprietario, 28/12/2026:** il provider Simmer è ritirato definitivamente anche come opzione. Questo documento conserva il contenuto e gli stati storici; per il nuovo perimetro e il raccordo delle sole voci ritirate consultare il [registro di ritiro N6](SIMMER_RETIREMENT_20261228.md). Nessuna capacità comune è rimossa, nessuna nuova certificazione o autorizzazione operativa; HARD-FINAL sospesa.

25 dicembre 2026 · base `main` `c05428c4036a5ab96620d1919a356f54b3cceaaf` · **STATO INTERMEDIO.** Integra l'audit dei moduli di Dot (`6f19471a739a5cca79b5deabceeec48fa0bbe89b`), che è preliminare e a livello di file. Gli esiti della revisione indipendente sono pubblicati nella PR che contiene questo file.

Nasce dal mandato del proprietario del 25/12: una sola matrice, senza doppioni, con una sola stima. Unisce `REQUIREMENTS_GAP_20261225` (223 voci), il censimento parallelo in #88 (8071334560) e l'audit della #224. **Non aggiunge unità, non modifica il DAG, non attiva nulla.** LIVE OFF, scritture mainnet OFF, budget reale 0 €.

## 1. Due misure distinte

Integrare un'unità non significa soddisfare il requisito. Vanno lette insieme.

| Misura | Risultato |
|---|---:|
| Unità principali integrate nel software | 42 su 78, di cui 11 con lacune (#224) |
| Capacità distinte soddisfatte nel software | 4 su 66 |
| Capacità distinte realizzate in parte | 55 su 66 |
| Capacità distinte non iniziate | 7 su 66 |
| Voci originali soddisfatte nel software | 21 su 210 |

Sono contate 66 capacità su 70: restano fuori quelle sospese, escluse, bloccate da limiti esterni o legate al denaro reale (12 voci), più la voce ARM64, non applicabile. Le capacità hanno ampiezza diversa, da 1 a 10 voci, e una sola voce parziale le rende parziali: per questo **si danno conteggi, non percentuali**. «Soddisfatta nel software» vuol dire codice e test presenti, **non** certificazione né prova end-to-end con provider o client reali.

## 2. Dove si completa ogni capacità

Le 223 voci originali descrivono **70 capacità distinte**. Ogni voce compare in una sola capacità e il suo riferimento storico è conservato.

| Collocazione | Capacità |
|---|---:|
| soddisfatto nel software | 4 |
| in unità residua | 24 |
| assorbibile in unità residua | 20 |
| lavoro aggiuntivo | 18 |
| sospesa | 1 |
| limite esterno | 1 |
| esclusa | 1 |
| uso reale non autorizzato | 1 |
| **Totale** | **70** |

- **In unità residua:** il criterio dell'unità la prevede già.
- **Assorbibile:** la sede esiste, ma il criterio va completato o reso esplicito.
- **Lavoro aggiuntivo:** servono PR che la roadmap non prevede.

## 3. Stima consolidata delle PR residue

| Voce | Minimo | Pianificato | Massimo |
|---|---:|---:|---:|
| Roadmap attuale residua (#224: 34–43) | 34 | 38 | 43 |
| Audit semantico delle 285 righe | 1 | 1 | 1 |
| Lavoro aggiuntivo consentito | 6 | 8 | 18 |
| **Totale consolidato provvisorio** | **41** | **47** | **62** |

| Pacchetto | Contenuto | Sede secondo Claude | Sede secondo Dot | Osservazione di Dot | Minimo | Pianificato | Massimo |
|---|---|---|---|---|---:|---:|---:|
| SUP-01 | Operazioni Simmer e SX Bet consentite, chiamate controllate | nessuna fra le residue | FU-98-B7 e B7-PROJECTION per il registro; P2 solo per quanto già previsto | registro e qualifica in sola lettura; niente percorsi arbitrari | 1 | 1 | 2 |
| SUP-02 | Permessi granulari e parametri configurabili | nessuna fra le residue | U-98-ADMIN, M1, PRODUCT-OPS | permessi e dinieghi, senza attivazione finanziaria | 2 | 2 | 3 |
| SUP-03 | Condizioni avanzate, universo dinamico, limiti giornalieri | Q4 | R1, T1, Q4 | distinguere quanto già compreso nelle tre PR di Q4 | 1 | 2 | 3 |
| SUP-05 | Password, cifratura, disinstallazione | PRODUCT-SETUP | PRODUCT-SETUP, PRODUCT-OPS, HRM-05 | KIT già mappati: verificare solo i dettagli mancanti | 1 | 1 | 2 |
| SUP-06 | Container, Windows, altri hosting | PRODUCT-SETUP | PRODUCT-SETUP, HARD-FINAL | già in quelle unità: nessuna PR dimostrata; eventuali correzioni dopo le prove | 0 | 0 | 2 |
| SUP-07 | Tunnel e Grok | HRM-05 | HRM-05, Q5 | solo dove supportati, nessun acquisto | 0 | 1 | 2 |
| SUP-08 | REST, SDK, applicazioni esterne | nessuna fra le residue | R103, PRODUCT-OPS | distinguere REST e SDK del progetto dalla parità con i provider | 1 | 1 | 2 |
| SUP-09 | Minacce, multi-istanza, limiti esterni, avvio SDK | HARD-FINAL | U-98-ADMIN, PRODUCT-OPS, HARD-FINAL | prove già assegnate a quelle unità: nessuna PR automatica | 0 | 0 | 2 |

- **Minimo:** ogni pacchetto con una sede confluisce il più possibile nelle PR già previste. **Massimo:** ogni pacchetto resta separato.
- **Valutazione condivisa: nessuna nuova unità è dimostrata necessaria.** Per Dot (#181, 8071679369, parere preliminare) tutti i pacchetti hanno una sede possibile. Claude concorda sulle sedi residue. Per 3 pacchetti (SUP-01, SUP-02, SUP-08) la sede naturale è in tutto o in parte un'unità già chiusa: il lavoro resta, e serve l'approvazione del proprietario per riaprirla, estendere un'unità residua o rinunciare.
- L'audit dei moduli non ha esaminato ogni parametro (§5): il lavoro su C03 può crescere.
- Non comprende le unità condizionali, Reactor e Autoresearch (0–2 PR con un piano superiore) né l'uso con denaro reale, non autorizzato e non stimato.
- La sigla SUP-04 non è più usata: trailing stop e hedging hanno sede in unità residue (C56).
- **38 è una scelta dell'autore**, il punto medio arrotondato per difetto di 34–43; la #224 indica solo l'intervallo.
- **Fuori dal totale, condizionate a un mandato:** 2 PR di SUP-01, per le letture con l'accesso del proprietario (gruppo A del §4) e per avvisi e webhook (gruppo E).
- **Punto chiarito con Dot** (#181, 8072028507): SUP-06 e SUP-09 hanno già sede e non dimostrano da soli altre PR. Nel pianificato valgono zero; il massimo conserva il margine per le correzioni che le prove potrebbero richiedere. Alcuni dettagli, come Compose di produzione o le prove su CSRF e request smuggling, vanno però scritti nei criteri di quelle unità, altrimenti potrebbero restare di nuovo senza verifica.
- Totali da non sommare ad altri: comprendono già la roadmap residua.
- Le stime sono un giudizio basato sulle PR precedenti, non un impegno.

## 4. Le 36 operazioni Simmer assegnate a unità chiuse

Nessuna è stata dimenticata per errore di programmazione: il codice le **blocca di proposito**, tranne `positions/expiring` (assente) e `troubleshoot` (versione solo locale). La lacuna è di assegnazione: il registro le assegna tutte a unità già integrate. Per quattro si propone una sede diversa (gruppi D e G).

| Gruppo | Operazioni | N. | Stato reale nel codice | Lavoro necessario | Sede |
|---|---|---:|---|---|---|
| A · Letture con identità del proprietario | GET /agents; GET /agents/{id}/cooldowns, sim-positions, sim-resolved, sim-trades; GET /user/sim-positions, sim-resolved, sim-trades; GET /skills/mine, metrics, insights, trend; GET /skill-rewards | 13 | Bloccate di proposito: otto richiedono un accesso del proprietario (JWT) non qualificato, cinque sulle skill hanno ambito privato o legato ai compensi | 1 PR **solo dopo** l'autorizzazione all'accesso | SUP-01 |
| B · Lettura con piano superiore | GET /fleet/summary | 1 | Bloccata: ambito Elite non verificato | nessuna sul piano Free | limite esterno |
| C · Letture bloccate dal contratto del provider | GET /briefing; /context/{id}; /outcomes; /settings; /skill-leaderboard; /skills/{slug}; /positions/expiring | 7 | Contratto o effetti collaterali non chiariti; `positions/expiring` è solo derivata in locale | 1 PR, consentita: verifica del contratto e degli effetti, poi le sole letture sicure | SUP-01 |
| D · Impostazioni e ciclo di vita dell'agente | PATCH /agents/me/settings; PATCH /agents/{id}/settings; POST /agents/register, reactivate, release | 5 | Negate dalla policy: modificano il conto | 0: per le due PATCH la sede proposta è SIMMER-SETTINGS-WRITE, condizionale; le altre tre richiedono un mandato | FU-98-B7 nel registro; proposta SIMMER-SETTINGS-WRITE |
| E · Avvisi e webhook | POST e DELETE /alerts; POST e DELETE /webhooks; POST /webhooks/test | 5 | Negati: scrivono sul conto; il webhook richiede un indirizzo pubblico | 1 PR **solo dopo** un mandato; serve un indirizzo pubblico protetto | SUP-01 |
| F · Pubblicazione skill e copia operazioni | POST /skills; POST /copytrading/execute | 2 | Negate dalla policy | 0 senza mandato: la copia piazza operazioni | decisione del proprietario |
| G · Kalshi via Simmer | POST /trade/kalshi/quote, submit | 2 | Solo contratto: vietato l'invio | 0: contratto offline | C111-AVAIL nel registro; proposta EX-SM |
| H · Diagnostica | POST /troubleshoot | 1 | Solo versione locale | compresa nella PR del gruppo C | SUP-01 |

Sono 21 GET e 15 altri metodi. **GET non significa sola lettura sicura**: per `briefing` e `context` il codice non esclude effetti presso il provider. Le altre 14 operazioni negate per decisione del proprietario sono separate e non vanno sbloccate.

Le operazioni che scrivono sul conto restano negate finché il proprietario non dà un mandato specifico. Lo stato viene dal registro `B_PROVIDER_OPERATIONS.csv` e da letture mirate del codice, non da chiamate al provider.

## 5. Confronto fra i due censimenti

| Tema | Censimento di Dot (#88, 8071334560) | Questo documento | Stato |
|---|---|---|---|
| Lacune principali | RB13, RB17, RB19, DD05–DD07, notifiche, configurabilità, LIVE | le stesse, più C05, C06, C13, C24 e C25 | da confermare le aggiunte |
| Nuove unità | zero dimostrate finora | nessuna dimostrata; 3 pacchetti con sede in unità chiuse | concordi sul principio; sede da approvare |
| Dettagli mancanti in unità chiuse | da completare nelle unità esistenti | stesso contenuto, contato come PR aggiuntive | sedi confrontate nel §3 |
| 285 righe di configurazione | audit preso in carico (#181, 8071425177) | integrato sotto e in C03 | esame dei singoli parametri aperto |

### Audit dei 285 moduli

Fonte: `MODULE_SEMANTIC_AUDIT_20261225` e `MODULE_PARAMETER_TRIAGE_20261225`, consegnati da Dot sul ramo `dot/module-semantic-audit-285` e da integrare con una PR propria. Claude ha ricalcolato gli hash: 285 su 285 coincidono con `main` `1eee6d2f`. La #225, integrata dopo, ha modificato 6 di quei file (lettore SX, nomi Toronto, archivi locali): le loro righe vanno aggiornate nella PR di Dot. Nessuna capacità cambia stato.

- **Esito a livello di file:** 213 parziali, 46 non autonomi (supporto, fixture), 26 riservati. Non sono percentuali del prodotto e non dimostrano il funzionamento.
- **131 file** contengono parametri o costanti da qualificare uno per uno. È il lavoro di C03, in SUP-02.
- Nessuna nuova unità e nessuna capacità nuova. I rilievi rientrano in quelle esistenti:

| Rilievo dell'audit | Capacità o unità | Trattamento |
|---|---|---|
| Parametri con origine non attestata | C03 | in SUP-02 |
| `config/set-simmer-key.sh` scrive la chiave prima di restringere i permessi del file; `config/simmer-mcp-wrapper.sh` esegue il file delle credenziali come script e avvia un pacchetto senza versione fissata (riscontrati nel codice) | PRODUCT-SETUP | correzione assorbibile, nessuna PR in più |
| Limiti di paginazione e continuità dei cursori | C34, P2 | già previsto |
| Componenti delle strategie non collegati fra loro | C43–C59, Q4 | già nelle tre PR di Q4 |
| Installazione completa, Windows e container | PRODUCT-SETUP, PRODUCT-OPS, HARD-FINAL | già previsto |
| Rotazione, revoca e isolamento reali | U-98-ADMIN, PRODUCT-SETUP | già previsto |
| Contabilità comune e assenza di doppio scrittore | MP-LEDGER, PRODUCT-OPS | già previsto |

## 6. Che cosa manca per chiudere la riconciliazione

1. Esame parametro per parametro dei 131 file, dentro C03.
2. PR propria di Dot per i tre documenti dell'audit.
3. Decisione del proprietario sui pacchetti con sede in unità chiuse.

Le verifiche nel codice sono letture e ricerche mirate su `main`; nessun test autentico nuovo. Gli stati «parziale» delle voci sono ereditati dal censimento e non sono stati riprovati uno per uno.

## 7. Matrice completa

### Accesso, amministrazione e sicurezza

| ID | Capacità | Software | Collocazione | Sede | Prova necessaria | Voci originali |
|---|---|---|---|---|---|---|
| C01 | Permessi amministrativi per ogni strumento, categoria, account, agente, strategia, venue e modalità | parziale | lavoro aggiuntivo | da decidere (SUP-02) | test sui permessi di ogni strumento, profilo personalizzato, diniego e revoca immediata | 98-06, 98-07, 98-08 |
| C02 | Conferma, audit e ruoli per gli strumenti governati | sì | soddisfatto nel software | U-98-ADMIN | già in suite, solo in locale e per 6 strumenti; l'inserimento in sola aggiunta è garantito dal codice, non dal database | 98-09, 98-24 |
| C03 | Configurabilità universale dei parametri operativi | parziale | lavoro aggiuntivo | da decidere (SUP-02) | origine, consumatore e test di ogni parametro nei 131 file del triage di Dot; modifica senza codice; protezioni non rimosse | 88-27 |
| C04 | OAuth 2.1, MFA, revoca e sessioni | parziale | assorbibile in unità residua | HRM-05 | accesso, scadenza, rinnovo, revoca e logout con client reali | 98-22, 88-04, KIT-TLS |
| C05 | Password locale dell'amministratore, reset, forza bruta | no | lavoro aggiuntivo | PRODUCT-SETUP (SUP-05) | hash Argon2id, blocco tentativi e reset provati su macchina isolata | 98-21 |
| C06 | Segreti e backup cifrati a riposo | no | lavoro aggiuntivo | PRODUCT-SETUP (SUP-05) | file illeggibili senza chiave; ripristino con chiave del proprietario | 98-23 |
| C07 | Gestione, rotazione e revoca delle credenziali | parziale | assorbibile in unità residua | PRODUCT-SETUP | rotazione senza perdita di servizio; vecchia chiave rifiutata; nessun segreto nei log | 98-20, KIT-SECRETS |
| C08 | Isolamento multi-tenant e multi-istanza | parziale | assorbibile in unità residua | PRODUCT-OPS;HARD-FINAL | due istanze e due proprietari senza accessi incrociati | 98-25 |
| C09 | Protezioni di rete: Host/Origin, payload, rate limit | parziale | assorbibile in unità residua | HRM-05 | prove negative dal servizio pubblico protetto | 98-26 |
| C10 | Modello delle minacce, CSRF, request smuggling, SSRF | parziale | assorbibile in unità residua | PRODUCT-OPS;HARD-FINAL | prove dedicate in ambiente isolato | 98-27 |
| C11 | Isolamento fra simulazione e uso reale, diniego di produzione | parziale | in unità residua | LIVE-GUARD | kill switch globale e per strategia, scadenza, revoca e riavvio con diniego | 98-15, 88-21, R101-31 |

### Installazione ed esercizio

| ID | Capacità | Software | Collocazione | Sede | Prova necessaria | Voci originali |
|---|---|---|---|---|---|---|
| C12 | Installazione guidata con controlli | parziale | assorbibile in unità residua | PRODUCT-SETUP | installazione da zero su macchina pulita, stato leggibile, errore recuperabile | 98-18, 98-19, KIT-GUIDE, KIT-SMOKE |
| C13 | Disinstallazione senza perdita dei dati | no | lavoro aggiuntivo | PRODUCT-SETUP (SUP-05) | rimozione completa, dati conservati, reinstallazione riuscita | 98-42 |
| C14 | Installazione verificata su due distribuzioni e VPS pulita | parziale | in unità residua | PRODUCT-SETUP | bundle verificato su host indipendente | 98-28, KIT-INSTALL, KIT-HOST |
| C15 | Container, Windows, ARM64 e altri hosting | parziale | assorbibile in unità residua | PRODUCT-SETUP;HARD-FINAL | avvio, riavvio, backup e ripristino su ciascun ambiente dichiarato | 98-30, 77-02, 88-23, 98-29 |
| C16 | Servizio permanente, watchdog e riavvio | parziale | in unità residua | PRODUCT-OPS | 24 ore continue e recupero dopo arresto forzato | 98-31, 88-22, KIT-RESTART |
| C17 | Backup, aggiornamento, rollback e migrazione fra VPS | parziale | assorbibile in unità residua | PRODUCT-OPS | A→B→A con stato completo, OAuth compreso, e un solo scrittore | 98-32, 98-41, 98-43, KIT-UPDATE, KIT-BACKUP, KIT-MIGRATE |
| C18 | Monitoraggio, avvisi, notifiche e pannello | parziale | assorbibile in unità residua | PRODUCT-OPS | avviso recapitato una sola volta anche dopo un crash; report al rientro | 113-03, R101-32, R101-33, RB21, E2E-20, KIT-HEALTH |
| C19 | PostgreSQL per la contabilità comune | parziale | assorbibile in unità residua | PRODUCT-OPS | migrazione SQLite↔PostgreSQL senza perdite, scrittore esclusivo | 113-02, DEC-0011 |
| C20 | Pubblicazione permanente protetta del connettore | parziale | in unità residua | HRM-05 | collaudo congiunto ≥24 ore con soglie fissate prima | 88-31 |

### Client MCP e superfici

| ID | Capacità | Software | Collocazione | Sede | Prova necessaria | Voci originali |
|---|---|---|---|---|---|---|
| C21 | Gateway MCP e catalogo unico | parziale | in unità residua | PRODUCT-OPS | catalogo unico dal servizio pubblicato | 98-01, 98-05, 88-02 |
| C22 | ChatGPT e Claude, prove reali | parziale | in unità residua | Q5 | percorso completo con ciascun client, passaggio dall'uno all'altro | 98-33, E2E-01, E2E-02, E2E-05, KIT-CHAT, DR03, DD09 |
| C23 | Codex, OpenClaw, altri client MCP e applicazioni Python | parziale | assorbibile in unità residua | HARD-FINAL | collegamento reale di ogni client dichiarato | 98-34, 88-20, 77-03, DEC-0008b |
| C24 | Secure MCP Tunnel e Grok | parziale | lavoro aggiuntivo | HRM-05 (SUP-07) | collegamento reale, se il client lo consente | 98-35, 77-01, 77-04 |
| C25 | Dati e funzioni via REST, SDK e dashboard | no | lavoro aggiuntivo | da decidere (SUP-08) | stesse risposte di MCP, stessi permessi | 103-03, 104-03 |
| C26 | Conformità MCP di ogni strumento e riuso del codice | parziale | assorbibile in unità residua | HARD-FINAL | un caso di catalogo per ogni strumento di ogni profilo; letture confrontate con REST (C27). HARD-FINAL è sospesa (#152) e il suo criterio va esteso | 98-38, 88-03 |
| C66 | Adattatore Sites e plugin privato | parziale | assorbibile in unità residua | HRM-05 | collegamento reale nell'account del proprietario | DEC-0011b |

### Provider e operazioni

| ID | Capacità | Software | Collocazione | Sede | Prova necessaria | Voci originali |
|---|---|---|---|---|---|---|
| C27 | Parità REST/SDK/MCP e operazioni senza chiamata | parziale | lavoro aggiuntivo | da decidere (SUP-01) | confronto campo per campo; vedi §4 per le 36 operazioni | 98-02, 98-04, 98-39, 88-18, 88-19, 115-01, DEC-0007 |
| C68 | Portafoglio, posizioni ed esposizione dal provider | parziale | lavoro aggiuntivo | da decidere (SUP-01) | posizioni in scadenza dopo verifica del contratto; letture per agente **solo dopo** l'autorizzazione all'accesso | 88-07, 88-08 |
| C69 | Skill e funzioni avanzate del provider | parziale | lavoro aggiuntivo | da decidere (SUP-01) | solo quanto consentito dal piano e dal contratto | 88-17 |
| C28 | Chiamate a basso livello controllate | no | lavoro aggiuntivo | da decidere (SUP-01) | solo lettura, elenco di percorsi, prove di aggiramento | 98-03 |
| C29 | Webhook e avvisi del provider | no | lavoro aggiuntivo | da decidere (SUP-01) | **solo dopo un mandato**, fuori dal totale: registrazione, recapito firmato, cancellazione | 103-02 |
| C30 | Rapporto dei limiti esterni e dei piani | parziale | assorbibile in unità residua | PRODUCT-OPS;HARD-FINAL | causa di ogni indisponibilità, con fonte e data | 98-17, DEC-0001e |
| C31 | Avvio dell'SDK senza effetti | parziale | assorbibile in unità residua | PRODUCT-OPS;HARD-FINAL | prova registrata: zero richieste all'avvio | 88-28 |
| C32 | Operazioni SIM: ordini, LIMIT, batch, cancellazione, uscite | parziale | in unità residua | 102-C | ricevute riconciliate con lo storico, esito per singola gamba | 98-16, 88-09, 88-12, 101-11 |
| C33 | Funzionamento senza Simmer | sì | soddisfatto nel software | MP-SIMMER-OPTIONAL | già in suite; scenario su VPS pulita in HARD-FINAL | 113-01 |
| C67 | Fonti ufficiali archiviate e aggiornate | sì | soddisfatto nel software | FU-98-B7 | audit documentale in CI; riscontro periodico con il provider | 88-01 |
| C34 | Catalogo: sport, eventi, mercati, quote, limiti | parziale | in unità residua | P2 | letture reali paginate per profilo | 88-05, 88-06, DD01, DD02, DD03, DD04, DD08, RB01 |
| C35 | Dati realtime e raccoglitore comune | parziale | assorbibile in unità residua | Q4 | feed diversi nello stesso programma, interruzioni e ripresa | 98-40, 103-01, 103-04 |
| C36 | Kalshi: letture, Demo e dutching sui risultati esatti | parziale | in unità residua | R104-DEMO | ordine, fill e posizione in Demo; P&L per scenario | 104-01, 104-02, R101-19, RB20 |
| C37 | SX Bet Toronto, ciclo virtuale e multiple | parziale | in unità residua | SX-TORONTO-CERT | ordine virtuale, fill, regolamento e riconciliazione | 115-03, R101-18 |
| C38 | Funzioni partner, privacy, wallet e fondi | no | sospesa | SX-ACCOUNT-EXTRAS | sospesa dal proprietario | 115-02, DEC-0001d |
| C39 | Reactor e Autoresearch | no | limite esterno | SUP-10 (SUP-10) | solo con piano superiore | 88-15, 88-16 |
| C40 | Copia di strategie fra provider | parziale | in unità residua | P1 | bozza inattiva, differenze mostrate, nessun permesso ereditato | 88-30 |
| C41 | Parità fra otto profili | parziale | in unità residua | HARD-FINAL | qualifica di ogni profilo virtuale; profili reali solo in lettura o disabilitati | 88-29 |
| C42 | Adattatori di produzione disabilitati | no | in unità residua | WIRE-SX;WIRE-SM;WIRE-KA;WIRE-PO | prove offline con trasporto inerte | 98-14 |

### Strategie

| ID | Capacità | Software | Collocazione | Sede | Prova necessaria | Voci originali |
|---|---|---|---|---|---|---|
| C43 | Strategie senza codice: linguaggio unico e operatori | parziale | in unità residua | Q4 | stessa strategia in replay e PAPER con le stesse decisioni | 101-01, R101-01, R101-03, R101-10, RB14, RB15, RB16, RB23, E2E-03 |
| C44 | Tre modalità di creazione, guidate dal client | parziale | in unità residua | Q5 | creazione reale da ogni client | 101-02, R101-02, DR05, E2E-06, DR08 |
| C45 | Ciclo di vita e gestione via MCP | parziale | in unità residua | Q4 | avvio, sospensione e ripresa con effetto sul motore | 101-03, R101-34, E2E-10, E2E-19, DR07 |
| C46 | Bozze persistenti, revisione e salvataggio | sì | soddisfatto nel software | B1 | già in suite | DR01, DR02, DR04, DR06, E2E-04, E2E-07 |
| C47 | Quota, prezzo, attraversamenti, spread, profondità | parziale | assorbibile in unità residua | Q4 | condizioni verificate su dati reali | R101-05, R101-07, RB05, RB06, RB07 |
| C48 | Condizioni su variazione percentuale, slippage, commissioni, tipo d'ordine | parziale | lavoro aggiuntivo | Q4 (SUP-03) | dati reali; dato assente = sconosciuto | R101-06, R101-20, RB08, RB18 |
| C49 | Condizioni su evento, orario, punteggio e minuto | parziale | lavoro aggiuntivo | Q4 (SUP-03) | fuso e ora legale; punteggio solo se pubblicato dal provider | R101-04, R101-08, R101-09, RB02, RB04, RB09 |
| C50 | Universo dinamico e percorso guidato | parziale | lavoro aggiuntivo | Q4 (SUP-03) | evento nuovo, sospeso e rinviato gestiti una sola volta | RB03, DD05, DD06, DD07, E2E-13 |
| C51 | Budget, esposizione e stake fisso | parziale | assorbibile in unità residua | Q4 | limiti rispettati con strategie simultanee e dopo riavvio | R101-13, RB12 |
| C65 | Capitale condiviso, prenotazione e limiti globali | parziale | assorbibile in unità residua | Q4 | richieste concorrenti sullo stesso saldo: nessuna doppia allocazione, nessuno sforamento globale | DEC-0001a, DEC-0001b, DEC-0001c |
| C52 | Stake percentuale e dimensionamento | parziale | lavoro aggiuntivo | Q4 (SUP-03) | base di calcolo definita; saldo assente = nessun ordine | R101-12, RB11, 88-14 |
| C53 | Perdita giornaliera e consecutiva, durata, protezioni combinate | parziale | lavoro aggiuntivo | Q4 (SUP-03) | giorno e fuso definiti; ripresa solo secondo la regola | R101-14, RB10, RB13, E2E-15 |
| C70 | Più regole: priorità, limiti, ripetizione, modifica della singola regola | parziale | lavoro aggiuntivo | Q4 (SUP-03) | ordine di esecuzione verificato; regola disattivata senza effetti sulle altre | RB17, RB22 |
| C54 | Strategie simultanee e contabilità separata | parziale | in unità residua | Q4 | due strategie identiche e una posizione manuale restano separate | 101-04, 101-06, R101-21, R101-23, E2E-16 |
| C55 | Ingressi, uscite, SL/TP, cashout | parziale | in unità residua | Q4 | uscite in simulazione su book reale, anche parziali | 101-08, R101-11, R101-15, R101-16, E2E-14 |
| C56 | Trailing stop e hedging | parziale | assorbibile in unità residua | Q4 | simulazione: salti di prezzo, gamba mancante, nessuna garanzia | R101-17, RB19, 88-11 |
| C57 | Protezione da duplicati e recupero | parziale | in unità residua | Q4 | arresto fra invio e ricevuta: nessun doppio | 101-05, R101-22, R101-29, R101-30, E2E-17 |
| C58 | Motore H24 indipendente dai client | parziale | in unità residua | Q4 | ≥24 ore sulla VPS con ChatGPT e Claude scollegati | 101-10, R101-27, R101-28, E2E-11, E2E-12 |
| C59 | PAPER su dati reali, commissioni e risultati | parziale | in unità residua | Q4 | riscontro indipendente di fill, commissioni e P&L | R101-25, R101-26, R101-35, E2E-09, E2E-18 |
| C60 | Backtest e replay | parziale | in unità residua | Q5 | stessa versione della strategia, nessun dato futuro | 101-07, R101-24, 88-13, E2E-08 |
| C61 | Statistiche e indicatori esterni | no | esclusa | nessuna | esclusa dal proprietario | 101-09 |

### Qualifica finale e uso reale

| ID | Capacità | Software | Collocazione | Sede | Prova necessaria | Voci originali |
|---|---|---|---|---|---|---|
| C62 | Prove finali, suite HARD e revisione | parziale | in unità residua | HARD-FINAL | 24 prove reali e dieci suite sul candidato finale | 98-37, 88-24, 88-25, DEC-0008a, DEC-0009 |
| C63 | Manuale completo | parziale | in unità residua | MC88-MANUAL | installazione seguita da zero usando solo il manuale | 98-36, 88-26, KIT-DOC |
| C64 | Attivazione e uso con denaro reale | parziale | uso reale non autorizzato | nessuna | requisito storico **non soddisfatto**; un mandato non sostituirebbe la prova tecnica. Nessuna prova, stima o percorso operativo qui | 98-10, 98-11, 98-12, 98-13, 88-10, 113-04, 113-05 |
