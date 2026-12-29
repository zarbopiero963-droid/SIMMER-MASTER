# Q4 — Programma PAPER H24 (passo 2 di 3)

`simmer-master-paper-service` tiene aperti i feed pubblici dei mercati usati
dalle strategie, passa ogni book al [motore PAPER](Q4_PAPER_ENGINE.md) e registra
acquisti, vendite, stop loss, take profit, cashout e regolamento **simulati**.

Non usa wallet, conti, firme o ordini e non ha listener. Le sole
chiamate esterne sono GET pubbliche e il socket pubblico di Polymarket; solo con `--sx-read-env` si aggiunge
il book di [SX Bet](#sx-bet), l'unica lettura con una chiave. Non
dipende da ChatGPT, Claude o altri client.

## Uso

Installare il pacchetto con l'extra `polymarket-paper`. Esempi:
`ops/paper/config.example.json` e `ops/paper/simmer-paper.service`.

```
simmer-master-paper-service run     --config C
simmer-master-paper-service status  --config C        # esce con 1 se il programma non è vivo
simmer-master-paper-service request --config C --account A --file R.json
simmer-master-paper-service recover --config C [--confirm]    # dopo un arresto anomalo
simmer-master-paper-service halt-all --config C              # emergenza: ferma tutti i conti; esce con 1 se uno non è fermato
```

Un conto PAPER appartiene a un solo provider e ha contante, commissione e
freschezza propri. Le richieste (`R.json`, campo `action`) valgono anche mentre
il programma gira: `add_market`, `create`, `edit`, `duplicate`, `duplicate_group`, `leagues`, `apply_group`, `create_hedge`, `create_dutch`, `rebalance_dutch`, `close_dutch`, `scenarios`, `create_group`,
`edit_group`, `add_group_market`, `select_markets`, `start_group`, `suspend_group`, `stop_group`, `remove_group`, `start`, `switch_rule`, `switch_group_rule`, `order_rules`, `order_group_rules`,
`limit_account`, `share_budget`, `unshare_budget`, `suspend`, `stop`, `remove`, `cashout`, `halt`, `release`, `report`, `results`, `positions`, `events`, `notifications`, `choose_notices`,
`incidents`, `markets`, `digest`, `digest_seen`. Da ChatGPT o Claude: [gestione MCP](Q4_PAPER_MANAGEMENT.md). `status` e `request` vanno eseguiti con
l'utente del servizio: il ledger di un altro utente è rifiutato.

**`freshness_ms`: per quanto vale un book.**

- Polymarket: si conta dall'orario del provider, che cambia solo quando qualcuno tocca il book. Prima di una partita passano anche due
  minuti: con 60000 un mercato quieto diventa di continuo `STALE` e apre un incidente ogni volta. L'esempio usa 300000. Non significa
  comprare su dati vecchi: ogni book si usa solo se una lettura REST fatta in quel momento lo conferma identico.
  Con quote in mano la conferma si ripete ogni 60 secondi anche se il book è fermo: se REST dice altro la lettura si ripete a ogni giro e dopo dieci
  rifiuti di seguito dello stesso esito si apre un incidente: con `poll_ms` 5000 di solito entro due o tre minuti, con valori alti anche dopo più di 300 secondi. Senza quote un flusso muto può invece restare `UP` fino a `freshness_ms`.
- Kalshi: si conta dalla lettura fatta dal programma, e un giro ne fa tre: il valore deve superare con margine la
  durata delle tre letture, comprese le attese per gli altri mercati, che passano una alla volta. Troppo basso: `NO_QUALIFIED_BOOK`.
  `poll_ms` non c'entra.
- Fa parte del conto e non si cambia dopo: serve un conto nuovo.

Un `cashout` vende sul primo book valido con offerte, una volta sola: una vendita
parziale è definitiva e il resto richiede una nuova richiesta. Senza offerte la
richiesta aspetta fino alla scadenza.

`add_market` lega un nome locale all'esito del provider: gli identificativi
Polymarket hanno fino a 78 cifre, il nome di mercato di una regola R1 ammette al
massimo 64 caratteri `a-z 0-9 _ -`. `add_market` accetta anche nomi diversi, ma un gruppo
li rifiuta (`ENGINE_MARKET_NAME`) e un legame non si modifica: usare solo quei caratteri.

| Provider | `token` | `reference` |
| --- | --- | --- |
| `POLYMARKET` | asset ID dell'esito | `{"condition": "0x…", "protocol_version": "v1"/"v2"}` |
| `KALSHI` | `kalshi.yes.TICKER` o `kalshi.no.TICKER` | `{"ticker": "TICKER"}` |
| `SX_BET` | `sx.one.HASH` o `sx.two.HASH` | `{"market": "HASH"}`, `marketHash` in minuscolo |
| `SX_BET_TORONTO` | `sx-toronto.one.HASH` o `sx-toronto.two.HASH` | `{"market": "HASH"}` |

## Come nasce un book valido

- **Polymarket**: il book del socket deve coincidere con una lettura REST
  indipendente, per livelli, hash e orario del provider (regola U39, invariata). Si controllano prima stato ed
  esito del mercato, poi si legge il book, fino a tre volte: su una partita in corso cambia più volte al secondo.
- **Kalshi**: il canale pubblico non dà orario né socket senza credenziali. Si
  fanno due letture complete, con lo stato del mercato in mezzo. Se sono uguali la
  ricevuta lo dice con `PUBLIC_POLL_V1`. Se il book è cambiato nel frattempo, come
  succede di continuo in partita, si usa **solo ciò che c'era in entrambe**: per
  ogni quantità, mai un prezzo migliore di quello di una delle due. Quel book è
  derivato, il provider non l'ha pubblicato così: la ricevuta lo nomina
  `PUBLIC_POLL_COMMON_V1`. Ciò che il conto ha già consumato si sottrae prima a ciascuna
  lettura, e lo scambio conta come consumo su entrambe. Il verso è prudente: prezzo di
  vendita e di acquisto derivati possono essere peggiori di quelli di entrambe le letture,
  quindi uno stop loss può scattare un po' prima e un take profit un po' dopo. Se non c'era nulla in comune il book è rifiutato
  (`BOOK_CHANGED_BETWEEN_READS`). Gli orari sono locali, presi prima della prima
  lettura e dopo la seconda. È una prova più debole di due canali. Kalshi pubblica
  solo offerte di acquisto: il prezzo di vendita di un esito è uno meno
  l'offerta sull'esito opposto.

Se la prova manca, il book non arriva alle strategie: il rifiuto è contato e, dopo
dieci di fila, il feed è `DOWN` con il motivo. `WAITING` indica un mercato senza un
book recente: nessuna valutazione, quindi nemmeno stop loss e take profit.
L’indisponibilità in WAITING (anche all’avvio in presenza di posizioni locali) o CLOSED senza risultato utilizzabile
è registrata come incidente nel ledger locale, senza dichiarare il feed UP.

Un nuovo provider è una classe in `SOURCES`; motore e ledger non cambiano.
Restano comuni l'esito binario e il prezzo tra 0 e 1.

## Guasti

| Fatto | Comportamento |
| --- | --- |
| Connessione persa, anche durante l'handshake; errore del provider | ripresa con attese crescenti, fino a 300 s |
| Limite di frequenza (429) | incidente `RATE_LIMITED`: tutti i mercati del provider fermi almeno 60 s, il feed riparte dopo 300 s |
| Rifiuto (403, certificato TLS o handshake non verificabile) | incidente `REFUSED`: **nessun nuovo tentativo** senza uno start dell'operatore, nemmeno dopo un riavvio. Mai un'altra via di accesso |
| Autorizzazione revocata (401) | incidente `REVOKED`: come sopra |
| Richiesta impossibile (451, mercato non supportato, identità diversa) | incidente `PERMANENT`: come sopra |
| Orologio locale arretrato (Kalshi) | i book precedenti all'ultimo usato sono rifiutati e il feed è `DOWN` con `BOOK_OLDER_THAN_LAST` finché l'ora non lo supera. Serve un orologio sincronizzato |
| Errore in un mercato | si ferma e riprova solo quel mercato |
| Crash o riavvio | il ledger conserva i dati; l'evento `SERVICE_STARTED` porta `after_crash`. Con mercati già associati e arresto non confermato, stato incerto: `UNCLEAN_SERVICE_STATE`, nessuna nuova lettura o modifica contabile automatica finché non si usa [`recover`](#ripresa-dopo-un-arresto-anomalo) |
| Seconda istanza | esce con codice 4 |
| Memoria o disco liberi sotto la soglia di `run`, per tre controlli di fila, ad almeno 10 secondi l'uno dall'altro, al primo giro utile di `poll_ms` | arresto regolare con `MEMORY_BELOW_FLOOR` o `DISK_BELOW_FLOOR`, codice 1: vedi [Memoria e disco](#memoria-e-disco) |
| Ledger occupato all'avvio | codice 1: systemd riprova |
| Ledger illeggibile, non scrivibile o che non quadra | il programma si ferma (codice 3) e systemd non lo riavvia |
| `halt` | persistente, anche dopo i riavvii: niente fill e cashout in attesa annullati. Il regolamento continua |

L'avvio non autorizza alcuna operazione reale. In presenza di un arresto
precedente non confermato e mercati associati, il programma resta fermo: non è
dimostrato che tutti i dinieghi siano stati persistiti. Un `halt` precedente resta
valido.

## Memoria e disco

```
simmer-master-paper-service run --config C --min-memory-mib 1536 --min-disk-mib 256
```

- Le due soglie sono facoltative: senza, il programma non si ferma. Il file systemd di esempio le usa.
- La memoria è quella disponibile di tutta la macchina (`MemAvailable`), il disco quello della cartella dei ledger. Un
  valore che non si riesce a leggere, o in contraddizione con gli altri della macchina, conta come insufficiente
  (`MEMORY_UNKNOWN`, `DISK_UNKNOWN`).
- Sotto soglia si ferma **solo questo programma**, in modo regolare: l'evento `SERVICE_STOPPED` e l'avviso portano il motivo, `status` lo
  mostra in `stopped_for`. Non serve `recover`, salvo che un altro processo tenga occupato un ledger per tutti e cinque i tentativi di scrivere
  l'arresto (circa 25 secondi in tutto): esce con `LEDGER_BUSY` e il riavvio risponde `UNCLEAN_SERVICE_STATE`, come in ogni arresto.
- **Da fermo non ci sono stop loss né coperture**, come in ogni arresto.
- Per partire servono 128 MiB oltre ogni soglia, così non continua a fermarsi e ripartire. Altrimenti esce con codice 1 prima di aprire i
  conti. Con systemd riprova ogni 20 secondi e riparte da solo quando c'è spazio.
  Il motivo di un avvio rifiutato è solo nel registro di systemd (`journalctl -u simmer-paper`): `status` mostra ancora l'esecuzione precedente.
- `status` mostra in `room_mib` memoria e disco dell'ultimo controllo, con le soglie.

## Ripresa dopo un arresto anomalo

Vale quando il programma esce con `UNCLEAN_SERVICE_STATE` (codice 3): un processo
ucciso, un riavvio improvviso della macchina, un errore contabile.

1. `recover --config C` mostra, per ogni conto, posizioni, vendite e cashout in
   attesa, dinieghi del provider e `halt`. Non sblocca nulla; esce con 1 se serve
   la conferma.
2. Verificata la causa, `recover --config C --confirm` consente il prossimo avvio.
3. Si avvia il programma come al solito.

Il comando richiede il programma fermo (altrimenti codice 4) e non contatta provider.
Prima ricostruisce i conti di ogni strategia dalle ricevute: se non tornano, non
registra nulla ed esce con 3. Poi:

- apre un incidente `UNCLEAN_STOP` su ogni esito in uso: le decisioni di acquisto in
  attesa sono annullate e servono tre book validi prima di un nuovo ingresso. Le
  protezioni ripartono dal primo book valido;
- lascia intatti i dinieghi registrati: per quei mercati serve ancora un nuovo avvio
  della strategia;
- conserva vendite e cashout in attesa, con la loro scadenza;
- registra l'avviso `SERVICE_RECOVERED`.

Resta un caso non dimostrabile: un diniego ricevuto un istante prima dell'arresto e mai
salvato. Dopo la ripresa il provider riceve quindi una nuova richiesta pubblica; se
rifiuta ancora, il diniego viene registrato e il mercato si ferma.

`run --recover-after-crash` esegue la stessa ripresa da solo a ogni avvio. È spento per
default e non è nel file di servizio di esempio: è un consenso permanente e lo decide il
proprietario. Senza, dopo un arresto anomalo le strategie restano ferme finché qualcuno
non interviene.

## Backup, ripristino e reinstallazione

```
simmer-master-paper-service backup  --config C --destination CARTELLA_NUOVA
simmer-master-paper-service restore --config C --source CARTELLA_DEL_BACKUP
```

- `backup` funziona anche con il programma acceso: copia ogni ledger in un solo istante
  coerente, ne ricontrolla ricevute e conti e scrive un manifest con impronte SHA-256. La
  cartella nuova sta dentro una cartella privata (`0700`). Se i conti non tornano, non resta
  nessuna copia.
- `restore` richiede il programma fermo e non sovrascrive mai: se un ledger esiste già, rifiuta
  (`LEDGER_EXISTS`). Controlla manifest, impronte e conti; la configurazione deve avere gli
  stessi conti con gli stessi valori. Come ogni altro comando va eseguito con l'utente del
  servizio, proprietario della cartella: altrimenti `run`, `recover` e `restore` rispondono
  `NOT_THE_OWNER_OF_THE_LEDGERS`, `request` e `backup` `INVALID_CONFIGURATION_OR_REQUEST`. Serve spazio per
  due copie dei ledger, più una per ogni tentativo interrotto: ciò che c'era viene tolto solo dopo aver controllato
  la copia nuova.
- Con `--account NOME` rimette **un solo conto**: il suo ledger deve mancare e i suoi valori devono essere quelli della copia; gli
  altri conti restano come sono, anche se la copia ne contiene di più o di meno. Tutto il resto vale come per il ripristino intero.
  Se manca anche il ledger di altri conti configurati, il conto torna a posto ma il programma resta chiuso (`RESTORE_INCOMPLETE`), e la
  risposta li elenca in `still_missing`: si rimettono uno alla volta, anche da copie diverse. Se la copia non contiene uno di quelli che
  mancano, il comando è rifiutato (`OTHER_LEDGERS_MISSING`): cominciare da quello, con una copia che lo contiene. Se nessuna copia li
  contiene tutti, o se uno non è mai stato aperto, lasciare per il momento nella configurazione solo il conto da rimettere e quelli
  intatti, ripristinare, poi aggiungere il conto successivo e ripristinarlo **prima di ogni altro comando**: aperto senza ledger nascerebbe vuoto.
- Senza `--account` ripristina tutti i conti o nessuno. Appena comincia scrive `paper-restore.unfinished` nella
  cartella dei ledger e lo toglie solo a ripristino riuscito. Se si interrompe o fallisce, anche
  per una copia danneggiata, tutti i comandi, `status` compreso, e il server MCP di gestione
  rispondono `RESTORE_INCOMPLETE`: nessun conto può nascere vuoto. Il server di sola ispezione non
  crea conti: legge quelli già rimessi. Ripetere `restore`, con la stessa copia o
  con una buona: toglie solo ciò che aveva messo e ricomincia.
- Rimuove solo le cartelle temporanee `.paper-restore-…` di cui ha scritto il nome in `paper-restore.unfinished`.
  Ogni altra cartella resta com'è, anche con un nome simile. Può quindi restarne una: senza ledger, se l'interruzione
  avviene proprio all'inizio; con dentro copie dei ledger, se la pulizia finale non riesce o se si è spostato il segno a
  mano. Dopo un ripristino riuscito si può cancellare.
- Non mettere nulla dentro quelle cartelle: verrebbe tolto con loro. Un backup che si trova lì è rifiutato
  (`SOURCE_IN_WORKING_FOLDER`): spostarlo e ripetere.
- **Un solo conto perso e nessuna copia buona.** Gli altri ledger sono intatti: **non spostarli**. Fermare programma e client MCP e
  scegliere:
  - *rinunciare a quel conto*: toglierlo dalla configurazione, poi spostare altrove `paper-restore.unfinished`;
  - *si è ritrovato il suo ledger*: rimettere la cartella `paper-v1-…` al suo posto, controllare che ogni conto configurato abbia la sua,
    poi spostare altrove `paper-restore.unfinished`.
- Altrimenti, se `restore` risponde ancora `RESTORE_INCOMPLETE` o `LEDGER_EXISTS`, c'è una cartella
  `paper-v1-…` che non ha creato lui o che è cambiata: non la tocca. Fermare programma e client
  MCP, spostarla altrove, ripetere `restore`. Se il blocco resta, il segno è illeggibile o di
  un'altra configurazione: spostare anche `paper-restore.unfinished` e ripetere **subito** `restore`,
  prima di ogni altro comando. Per rinunciare al ripristino e ripartire da conti
  vuoti, spostare altrove le cartelle `paper-v1-…`, `.paper-restore-…` e `paper-restore.unfinished`.
- Dopo un ripristino il programma non riparte da solo: serve `recover --confirm`, come dopo un
  arresto anomalo, anche se è attivo `--recover-after-crash` (`RESTORED_NEEDS_RECOVER`). Vale
  se almeno un mercato è registrato; il primo `recover --confirm` o arresto regolare toglie il
  vincolo. Ciò che è avvenuto dopo il backup non c'è, e l'avviso `SERVICE_RESTORED` ne
  riporta l'orario.
- `RECOVER_FIRST` in un backup: un arresto ha troncato una scrittura. Eseguire prima `recover`.
- Un backup interrotto può lasciare nella cartella di destinazione una cartella nascosta
  `.paper-backup-…`: non è una copia valida e si può cancellare.
- Il backup contiene solo i ledger. Configurazione e permessi dei client MCP sono file del
  proprietario, da conservare a parte. Le copie non sono cifrate: contengono strategie e
  conti simulati, nessuna credenziale.

### Un tetto comune a tutti i conti

Facoltativo, spento se non si aggiunge alla configurazione:

```json
"total_open_cost": "150"
```

- È il costo massimo delle posizioni aperte di **tutti** i conti della configurazione insieme, commissioni comprese. Oltre, l'acquisto non si
  fa (`TOTAL_OPEN_COST`), coperture comprese. Non vende nulla e non tocca le protezioni. Si aggiunge ai limiti di ogni conto e si cambia
  solo qui, con un riavvio: nessun client MCP può farlo.
- Gli importi sono simulati e si sommano come sono, senza cambio fra le valute dei provider; un conto della rete di prova conta come gli altri.
- Lo stato mostra il tetto e quanto resta; un client MCP lo vede solo se può leggere tutti i conti. Se una vendita arriva da un altro processo,
  per esempio `cashout`, il posto si libera al book successivo di quel conto: nel frattempo si compra meno, mai di più.
- Una versione precedente del programma rifiuta questa voce (`INVALID_CONFIGURATION`): per tornare indietro bisogna toglierla.

### Copie automatiche

Facoltative, spente se non si aggiunge alla configurazione:

```json
"copies": {"folder": "/percorso/privato/copie", "every_hours": 24, "keep": 7}
```

- La cartella deve esistere, essere privata (`0700`), servire a un solo programma e stare **fuori** da `root`. `every_hours` da 1 a 744, `keep` da 1 a 100.
  Con l'unità systemd fornita deve essere scrivibile dal servizio: per esempio una seconda voce di `StateDirectory`.
- Mentre lavora, il programma scrive `copy-<millisecondi UTC>` quando l'ultima è abbastanza vecchia. Feed e protezioni continuano, ma possono aspettare un
  attimo mentre la copia viene controllata: decimi di secondo con migliaia di ricevute, di più se il registro cresce. È la
  stessa copia controllata di `backup`; si rimette con `restore`.
- Rinvia la prossima copia solo una copia recente **intera e di questa configurazione**: manifest, permessi e impronta dei ledger. Una cartella
  vuota, un file con quel nome o una copia danneggiata non contano, né per l'attesa né per `keep`. Un conto aggiunto o
  cambiato fa partire subito una copia nuova.
- **Al massimo due copie per intervallo.** Se quella appena fatta non è più intera, o non c'è più, il programma lo segnala (`BACKUP_FAILED` con
  `COPY_NOT_WHOLE`) e ne fa una sola altra; se succede di nuovo aspetta l'intervallo successivo. Cause tipiche: uno strumento che crea collegamenti fisici alle
  copie (`cp -al`, `rsnapshot`), allarga i permessi o le sposta. Per portarle altrove usare una copia normale e lasciare l'originale.
- Solo a copia nuova riuscita toglie le più vecchie **di questi conti** oltre `keep`: prima quelle con una data
  futura, fatte con un orologio sbagliato. Delle proprie copie non più intere ne restano al massimo altre `keep`. Le copie fatte con conti diversi,
  anche dallo stesso programma prima di un cambio, restano: si tolgono a mano. Il file `.made-…` ricorda quando sono state fatte: chi svuota
  la cartella lo lasci. Se sparisce anche quello, o non si riesce a scriverlo, se ne ricorda solo il programma, fino al riavvio. Toglie anche ciò che ha lasciato un'interruzione: `.old-copy-…`, e `.paper-backup-…` dopo un giorno.
  Ogni altra cosa resta.
- Avvisi: `BACKUP_DONE` (ordinario) con il nome della copia; `BACKUP_FAILED` (critico) con un codice fisso, una volta sola finché la causa è la
  stessa, e riprova dopo un quarto d'ora. `NO_ROOM_FOR_A_COPY`: il disco, tolta la dimensione dei ledger, sarebbe troppo vicino alla soglia di `--min-disk-mib`. Vale per il disco dei ledger e per
  quello della cartella delle copie.
- Una copia sullo stesso disco non protegge dalla perdita del disco: conservarne una altrove resta compito del proprietario.

## Impostazioni in un file

Le azioni `export_settings` e `import_settings` (con `request` o dal client MCP) portano strategie, gruppi, coperture, mercati e ricerche
da un conto a un altro, o in un'altra installazione.

- Il documento contiene **solo scelte**: niente posizioni, risultati, stato acceso o spento, limiti del conto, budget condivisi o credenziali.
- L'importazione crea tutto **fermo**, o nulla: passa gli stessi controlli di ciò che si scrive a mano, budget compreso. Con `only_check` dice
  che cosa accadrebbe senza creare nulla. Il budget è del conto che riceve: due conti con la stessa strategia da 100 impegnano 200.
- Se una sola strategia ha impostazioni oggi non ammesse, tutto il documento è rifiutato (`ENGINE_LIMITS`). Succede con quelle vecchie in cui una
  progressione in calo scende sotto `min_stake`: correggerle con `edit`, o esportare le altre per nome.
- Un dutching con mercati già finiti, se avevano quote, non si può ricreare uguale: resta fuori, in `left_out` con `finished`, e il resto entra. Per riusarne le
  impostazioni, registrare altri mercati e indicarli in `markets` al posto di quelli finiti.
- I file salvati prima della copertura dopo un guadagno restano validi.
- `names` cambia i nomi, per esempio per duplicare nello stesso conto.
- **Verso un altro provider** gli esiti non sono gli stessi: vanno prima registrati nel conto che riceve e poi indicati in `markets`
  (`{"nome nel documento": "nome qui"}`). Senza, la risposta è `imported: false` con `markets_needed`. Di un gruppo restano fuori, elencati in
  `left_out`, i mercati non indicati e la ricerca automatica, perché i filtri di un provider non significano nulla per un altro. Una soglia di
  prezzo resta quella scritta: va riletta, il nuovo mercato può avere commissioni e liquidità diverse.
- `settings_history` mostra le impostazioni attuali e ogni modifica, dalla più recente. Per tornare indietro si danno a `edit` quelle di `before`:
  `edit` accende tutte le regole, quindi vanno spente di nuovo quelle elencate in `rules_off_before`; per spegnerle serve anche il permesso `run`.
- `overview` (anche comando: `simmer-master-paper-service overview --config C`) mette i conti uno accanto all'altro e segnala in `same_name` i nomi
  presenti in più conti, con la somma dei budget.

**Disinstallare e reinstallare senza perdere dati:** fermare il servizio, eseguire `backup`,
conservare i due file del proprietario, rimuovere il programma. I ledger restano in
`/var/lib/simmer-paper` finché non si cancella quella cartella. Dopo la reinstallazione,
se i ledger ci sono ancora basta riavviare; altrimenti `restore`, poi `recover --confirm`.
Eseguire `restore` **prima** di avviare il programma o un client MCP: aprendo un conto mancante
lo creano vuoto e `restore` risponde `LEDGER_EXISTS`. In quel caso fermare tutto, verificare che
il ledger sia vuoto e spostare altrove la sua cartella `paper-v1-…`.

**Aggiornare il programma:**

1. Fermare il servizio e i client MCP. Un servizio vecchio lasciato acceso continua a lavorare e ignora i limiti che non conosce; i
   client MCP di gestione vecchi rispondono `ENGINE_VERSION` alla prima richiesta.
2. Eseguire `backup` **con il programma vecchio**: quello nuovo segna la copia come sua e il vecchio non la riaprirebbe.
3. Installare la versione nuova accanto alla vecchia, puntarci `current` e riavviare. I ledger si aggiornano da soli
   alla prima apertura; se i conti non tornano restano come prima e il programma non parte.
4. Controllare `status` e il report. Dopo un arresto regolare le strategie che erano attive riprendono da sole.

**Tornare alla versione vecchia:** una versione che non conosce alcune impostazioni, come il prezzo o la perdita
massima, le ignorerebbe. Per questo un ledger già aperto da questa versione è rifiutato da quelle precedenti
(`ENGINE_VERSION`, codice di uscita 2, nessun riavvio automatico). Per tornare indietro: fermare tutto, spostare altrove le
cartelle `paper-v1-…`, rimettere il programma vecchio ed eseguire `restore` con la sua copia, poi `recover --confirm`.
Ciò che è avvenuto dopo l'aggiornamento non c'è. Una versione precedente alla #271 non ha `backup` né `restore`.

Il giro completo (backup vecchio, aggiornamento, rifiuto del programma vecchio, ritorno con la copia) è provato offline il
28/12/2026 con il programma della #271 e un conto con un mercato registrato.

Il 28/12/2026 una prima versione è stata provata sulla VPS su un ledger nato da book pubblici veri:
backup e ripristino in un'altra cartella, conti uguali. L'interruzione a metà è provata solo offline. Un backup sulla stessa macchina
non protegge dalla perdita della macchina.

## Backtest con lo stesso motore

`simmer-master-paper-backtest` prova le strategie PAPER su prezzi passati. Non imita il
programma: usa lo stesso motore, in un conto vuoto che alla fine viene cancellato. Stop,
limiti, budget condivisi, coperture, gruppi, commissioni e profondità sono quindi quelli
del PAPER. Non usa rete né credenziali, e i conti del programma non vengono aperti.

```
simmer-master-paper-backtest convert --table prezzi.csv --markets mercati.json --tape nastro.jsonl
simmer-master-paper-backtest run --tape nastro.jsonl --settings mie.json [--options opzioni.json]
simmer-master-paper-backtest walk --tape nastro.jsonl --settings a.json --settings b.json --train-ms N --test-ms N
```

- `--settings` è il file di `export_settings`; più file vengono confrontati.
- Il **nastro** è un file privato (0600) di righe JSON. La prima dice formato, fonte
  (`imported` o `synthetic`), provider e mercati. Le altre, in ordine di tempo UTC in
  millisecondi, sono:
  - `["book", quando, esito, [[prezzo, quantità]…], [[prezzo, quantità]…], {game, start_ms}]`:
    offerte di acquisto e di vendita, a più livelli; l'ultimo elemento può mancare;
  - `["down", quando, esito, tipo]`: un guasto della fonte;
  - `["result", quando, esito, valore]`: il risultato, `null` se il mercato è annullato.
- Una riga non valida, fuori ordine o doppia fa rifiutare tutto il nastro.
- `convert` lo crea da un CSV con le colonne `at_ms,market,bid,ask,bid_qty,ask_qty,result`.
  Un prezzo senza quantità è rifiutato: la quantità non si inventa.
- `opzioni.json`: `opening_cash`, `fee_rate`, `markets` (nome nel file → nome nel nastro),
  `groups` (mercati di un gruppo, al posto della selezione automatica), `limits` e `pools`
  del conto, `from_ms`, `to_ms`, `by` e un elenco `stress`.
- `stress` rende il passato più difficile: `gap_ms` (tempo minimo fra due prezzi),
  `depth_share` (parte della quantità), `worse_price` (prezzo peggiore), `empty_every`
  (un prezzo ogni tanti resta senza offerte), `outages` (periodi senza prezzi).
- `walk` sceglie in un periodo le impostazioni migliori fra quelle date e le prova sul
  periodo successivo, che la scelta non ha visto. Non ne inventa e non ne modifica. Ogni
  periodo parte da un conto vuoto. Un periodo senza prezzi, o con una posizione aperta che
  non ha mai avuto un prezzo di acquisto, è segnalato e non conta nella somma.

La risposta riporta le impronte del nastro e delle impostazioni, i risultati, le posizioni
rimaste aperte al costo e all'ultimo prezzo di acquisto, gli acquisti non eseguiti con il
motivo, ciò che non è stato possibile portare (`left_out`) e le strategie senza prezzi.

Con il server MCP un client con il permesso `read` vede con `tapes` i nastri che l'operatore
ha messo nella cartella privata `tapes` accanto ai conti, e con `backtest` prova le proprie
strategie come sono impostate ora, con limiti e budget condivisi del conto. Nel conto non
cambia nulla. Il limite è di 3000 righe per richiesta.

**Che cosa non dice.** Un backtest dice che cosa sarebbe successo su quel nastro, non che
cosa succederà. Gli ordini simulati non muovono il mercato. Prezzi assenti dal nastro non
esistono per il motore. Il programma non registra ancora nastri da sé.

## Incidenti e ripresa

Un guasto del feed apre un incidente per ogni esito interessato. È salvato nel
ledger, quindi resta anche dopo un riavvio.

1. Le decisioni di acquisto in attesa sono annullate e non si aprono ingressi. Le
   vendite già decise restano, fino alla loro scadenza.
2. Senza un book valido non si simula nulla: **stop loss e take profit di quel mercato
   non lavorano finché il feed non torna**. Nessun dato vecchio è usato al loro posto.
   L'evento elenca le strategie scoperte (`unprotected`).
3. Al primo book valido i conti di ogni strategia sono ricostruiti dalle ricevute. Se
   non tornano, il programma si ferma. Poi le protezioni valutano subito quel book, al
   suo prezzo reale: una perdita maturata durante il guasto può superare la soglia.
4. Dopo tre book validi l'incidente si chiude e gli ingressi riprendono. Una regola
   `ONCE` non si consuma mentre gli ingressi sono bloccati, e i rami di vendita sotto un acquisto bloccato restano attivi.
5. Anche il risultato del mercato chiude l'incidente, pure su un esito che nessuna strategia segue più, purché ne sia seguito l'altro: se nessuno segue
   il mercato il risultato non viene letto. Dopo la
   conclusione su quell'esito non se ne aprono altri.

Le protezioni non si duplicano: ogni book è valutato una volta per strategia.

**Dopo un diniego del provider la ripresa non è automatica**: le posizioni di quel
mercato restano senza protezioni finché l'operatore, verificata la causa, non ferma
(o sospende) e riavvia una strategia del mercato. Vale anche con una posizione aperta,
e se la causa era locale, per esempio i certificati della macchina. Un riavvio del
programma non basta.

Finché l'incidente è aperto, le posizioni senza protezioni restano elencate in
`status` (`unprotected`), con causa e inizio. Un arresto pulito non viene dichiarato
finché un diniego pendente non sia persistito. Se la coerenza individuale del
registro locale non è confermata dalle ricevute, la modifica contabile viene rifiutata.
In caso di arresto incerto la consultazione diagnostica del registro resta separata
dalla disponibilità del servizio; la riconciliazione verificata di `recover` resta obbligatoria.

Ogni avviso è una riga `NOTICE {…}` su standard error, conservata da systemd
(`journalctl -u simmer-paper`), senza client AI. Un callback locale ritornato
normalmente viene confermato nel prefisso contiguo del conto, anche se un
avviso successivo fallisce. In caso di errore o conferma incerta non si
avanza il cursore oltre il prefisso confermato. Il canale resta
at-least-once: un crash tra consegna e conferma, una conferma non persistita
o un callback che consegna ma poi solleva un errore può ripetere l'avviso
con gli stessi conto, `history` e `seq`, scritti nella riga: soltanto tutti e tre insieme riconoscono una ripetizione. Non è una garanzia exactly-once verso stderr
o un destinatario esterno. Uno stato iniziale non ancora ispezionato è
`WAITING`; il risultato diagnostico per conto resta separato, e nel
campo aggregato `notices` (schema invariato) `FAILED` prevale su `WAITING`,
che prevale su `OK`. Un errore non viene cancellato dal successo di un
altro conto né durante un tentativo non ancora confermato. `OK` indica
l'ultimo controllo/conferma del canale, non la completezza di tutta la
coda. Un canale bloccato o chiuso non ferma il programma. Invii esterni
(posta, Telegram, webhook) non ci sono, per scelta del proprietario.

### Storico, livelli e scelta degli avvisi

`notifications` legge lo storico persistente di un conto, anche a programma fermo e da più lettori insieme.

- **Livello.** `CRITICAL` chiede qualcuno adesso: rifiuto di un provider (`FEED_DENIED`), incidente aperto o cambiato, risultato
  inutilizzabile, blocco generale, valutazione rifiutata, poco spazio (`ROOM_LOW`), arresto con un motivo, avvio dopo un arresto
  anomalo, book troppo sottile per calcolare le protezioni, copertura fermata da un limite. Tutto il resto è `ORDINARY`, stop loss compreso: è il motore che fa il suo lavoro.
- **Ripresa.** Il lettore conserva `cursor` e `history` dell'ultima risposta e richiede con `after` e `history`: non perde e non ripete nulla,
  anche dopo una disconnessione o un riavvio. `after` senza `history` è rifiutato (`ENGINE_HISTORY`). Un ripristino da una copia comincia
  un'altra storia, con un'identità estratta a caso e conservata nel registro, che non dipende dall'orologio: la risposta ha `reset: true` e riparte dall'inizio, anche se il registro ha già superato il vecchio cursore.
  L'identità di un avviso è conto, `history` e `seq` insieme. Non si riconosce una copia rimessa a mano, senza `restore`, o
  ripristinata con una versione del programma che non conserva ancora questa identità.
- **Filtri.** `level`, `kinds`, `strategy`, `from_ms` compreso, `to_ms` escluso; `chosen: true` toglie ciò che l'operatore ha spento.
- **Non eseguito** (`NOT_EXECUTED`, con `reason`): un budget, un limite, la commissione massima o un esito opposto hanno fermato un acquisto. È
  detto una volta per strategia e motivo, fino al prossimo scambio o a un nuovo `start`; per una copertura, una volta per ogni posizione che non copre. Una strategia già piena, in pausa o al limite
  al minuto non è un avviso: resta nell'ultimo esito di `report`.
- **Poco spazio.** `ROOM_LOW` arriva quando mancano meno di 128 MiB alla soglia di memoria o disco, prima dell'arresto; torna solo dopo essere
  risaliti di 256 MiB sopra la soglia. Senza soglie non c'è. Memoria e disco
  sono avvisi separati; un conto occupato riceve il suo al controllo seguente, senza ripeterlo agli altri.
- **Scelta** (`choose_notices`, permesso `run`): `mute` elenca i tipi ordinari da non consegnare; quelli critici non si possono spegnere. Lo
  storico resta completo. Ciò che è stato scritto mentre un tipo era spento, o che al momento dello spegnimento attendeva ancora la consegna, non viene consegnato quando si riaccende.
- **Riepilogo** (`summary`: `DAILY` o `WEEKLY`, altrimenti nessuno): un avviso `SUMMARY` alla fine di ogni giorno, o settimana dal lunedì, in UTC, con
  netto realizzato, commissioni, posizioni chiuse, acquisti non eseguiti e incidenti. Il primo parte dalla scelta; dopo un'assenza ce n'è uno
  solo per tutto il periodo.

Se un altro processo tiene occupato il registro, la lettura degli avvisi attende
al massimo 0,05 s e la conferma 0,5 s per conto, invece di 5 s: feed e protezioni
PAPER non restano fermi per gli avvisi. Il conto risulta `FAILED` e si riprova al
giro successivo; una conferma mancata ripete gli avvisi, non li perde. All'arresto
non c'è un giro successivo: il programma attende il registro per circa 4 s, per l'insieme
dei conti (di rado fino a circa 8 s, se è occupato anche alla conferma). Ciò che resta viene
inviato all'avvio seguente, e lo stato salvato lo dice: `notices` diverso da `OK`. Le altre
operazioni sul registro conservano l’attesa di 5 s. Resta un limite: un callback
che non ritorna trattiene gli avvisi dei conti successivi, non il programma.

## Regolamento

Si applica solo un risultato finale esplicito: `payouts` del condition Polymarket
con somma 1, oppure `result` yes/no di un mercato Kalshi `finalized`, non
contraddetto da `settlement_value_dollars`. Altrimenti la posizione resta aperta e
compare `RESULT_UNUSABLE`. Le strategie del mercato regolato si fermano.

## Limiti

- I test sono offline, con trasporti iniettati. Il 28/12/2026 il programma ha seguito partite vere con dati pubblici,
  su Polymarket e Kalshi, per meno di un'ora alla volta. **Il funzionamento H24 non è dimostrato**: serve il collaudo di
  almeno 24 ore sulla VPS con i client AI scollegati.
- La liquidità consumata è ricordata per esito. Comprare YES e vendere NO usa la
  stessa liquidità reale, ma qui conta due volte.
- La liquidità consumata non torna disponibile finché quel prezzo resta visibile:
  nessun feed dimostra che sia stata rinnovata. Se il prezzo sparisce e ritorna senza scambi nel
  mezzo, resta consumata. Su un mercato fermo una strategia
  può non riuscire più a comprare, o uno stop loss restare in
  `EXIT_DEPTH_INSUFFICIENT`, per un tempo indefinito.
- Report, cashout e apertura rileggono tutte le ricevute: il costo cresce con lo
  storico. Centinaia di uscite parziali senza mai tornare a zero possono esaurire
  la precisione del costo medio; l'operazione è allora rifiutata.
- La commissione è `tasso × prezzo × (1 − prezzo)` senza arrotondamento, uguale per
  tutti i mercati del conto. I tassi dell'esempio sono da verificare sui listini.
- Mercati Kalshi scalari non ci sono.
- I limiti di SX Bet sono nella [sua sezione](#sx-bet).

## SX Bet

Stato: **codice e prove offline; nessuna lettura autentica fatta da questo programma**. Il book di SX Bet richiede una chiave con il
permesso «Market data: read». Senza `--sx-read-env` il programma non ne legge nessuna e un conto SX Bet resta
`DENIED`, codice `SX_KEY_MISSING`; riavviando il programma con la chiave riprende da sé, senza un nuovo `start`. **Usarla in un processo permanente richiede un'autorizzazione del proprietario.**

```
simmer-master-paper-service run --config C --sx-read-env /percorso/privato/mainnet-read.env
```

| File | Provider del conto | Rete |
| --- | --- | --- |
| `mainnet-read.env` | `SX_BET` | mercato reale, `api.sx.bet` |
| `read.env` | `SX_BET_TORONTO` | rete di prova, `api.toronto.sx.bet`: prezzi e liquidità non sono quelli reali |

Sono i file già usati dalle [letture del conto](P2_SX_MAINNET_OWNER_BALANCE_READ.md) e da
[Toronto](SX_TORONTO_READ_RUNTIME.md): 0600, in una cartella 0700. L'opzione si può ripetere, una volta per rete. La rete dipende dal
nome del file e della variabile: una chiave non arriva mai all'altra rete. Una lista fissa di sei indirizzi, solo GET; la chiave
accompagna solo il book. Prima di ogni altra lettura si verificano rete e decimali dell'USDC.

- **Prezzi.** Un ordine in attesa vuole l'esito del suo lato, quindi è un'offerta di acquisto di quell'esito e, per chi punta, un
  prezzo di vendita dell'altro: uno meno il suo. L'importo diventa quote dividendo per il prezzo, arrotondate per difetto al
  milionesimo. Fonte: [The order book](https://docs.sx.bet/developers/order-book.md), il cui esempio è una prova di regressione.
- **Book valido.** Come Kalshi: book, stato del mercato, book, e conta solo ciò che c'era in entrambi. In più la versione pubblicata
  non può tornare indietro (`BOOK_VERSION_BACK`), anche se il feed viene riaperto. Ogni conto confronta solo i book letti da sé. L'ultima versione è ricordata finché il programma è
  acceso: **subito dopo un riavvio** una copia vecchia, se il provider la dà in entrambe le letture, non si riconosce. Il provider non dà l'ora del book: vale quella locale, e `freshness_ms` si sceglie come per Kalshi.
- **Risultato.** Solo `outcome` con `reportedDate` su un mercato `INACTIVE`: 1, 2, oppure 0 (annullato), che restituisce il costo delle
  quote ancora in mano. Ogni altro valore è `RESULT_UNUSABLE`: la posizione resta. Un mercato `ACTIVE` con un risultato, o con uno stato
  diverso da questi due, non si scambia e non si regola (`MARKET_STATUS_UNKNOWN`).
- **Linee a quarti** (`-0,75`, `2,25`) e multiple sono rifiutate (`MARKET_TYPE_UNSUPPORTED`): possono pagare a metà e il
  risultato pubblicato non lo dice.
- `minutes_to_start` usa `gameTime` della riga del mercato. Minuto e gol non sono usati (`GAME_NOT_SUPPORTED`): formato e verso
  casa-trasferta non sono verificati.

Differenze dal vero, da conoscere prima di leggere un risultato:

- **La commissione SX Bet si paga alla fine e solo sulla vincita**, a un tasso del singolo conto (`takerPayoutFee`). Qui si usa la formula comune, `tasso × prezzo ×
  (1 − prezzo)` all'acquisto: è la stessa cifra **in media**, se il prezzo è giusto, non sulla singola scommessa. Chi vince qui paga meno del vero, chi perde paga
  qualcosa che nel vero non pagherebbe.
- Su SX Bet non si vende: si punta sull'esito opposto. Una vendita simulata al prezzo di acquisto dà lo stesso risultato se il mercato si
  conclude, **ma se è annullato** nel vero tornano entrambe le puntate, mentre qui il guadagno o la perdita della parte venduta resta.
  Non riguarda solo le partite annullate: anche il pareggio esatto su una linea intera (`NO_GAME_OR_EVEN`) è un annullamento.
- Non sono simulati il ritardo sulle puntate (`bettingDelay`), l'importo minimo e la commissione sui rimborsi.
- Ogni giro legge un mercato con una richiesta al catalogo e due al book. SX Bet ammette 500 richieste al catalogo al minuto per indirizzo:
  con `poll_ms` 5000 al massimo circa 36 mercati, ricerca compresa.
- **Per tornare a un programma che non conosce SX Bet** bisogna prima togliere i suoi conti dalla configurazione: altrimenti rifiuta tutto,
  anche i conti Kalshi e Polymarket (`INVALID_CONFIGURATION`). I registri restano e si possono rimettere dopo.

## Condizioni sulla partita

Oltre al prezzo e alla profondità, una regola può leggere la partita. Quando si crea la strategia, un campo che
non è in questa tabella viene rifiutato.

| Campo | Significato | Polymarket, calcio | Kalshi, calcio | Altri sport | SX Bet |
| --- | --- | --- | --- | --- | --- |
| `bid_micros`, `ask_micros`, `spread_micros` | prezzo, milionesimi | sì | sì | sì | sì |
| `bid_probability`, `ask_probability` | lo stesso prezzo, 0–1: probabilità implicita | sì | sì | sì | sì |
| `bid_qty`, `ask_qty` | quantità al miglior prezzo | sì | sì | sì | sì |
| `bid_depth`, `ask_depth` | quantità su tutti i livelli del book ricevuto | sì | sì | sì | sì |
| `bid_change_Nm`, `ask_change_Nm`, con N da 1 a 60 | variazione percentuale del miglior prezzo rispetto a N minuti prima | sì | sì | sì | sì |
| `game_minute` | minuto pubblicato | sì | sì | mai vero né falso | mai vero né falso |
| `goals_home`, `goals_away` | gol casa, gol trasferta | sì | sì | mai vero né falso | mai vero né falso |
| `goals_total`, `goals_difference` | somma; casa meno trasferta | sì | sì | mai vero né falso | mai vero né falso |
| `minutes_to_start` | minuti interi all'inizio pubblicato, per difetto; negativi da quel momento in poi | sì | sì | sì | sì |

- Fonte Polymarket: riga pubblica del mercato (`score`, `elapsed`, `period`, `live`, `ended`, `updatedAt` dell'evento).
  Fonte Kalshi: `milestones`, per trovare l'unica partita dell'evento, poi `live_data` di quella partita. Letture ogni
  15 secondi circa e solo se una strategia attiva usa questi campi. Una partita alla volta, su un canale separato: una
  risposta lenta non ritarda prezzi e protezioni.
- **Kalshi non pubblica l'ora del dato.** Il programma usa il dato solo dopo aver visto avanzare il minuto tra due
  letture, e lo considera vecchio quanto l'ultimo avanzamento, o quanto l'ultimo punteggio nuovo visto nello stesso minuto: un gol non aspetta il minuto dopo. All'avvio serve quindi circa un minuto. Una
  risposta inutilizzabile, una pausa oltre 180 secondi o l'orologio locale portato indietro non provano un avanzamento. Dopo
  180 secondi di minuto fermo la condizione è sconosciuta: succede sempre nell'intervallo, dopo i primi tre minuti. Un
  ritardo costante della fonte non si può riconoscere. Se nello stesso minuto torna un punteggio già superato, può essere una pagina vecchia o
  un gol annullato: il punteggio è sconosciuto (`GAME_SCORE_UNCERTAIN`) finché non torna l'ultimo o il minuto non avanza. Il minuto resta
  valido. Se la fonte alterna pagine vecchie e nuove, l'istante attribuito al dato può essere di qualche decina di secondi troppo recente.
  Prove su ordine casa-trasferta e formati: `evidence/kalshi-soccer-20261228/README.md`.
- Periodi accettati: `1H`, `HT`, `2H` su Polymarket; `1st`, `Halftime`, `2nd` su Kalshi. **Supplementari e rigori restano sconosciuti**, perché non è noto come li scriva
  il provider. Nell'intervallo il punteggio c'è, il minuto no.
- Un dato assente, scritto in un'altra forma (per esempio `45+2`) o aggiornato dal provider da più di
  180 secondi rende la condizione **sconosciuta**: la regola non decide. Lo stesso vale prima dell'inizio e a
  partita finita. Il perché è nell'evento `GAME_UNAVAILABLE`, che si legge con `events`: `SPORT_UNSUPPORTED`,
  `GAME_NOT_LIVE`, `GAME_PERIOD_UNSUPPORTED`, `GAME_TIME_UNKNOWN`, `GAME_TOO_OLD`,
  `GAME_TIME_AHEAD` (orario del provider nel futuro), solo Kalshi `GAME_SCORE_UNCERTAIN` (vedi sopra), `GAME_UNKNOWN` (nessuna partita, o più di una, per
  quell'evento) e `GAME_SIDES_UNCLEAR` (la fonte segnala squadre invertite), o il codice dell'errore di lettura. Lo stesso motivo si registra
  al massimo una volta ogni 10 minuti per mercato.
  Se manca solo il minuto o solo il punteggio non c'è un evento.
- Stop loss, take profit, trailing stop e coperture non dipendono dalla partita e continuano se la lettura fallisce.
  **Due eccezioni, come per ogni altra lettura.** Se il provider rifiuta l'accesso (401, 403, 451) si ferma il feed di
  quel mercato. Se impone un limite di frequenza (429, o 503 con `Retry-After`) la pausa vale per tutti i mercati di
  quel provider. In entrambi i casi si fermano anche le protezioni e la posizione compare tra quelle non protette.
- **Variazioni di prezzo:** `ask_change_15m` maggiore o uguale a 10 vuol dire che il miglior prezzo di acquisto è salito di almeno il 10% in un quarto d'ora
  (da 0,40 a 0,44; in quote decimali è una **discesa**, da 2,50 a 2,27). È relativa al prezzo di allora, non in punti, ed è arrotondata a sei decimali.
  Serve l'intera finestra di osservazione continua: dopo un avvio, un incidente, un `halt`, una riapertura del feed, un salto dell'orologio locale di oltre 5 secondi o più di un minuto senza
  un prezzo valido (con `poll_ms` alto, tre giri) la condizione è sconosciuta
  finché non sono passati di nuovo gli N minuti. Conta l'ora in cui il programma ha visto il prezzo. Rifiuti più brevi di
  così non azzerano la finestra. Su prezzi molto bassi un solo centesimo è già una variazione grande.
- **`minutes_to_start`** è l'orario in calendario, non il fischio d'inizio: con un ritardo diventa negativo a partita non
  cominciata, e se il provider sposta la partita segue il nuovo orario. Esempio: solo nell'ultima ora prima dell'inizio, `BETWEEN` 0 e 59 (a 60 minuti e mezzo il valore è ancora 60). Fonte Polymarket:
  orario del mercato, solo se il suo unico evento pubblica lo stesso; letto ogni 15 secondi circa; una risposta con `updatedAt` più vecchio di una già vista è ignorata. Fonte Kalshi: `start_date`
  dell'unica `milestone` dell'evento; letto ogni 5 minuti circa, o dopo un minuto se la lettura fallisce o l'orario non è pubblicato; anche qui una pagina con `last_updated_ts` più vecchio è ignorata.
  Quest'ordine resta se il feed si riapre, non dopo un riavvio del programma. Se manca la condizione è sconosciuta (`GAME_UNAVAILABLE`,
  codice `START_UNKNOWN`); se la lettura fallisce l'ultimo orario vale ancora 10 minuti.
- **Ordine dei rami:** si valutano dall'alto e un ramo sconosciuto ferma quelli sotto. Mettere le regole sulla partita
  dopo quelle sul solo prezzo, altrimenti queste non scattano finché la partita non è in corso.
- `CROSS_ABOVE` e `CROSS_BELOW` sui campi della partita e su `minutes_to_start` sono rifiutati (`ENGINE_GAME_CROSS`): usare `CHANGED`, oppure `GTE` o `LTE` dentro `ONCE`.
- Una regola si valuta quando arriva un nuovo book, non al momento del gol. Il punteggio arriva in ritardo rispetto
  al campo e i prezzi si muovono prima: **non è un modo per anticipare il mercato**.
- `updatedAt` riguarda l'intero evento: il provider non dichiara a parte l'ora del punteggio.
- L'ordine casa-trasferta è verificato sul calcio, il 28/12/2026: concorda con il risultato ufficiale in 162 partite
  concluse su 162, in 23 competizioni ([elenco](../evidence/polymarket-soccer-20261228/README.md)). Per gli altri sport
  non c'è una prova, quindi non si usa.
- Il backtest su nastri di prezzi rifiuta questi campi, perché i nastri non li contengono.

## Campionati per nome

Chi usa il programma crea la strategia, chiede quali campionati ci sono e sceglie. Il programma non sceglie e non avvia niente.

```json
{"action": "leagues"}
{"action": "leagues", "sport": "Soccer"}
{"action": "apply_group", "group": "calcio-tre", "source": "calcio", "sport": "Soccer",
 "leagues": ["NOME", "CODICE"], "selection": {"side": "yes", "from_h": 0, "within_h": 48, "start": true}}
```

- `leagues`: per ogni provider gli sport o, per uno sport, i campionati con nome e codice. Sport e nomi sono quelli pubblicati, nella lingua del
  provider; un nome assente è `null`.
- **Kalshi** ha un elenco, e sono le sue **serie**: di solito una serie è un campionato con un tipo di mercato, quindi lo stesso
  campionato può comparire in più voci, ma il provider non garantisce che ogni serie sia un campionato. L'elenco non è una copertura
  verificata: decide chi legge il nome. Polymarket risponde `LIST_NOT_SUPPORTED`: i codici si danno ancora a mano in `select_markets`.
- **SX Bet** ha un elenco dei campionati con eventi aperti. L'elenco è pubblico; per usarne uno serve la [chiave di lettura](#sx-bet), altrimenti la ricerca
  è rifiutata (`SX_KEY_MISSING`). `SX_BET_TORONTO` compare solo dove è o è stato in uso.
- Gli elenchi li legge il programma mentre gira, anche di un provider senza conto, una volta al giorno (`at_ms`); dopo un errore (anche del disco) riprova ogni 15 minuti e tiene l'ultimo valido, con
  l'errore in `code`; un errore del disco non può essere scritto e si vede solo da `at_ms` che non avanza. Dopo un rifiuto del provider riprova solo al prossimo avvio. La lettura viene dopo la ricerca dei mercati, ma se è lenta
  ritarda la ricerca successiva; prezzi e protezioni non aspettano. All'arresto si attendono al massimo le due richieste di una lettura SX Bet. Lo strumento MCP legge il file e non accede alla rete.
- `apply_group` copia le impostazioni di un gruppo in un gruppo nuovo e **fermo**, con la ricerca sui campionati indicati; parte solo con `start_group`.
  Il gruppo di origine non cambia. Un errore o un'interruzione non lasciano un gruppo a metà; ripetere la richiesta dà `ENGINE_GROUP_EXISTS`;
  un'origine rimossa dà `ENGINE_TRANSITION`.
- **Vale per un solo conto, quindi per un provider.** `source` è il gruppo con quel nome in quel conto: in un altro conto lo stesso nome può avere
  regole diverse, o non esistere (`ENGINE_GROUP_UNKNOWN`). La risposta mostra conto, provider, impostazioni copiate, nomi scelti e data dell'elenco (`listed_at_ms`, con l'eventuale errore in `list_code`). Per usare la stessa strategia su un
  altro provider va prima creata in quel conto, con i limiti decisi da chi la usa. **Il budget non è in comune:** 100 in due conti sono 200.
- Un nome vale se è uguale a quello pubblicato, senza contare maiuscole e spazi; un codice dev'essere identico. Se anche uno solo è sconosciuto
  (`LEAGUE_UNKNOWN`) o comune a più voci, anche codice di una e nome di un'altra (`LEAGUE_AMBIGUOUS`), **non viene creato nulla** e la risposta elenca fino a 20 alternative.
  Se una voce resta ambigua comunque la si chiami, il suo codice si dà in `select_markets`.
- Un doppione conta una volta. Al massimo 20 codici per gruppo, come nella selezione.

## Selezione automatica dei mercati

Un gruppo appartiene a un solo provider, quello del suo conto. `side`, `from_h`, `within_h` e `start` valgono per tutti.

Esclusioni, facoltative, per tutti; vincono sempre sugli altri filtri e lo stato le conta in `EXCLUDED`:

- `exclude`: fino a 200 codici da non aggiungere. Kalshi: ticker dell'evento, cioè tutti i suoi mercati,
  o del singolo mercato. Polymarket: `condition`, in minuscolo. SX Bet: `sportXeventId` della partita, o `marketHash`;
- `exclude_outcomes`: fino a 50 testi. Kalshi: il testo dell'esito YES. SX Bet: il nome dell'esito da comprare. Polymarket: `groupItemTitle` o,
  nei mercati fra due nomi, anche uno dei due. Se il testo da confrontare non è pubblicato, il mercato è
  escluso. Vale per il singolo mercato: per escludere una partita intera su Kalshi serve, in `exclude`, il ticker
  dell'evento di ognuna delle serie indicate.

Maiuscole e spazi esterni o ripetuti non contano; per il resto il testo deve essere quello pubblicato, accenti compresi. **Un
errore di scrittura non è segnalato.** `EXCLUDED` conta solo i mercati attivi e nella finestra oraria, compresi quelli
esclusi perché senza nome, e a zero non compare: da solo non prova che ogni voce sia giusta. Conviene copiare i testi
dai mercati pubblicati. Su Polymarket, un mercato escluso in un protocollo lo è anche nell'altro, anche quando
in uno dei due manca il nome; il conteggio è di righe, quindi può valere due.

Un'esclusione vale per le aggiunte future: i mercati già nel gruppo restano.

### Kalshi

```json
{"action": "select_markets", "group": "calcio", "selection": {
  "series": ["SERIE"], "types": ["TIPO"], "outcomes": ["TESTO"],
  "side": "yes", "from_h": 0, "within_h": 48, "start": true}}
```

- `series`: da 1 a 20 serie Kalshi; una serie identifica lega e tipo di mercato;
- `types` (facoltativo): tipo pubblicato dell'evento, cioè lo sport;
- `outcomes` (facoltativo): testo esatto dell'esito YES. Senza, si prendono i
  mercati di tutti gli esiti, finché ci sono posti: un evento può entrare a metà;
- `from_h`, `within_h`: inizio tra quante ore, al massimo 60 giorni.
- `min_volume_24h` (facoltativo): numero intero di contratti scambiati nelle ultime 24 ore, come pubblicati da Kalshi
  (`volume_24h_fp`). Lo stato conta in `VOLUME` i mercati sotto la soglia e in `VOLUME_UNKNOWN` quelli senza il dato: restano
  fuori entrambi. Il controllo avviene quando il mercato è trovato: a una ricerca successiva un mercato cresciuto può
  entrare, mentre uno già nel gruppo resta anche se il volume cala. **Polymarket rifiuta questo filtro**, perché il suo
  schema ufficiale non dichiara l'unità del volume.

L'inizio è `start_date` della milestone di cui l'evento è primario. Se manca, se ce ne sono
due diversi o se una milestone dello stesso evento è senza data o tipo, l'evento è escluso:
non si usa la chiusura del mercato al suo posto. L'inizio si ricontrolla al momento
dell'aggiunta. Un mercato che non si può aggiungere (nome già usato o non ammesso dalle
regole, identificativo troppo lungo, già concluso, legato ad altro) è escluso e contato;
gli altri proseguono.

### SX Bet

```json
{"action": "select_markets", "group": "calcio", "selection": {
  "series": ["30"], "types": ["2"], "outcomes": ["Over 2.5"],
  "side": "yes", "from_h": 0, "within_h": 48, "start": true}}
```

- `series`: da 1 a 20 `leagueId`, i codici dell'elenco dei campionati;
- `types` (facoltativo): [tipi di mercato](https://docs.sx.bet/api-reference/market-types.md), per esempio 1 (1X2), 2 (over/under), 3 (handicap). **Conviene indicarli**:
  ogni linea di ogni partita è un mercato, e oltre 5.000 per campionato la ricerca è rifiutata (`SELECTION_TOO_WIDE`);
- `side`: `yes` compra il primo esito, `no` il secondo;
- `outcomes` (facoltativo): nome esatto dell'esito **da comprare**, linea compresa. Con `side` `no`, per esempio `Under 2.5`;
- `min_volume_24h` è rifiutato: SX Bet pubblica solo se un mercato è mai stato scambiato.

Linee a quarti e multiple sono contate in `TYPE`. Con `exclude`, un mercato di cui non si sa con certezza la partita è lasciato fuori
(`EVENT_UNKNOWN`). L'elenco finisce solo quando il provider non indica un'altra pagina, e una ricerca incompleta **non aggiunge nulla**:
se la risposta contiene un altro campionato o tipo (`SELECTION_FILTER_IGNORED`) o una pagina già vista ritorna
(`SELECTION_PAGES_REPEATED`) è `REFUSED`, fino a filtri nuovi o a un riavvio; se un mercato compare due volte (`SELECTION_PAGES_MOVED`)
l'elenco è cambiato durante la lettura, e si ripete alla ricerca successiva.

### Polymarket

```json
{"action": "select_markets", "group": "calcio", "selection": {
  "tags": ["104319"], "types": ["moneyline"], "outcomes": ["Nome squadra"],
  "side": "yes", "from_h": 0, "within_h": 48, "start": true}}
```

- `tags`: identificativi delle leghe, cioè `primaryTagId` dell'elenco pubblico
  `https://gamma-api.polymarket.com/sports`;
- `types`: tipi di mercato pubblicati (`/sports/market-types`), come `moneyline` o `totals`. Al
  massimo 20 coppie lega–tipo;
- `outcomes`, mercati Sì/No: testo esatto di `groupItemTitle`, di solito la squadra; `side`
  sceglie Sì o No. Mercati fra due nomi (due giocatori, Over/Under): serve il nome da prendere, e
  `side: "no"` prende l'altro. Se manca o sono indicati entrambi, il mercato è escluso.

L'inizio è `gameStartTime` del mercato e deve coincidere con `startTime` del suo evento;
altrimenti il mercato è escluso (`NO_SINGLE_START`). Si leggono entrambi i protocolli, v1 e v2.
Ogni riga deve riportare la lega e il tipo richiesti: se il provider ignora un filtro, la
lettura è scartata (`FILTER_MISMATCH`), non aggiunge mercati e si ritenta dopo 10 minuti: lo mostra lo
stato, senza avviso. Lo stesso mercato pubblicato in v1 e v2 entra una volta sola. Oltre 1000 mercati per coppia e protocollo:
`SELECTION_TOO_WIDE`.

### Per entrambi

Lo stato mostra in `selections` l'ultima ricerca di ogni gruppo: trovati, aggiunti, esclusi e
perché. Resta visibile anche a gruppo pieno, fermo o sospeso, finché la ricerca è attiva.
`INTERRUPTED` conta i mercati non esaminati perché, durante le aggiunte, il gruppo è stato
fermato, l'account bloccato o i filtri cambiati. Dopo lo sblocco si riprovano alla ricerca
successiva, entro 10 minuti; con nuovi filtri subito.

- La ricerca si ripete ogni 10 minuti e legge tutte le pagine, con un secondo di pausa fra una
  e l'altra. Usa lo stesso canale dei feed del provider: ogni pagina lenta li fa attendere, e un
  limite di frequenza del provider ferma insieme ricerca e feed.
- Oltre 2000 eventi per serie Kalshi non sceglie su dati parziali (`SELECTION_TOO_WIDE`). Un evento
  malformato fa rifiutare tutta la lettura.
- Un rifiuto, `SELECTION_TOO_WIDE` compreso, produce un avviso `SELECTION_REFUSED` e non si
  ritenta fino a nuovi filtri o al riavvio del programma.
- All'arresto non si chiedono altre pagine: si attende al massimo quella in corso.

Polymarket: il 28/12/2026 il filtro è stato eseguito su dati pubblici veri, con 10 letture: due
leghe di calcio, 99 mercati vincitore riconosciuti; con `totals` e i nomi, 237 scelti e 75 esclusi. È una
lettura singola, senza ledger né strategie: non prova il funzionamento continuo.

Kalshi: il 28/12/2026 il filtro è stato eseguito su dati pubblici veri, una volta: tre serie di calcio, tipo
`soccer_tournament_multi_leg`, esito `Tie`, 26 ore: 18 partite scelte, 36 mercati di altri esiti e 45 eventi fuori orario
esclusi. Restano da verificare, sui campionati scelti: che `start_date` sia l'inizio effettivo della partita; che
`primary_event_tickers` leghi l'evento alla partita anche per le serie diverse dal vincitore; la stabilità nel tempo del
testo dell'esito (`yes_sub_title`).
