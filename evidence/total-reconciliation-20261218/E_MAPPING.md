# E · Mappatura delle lacune F01–F09 e delle schede della roadmap sul piano E

La vista candidata più recente è [E-DAG1](E_EXECUTION_DAG_CANDIDATE.md); le quantità intermedie sotto restano storiche. Per il responsabile primario corrente vedere [E-COV1](E_REQUIREMENT_PRIMARY_ASSIGNMENT.md).

Fonti:
- [MASTER_GAP_REGISTER_FOLLOWUP.md](../../MASTER_GAP_REGISTER_FOLLOWUP.md), F01–F09;
- [roadmap/UNIVERSAL_PORTABILITY.md](../../roadmap/UNIVERSAL_PORTABILITY.md), schede R22–R30+;
- per F01/F09: [residual-r22](../residual-r22/README.md); per F02/F03: [residual-r23](../residual-r23/README.md); per F09: [residual-r24](../residual-r24/README.md).

Le etichette R dei titoli delle PR GitHub non coincidono con le schede della roadmap: per esempio la PR "R27" è il laboratorio Colab e la PR "R28" contiene i profili hosting. Qui "scheda" indica sempre la riga della roadmap.

CLOSURE-1: [raccordo dei 21 pacchetti storici alla sequenza candidata](E_LEGACY_RESIDUAL_WORK_ASSIGNMENT.csv). Il raccordo non aggiunge 21 PR né promuove i gate.

## Lacune F01–F09

| Lacuna | Stato su main | Righe del piano E |
|---|---|---|
| F01 parità REST/SDK/MCP | aperta (residual-r22) | FU-98-B7, FU-98-A |
| F02 transizione fra host e riconciliazione degli intenti sospesi | aperta (residual-r23) | U-98-INSTALL (fra host); FU-102-JD e 102-C (intenti ambigui SIM) |
| F03 capitale condiviso, riciclo e redemption | aperta (residual-r23) | R101 (riciclo dopo riconciliazione autorizzata); FU-98-B7 (redemption nativa) |
| F04 ordini SIM autentici | aperta | 102-C |
| F05 batch e parziali | aperta | FU-98-B1 |
| F06 cashout totale/parziale | coperto in SIM da #100 (SW-LIFE-02/03) secondo [#98](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/98#issuecomment-7811896635); il registro F non è aggiornato | verifica in HARD-FINAL |
| F07 stop-loss / take-profit | aperta | FU-98-B5+B6 |
| F08 dutching | aperta | FU-98-B2 (condizionale) |
| F09 integrazione nel gateway e nei client | aperta (residual-r22, r24) | U-98-INSTALL, HRM-05, FU-98-A |

## Schede della roadmap R22–R30+

| Scheda | Righe del piano E | Nota |
|---|---|---|
| R22 inventario riconciliato | FU-98-B7 | |
| R23 ledger e portabilità dati | U-98-INSTALL (F02), R101 (F03) | ledger SQLite/PostgreSQL integrato; restano F02 e F03 |
| R24 gateway e confini di accesso | U-98-INSTALL | |
| R25 adattatore Sites e profili client | HRM-05 | |
| R26 installazione riproducibile | U-98-INSTALL | stato di chiusura scheda per scheda: ASSUMED aperto |
| R27 profili hosting | U-98-INSTALL | stato di chiusura scheda per scheda: ASSUMED aperto |
| R28 operazioni SIM e piani | 102-C, FU-98-B1…B4 | |
| R29 strategie e segnali H24 | R101, FU-98-B2, FU-98-B5+B6 | |
| R30+ convergenza e certificazione | R103, HARD-FINAL | |

## Linee di continuità della #111

| Linea | Righe del piano E |
|---|---|
| 1 registro della disponibilità per provider | C111-AVAIL |
| 2 dati obsoleti esposti via MCP | R103 |
| 3 adattatori diretti | C111-INDEP (Polymarket REST+WS), R104 (Kalshi) |
| 4 ledger e simulazione proprietari | C111-OWNSIM |
| 5 riconciliazione dopo il ripristino | C111-RESTORE |

