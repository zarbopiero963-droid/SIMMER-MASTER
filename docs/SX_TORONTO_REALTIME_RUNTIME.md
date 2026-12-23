# SX Bet Toronto, runtime locale dei book in tempo reale

Unità TOR-REALTIME-RUNTIME (U52). Processo locale esplicito, solo lettura.
Non aggiunge strumenti o route MCP al runtime remoto. Non attiva un servizio,
una porta pubblica o un collector nelle installazioni esistenti.

Installazione in un ambiente Python isolato su Debian/Ubuntu, con curl e il
bundle CA di sistema. Usare il file `read.env` privato già descritto in
[SX_TORONTO_READ_RUNTIME](SX_TORONTO_READ_RUNTIME.md). La chiave già abilitata
per letture e token realtime resta sulla macchina autorizzata.

```text
python -m pip install '.[toronto-realtime]'
simmer-master-sx-toronto-realtime --read-env /percorso/privato/read.env \
  --book 'MARKETHASH=EVENTID' --observe-seconds 45
```

Sostituire `MARKETHASH` (0x + 64 caratteri esadecimali minuscoli) e `EVENTID`
con una coppia verificata dal catalogo Toronto. Ripetere `--book` per
sottoscrizioni simultanee. La selezione locale esplicita, limitata a 32 coppie
per contenere il lavoro iniziale di snapshot seriali, non è un limite del
provider. Il catalogo non è scansionato automaticamente. Senza
`--observe-seconds` il processo continua finché l'operatore lo ferma o viene
rilevato un diniego; il comando produce solo diagnostica aggregata. Non stampa
credenziali, payload, identificativi di canale, livelli, percorsi locali o
eccezioni del provider. Non abilita esecuzioni né trasferimenti.

## Confini del trasporto

1. Metadati Toronto OBv3 verificati tramite chain ID `79479957` in entrambe
   le posizioni documentate, proxy identificato attraverso il binding del
   runtime di lettura. Se configurato il proxy atteso deve coincidere.
2. TLS ordinario con verifica identità e CA di sistema
   (`/etc/ssl/certs/ca-certificates.crt`), destinazione immutabile
   `wss://realtime.toronto.sx.bet/connection/websocket`, senza proxy
   d'ambiente né redirect (anche sulla stessa origine). Un diniego di
   handshake o errore TLS riconosciuto non viene aggirato. Le chiusure
   terminali di Centrifugo e le revoche terminali della sottoscrizione
   fermano tutta l'istanza locale; non sono trattate come perdita di rete.
   Un'invalidazione temporanea 2502 rimuove il cursore del solo canale
   coinvolto prima della successiva sottoscrizione e reseed.
3. Solo dopo l'upgrade verificato, GET autenticato a
   `https://api.toronto.sx.bet/user/realtime-token-v3/api-key`. Il token
   effimero è inviato nel comando JSON `connect` e resta in memoria; non
   compare in URL, CLI, schema o log di trasporto.
4. Si usa il protocollo JSON documentato di Centrifugo, in un sottoinsieme
   esplicitamente di sola lettura. L'SDK Python Centrifuge 0.7.0 è una
   referenza contrattuale, non il trasporto: non espone un'opzione pubblica
   per impedire tutti i redirect. Il pin opzionale `websockets==16.0`
   e la prova locale con risposta 308 verificano l'intercettazione prima di
   qualsiasi invio del token sull'endpoint reindirizzato.
5. Le sole sottoscrizioni sono `orderbook_v3:{marketHash}` già autorizzate
   dalla selezione locale. Rifiutati canali aggiunti dal server o push
   estranei. Nessun comando di pubblicazione, history, RPC o aggiornamento
   delle impostazioni. Nessun fallback anonimo, mainnet, altri provider o
   fixture.

## Lettura, freschezza e recupero

