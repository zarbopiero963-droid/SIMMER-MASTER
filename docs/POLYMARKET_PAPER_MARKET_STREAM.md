# U39 · Polymarket Market pubblico per PAPER

U39 POLY-WS-PAPER ([#111](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/111),
[#113 M06](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113)).
Questo percorso è privato, esplicitamente scelto e non aggiunge una
superficie HTTPS, strumenti di esecuzione o operazioni su un conto.
Non usa chiavi, wallet, Simmer, API di ordini o una sorgente di ripiego.
Non modifica l'MCP d'ispezione del ledger PAPER. Lo stream Sports, il
canale User e PolyBolt non sono attivati né qualificati da questa unità.

## Origini e semantica

- [REST U38](POLYMARKET_PUBLIC_READ.md) fornisce il binding: un condition
  richiesto, esattamente due esiti e identificativi della versione esplicita
  v1 o v2 da Gamma. Non si scelgono strumenti usando apparenti ID dal socket.
- [Market Channel ufficiale](https://docs.polymarket.com/api-reference/wss/market)
  e [Real-Time Data](https://docs.polymarket.com/market-data/websocket/overview):
  un solo endpoint pubblico canonico e i due asset già riscontrati; verifica
  TLS, connessione limitata, niente proxy d'ambiente, redirect, autenticazione
  o accesso privato. PING/PONG di protocollo applicativo non aggiorna la
  freschezza dei dati. Lo STOP di policy/TLS o il diniego REST non innescano
  fallback né reconnessione automatica.
- `book` sostituisce livelli per asset. `price_change` imposta la dimensione
  aggregata, anche zero per cancellare il livello; se il provider invia
  `epoch` e `seq`, si verifica la progressione per singolo asset, incluso zero
  nella snapshot iniziale. Pacchetti identici non mutano lo stato; un gap o
  epoch incompatibile nasconde i book e richiede una nuova sottoscrizione
  con snapshot. Senza sequenza non si dimostra continuità. Anche con sequenza
  non si promette replay dopo disconnect. La separazione di generazioni e
  il fence in memoria seguono il principio R103; non si usa il suo collector
  persistente facendo passare per cursore generale una sequenza opzionale
  valida solo per asset/epoch.
- Ricostruzione: al reconnect, GET REST U38 per le snapshot dei due asset e
  lo stato condizione Data API. Snapshot più vecchie del fence corrente non
  tornano visibili. La snapshot REST resta separata: non può inizializzare
  i delta WS, modificare la sequenza o sostituire un book WS fresco. Per
  ogni asset si scartano aggiornamenti prima di un nuovo book pieno WS
  dopo la connessione; PONG, riconnessione o dato stantio non valgono come
  conferma di freschezza. Valori mancanti, estranei, obsoleti o invalidi non
  diventano prezzi validi. Un restart di processo non conserva o riproduce
  i messaggi non visti.
- `last_trade_price` è distinto dai livelli. Il confronto opzionale con
  [Data API v2](https://data-api.polymarket.com/v2/openapi.json) richiede
  condition, asset, hash, lato, prezzo, quantità e secondo corrispondenti
  su un campione limitato. Zero risultati, più risultati o una nuova
  osservazione durante la lettura restano espliciti. Un match del campione
  non implica ID univoco di fill né completezza o possibilità di operare.
- `market_resolved` richiede opt-in, entrambi gli asset, vincitore e label
  riscontrati. È una notifica distinta dal regolamento; un metodo locale
  può confrontarla con lo stato esplicito Data API e payout binario quando
  disponibile. Un risultato sconosciuto o incompatibile non si inventa.

## Uso e protezioni

Installare, se autorizzato, l'extra `.[polymarket-paper]` (stesso pin WebSocket
16.0 del runtime Toronto, senza dipendenze da Toronto). Processo separato,
senza listener: `simmer-master-polymarket-paper-mcp --operating-mode PAPER
--public-feed POLYMARKET --condition <condition> --protocol-version v1
--freshness-ms <finestra-locale-ms>`. L'operatore sceglie la condizione e la
versione; vale il solo book riscontrato da Gamma. `--include-resolution` è
facoltativo. Lo strumento STDIO `paper_polymarket_public_view` richiede
`mode=PAPER` e un asset del binding già avviato; legge solo lo stato locale.
Distingue orario nativo e ricezione locale e non espone hash delle
transazioni, partecipanti, scritture, routing o altri profili.

Il bridge verso il ledger privato è un metodo per il chiamante fidato, non
un comando MCP. Riutilizza la `Snapshot` di C111-OWNSIM: book WS corrente,
livelli, timestamp e hash coincidono con REST, Gamma indica mercato aperto
e Data API segnala esplicitamente lo stato non terminale. Nessuna notifica
WS terminale, stato REST terminale osservato nel frattempo, cambio di generazione o valore discordante può ammettere
una snapshot. Il campo hash deprecato può essere vuoto: non si ricostruisce
e allora la vista resta consultabile, ma non è eleggibile per l'ammissione
PAPER esistente. Nessuna esecuzione viene avviata dal bridge.

## Evidenze

Solo fixture offline e prova locale di policy di trasporto; la suite CI
installa anche l'extra fissato per non saltare la prova di trasporto. Il test PAPER
usa il ledger esistente in directory temporanea e non un provider. Non
qualificati qui: traffico WS autentico, Sports, client esterni, H24,
completezza trade/replay, attivazione di strategie e regolamento. Qualsiasi
prova autentica va registrata con SHA e limiti a parte.
