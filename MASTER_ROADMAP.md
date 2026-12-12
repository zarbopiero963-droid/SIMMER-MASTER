# SIMMER MASTER · MASTER ROADMAP V3

## Configurabilità trasversale

Il requisito trasversale della [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7603178837) si applica a tutte le 26 schede. Vedi la [politica operativa](docs/SIM_CONFIGURATION_POLICY.md): per ogni capacità distinguere scelta esplicita, parametri utente, entitlement del provider e stato di qualifica. Nessuna modalità implicita, LIVE OFF e nessuna promozione da fixture a prova autentica.

> **Nota operativa vigente.** Per sviluppo sequenziale, integrazioni nel solo ramo di sviluppo e rinvio del collaudo esterno e dell’audit indipendente, si applicano le [decisioni attive](MASTER_DECISIONI_DEL_PROPRIETARIO.md) e lo [stato operativo della MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2). Le disposizioni storiche riportate sotto non prevalgono. La baseline congelata al commit `8e0078ab90310c6bcb4ac3f9d722b2bad818f95b` resta immutata.

> **Addendum V3.1 vigente: [SM-DEC-0001 · Pro e wallet gestito](MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0001--simmer-pro-e-wallet-gestito)**. La configurazione iniziale usa SIM e prende Simmer Pro con wallet gestito condiviso come profilo di riferimento, non come abbonamento già attivo. I requisiti di contabilità, riserva concorrente, riconciliazione e matrice Free/Pro/Elite sono obbligatori senza eliminare o rinviare nessuna delle 26 PR. PR19–PR26 restano integrali; wallet privati/esterni/dedicati, chiavi o firma autonoma e sole capacità Elite sono OFF di default. LIVE OFF fino a certificazione finale e autorizzazione esplicita. Per operatività di sviluppo e prove esterne differite vale la decisione successiva del proprietario documentata nella [MASTER ISSUE #2](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/2#issuecomment-7388126481). Zero spese o depositi.

**Proposta documentale; nessuna PR applicativa, registrazione, installazione, chiamata Simmer, spesa o attivazione autorizzata qui.** V3 sostituisce la sequenza proposta dalla V2, senza riassegnare numeri già discussi. Ogni ID è una futura PR, non un numero GitHub assegnato. Il percorso principale è sviluppare e verificare **Simmer autentico in modalità SIM, non un simulatore che sostituisce Simmer**. Le prove autentiche precedono il rilascio, a livello di singola capacità e progressivamente dalla prima integrazione. Fixture/local replay sono strumenti complementari e non attestano parità provider.

## Piani, quote e stati

Fonti: [API Overview e quote per chiave](https://docs.simmer.markets/api/overview), [FAQ piani](https://docs.simmer.markets/faq), [MCP tools pubblici e protetti](https://docs.simmer.markets/plugins/mcp-tools), [SDK ufficiale e side effect](https://github.com/SpartanLabsXyz/simmer-sdk), [venue SIM](https://docs.simmer.markets/venues), [indice provider](https://docs.simmer.markets/llms.txt). I valori documentali non rappresentano misure sull’account. Risolvere eventuali discrepanze tra pagine con il valore più prudente, poi verificare quota/scope effettivi via `agents/me` se autorizzati.

- **F/P/E** = Free / Pro ($19/mese documentati) / Elite ($49/mese documentati); Free a costo abbonamento zero. Costo incrementale autorizzato **€0 in ogni PR**. Nessun acquisto, upgrade, x402 o SaaS/runner a pagamento. I limiti si intendono richieste/minuto per chiave salvo indicazione. Le quote REST non provano entitlement dei tool MCP protetti. Regole n.d. richiedono verifica; non estrapolare.
- **Locale**: uso interno senza piano/quote Simmer e senza costo incrementale; non sostituisce un'integrazione autentica.
- **Evidenza per capacità**: `DOCUMENTED_ONLY`, `PASS_FIXTURE`, `PASS_AUTHENTIC_READ`, `PASS_AUTHENTIC_SIM`, `NOT_RUN`, `FAIL`, `BLOCKED_AUTHORIZATION`, `BLOCKED_PLAN`, `BLOCKED_PROVIDER_CONTRACT`, `OUT_OF_SCOPE`. Mantenere separati esiti autentici, fixture e compatibilità documentata.
- **Gate autentici**: read-only autorizzato per identità/scope; mutazioni provider solo previa autorizzazione esplicita, account SIM isolato e attestato, niente credenziali reali o wallet, quote e budget SIM, verifica pre/post. Un test per ogni capacità subito nella PR che la introduce, non per la prima volta in PR18. Se manca autorizzazione/piano/contratto il gate resta bloccato; real-money sempre escluso in questo percorso. PR possono restare draft con codice futuro verificato offline senza alcuna certificazione operativa.

## Fasi e criteri per PR

| ID · dipendenze | Operazioni e perimetro | Minimo piano F/P/E, quote e blocchi | FAST · HARD · autentico · rollback |
|---|---|---|---|
| PR01 · — | **Policy/contratti**: capability registry; modalità, scope, prove; contratto monetario $SIM; divieto reale | Locale; capacità reali documentate separatamente ma non eseguibili | FAST schema/policy · HARD zero scritture e zero rete negata · autentico N/A · ripristino del registro, boot fail-closed |
| PR02 · 01 | **REST + gateway MCP minimale STDIO e servizio Atlas H24 via GitHub**: health, catalogo pubblico ove documentato, identità/quote. Contratti minimi e smoke reale Atlas/OpenClaw dal primo trasporto; READY_FOR_ATLAS, coda persistente, commento da evidenze e invalidazione al cambio SHA. | Salute pubblica senza quota documentata; API Bearer F/P/E, generica 30/90/300 salvo endpoint; minimo Free con scope per dati account | FAST parsing/timeout · HARD paginazione/redirect senza bearer · OpenClaw invoca il nostro `sm_get_health` e, se autorizzato, `sm_agent_status`; REST e SDK sono verifiche complementari · rollback launcher e cache |
| PR03 · 01/02 | **SDK parity**: parità operazione per operazione e pin del Python SDK; niente fallback silenzioso | F/P/E come REST sottostante per operazione; nessuna quota SDK distinta provata; auth necessaria | FAST mapping/stati · HARD guardia contro side effect al costruttore · prova autentica in lettura SDK e REST su stesso input · revert al pin precedente |
| PR04 · 02/03 | **Catalogo mercati/sport/prezzi/storico/import**: discovery, evento, tipi e copertura reale sport (Correct Score, 1X2, totals se esistenti), snapshot, storico, verifica import esistente e import autenticato isolato | Mercati F/P/E 60/180/600; generico storico 30/90/300 salvo eccezioni; import 6/18/60 e 10/100/250 giorno (discrepanze endpoint da annotare); disponibilità sport non dedotta dalla quota | FAST mapping outcome e precisioni · HARD buchi, duplicati e scadenza · autentico letture per sport e import soltanto con consenso writers/isolamento; altrimenti blocked · conservare snapshot precedente, non ripetere l’import alla cieca |
| PR05 · 01–04 | **Storage durabile/idempotenza/recovery**: ledger, checkpoint, audit/reconciliation, ambiguità dopo timeout | Locale; se si rilegge provider consumare quote di PR02/04 | FAST chiavi e migrazioni · HARD kill durante commit e restore verificato · autentico rilettura autorizzata dello snapshot sorgente, nessuna scrittura aggiunta · rollback a schema compatibile + snapshot verificato |
| PR06 · 03–05 | **SIM provider preview e BUY/SELL + stake**: YES/NO distinti, importi e share, preview senza esecuzione, acquisto/vendita SIM autentici, verifica ricevuta | SIM Free documentato; trade F/P/E 60/180/600, default acquisti/giorno 50/500/illimitati, cooldown Free SIM 120 s/lato; cap documentati 500 per operazione e 2.000 per mercato in SIM; preview/quote da verificare separatamente | FAST schema/precisione, zero venue non-SIM · HARD timeout ambiguo, idempotenza e no invio implicito da preview · OpenClaw invoca `sm_sim_order`; prova minima BUY+SELL SIM autorizzata, riconciliare · stop/no retry senza riconciliazione, non compensare automaticamente |
| PR07 · 06 | **Portafoglio/cashout/settlement**: saldo/posizioni, cashout parziale o totale tramite uscita SIM se supportata, mercato risolto e payout virtuale | Posizioni F/P/E 12/36/120; portafoglio 6/18/60; uscite quota trade PR06. Cashout nativo, settlement temporale e payout da provare; riscatto reale separato PR13 | FAST esposizione/residui · HARD zero-fill/partial/full, doppio settlement e annullo · prove autentiche per letture e uscite, osservazione settlement se finestra disponibile; nessuna certificazione nativa per analogia · ripristino ledger e confronto provider |
| PR08 · 04/06/07 | **Correct Score/dutching componibile**: esiti disgiunti, Others, quote/liquidità/fee, allocazione stake, nessuna promessa di atomica o rendimento | Calcolo locale; autenticità catalogo/quote PR04, esecuzione SIM PR06; senza mercato sportivo e copertura effettivi bloccato | FAST arrotondamento e copertura · HARD snapshot stantio, invalidazioni e rischio fill di una sola gamba · autentico verifica dati/esiti e percorso SIM autorizzato se fattibile · annullare preview, riconciliare gambe prima di retry |
| PR09 · 06/07 | **Ordini/TIF/batch**: limit, cancel/replace, FOK/FAK/GTC/GTD, bulk, semantica atomica/best effort | Batch API F/P/E 2/6/20; atomicità Elite documentata non provata per SIM; CLOB SIM nativo `BLOCKED_PROVIDER_CONTRACT` finché non comprovato; non qualificare parità usando fixture | FAST idempotenza e fill · HARD cancel/fill race, scadenza e rollback batch · test autentico di ogni capacità SIM documentata/consentita, altre fixture/blocked · riconciliare per riga e nessun ripristino RMW upstream alla cieca |
| PR10 · 06/07/09 | **Rischio/SL-TP**: lettura soglie/alert, eventuale scrittura SIM separata; trigger non garantisce fill | Endpoints specifici da verificare F/P/E, generica 30/90/300 ove applicabile. Native SIM SL/TP `BLOCKED_PROVIDER_CONTRACT` se non risulta; nessun monitor reale | FAST soglie, budget e kill switch · HARD trigger simultanei, dati stantii e side effects SDK · autentico scope SIM, osservare/notificare; write solo autorizzata e isolata · disattivare regole test con consenso e riconciliare effetti |
| PR11 · 04/05/10 | **Alert/webhook/eventi/WS**: letture alert, webhook firmati se supportati, stream interno e fallback dichiarato | Letture/scritture F/P/E e quote per endpoint da provare; WS nativo senza URL/schema/scope/quote `BLOCKED_PROVIDER_CONTRACT`; stream interno locale | FAST schema/event ID · HARD gap, firma e replay, reconnect/backpressure · autentico alert/contratto webhook solo con account/endpoint autorizzati, nessuna esposizione automatica · ripristino checkpoint, provisioning/revoca separati |
| PR12 · 06–11 | **Multi-agent/multi-strategy**: segregazione SIM e attribution, budget e conflitti, account/strategy isolation | F/P/E 1/10/20 agenti documentati; multi-agent provider minimo Pro se servono più di uno, `BLOCKED_PLAN` se piano insufficiente; non creare account; in locale nessun piano | FAST chiavi e quote per agente · HARD due namespace e concorrenza · autentico solo agenti già autorizzati, tracciare per-key · disabilitare agente, non cancellare ledger né registrare nuovi agenti |
| PR13 · 06/07/12 | **Policy comune per capacità finanziarie sottoposte a gate**: threat model, ruoli, opt-in specifici, scope, prove sicure; non implementa né sostituisce il flusso finanziario. | Nessun nuovo piano o spesa. PR19–26 dettagliano moduli e piani per capacità. | FAST/HARD di negazione; nessuna prova autentica con wallet reale; approvazioni distinte per ciascuna successiva tranche. |
| PR14 · 04/05/08–12 | **Toolkit locale/backtest/replay**: versioni dati, strategia fornita dall'utente, virtual fills, niente pronostici | Locale; quote catalogo/storico applicano solo a eventuale acquisizione autorizzata; non inferire parità nativa da replay | FAST determinismo · HARD qualità dati e parità di replay dopo kill · confronto con campione reale in sola lettura ove autorizzato, non `PASS_AUTHENTIC_SIM` · restore snapshot/dataset |
| PR15 · 01–14 | **Consolidamento gateway MCP e STDIO**: estensione del gateway introdotto in PR02, catalogo, discovery, schema e privilegi tool, launcher | Locale; [tool Simmer](https://docs.simmer.markets/plugins/mcp-tools) pubblici senza chiave (browse/leaderboard), data query documentate Pro+chiave, Elite/quota specifica da verificare; niente passthrough | FAST schema e allowlist · HARD avvio/terminazione, env e stdout · smoke MCP su autentica lettura e SIM solo se già autorizzato, documentare tool per tool · rollback tool registry/launcher |
| PR16 · 15 | **Streamable HTTP e client reali**: ChatGPT, Codex, Claude, OpenClaw, Hermes e altri provati per versione | Costo incrementale €0; ChatGPT custom full/documentato Business/Enterprise/Edu web, Plus/mobile non provati; nessun tunnel/hosting/upgrade automatizzato; quote strumenti passano ai gate PR15 | FAST OAuth/session/Origin · HARD test per client, auth failure e isolamento · prova con lettura Simmer autentica autorizzata e nessun effetto reale, mock distinto · rollback transport/sessione e nessuna nuova esposizione |
| PR17 · 05/11/15/16 | **Operatività H24, Linux/Windows/Docker**: modalità SIM/lettura, osservabilità, kill switch, restart e rollout/rollback | Locale nei test; quote Simmer applicano in regime H24 e sono condivise per chiave, nessun costo/deploy non autorizzato | FAST configurazione e servizio · HARD smoke per piattaforma, rinunce, spegnimento, riavvio e restore · soak autentico nel solo perimetro autorizzato senza ordini periodici live · kill switch, snapshot e revert versione |
| PR18 · 01–17 | **Benchmark, audit indipendente e release evidence**: aggrega prove già prodotte, incertezze e incident response | Locale per benchmark; riepilogo entitlement per capacità e scope; nessuna release/merge automatico | FAST manifest e diff · HARD benchmark riproducibile, regressioni e rollback · rieseguire campione autentico autorizzato, **non** prima prova autentica · revert release pianificato e conservazione evidenze |

| PR19 · 13 | Identità/registro wallet multi-agent | Elite documentato per wallet per agente; permessi e quote da provare | Deduplica e segregazione; letture approvate soltanto; rollback stato isolato |
| PR20 · 13/19 | Link, import, rotazione credenziali e deposit wallet | Piano per modalità da accertare; nessun costo approvato | Mock/sandbox riconosciuta; vietati wallet/passaggi finanziari reali; revoca autorizzata |
| PR21 · 13/20 | Approvals, firme vincolate e revisione transazione | Piano e costi rete da verificare; nessuna spesa | Fixture e catene di test autorizzate; niente firma generica; stop e preservare ricevute |
| PR22 · 07/19 | Letture wallet, P&L e reward | Elite per wallet per agente documentato; scope letture e reward distinti | Lettura autentica solo autorizzata; riconcilia osservazioni senza effetto |
| PR23 · 07/20/21 | Settlement verificabile, redemption e auto-redemption | Redeem REST 20/60/200 rpm da guida; dipende da venue/piano | Replay/fixture o SIM supportata e autorizzata; nessun riscatto reale |
| PR24 · 04/09/20/21 | Combo catalogo, preview e ciclo ordini condizionato | Piano e quote da confermare per superficie | Esiti e prezzo noti; nessun invio reale; rollback locale e riconciliazione |
| PR25 · 04/09/20/21 | Adattatori specifici venue, incluso Kalshi e Hyperliquid | Accesso e quota per venue/modalità non confermati | Verifica separata catalogo pubblico/SDK e contratto; nessuna conclusione LIVE |
| PR26 · 13/19–25 | Gateway vincolato, revisione dell’intento e ricevute | Piano non equivale a permesso; nessun acquisto e spesa 0 | Sandbox/fixture e zero transazioni reali; azioni finanziarie riservate restano a cura del proprietario |

## Criterio di completamento

Un [ciclo SIM autentico BUY/SELL via SIMMER MASTER MCP](docs/SIM_CONFIGURATION_POLICY.md#criterio-di-rilascio-demo-sim-autentico) con saldo, posizioni e registro del provider riconciliati è un criterio obbligatorio per chiudere il rilascio. Se non è disponibile nelle condizioni autorizzate, il rilascio resta aperto e le attività indipendenti proseguono.

Per ogni operazione registrare SHA, upstream/documentazione, account anonimizzato, modalità, venue, data UTC, operazioni e quota osservate, esiti e log redatti, fingerprint dell’evidenza, difetti e piano di rollback. Passa solo il perimetro realmente provato. Prima di proporre merge o attivazione: approvazione iniziale della roadmap, audit indipendente positivo e test FAST/HARD ripetibili, prova autentica già svolta per ciascuna capacità provider attivabile, accettazione esplicita di eventuali scope esclusi. Nessun merge, installazione, esecuzione H24 o sviluppo corrente. GitHub unico archivio ufficiale, senza interferenze con FUTODDS o BETWATCH.

## Copertura integrale come obiettivo, non come risultato dichiarato

La [FULL_COVERAGE_MATRIX.csv](FULL_COVERAGE_MATRIX.csv) è il registro di tracciabilità: il denominatore è l'inventario versionato di tutte le capacità e superfici provider, non il sottoinsieme praticabile oggi con Free/SIM. Ogni riga deve avere categoria, fonte, PR responsabile e criterio di prova; una riga di supporto può essere raggruppata o diagnostica anziché una tool o PR autonoma. I gate economici, contrattuali, di autorizzazione, wallet e reale non eliminano righe: restano visibili con stato, ragione, prerequisiti e passaggio futuro condizionato. Il percorso corrente copre questi ultimi casi documentalmente e non li attiva. Riportare separatamente copertura inventariale (righe mappate/totale), evidenza autentica SIM/read (per superficie e denominatore dichiarato) e blocchi; non dedurre 100% operativo dal 100% mappato.

Il report PR18 pubblica **quattro metriche indipendenti**, ciascuna con conteggi e baseline SHA: (1) documenti con match fonte/snapshot ÷ documenti totali inventariati; (2) capacità tracciate alla PR/prova ÷ elementi eleggibili della baseline, inclusi quelli condizionati; (3) capacità implementate ÷ capacità tecnicamente esponibili; (4) capacità certificate HARD ÷ capacità effettivamente testabili. Una riga può contribuire alla (2) ma non alle (3)–(4). I denominatori ignoti (o zero), le lacune di fonte e le capacità bloccate si espongono a parte, senza percentuali fittizie né rimozioni silenziose. Evidenze HARD fixture e autentiche rimangono distinguibili.

**Proposta controllo deriva upstream (PR18):** confrontare manifest baseline con uno snapshot successivo di documenti/REST, contratto SDK, MCP, fonti sul piano e sui limiti, e contratto WS se pubblicato. Salvare manifest prima/dopo, versioni, fonti e SHA-256; produrre diff classificato (nuovo/rimosso/modificato; schema, quota, prezzo, auth o semantica), impatto sulle capability/PR e casi HARD da rieseguire. Una divergenza diventa finding revisionabile, non aggiorna automaticamente piani, dipendenze, endpoint, fiducia del contratto o autorizzazioni. Nessuna schedulazione o attivazione adesso. La PR18 riguarda il rilascio del perimetro SIM approvato e la deriva; non chiude i gate PR19–26.


## Schede esecutive e gate OpenClaw
- [Indice PR](roadmap/pr_specs/README.md): 26 schede, strumenti e prove richieste; [sequenza esecutiva](roadmap/DELIVERY_SEQUENCE.md).
- [Contratti proposti](contracts/mcp/README.md): contratti del nostro MCP, distinti dai payload Simmer.
- [Collaudo Atlas su PrimeClaws](tests/openclaw/QUALIFICATION_PLAN.md): installazione futura soltanto sul commit autorizzato, smoke realmente da OpenClaw e verifica indipendente REST/SDK. `NOT_RUN` non è PASS.
- [Tranche condizionate](FUTURE_IMPLEMENTATION_PLAN.md), [115 associazioni](FUTURE_CAPABILITY_ASSIGNMENTS.csv), [94 revisioni LOCALE](LOCAL_CLASSIFICATION_REVIEW.csv), [registro canonico](CANONICAL_CAPABILITIES.csv).

Ogni futura PR aggiorna la matrice, il registro canonico, i contratti e le evidenze versionate in GitHub; i quattro indicatori sono ricalcolati sullo stesso snapshot. Dopo l’approvazione iniziale, Dot unisce autonomamente soltanto gli SHA con tutti i gate obbligatori PASS e procede alle successive PR. In presenza di un blocco, prosegue sulle PR indipendenti quando consentito.

[Governance autonoma](roadmap/GOVERNANCE.md) · [Handoff automatico Dot–Atlas (PR02)](tests/openclaw/GITHUB_HANDOFF_SPEC.md). Nessuna attività o merge prima dell’approvazione iniziale.

## Chiusura audit documentale V3

- I [137 riesami output](contracts/mcp/OUTPUT_REVIEW.csv) distinguono payload in linea, proiezioni e recupero tipizzato. I contratti con schema remoto non accertato sono bloccati per l’esposizione, non completati per analogia.
- La PR02 deve qualificare [otto check e regole GitHub](MERGE_PROTECTION_PR02.md) e il [revisore H24 indipendente](tests/openclaw/INDEPENDENT_AUDIT_HANDOFF.md). [Situazione effettiva](VERIFICATION_PR02.md): branch non protetti, ruleset privato con entitlement bloccato; pubblicazione check del revisore non dimostrata.
- Nessun merge autonomo se GitHub non applica i gate o manca l’attestazione indipendente sullo SHA/merge ref esatto. Nessun acquisto e nessuna modifica alle impostazioni durante la revisione.

## Correzione documentale V3.1

Le 26 PR e le 102 dipendenze restano invariate. Il gateway PR02 è read-only e la diagnostica senza rete è ricondotta a PR14. I suggerimenti TIF PR09 sono contributi separati: PR06 resta owner del contratto SIM di base, non supporta TIF/CLOB nativo per analogia. Il [rapporto prima/dopo](V31_CORRECTIVE_AUDIT.md) distingue correzioni documentali, cronologia pubblica e gate operativi ancora non attivi.


## Estensione operativa SM-DEC-0008 · MCP remoto e integrazione ChatGPT

Estensione permanente ([registro owner](MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0008--mcp-remoto-e-integrazione-chatgpt)), valida sul ramo di sviluppo. Non sostituisce e non modifica la baseline V3.1 congelata.

[Criteri di accettazione e casi HRM-01–HRM-24](roadmap/HARD_REAL_MCP.md). I 24 casi sono inizialmente tutti NOT_RUN. La PR26 apre il consolidamento; la certificazione non scatta dal solo merge.

### 1. Obiettivo operativo

SIMMER MASTER dovrà essere installabile sulla VPS Atlas/PrimeClaws e utilizzabile direttamente da ChatGPT tramite MCP remoto, senza necessità di interagire con la chat OpenClaw.

Il software dovrà funzionare autonomamente H24 anche quando ChatGPT è chiuso.

### 2. Compatibilità dei client

Prevedere e verificare la compatibilità con:

- ChatGPT.
- OpenClaw.
- Claude.
- Codex.
- Client MCP standard.
- Applicazioni Python esterne.

Verificare la documentazione ufficiale aggiornata, i piani richiesti e le limitazioni effettive di ciascun client.

### 3. Infrastruttura MCP

Implementare e completare:

- MCP STDIO.
- MCP Streamable HTTP remoto.
- HTTPS e certificati TLS.
- Autenticazione sicura compatibile con i client.
- OAuth dove richiesto.
- Autorizzazioni granulari per strumento.
- Separazione READ, SIM e LIVE.
- Revoca degli accessi.
- Protezione delle credenziali.
- Gestione delle connessioni concorrenti.
- Rate limiting.
- Logging e audit trail.
- Persistenza e recovery automatico.
- Avvio automatico dopo riavvio VPS.
- Aggiornamento controllato da GitHub e rollback.

Non esporre pubblicamente endpoint privi di autenticazione.

### 4. HARD REAL TEST

Aggiungere una suite permanente HARD_REAL_MCP, distinta dai test sintetici e dalle fixture.

Collaudare realmente:

1. Installazione del software su Atlas.
2. Avvio del server MCP remoto.
3. Connessione HTTPS da un client esterno.
4. Autenticazione e autorizzazioni.
5. Collegamento autentico da ChatGPT, se supportato dal piano disponibile.
6. Collegamento autentico da OpenClaw.
7. Discovery degli strumenti MCP.
8. Invocazione effettiva degli strumenti autorizzati.
9. Letture autentiche dal provider Simmer.
10. Parità MCP, REST API e SDK Python.
11. Operazioni SIM autentiche, previa autorizzazione specifica.
12. Accessi concorrenti da client differenti.
13. Prevenzione delle operazioni duplicate.
14. Isolamento tra agenti e strategie.
15. Interruzione improvvisa del processo.
16. Riavvio e ripristino automatico.
17. Revoca delle autorizzazioni durante una sessione.
18. Disconnessione e riconnessione dei client.
19. Funzionamento autonomo senza ChatGPT connesso.
20. Collaudo continuativo H24 per almeno 24 ore.
21. Aggiornamento software e rollback.
22. Misurazione latenza p50, p95 e p99.
23. Misurazione CPU, RAM e stabilità.
24. Verifica dell'impossibilità di effettuare trading LIVE non autorizzato.

### 5. Criteri di certificazione

Ogni test deve riportare:

- Commit SHA esatto.
- Client e versione.
- Ambiente di esecuzione.
- Risultato atteso ed effettivo.
- Evidenza verificabile.
- Provenienza autentica o sintetica.
- Latenza.
- Stato PASS, FAIL, BLOCKED, NOT_SUPPORTED oppure NOT_RUN.

Nessuna fixture può sostituire un HARD REAL TEST.

Un collegamento MCP simulato non costituisce certificazione del collegamento autentico a ChatGPT.

### 6. Portabilità

Non rendere SIMMER MASTER dipendente esclusivamente da Atlas.

Garantire la possibilità di installazione su Linux, Windows, Docker, VPS e infrastrutture cloud compatibili.

Atlas rappresenta il primo ambiente operativo da collaudare.

### 7. Sequenza operativa

Prosegui autonomamente con PR23–PR26.

Integra questo nuovo requisito nella successiva fase di consolidamento funzionale e nella certificazione finale.

Non alterare la baseline storica congelata: aggiungi un'estensione tracciabile della roadmap e dei relativi criteri di accettazione.

Non dichiarare SIMMER MASTER definitivamente certificato finché i test autentici applicabili non sono superati.

Mantieni tutti i mandati precedenti, incluso SM-DEC-0007.

Nessuna nuova spesa, nessun acquisto di abbonamenti, nessuna esposizione pubblica non autorizzata, nessuna operazione con denaro reale.

LIVE OFF.

## Estensione operativa SM-DEC-0009 · Certificazione matematica e test avversariali

Estensione permanente ([registro owner](MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0009--certificazione-matematica-e-test-avversariali)). Baseline V3.1 congelata immutata.

[Criteri di accettazione delle dieci suite HARD](roadmap/HARD_MATH_QA.md). Nuovi gate: NOT_RUN. Le suite dovranno essere implementate, eseguite e collegate a GitHub Actions e HARD_REAL_MCP nel consolidamento; la registrazione non equivale a completamento.

### 1. Suite permanenti

Implementare e mantenere:

- HARD_MATHEMATICAL
- HARD_ADVERSARIAL
- HARD_REGRESSION
- HARD_TIMEOUT
- HARD_CONCURRENCY
- HARD_RECOVERY
- HARD_PROVIDER_PARITY
- HARD_PROPERTY_BASED
- HARD_FUZZING
- HARD_STRESS

Distinguere sempre test sintetici, test matematici indipendenti e test autentici del provider.

### 2. Certificazione matematica Dutching

Verificare:

- Dutching da 2 fino al massimo numero di risultati supportati.
- Correct Score.
- Profitto netto equo.
- Stake personalizzati.
- Budget fisso.
- Commissioni di acquisto.
- Commissioni di vendita.
- Commissioni sul profitto, dove applicabili.
- Commissioni specifiche per mercato e venue.
- Costi fissi e variabili.
- Eventuali commissioni minime.
- Arrotondamenti degli stake e delle shares.
- Stake minimo e massimo.
- Precisione numerica.
- Slippage.
- Liquidità disponibile.
- Variazione dei prezzi.
- Risultati non coperti.
- Mercati non mutuamente esclusivi.
- Mercati non esaustivi.
- Annullamenti e rimborsi.
- Esecuzione parziale.
- Fallimento di una o più posizioni.
- Ricalcolo dopo esecuzione parziale.
- Profitto e perdita netti per ogni possibile esito.

Non assumere commissioni universali. Ricavare le formule dalla documentazione ufficiale e verificare la corrispondenza con le risposte autentiche del provider.

Non dichiarare profitto garantito quando esistono esiti non coperti, costi incerti o posizioni non eseguite.

### 3. Test matematici delle altre funzionalità

Verificare integralmente:

- BUY e SELL.
- Conversione quote, probabilità e shares.
- P&L realizzato e non realizzato.
- Cashout parziale e totale.
- Stop-loss.
- Take-profit.
- Esposizione complessiva.
- Capitale disponibile e riservato.
- Contabilità multi-agent e multi-strategy.
- Settlement.
- Rimborsi.
- Reward.
- Commissioni.
- Riconciliazione del saldo.
- Prevenzione del doppio conteggio.

Utilizzare un verificatore matematico indipendente dall'implementazione applicativa, con risultati attesi calcolati separatamente.

### 4. Test avversariali

Verificare:

- Input malformati.
- Valori negativi, nulli, NaN e infiniti.
- Overflow e perdita di precisione.
- Risposte provider incomplete o contraddittorie.
- Quote obsolete.
- Identificativi duplicati.
- Eventi fuori sequenza.
- Timestamp errati.
- Replay delle richieste.
- Race condition.
- Accessi concorrenti.
- Credenziali revocate.
- Scope non autorizzati.
- Manipolazione delle ricevute.
- Prompt injection attraverso dati esterni.
- Tentativi di aggiramento del blocco LIVE.

### 5. Timeout e resilienza

Collaudare:

- Timeout di connessione, lettura e scrittura.
- DNS non disponibile.
- Errori TLS.
- HTTP 429 e rate limiting.
- HTTP 500, 502, 503 e 504.
- Disconnessione WebSocket.
- Perdita della risposta dopo una richiesta.
- Esito di esecuzione ambiguo.
- Retry controllati.
- Backoff.
- Circuit breaker.
- Arresto forzato.
- Riavvio VPS.
- Database bloccato.
- Spazio disco esaurito.
- Recovery da checkpoint.
- Assenza di duplicazioni dopo recovery.

Non ripetere automaticamente operazioni con esito finanziario ambiguo senza riconciliazione.

### 6. Property-based testing e fuzzing

Generare almeno 100.000 combinazioni matematiche sintetiche riproducibili per Dutching e contabilità, con seed registrati.

Verificare invarianti matematiche, casi limite e distribuzioni casuali.

Conservare ogni controesempio trovato come test permanente di regressione.

### 7. Certificazione

Per ogni test registrare:

- Identificativo.
- Commit SHA.
- Input.
- Formula applicata.
- Risultato atteso.
- Risultato effettivo.
- Errore numerico.
- Tolleranza giustificata.
- Evidenza.
- Provenienza.
- Stato PASS, FAIL, BLOCKED, NOT_SUPPORTED o NOT_RUN.

Non utilizzare fixture come sostituti della certificazione autentica.

Integrare le suite nelle GitHub Actions e nella certificazione finale HARD_REAL_MCP.

Proseguire autonomamente con PR24–PR26 e completare questo mandato durante il consolidamento funzionale.

Nessuna nuova spesa, nessuna operazione con denaro reale. Eventuali operazioni SIM autentiche richiedono autorizzazione specifica.

LIVE OFF.

## Estensione operativa SM-DEC-0010 · Riconciliazione integrale

[Decisione permanente del proprietario](MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0010--riconciliazione-integrale-e-roadmap-definitiva-residua).
Completata la #36, non pianificare né aprire nuove PR funzionali prima della
riconciliazione integrale e del rapporto al proprietario. Il conteggio
precedente di 8–12 PR non è un vincolo. Baseline V3.1 conservata.
[Rapporto in corso](MASTER_RECONCILIATION_REPORT.md) ·
[Roadmap residua non ancora determinata](MASTER_REMAINING_PR_ROADMAP.md).


## PR #90 · Stato della tranche R33

Le schede 04, 09, 10, 19, 21 e 22 ricevono il grant persistente STDIO, i controlli aritmetici sui movimenti e il recupero del contesto dell’intento per la ricevuta. I risultati offline sono registrati nella PR #90. Restano aperti il collaudo autentico, la parità fra superfici e la qualifica dei client e dell’automazione H24.

Per le schede 09 e 10 il journal applica i budget cumulativi e STDIO consulta lo storico SIM dopo la cattura contabile. Resta da qualificare la semantica dei movimenti monetari sul provider.