- Per ogni ACK, uno snapshot REST della stessa coppia e stesso ambiente
  con `showTakerPerspective=false`. La versione del book è confrontata
  anche quando una pubblicazione precede la risposta REST. Ogni versione
  valida sostituisce il book intero, non applica delta; un book vuoto è
  rappresentato come tale, non come disconnessione o mancanza di permessi.
- La vista locale in memoria distingue `REST_SEED`, `STREAM`, `STALE` e
  `UNAVAILABLE`. Una ricevuta, un heartbeat, un replay identico o un ACK
  non prolungano la freschezza. Lo snapshot usa l'inizio della richiesta;
  la pubblicazione usa il timestamp `tags.publishedAt` per sottrarre il
  ritardo già accumulato dalla finestra di freschezza. Il ritardo osservato
  risente della sincronizzazione degli orologi. Il timestamp del più
  recente ordine su un livello non è la data di ricezione del book.
- Alla perdita della connessione il book precedente non è più visibile;
  un risultato REST tardivo della generazione chiusa viene scartato.
  Sulla riconnessione si propone il cursore validato in memoria, con
  epoch/offset per canale. Si verifica la sequenza contigua di replay
  quando il server dichiara `recovered=true`, e si richiede sempre un nuovo
  snapshot REST. Se questo è scaduto o più vecchio della versione già
  osservata, il solo sostituto ammesso è un book WebSocket completo e
  ancora fresco, non proveniente da replay, con canale, hash, evento,
  sequenza e versione validati. Una pubblicazione più vecchia, stantia
  o di un altro mercato non riapre la vista. Se il recupero manca, il
  nuovo ACK è unicamente un nuovo punto di partenza e la nuova baseline
  non ricostruisce la cronologia mancante. Il riavvio parte a freddo, con
  sottoscrizione e nuovi snapshot; non è promessa una cronologia durabile.
- Il namespace del singolo book conserva una sola pubblicazione e non
  supporta history esplicita. Il namespace aggregato per evento ha
  capacità diverse ed è fuori perimetro.
- Telemetria distinta per handshake, autenticazione, ACK, recupero
  dichiarato (`transport_recovered_declared`) e range validato
  (`transport_recovered`). Si separano pubblicazioni replay/realtime,
  aggiornamenti WebSocket validati (`stream_valid_updates`) e resi
  effettivamente visibili (`stream_updates`). Un replay incompleto non
  supera il controllo del range. Lo stato
  di un processo che “si connette” non equivale a copertura realtime o H24.

## Livelli di prova

| Superficie | Riscontro |
|---|---|
| Baseline Agent37 precedente | Token 200; tre ACK; riconnessione con `recovered=true` e posizione conservata; zero pubblicazioni da recuperare. Non è una prova sul runtime U52. |
| Baseline scansione quote | 1.620 risposte senza offerte e tre book vuoti; scansione interrotta da 403. Non prova che Toronto sia priva di liquidità. |
| Candidato locale | Fixture deterministiche su più canali più handshake redirect via loopback, nessuna credenziale o chiamata al provider. |
| U52 su Agent37 | NOT_RUN in questa evidenza. Richiede smoke in sola lettura sullo SHA esatto. |
| Quote e recupero di pubblicazioni autentiche | NOT_RUN: occorre osservare vere variazioni, distinguere book vuoti e verificare la parità con REST. |
| Stabilità H24 e ChatGPT/Claude | NOT_RUN: un test di connessione breve e la CI non abilitano né certificano questi ambienti. La configurazione MCP remota è separata. |
| Acquisti, vendite, firme, ordini e mainnet | Esclusi. |