Le 26 schede della [#2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7559747766) sono assegnazioni, non PR. La loro mappatura scheda per scheda è NOT_RUN in questa tornata.

## Migrazione multiprovider #113 (proposta)

[Requisiti M01–M18](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113). Una sola riga responsabile per requisito; le contribuzioni secondarie non aggiungono PR. Il riferimento A–E è tematico: B resta esclusivamente OpenAPI Simmer, C non accresce l'inventario attuale, D non dichiara nuove osservazioni. La voce M18 è progettuale, con LIVE OFF.

| ID | PR responsabile | Registri pertinenti | Perimetro e contributi |
|---|---|---|---|
| M01 | DOC-FUNCTIONAL | A/B/C/E | Inventario avvio, configurazione, rete, ordini, storage e test su main; versione installata da provare. |
| M02 | DOC-FUNCTIONAL | A/B/C/E | Verifica funzionale fonti, parità campi e regressioni; B7 realizza il registry a valle. |
| M03 | MP-CORE | A/E | ADR reversibile, migrazione e rollback; non trasferire certificazioni tra perimetri. |
| M04 | MP-CORE | A/B/C/D/E | Confini e modello di capacità; C111-AVAIL/B7 pubblicano stati, limiti e freschezza. |
| M05 | MP-SIMMER-OPTIONAL | A/B/C/D/E | Bootstrap e compatibilità Simmer opzionale, senza OpenClaw obbligatorio. |
| M06 | C111-INDEP | A/D/E | Letture Polymarket dirette ufficiali, senza esecuzione o relay monetario. |
| M07 | R104 | A/D/E | Kalshi diretto: pubblico, DEMO e produzione distinti; nessun ordine in questa fase. |
| M08 | MP-CORE | A/B/D/E | Identificativi originali, precisione, scadenze e regole; adapter forniscono la mappatura. |
| M09 | R103 | A/C/D/E | Collector senza client AI, gap, snapshot, deduplica, checkpoint e prova H24. |
| M10 | MP-LEDGER | A/D/E | Contabilità per provider/account/strategia, backup e migrazioni ripetibili. |
| M11 | C111-OWNSIM | A/C/D/E | PAPER locale: saldi configurabili, portafogli multipli, BUY/SELL MARKET/LIMIT, ordini aperti, fill parziali, cancellazione e race fill/cancel; book, profondità, liquidità, latenza, slippage, fee e regolamento con ipotesi di coda/non osservabilità esplicite; zero doppio consumo. Supporto MP-LEDGER/ATTR. |
| M12 | R101-RUNTIME | A/C/D/E | Cashout parziale/totale, batch, dutching, SL/TP e monitor locali; esiti parziali, uscite concorrenti, mercati sospesi e risolti; nessuna equivalenza con automazioni provider. C111-OWNSIM: matching, cashout e settlement PAPER; MP-LEDGER e MP-LEDGER-ATTR: persistenza, saldi e attribuzione; R101-RUNTIME: batch, dutching, monitor, SL/TP e orchestrazione concorrente; nessuna duplicazione del motore. |
| M13 | R101-BACKTEST | A/C/E | Backtest e replay con input datati e parametri versionati, senza look-ahead; confronto con risultati attesi fissati prima della prova (esecuzioni, saldo, fee e P&L) su scenari a esito noto. Simulazione locale, $SIM, Kalshi DEMO e LIVE restano distinti. |
| M14 | MP-LEDGER-ATTR | A/B/D/E | Per ogni provider e account: riferimento univoco e idempotenza per singolo intento, esclusione atomica al commit, prova di conflitti tardivi con contestazione tracciata, nessun invio automatico dopo esito incerto. Storico incompleto o obsoleto non conferma; al ripristino riconciliare prima di riattivare. #102 e #110 preservate; prove Simmer in FU-102-JD/102-C/C111-RESTORE separate. |
| M15 | R101 | A/C/E | [Prova di accettazione M15](E_PROVIDER_SCOPE_AND_ACCEPTANCE.md#m15--verifica-indipendente-delle-strategie):  Strategie manuali, assistite dall’AI e sperimentali configurabili senza cambiare il codice; creare, duplicare, modificare, confrontare, avviare, sospendere, riprendere e rimuovere. Budget, limiti, indicatori, condizioni ingresso/uscita, esiti e statistiche separati. Intenti a parametri uguali sullo stesso mercato hanno ID distinti; nessuna uscita concede quote di altre strategie o posizioni manuali, nessuna liquidazione implicita alla rimozione. |
| M16 | FU-98-A | A/B/C/E | B7 per registry, HRM-05 per client; transcript initialize/tools/list/tools/call per profilo. |
| M17 | U-98-INSTALL | A/C/D/E | VPS pulita senza dipendenza da Agent37/OpenClaw: segreti, autenticazione, avvio automatico, supervisione, aggiornamento, rollback, dashboard, alert, report, export e ripartenza senza chat. Ripartizione e prove nel dossier E-BOUND1. |
| M18 | MP-CORE | A/C/D/E | Solo architettura e requisiti per venue; nessuna attivazione, trasferimento o fallback. |

**Conteggio verificabile della proposta E:** 28 righe = 14 tecniche + 5 di certificazione + 6 esterne (1 condizionale) + 2 opzionali + 1 commerciale sospesa. Minimo **24 inclusa #112 / 23 dopo merge**, di cui 5 dipendenti da fattori esterni; +1 solo se FU-98-B2 rientra nel perimetro, a parte gli opzionali. Non è un totale definitivo: B7, HARD-FINAL e altre righe con granularità aperta possono richiedere più di una PR. Nessun merge o nuovo ordine di sviluppo implicito.


## Ricalcolo proposto da DOC-FUNCTIONAL

Il conteggio precedente è storico. 23 unità minime includevano DOC-FUNCTIONAL. Sottraendo questa PR dopo il suo eventuale merge e aggiungendo i tre split verificabili, il minimo proposto diventa **25 PR dopo DOC-FUNCTIONAL** (26 incl. ancora #114); la decisione resta del proprietario. Non contare FU-98-B2 se non qualificata, né rami di audit/CLAUDE.md/#89. Non contare le 26 schede come nuove PR. Carte di #2 nella [crosswalk](DOC_FUNCTIONAL_GITHUB_AND_CARDS.md).

| Righe in precedenza ≥1 | Stima proposta e confine |
|---|---|
| FU-98-B7 | 2: registry e discovery; FU-98-B7-PROJECTION separata per filtri/proiezioni consentiti emersi dal registro B (F01/M02/M16). |
| C111-INDEP / R104 | 1 ciascuna per adapter dati e normalizzazione della propria venue; nessun ordine aggiunto. R103 governa congiuntamente recovery e H24. |
| R103 | 2: ingestione e contratti dati; R103-RECOVERY separata per checkpoint, epoca, gap, stale, continuità H24 (M09). |
| C111-OWNSIM / R101 | 1 ciascuna come minimo: simulazione PAPER e strategie/replay. Nessuna certificazione SIM si compra o si trasferisce. |
| U-98-INSTALL | 2: installazione/permessi; U-98-HOST-RECOVERY separata per migrazione, assenza split-brain e rollback (F02/M17). |
| HARD-FINAL | 1 campagna minima riferita a candidato immutabile; non include funzionalità mancanti né è una ripetizione automatica delle 24 attestazioni. |

Sono unità perimetralmente distinte e collegabili, non promesse di quello specifico numero di commit o PR definitive. L'audit commenti e la qualificazione campo per campo possono cambiare la stima.

## Tranche 6 · Kalshi tokenizzato e congelamento sviluppo

[R104, confini wallet e capacità per canale](KALSHI_AND_WALLET_INDEPENDENCE.md) riconcilia #104/#113 M07–M08/M18 senza duplicare le schede. R104 obbligatoria nella proposta per REST/WS/DEMO documentati, indipendente dall'esecuzione tokenizzata. La scheda condizionata **R104-TOKEN-LEGACY** fuori dal minimo richiede disponibilità verificabile del singolo prodotto e decisione owner; il raggiungimento del catalogo non certifica vendita/riscossione. Totale minimo provvisorio ancora 25 dopo #114; +1 solo se questa scheda viene approvata, oltre alle altre voci condizionate già indicate. Il totale univoco sarà determinato alla fine della riconciliazione.

Subito eseguibile ora: **solo DOC-FUNCTIONAL**, incluse letture pubbliche qualificate e analisi. Dopo i gate, il merge, la CI su main e il rapporto, le unità nell’ordine e nel perimetro invariati approvati il 20/12 procedono una alla volta senza un nuovo assenso. Eventuali cambi sostanziali richiedono decisione esplicita; le autorizzazioni specifiche non sono sostituite. Fonte: [decisione del 20/12](E_OWNER_DECISION_20261220.md). Separare obbligatorie tecniche, opzionali, certificazioni, provider-dependent e decisioni owner. Nessun mandato futuro è implicato nel merge della #114.

La [matrice delle dipendenze e continuità](EXTERNAL_DEPENDENCIES_PROVIDER_CONTINUITY_MATRIX.md) riconcilia #2/#77/#88/#97/#98/#101/#102/#103/#104/#111/#113. Le nuove dipendenze documentate (relay, indicizzazione, RPC, custody, feed) non aggiungono da sole PR: C111-AVAIL pubblica lo stato per capacità; C111-INDEP e R104 separano i provider dati; MP-LEDGER e C111-RESTORE isolano la contabilità e la ripresa. NON si assume un nuovo relay in sostituzione di quello usato da Simmer. Stima provvisoria invariata; il conteggio definitivo attende copertura integrale nella #114.

## #115 — SX Bet e alternativa SX BET FIRST (in ingresso, non approvata)

Vedi [ricezione per requisito SX01–SX11](SX_BET_REQUIREMENT_INTAKE.md). Riuso: MP-CORE per selezione provider/rete esplicita, MP-LEDGER per contabilità, R103/R103-RECOVERY per WS e recupero, R101 e C111-OWNSIM per strategie e modelli, U-98-INSTALL/FU-98-A/HRM-05 per MCP, accesso e prove client. Conservare tutte le righe relative a Simmer, Polymarket e Kalshi.

Delta da quantificare dopo audit: SX-V3-READ (REST/metadata/catalogo/book e tariffe), SX-V3-ORDER (ciclo singole e riconciliazione), SX-SAFE (permessi, custodia e dipendenze), SX-RFQ (multiple e parità UI/API), SX-MCP (mappatura e proiezioni) e SX-TORONTO-CERT (gate integrato segregato, autorizzato in futuro). Sono **aree candidate, non sei PR aggiuntive accertate**: la matrice determinerà separazione, assorbimenti, disponibilità e dipendenze. Non modificare per ora le quantità E né il mandato solo documentale.

### Riscontro SX4: confini di ambiente, token e collector

La [matrice Toronto/auth/realtime](SX_BET_TORONTO_AUTH_REALTIME.md) assegna la separazione profilo e credenziali a MP-CORE/SX-V3-READ/SX-SAFE, e i circuiti di recovery a R103/R103-RECOVERY con adattamento SX. SX-MCP eredita un confine capability per scope, non una scorciatoia rispetto al provider; SX-TORONTO-CERT verifica l'assenza di traffico cross-environment, le ricevute e il comportamento nei gap. I canali RFQ non garantiscono recupero; test comuni di recovery non coprono automaticamente questa capacità. Nessun nuovo totale E in questa tranche.

### Riscontro SX5: mercati ed esposizione

SX-V3-READ include [i 60 tipi catalogati e le anomalie di contratto](SX_BET_MARKETS_POSITION_LIFECYCLE.md); non è un censimento mercati accessibili. SX-V3-ORDER e MP-LEDGER separano copertura sul lato opposto da cashout nativo e riconciliano quarter-line padre/figli. Il dutching SX non è prioritario, ma il componente multiprovider resta. Nessun cambiamento del totale E.

### Riscontro SX8: percorsi main e MCP

Il [crosswalk SX8](SX_BET_MAIN_MCP_CROSSWALK.csv) assegna i 60 contratti pin ai candidati E esistenti, con gateway SX-MCP condiviso e separazione della continuità del provider. Non è una decisione sulla scomposizione finale o un via libera per sviluppare. Nessun incremento del totale.

### Delta supporto 19/12

[SUP-1…6 e criteri](SIMMER_SUPPORT_20261219_DELTA.md): fonte attribuita al provider tramite #88, non prova runtime. Conservare limiti per venue e stati HARD REAL esistenti. Nessuna operazione o nuova autorizzazione.

### Preferenza d’ordine aggiornata dal proprietario, 19/12 11:47 CET

Valutare come variante principale **infrastruttura condivisa → SX Bet (Toronto) → Simmer ($SIM) → Kalshi (Demo; tokenizzato separato) → Polymarket diretto**. La sequenza era inizialmente una preferenza; il proprietario l’ha approvata il 20/12 per il perimetro invariato e subordinatamente ai gate. Non rinviare i prerequisiti comuni o il simulatore necessario a test indipendenti, non degradare gli altri provider e non dedurre il blocco automatico della fase successiva da una certificazione condizionata. Ricalcolare il totale solo dopo dipendenze, perimetri e prove applicabili. Nessuna autorizzazione a sviluppare o usare ambienti/credenziali.

### Riscontro SX30: confini di prodotto e permessi

La [matrice di recepimento #115](SX_BET_REQUIREMENT_INTAKE.md) qualifica esplicitamente le capacità UI che non possono ancora diventare tool. Correggere la classificazione finale di `setUserPrivacyV3` e `createPartnerUser`: tali POST sono mutativi e non devono entrare nei criteri di accettazione o permessi di una scheda sola lettura solo perché ereditano il candidato SX-V3-READ nella matrice statica. Partner non è prerequisito di Toronto personale. Non determinato se servano nuove PR: assegnare proprietario e confine nel piano deduplicato. Non far dipendere la certificazione delle singole dalla prova di creazione RFQ lato bettor.

### Riscontro OA-4: operazioni Simmer non CALLABLE

[Matrice delle 64 operazioni](OPENAPI_NONCALLABLE_GAPS.csv) aggancia i candidati E senza modificare il totale: separare contratto/deny, fixture, policy, entitlement e indisponibilità. Le scelte owner su wallet, lifecycle, funzioni commerciali e dipendenze tokenizzate non diventano lavori obbligatori solo perché censite. In particolare i rimandi Kalshi intermediato non condizionano R104 Demo diretto e il local expire non è prova di cancellazione Simmer SIM.


### Gate di accesso per client: prerequisito distinto dal server (19 dicembre 2026)

Una VPS installabile (`U-98-INSTALL`) non certifica un client. Separare prova MCP generica (`FU-98-A`), prova di accesso su ogni superficie (`HRM-05`), strumenti SX (`SX-MCP`) e prova delle sole operazioni Toronto autorizzate (`SX-TORONTO-CERT`). Questi sono candidati già esistenti, non nuove PR.

| Superficie | Riscontro documentale | Criterio di accettazione futuro, non eseguito |
|---|---|---|
| Claude web | [Anthropic remote MCP](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp): Free include un connettore custom. Connessione remota lato cloud con HTTPS 443 secondo guide per accesso pubblico. | Candidato iniziale senza upgrade. Verificare slot, connessione autenticata, discovery e chiamata di sola lettura su workspace/account autorizzato; non dedurre autorizzazione Toronto. |
| Claude Android | [Anthropic connettori](https://support.claude.com/en/articles/11176164-use-connectors-to-extend-claude-s-capabilities): installazione mobile in beta, web/desktop percorsi principali per il custom. | Separare aggiunta da Android dall’uso in app del connettore configurato altrove. Evidenza autonoma su build/versione, autenticazione, tool concreto. |
| ChatGPT web | [OpenAI Help](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt): custom MCP completo documentato per Business ed Enterprise/Edu su web, con autorizzazioni specifiche. | Non promettere disponibilità su piano personale. Registrare piano/superficie/permessi prima della prova; nessun acquisto o cambio piano previsto. |
| ChatGPT Android | La stessa guida OpenAI indica che collegare un server custom è limitato al web. | Non assimilare browser web da Android all’app nativa, né dedurre uso di un connettore già configurato. Questa superficie resta non verificata; non farne un prerequisito del server o di Claude. |

La readiness del server può precedere questi gate, ma non basta a dire «Toronto utilizzabile in ChatGPT e Claude». Lo stato per ognuno è documentale. Nessuna installazione, account o chiamata a Toronto in questa fase.

### INT-1 — riuso portabilità e trasporti esistenti

[Controllo bidirezionale](INTERNAL_RUNTIME_REVERSE_TRACE_INT1.md): riusare l’installatore offline e i quattro entrypoint; non conteggiare le unità Linux, Windows e Docker come servizio remoto H24 qualificato. U-98-INSTALL copre avvio/installazione, U-98-HOST-RECOVERY il mantenimento dello stato e il rollback; FU-98-A scoperta/invocazione di protocollo; HRM-05 verifica per client. DEMO-SIM-RELEASE riusa le evidenze 102-C senza raddoppiare la prova operativa. Nessuna unità additiva.

### INT-2 — proprietà primaria fra strategia, ledger e collector

[Controllo bidirezionale](INTERNAL_STRATEGY_LEDGER_COLLECTOR_INT2.md): MP-LEDGER possiede movimenti/attribuzione; R101 il ciclo dichiarativo e runtime strategia; C111-OWNSIM matching e regole PAPER; R103 la distribuzione osservazioni, R103-RECOVERY le garanzie di ripresa e C111-INDEP il solo adattatore dati Polymarket. 102-C conserva l'evidenza autentica Simmer separata dai test sulla persistenza o sul motore. I candidati sono già presenti; questo raccordo non aggiunge unità.

### E-DAG1 — sequenza proposta e conteggio verificabile

La [vista candidate](E_EXECUTION_DAG_CANDIDATE.md) distingue 27 unità base e 12 esterne previste, per 39 proposte, più 5 condizionali e COMM-89 non stimabile. La numerazione della vista non rimpiazza ancora le ID del registro E; destinazioni e traguardi vanno verificati contro tutte le lacune prima della revisione finale. Nessuna autorizzazione.

### E-COV1 — tracciabilità inversa del piano candidato

[Registro primario per riferimento](E_REQUIREMENT_PRIMARY_ASSIGNMENT.md): deduplica il conteggio, non cancella le fonti. Confermati i riferimenti di sette famiglie; nessun PASS HARD REAL trasferito. Servono verifica delle capacità fuori OAS e riscontro indipendente per chiudere.

### E-COV2 — superfici e dipendenze fuori OpenAPI

[177 riferimenti](E_SURFACE_AND_DEPENDENCY_ASSIGNMENT.md) con responsabilità primaria, inclusi registry C, MCP nativo e feed SX. Catalogo di trasporti e capacità, non conteggio aggiuntivo di PR.

### E-COV3 — SDK fissato, non sinonimo di 223 tool

[Inventario e responsabilità SDK](E_PINNED_SDK_ASSIGNMENT.md): mantenere storico separato, 13 binding di lettura protetti su main e operazioni della corsia SIM soggette a 102-C. I simboli locali o interni non estendono automaticamente il gateway.
