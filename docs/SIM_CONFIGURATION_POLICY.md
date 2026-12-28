# Configurazione operativa e assenza di fallback

> **In parte ritirata il 28/12/2026.** Il provider Simmer è stato eliminato: ordini SIM, profili `sim-operator` e `sim-order-limits`, trasporto, grant di strategia e DEMO SIM valgono solo come storico. Restano in uso le sezioni [Backtest locale e osservazione rischio](#backtest-locale-e-osservazione-rischio), [Policy gerarchica locale v1](#policy-gerarchica-locale-v1) e [Capienza del journal del replay pianificato](#capienza-del-journal-del-replay-pianificato). Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

È l'operatore a scegliere esplicitamente quando attivare SIM o LIVE. Ogni richiesta dispositiva deve indicare la modalità: né il sorgente né una configurazione mancante ne scelgono una di default. La scelta e l'autorizzazione sono controlli separati: una richiesta LIVE non abilita la modalità, non autorizza un ordine e non modifica il profilo attuale. Senza profilo completo o in caso di conflitto tra profilo, richiesta e venue, rifiutare prima del journal e della rete. Nessun fallback, anche su errore, timeout, riavvio o cambio configurazione.

Il perimetro operativo autorizzato al momento è solo SIM, **LIVE OFF**, pausa invariata. Il collaudo del DEMO resta subordinato alla prova del percorso esclusivamente virtuale; una chiave SIM-only non è l'unica prova ammessa. Questa specifica non attiva alcuna venue.

| Livello | Responsabilità | Regola |
| --- | --- | --- |
| Operatore | Stake e quote massimi, filtri mercati, strategie, automazioni, stop-loss e take-profit | Valori espliciti in configurazione fidata; nessun tetto o elenco commerciale arbitrario nel sorgente, nessuna auto-esecuzione per assenza di configurazione. Un argomento MCP non può modificare i limiti. |
| Fornitore | Venue, mercati ed esiti supportati, precisione, min/max, piano, permessi, rate limit, pausa | Il profilo locale può restringere, non ampliare l'accesso. Non inferire assenza di un limite o arrotondare/reindirizzare tacitamente; distinguere limiti documentati, osservati e ignoti. |
| Sicurezza | Identità, routing, unità, integrità, journal, replay, avvio SDK | Dati o premesse mancanti non producono invio. Se l'esito è incerto, riconciliare in sola lettura. Non avviare un SDK capace di inviare ordini per consultare lo stato. |

Per ogni capacità della [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) registrare superficie e venue, parametri utente, vincoli del provider con fonte/versione, invarianti, stato di configurazione e stato di qualifica separati. Assegnazioni: PR-04 identità e autorizzazioni; PR-05–08 catalogo/saldo/posizioni; PR-09–14 ordini, uscite, strategie e rischio; PR-15–19 automazioni, entitlement e parità; PR-20–23 isolamento, recovery e portabilità; PR-24–26 evidenze, audit e manuale.

I test devono includere modalità o configurazione assente/errata, limiti utente e provider, cambio modalità durante recovery e assenza di invii in caso di rifiuto. Nessuna nuova certificazione HARD REAL deriva da questa specifica.

## Uso e stato corrente

1. Scegliere esplicitamente la modalità richiesta. Con la configurazione attuale, la sola venue operativa ammissibile è `sim`; la richiesta LIVE non equivale a un'autorizzazione.
2. Concordare separatamente il tetto di importo BUY in SIM e il tetto di quote SELL. Usare lo schema `config/sim-order-limits.schema.json` e il file di esempio senza segreti `config/sim-order-limits.example.json`. Il costruttore dell'adattatore usa `SimOrderLimits.from_mapping()`; il file è un esempio per l'integrazione fidata, non un'opzione di attivazione CLI.
3. I limiti locali possono solo restringere l'operazione autorizzata. Precisione, restrizioni e disponibilità del provider restano indipendenti. Nessuna riscrittura automatica dell'importo o della venue.
4. Questa tranche rimuove il default del selettore e sostituisce il tetto fisso del parser SIM con massimali utente facoltativi. Strategie e automazioni globali, esposizione in configurazione CLI e routing LIVE non sono completati da questa tranche.

### Profilo JSON dell'adattatore

Per l'integrazione fidata utilizzare `SimOrders.from_operator_config()` con i byte del profilo di esempio `config/sim-operator.example.json` e separatamente le dipendenze operative e il permesso. Lo schema del profilo `config/sim-operator.schema.json` richiede esplicitamente `mode`, `venue` e `limits`. Questa corsia accetta solo SIM e venue `sim`; l'assenza di modalità, un conflitto, duplicati o campi estranei sono errori. Il profilo non contiene credenziali, grant o un interruttore per il provider. Non è caricato automaticamente dal CLI.

### Importazione, esportazione e precedenza

`export_sim_operator_config()` restituisce byte JSON canonici con `schema_version: "1"`; l'importatore mantiene il formato precedente privo del campo e rifiuta versioni sconosciute. L'export non include credenziali, grant o autorizzazioni; il chiamante decide dove salvare il file. Non è ancora un archivio globale di profili per agente/strategia/mercato.

Nell'adattatore SIM, prima si verifica il permesso operativo indipendente, poi si applica al singolo intento esplicito il tetto operatore se configurato. Quest'ultimo non estende i permessi o i limiti del provider. Non si trasformano importo, unità o venue per far rientrare una richiesta.

### Backtest locale e osservazione rischio

- Nel replay degli esperimenti, passare `--max-scenarios` e `--max-window-seconds` a `python -m simmer_master.replay.experiments` (manifest JSON via stdin). Il budget dell'operatore restringe il perimetro consentito invece di troncare l'esperimento. I soffitti di risorse `8` scenari e `31` giorni restano in attesa di qualifica separata. Il risultato e il digest non cambiano per un manifest che rientra in entrambi i budget.
- Nell'[esempio di osservazione SIM](../config/sim-observation.example.json) le soglie sono frazioni, non percentuali intere. Il chiamante costruisce `SimObservationConfig.from_mapping()` e lo passa come `config` a `observe_fixture_position()`. La policy e gli override puntuali sono alternativi: se presenti insieme sono rifiutati. `halted` decide se riportare un trigger; un trigger non rappresenta invio o esecuzione. Identità, venue SIM, unità, timestamp UTC e massima freschezza restano protetti. Nessun monitor provider viene armato.

### Policy gerarchica locale v1

Il [profilo di esempio](../config/operator-policy.example.json) e il suo [schema](../config/operator-policy.schema.json) contengono solo massimali tecnici locali. L'operatore sceglie il file; non viene letto da richieste REST/MCP o dal manifest dell'esperimento. La policy applica, in ordine, generale → modulo → agente → strategia → mercato → operazione. Per i massimali vince il minimo tra i livelli applicabili e il tetto esplicito del chiamante. Nessun livello può rialzare un tetto; regole non corrispondenti non si applicano. `OperatorPolicy.export()` restituisce JSON canonico da salvare o reimportare.

- Replay: `python -m simmer_master.replay.experiments --operator-policy config/operator-policy.example.json < manifest.json` applica entrambi i massimali prima del caricamento del tape. Modulo `replay`, operazione `replay.compare`; non deduce agente, mercato o strategia dal manifest. Il profilo non cambia i risultati ammissibili.
- Rischio locale: passare la policy validata e, quando disponibile, la strategia scelta dal chiamante fidato a `observe_fixture_position(..., config=..., policy=..., strategy=...)` o a `SimObservationConfig.evaluate()`. Modulo `risk`, operazione `risk.observe`; usa l'agente e il mercato attesi, non quelli del dato ricevuto, e applica il solo tetto sulla freschezza.

Questi ingressi sono locali e non concedono autorità, non espongono segreti, non selezionano una venue e non sostituiscono i collaudi Simmer.

### Capienza del journal del replay pianificato

Il manifest locale v2 richiede `journal_max_records`, un intero da 1 al soffitto tecnico esistente di 50.000 righe. Il CLI inizializza il journal con `resume_plan`: SQLite conserva il limite con il pin del piano e lo applica in transazione prima di inserire una nuova riga. Non elimina ricevute. Il limite viene rispettato anche dopo riavvio e dagli step legacy; un limite esplicito incompatibile viene rifiutato. Un ripristino con capienza diversa non è equivalente, anche con ricevute identiche.

I journal v1 conservano il limite storico durante la migrazione. L'API Python legacy `resume(sha, build)` non può leggere la policy contenuta in un manifest: per inizializzare una capienza personalizzata occorre `resume_plan`. La capienza del journal non fa ancora parte della policy gerarchica e non è una prova H24.

### Provenienza degli errori di scrittura SIM

Il controllo locale di qualifica rifiuta prima del journal e della rete con fase `local_preflight` e senza codice HTTP; non è un rifiuto di Simmer. Dopo un tentativo ammesso, un esito non riconciliato resta `AMBIGUOUS_COMMIT` e l'ordine non è reinviato automaticamente. Se è stata ricevuta una risposta, il percorso provider conserva solo lo status HTTP, non il corpo o le credenziali. Il codice non dimostra l'esito contabile: controllare registro e posizioni prima di qualsiasi altra iniziativa. La scrittura del DEMO resta subordinata all'isolamento effettivo e agli entitlement del fornitore; questa diagnostica non la attiva.

### Entrypoint proprietario per un intento SIM

Il flag STDIO `--sim-provider-intent-file` richiede un file regolare privato dell'operatore, un journal già inizializzato sullo stesso agente, una directory evidenze privata e il profilo portfolio esplicitamente abilitato. Il file contiene `schema_version: "1"`, `agent_id`, il `profile` SIM già descritto e un singolo `intent` esatto, con quantità decimale espressa come stringa e chiave di idempotenza. Non contiene credenziali. Il bearer e il pin provengono dal profilo esistente. Un permesso SELL può collegare anche la chiusura: quantità, mercato, esito e chiave devono corrispondere comunque all'intento. Non vale per HTTP e non ammette fixture ordini nello stesso processo.

Prima di registrare o inviare, il codice legge solo le impostazioni e l'identità ufficiali, senza redirect. Pausa attiva, stato della pausa sconosciuto o discordante, flag SDK LIVE non esplicitamente disabilitato o identità diversa bloccano l'invio. I metadati wallet non sono richiesti; il flag per-agente deve essere booleano, ma il suo valore non seleziona la venue. Questo è un controllo conservativo del profilo corrente, non richiede una nuova chiave, non modifica impostazioni e non sostituisce le verifiche di Simmer alla ricezione. Il POST ammesso dalla policy conserva solo `venue="sim"`, senza fallback o ritentativi automatici. Finché il provider non rende il profilo idoneo, il DEMO resta bloccato; test offline e preflight GET non certificano la scrittura o il suo esito contabile.

## Criterio di rilascio: DEMO SIM autentico

Il rilascio finale richiede un ciclo BUY/SELL realmente eseguito dal nostro MCP su Simmer, con soli fondi virtuali, venue esplicita `sim`, LIVE OFF e nessun fallback. Questo criterio non è derogabile con test sintetici né rinviabile a dopo il rilascio. I collaudi autentici ammissibili avanzano insieme a sviluppo e test OFFLINE.

- Coprire YES e NO, più posizioni, più categorie scelte dal catalogo, importi virtuali differenti anche decimali, chiusure parziali e totali. Collezionare prove separate per dutching e uscite di rischio, dove ufficialmente supportati o effettivamente implementati e qualificati dal motore.
- Per ogni caso conservare saldo iniziale e finale, importo e quantità eseguiti, venue e mercato, ordine/operazione, posizioni, commissioni e P&L riconciliati e riscontro nel registro del provider. Conservare i dettagli sensibili in privato e pubblicare nella #87 e nella #88 solamente ricevute redatte, SHA esatto, CI ed esito della revisione.
- La pausa dell'account non si modifica senza autorizzazione distinta. Se il percorso non è ammissibile, il requisito rimane aperto: documentare il blocco, proseguire le attività indipendenti e non attribuire al provider un rifiuto che non ha restituito. Una GET riuscita non è un ordine.

### Fonte del controllo della pausa account

Prima di una scrittura SIM, il trasporto legge in sola lettura `GET /api/sdk/user/settings`, la fonte documentata della pausa globale. La pausa deve essere esplicitamente `false` lì. `GET /api/sdk/settings` resta necessario per il flag LIVE SDK, ma non deve duplicare il campo della pausa; un eventuale valore in conflitto blocca l'invio. Un blocco in questa fase è locale: non equivale a un rifiuto del provider di un ordine SIM. Il trasporto non cambia impostazioni, non avvia il client SDK e non può effettuare fallback verso LIVE.

### Flag LIVE e metadati wallet

La [venue SIM](https://docs.simmer.markets/venues) non richiede un wallet reale. Il trasporto controlla separatamente `sdk_real_trading_enabled` ([impostazioni SDK](https://docs.simmer.markets/api-reference/get-settings)) e `real_trading_enabled` ([identità agente](https://docs.simmer.markets/api-reference/get-agent-me)): il profilo locale richiede il primo a `false`. Il secondo deve essere booleano. Entrambi i valori sono compatibili con il percorso REST a venue fissa SIM. La guida delle venue cita il flag agente per Kalshi e indica come requisito SIM la chiave API. Non è documentata una precedenza tra i due flag per il SIM. Il preflight SIM usa i flag e l'identità. I metadati wallet, incluso Hyperliquid che ha un catalogo in sola lettura, sono estranei all'autorizzazione SIM. Nel client SDK 0.27.3 il percorso di verifica e firma del wallet è condizionato alla venue reale.

### Precisione del REST SIM

Il client SDK 0.27.3 arrotonda BUY a due decimali e SELL a cinque. Lo [schema OpenAPI](https://docs.simmer.markets/openapi.json) dei campi REST `amount` e `shares` dichiara numeri JSON senza imporre quella scala. Il gateway trasmette il decimale esatto e conserva il limite tecnico di 100 caratteri per quantità in notazione fissa. Il collaudo con trasporto controllato verifica la serializzazione. La scala ammessa in produzione resta da misurare con prove autorizzate.


### Grant persistente per una strategia STDIO

L’operatore configura il grant nel journal privato già associato all’agente,
tramite `Journal.issue_sim_strategy_grant()`. Il grant identifica una strategia,
un mercato, un esito, l’intervallo UTC (inizio incluso e fine esclusa, in
secondi Unix) e ciascuna azione permessa. `max_buy_sim` limita il budget
virtuale del singolo BUY e `max_sell_shares` le quote del singolo SELL. Usare
`None` per l’azione da disabilitare. Emettere grant distinti per altri mercati
o esiti. L’operatore può verificare il grant con `sim_strategy_grant_status()`
e la registrazione di un tentativo con `sim_strategy_claim()`.

Avviare lo stesso gateway proprietario con
`--sim-provider-strategy-grant GRANT_ID --journal-dir PATH --journal-scope AGENT`,
insieme alle opzioni esistenti per evidenze, SHA e portafoglio. Questa opzione è
alternativa al file per un intento singolo. Ogni richiesta deve includere venue
`sim`, quantità e un idempotency key distinto. La strategia e il grant provengono
dalla configurazione di avvio, mentre mercato, esito, direzione e quantità del
tool devono rientrare nel perimetro del grant. L’adattatore Python fidato può
usare `SimOrders.for_strategy()` con lo stesso journal e lo stesso grant.

`Journal.revoke_sim_strategy_grant()` revoca i tentativi futuri anche se il
gateway è già avviato. La revoca e il consumo del tentativo sono serializzati
nello stesso archivio. Un tentativo già consumato può avere esito ambiguo e
richiede riconciliazione in sola lettura. Il permesso non riapre un tentativo
consumato dopo un riavvio.

Il grant è circoscritto alla singola operazione. Un budget aggregato, uno
scheduler sul provider e una politica per dutching o trigger di rischio
richiedono integrazione separata. Il preflight continua a richiedere identità,
pausa disattivata, SDK LIVE disattivato e flag agente booleano.

### Stato locale per profilo esplicito (STDIO)

L'ingresso opt-in `--journal-root ROOT --journal-scope AGENT --operating-mode SIM --operating-venue sim`
richiede inoltre `--evidence-dir ROOT/profile-v1-ID/evidence`. L'identificatore di
directory è il digest opaco di agente, modalità e venue, calcolato dall'API pura
`simmer_master.storage.profile.select_namespace(mode=..., venue=..., agent=...).identifier`.

L'operatore predispone una root privata di sua proprietà e i figli
`profile-v1-ID/journal` e `profile-v1-ID/evidence` (0700). Il journal SIM si inizializza una volta
con la normale procedura locale (`Journal(..., AGENT, create=True)`). Una partenza MCP non
crea lo spazio mancante, non sostituisce un journal precedente e non migra alcunché:
il riavvio deve usare esattamente lo stesso profilo e la stessa root. L'evidenza
non può puntare a un figlio di un altro profilo o a un link simbolico. Questo
controlla la custodia del percorso, non verifica crittograficamente il contenuto
già presente: al primo avvio si usa una directory evidenze vuota, al riavvio
solo quella custodita per lo stesso profilo, senza adottare ricevute importate.
Se le letture autenticate sono configurate, sono obbligatori sia la chiave sia
il pin del medesimo agente. Una configurazione incompleta o discordante si
ferma prima di aprire il journal, registrare strumenti o creare il trasporto.
La corrispondenza della configurazione non sostituisce la verifica esistente
dell'identità riscontrata presso Simmer nelle letture autenticate. Gli stati SIM
storici (incluse richieste ambigue e grant persistenti) restano nel journal
precedente finché l'operatore non prepara un passaggio verificato, senza
aprire due istanze esecutive per lo stesso agente. L'ingresso nuovo espone lo
stato locale ma non abilita ordini provider: prima di consentirli serve un
passaggio verificato del journal e della custodia delle chiavi di idempotenza,
inclusi tentativi ambigui e grant, senza esecuzione parallela del percorso precedente.

L'ingresso storico `--journal-dir ... --journal-scope ...` resta esclusivamente SIM
e conserva layout, digest e interfaccia. Non è combinabile con il selettore nuovo.
Il selettore riconosce le coppie LIVE/Polymarket e LIVE/Kalshi come distinte,
ma STDIO rifiuta entrambe prima di aprire file, caricare il profilo esecutivo
o creare trasporti; non prova SIM in alternativa. Nessun permesso provider
deriva dalla selezione. Questa tranche riguarda il journal operativo e le sue
evidenze su STDIO, non archivi dati, HTTP o configurazione LIVE eseguibile.