Fonti: [SX Bet Initialisation](https://docs.sx.bet/developers/realtime-initialization),
[SX Bet Reliability](https://docs.sx.bet/developers/realtime-reliability),
[SX Bet Channel and limit reference](https://docs.sx.bet/developers/realtime-reference),
[SX Bet Order Book Updates](https://docs.sx.bet/api-reference/channel-orderbook-v3),
[Centrifugo client protocol](https://centrifugal.dev/docs/transports/client_protocol),
[Centrifugo protocol codes](https://centrifugal.dev/docs/server/codes),
[Agent37 #115](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/115#issuecomment-7908658700).

## Correzione del binding evento per lo snapshot REST (23/12/2026)

La [documentazione del singolo snapshot](https://docs.sx.bet/api-reference/get-market-orderbook-snapshot)
non richiede `eventId` nel payload del book, mentre il
[channel WebSocket](https://docs.sx.bet/api-reference/channel-orderbook-v3)
lo include esplicitamente. Il [collaudo Toronto #115](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/115#issuecomment-7993402072)
su main `70d6d38` ha confermato il payload REST senza eventId, hash
corretto e book vuoto 0/0. Lo snapshot per evento ha restituito il parent
esatto ma nessuna riga nel campione; non viene usato come fallback. In
precedenza il parser tollerava l'assenza del campo appoggiandosi alla
selezione dell'operatore, senza una distinta prova provider della coppia.

Per ogni seed REST, incluso il ripristino successivo alla riconnessione,
l'adattatore verifica ora la coppia mercato/evento con la GET pubblica
ufficiale [findMarkets](https://docs.sx.bet/api-reference/get-markets-find), sullo stesso ambiente Toronto, con un solo hash
esplicito. È richiesta una singola riga con l'hash esatto e identificativo
evento univoco corrispondente; si riusa la stessa convalida D1 degli alias
`sportXeventId` / `sportXEventId`. Nessun seed da riga assente,
estranea, duplicata o conflittuale. Se la verifica fallisce in modo
determinante, l'istanza nega il seed e si ferma senza riconnessione
automatica; errori transitori del trasporto mantengono la politica già
prevista; response catalogo malformata o rifiuto non transitorio non
costituiscono un binding. Il diniego terminale è mantenuto per la
generazione anche se coincide con un pong sospeso, ricezione o errore di
chiusura; prevale sul normale ritorno e non avvia una nuova sessione.
Le viste della generazione sono nascoste immediatamente. Lo scope
dell'eventuale token effimero e i GET autenticati restano invariati.

Il payload REST originale resta immutato. Il risultato interno del seed
trasporta separatamente la coppia verificata, senza inventare un campo
provider. Anche il confine locale TorontoBook verifica il catalogo quando
il payload REST non contiene l'evento e invalida la generazione interessata
se il binding risulta incerto. Un callback senza binding separato deve contenere il campo
evento esatto. Un eventId esplicito ma nullo o discordante è sempre
rifiutato. Le pubblicazioni WebSocket devono continuare a contenere
l'eventId esatto; nessuna modifica alle verifiche di epoch/versione,
continuità, scadenza, source timestamp e book completo. La GET di
associazione e lo snapshot rientrano nella stessa finestra di freschezza;
il ritardo non viene occultato né azzera l'età. Questa correzione è
inclusa nel requisito TOR-REALTIME-RUNTIME già approvato. La prova
autentica di WebSocket, recupero pubblicazioni e H24 resta separata.

## Tranche di raccordo MCP locale (lettura del book già vincolato)

Il tool esistente `sm_sx_toronto_book_view` ha ora un percorso opt-in dal
`Feed` realtime al protocollo MCP STDIO locale, oltre al binding isolato
storico. Non è un nuovo tool né una nuova funzionalità della roadmap:
contratto e scope `sx_market_data` rimangono identici. Il modo precedente
(di sola osservazione) è invariato. Esempio di comando del client MCP
locale, con una selezione già verificata dal proprietario:

```text
simmer-master-sx-toronto-realtime --read-env /percorso/privato/read.env \
  --book 'MARKETHASH=EVENTID' --mcp-stdio
```

Il profilo STDIO richiede il pin del proxy in `read.env` e la stessa
verifica chain/account di `_startup`; se non è presente non effettua
richieste. La selezione è fissata all'avvio dal processo fidato, non dal
client: fino a 32 coppie esplicite; `tools/list` espone soltanto il book
view, `tools/call` accetta un solo `market_hash` già incluso. Non espone
strumenti account, ordini, token, sottoscrizioni o operazioni di scrittura;
nessun parametro per modificare l'ambiente o la selezione. Non espone
credenziali, account, eventId, eccezioni o identificativi di canale.

La vista e il loop WS coesistono nello stesso event loop; una richiesta
MCP legge soltanto lo snapshot in memoria, non avvia I/O o un refresh.
`REST_SEED` e `STREAM` riportano rispettivamente lo snapshot REST ammesso
ed il book WS ammesso. `STALE` e `UNAVAILABLE` hanno `data=null`; un book
valido senza livelli ha invece due array vuoti. Il source storico
`ISOLATED_BOOK` indica la vista del binding locale, non una certificazione
autentica: i test iniettano fixture; il percorso produzione continua a
richiedere i controlli documentati sopra. Un hash non autorizzato,
parametri extra o un binding evento cambiato sono rifiutati senza
fallback, anche se il client conosce un hash valido del catalogo.

STDOUT è riservato ai messaggi MCP, nessuna telemetria di console vi viene
mescolata. La fine della connessione STDIO ferma il proprio feed e una
negazione terminale del feed arresta il server companion; nessun processo
permanente o servizio HTTP viene avviato. Le disconnessioni transitorie
seguono la politica di retry preesistente del feed, con vista nascosta
finché non è nuovamente validata. Non si può combinare `--mcp-stdio` con
`--observe-seconds`.

La prova di accettazione locale usa il client SDK2 su memoria e sul vero
entrypoint STDIO con callbacks provider sintetiche; scope, stato prima
seed, book vuoto, pubblicazione, scadenza, disconnessione e lifecycle
sono distinti. Non è una prova HTTPS/OAuth, non aggiorna il plugin né
espone questo tool nella risorsa unificata remota. L'integrazione nel
server unico e il funzionamento indipendente da qualsiasi client su una
VPS continuativa sono prove/collegamenti residui di U52/U17/Q1/Q5;
nessuna certificazione H24 o invio di operazioni è implicita.

### Arresto terminale e pipe STDIO (R2)

La prima revisione indipendente #180 ha riprodotto due difetti: un diniego
WS non transitorio poteva essere sostituito da cancellazione/errore durante
il close, e il reader STDIO predefinito dell'SDK poteva rimanere in attesa
bloccante della pipe del client dopo il diniego. Nessuna certificazione
sullo SHA R1.

Il latch della generazione ora conserva anche i dinieghi di connessione,
comando, sottoscrizione, revoca/disconnect e codice WS terminale già
osservato prima della chiusura. L'esito terminale prevale su errore o
cancellazione durante close e cleanup; i book sono invalidati prima del
close. Nessuna nuova sessione a seguito di diniego. Gli errori transitori
continuano a usare la politica retry precedente.

Il nuovo modo STDIO è destinato alle pipe di un client locale Linux, non
al terminale interattivo, a file regolari o a stderr unito al canale MCP.
Usa le pipe distinte del proprio processo con fd privati non bloccanti;
stdin originale è temporaneamente deviato a EOF e stdout a `/dev/null`
mentre il canale protocollare appartiene al solo SDK. Il parser JSON-RPC,
la negoziazione e le sessioni restano SDK MCP 2.4.0, con input/output
asincroni espliciti. Niente thread di lettura/scrittura delle pipe,
fallback bloccante o kill di processi esterni. Lettura per frame delimitati
da newline, limite locale 4 MiB (superiore al book WS massimo e alle copie
strutturata/testuale del risultato), nessuna troncatura; frame incompleto
o sovradimensionato fallisce chiuso. L'attesa di leggibilità/scrivibilità
è cancellabile anche se il client non produce altri dati o non consuma le
risposte. Al termine vengono ripristinati i descriptor e i flag originari.
Il controllo di pipe richiesto avviene prima del bootstrap remoto.

Le regressioni R2 riproducono il diniego durante close e durante errore
socket, inclusi i percorsi terminali di comando, sottoscrizione,
disconnessione, token e close WS. I subprocess eseguono il vero modo CLI
con SDK effettivo e provider fixture: EOF normale → exit 0; diniego con
stdin tenuta aperta dopo initialize/tools/list → exit 2; diniego mentre
stdout è piena e non viene drenata, stdin ancora aperta → exit 2. Il
limite osservato nel test non equivale a una garanzia generale sul kernel
o sul tempo di teardown di un GET già in corso (trasporto con timeout
separato). No deploy, H24 o prova remota implicita.

### Classificazione terminale unica (R3)

La revisione R2 ha confermato la correzione di entrambe le pipe, ma ha
mostrato che le eccezioni raw TLS e `InvalidStatus` HTTP 3xx/401/403
classificate terminali dal trasporto di produzione potevano ancora essere
mascherate durante il close. `_terminal_socket_error` è ora il solo
classificatore per la traduzione produttiva e il latch anticipato, incluse
le eccezioni `FeedDenied` e i codici WS terminali già documentati.
La matrice di regressione usa il vero wrapper produttivo con socket
sintetico: TLS, HTTP 302/399/401/403 e WS 3500 sia in ricezione sia in
invio, con close normale, errore di close o fine concorrente del client.
HTTP 503 resta transitorio anche in caso di errore di close. Il preflight
Linux verifica inoltre `O_ACCMODE` (stdin `O_RDONLY`, stdout `O_WRONLY`):
pipe invertite sono negate prima del bootstrap remoto.

### Diniego osservato dal task figlio e drain dei callback (R4)

La revisione R3 ha riprodotto il caso in cui `recv()` aveva già sollevato
un errore terminale, ma il task chiamante non aveva ancora letto il suo
risultato quando iniziava cancellazione/close. Lo stesso vale per un
callback bloccante token/seed che osserva un diniego mentre è in corso il
teardown. La vista era nascosta ma l'esito poteva essere falso `0` o
`RECONNECTING`.

Il wrapper dell'I/O asincrono usa il classificatore condiviso **nel task
che osserva l'eccezione**, chiude subito la vista della generazione e
memorizza il diniego prima del ritorno al chiamante. Un frame ricevuto ma
non ancora analizzato non è reinterpretato come diniego. I callback
bloccanti hanno task di risultato separati e shielded, appartenenti alla
singola generazione: un waiter cancellato non scarta l'esito già
osservato. Token e payload completati non sono conservati nel registro
dei task. Le richieste seed 401/403 o `FeedDenied` vengono registrate
senza duplicare il contatore; gli altri errori conservano la politica
preesistente. Il close nasconde immediatamente le viste e annulla i
consumer; prima di una nuova generazione i risultati in corso vengono
drenati fino a 40 secondi (due GET con timeout per lo snapshot/catalogo
più margine). Un esito ancora ignoto a quella scadenza, o drain
interrotto, termina in diniego e impedisce il riuso della stessa istanza
Feed; nessun retry su callback incerto. Un thread già entrato in I/O non
può essere forzatamente cancellato: il trasporto effettivo mantiene i
propri timeout e il dato non può essere pubblicato dopo la chiusura.

Le regressioni comprendono `recv` terminale prima del client EOF,
`recv` durante refresh/close, callback seed negato durante refresh,
callback token negato durante client close e timeout deterministico con
istanza non riutilizzabile. Restano prove offline, non H24, nuove
sottoscrizioni o qualifica di provider/client reale.
