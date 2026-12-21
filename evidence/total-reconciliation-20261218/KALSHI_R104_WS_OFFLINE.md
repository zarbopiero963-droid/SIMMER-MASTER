# U35 · R104-WS — Libro Kalshi, prova locale isolata

Perimetro U35 del DAG, #104/#103. R104-WS non attiva alcun servizio,
trasporto, credenziale, firma, account, portafoglio o ordine. Il bootstrap
inietta esclusivamente una fixture di sessione e un orologio locale fidato.
Lo scope combina profilo Kalshi esatto, ticker R104, permesso locale
`market_data` e contesto non segreto. La fixture deve dichiarare **lo stesso
scope** prima di inviare la sottoscrizione. Questo è un controllo del confine
locale, **non** una prova dell'handshake autentico o di un entitlement.

## Contratto verificato

- [Quick Start WebSocket](https://docs.kalshi.com/getting_started/quick_start_websockets):
  selezione esplicita di produzione pubblica o Demo, con i rispettivi host
  raccomandati `wss://external-api-ws.kalshi.com/trade-api/ws/v2` e
  `wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2`. Anche il book di
  mercato richiede autenticazione all'handshake; nessun fallback/alias.
- [Connessione](https://docs.kalshi.com/websockets/websocket-connection),
  [Orderbook Updates](https://docs.kalshi.com/websockets/orderbook-updates) e
  [AsyncAPI ufficiale](https://docs.kalshi.com/asyncapi.yaml), SHA-256
  `0e23f347fb50a477a6a4efe8eeac8640caa8a02a89bc2a15f677b8c59647ba39`:
  un solo `market_ticker`, canale `orderbook_delta`, intervallo reale 0,
  correlazione dell'ack al comando non nullo e SID valido. Lo snapshot
  precede i delta secondo Orderbook Updates (§ Market specification). Un book vuoto è riportato come `EMPTY_UNCONFIRMED`, non
  come regolamento; il formato consente entrambi i lati omessi, e ID
  vuoto con clock zero e nessuna modifica. Le annotazioni eventualmente
  personali del delta non entrano in viste, checkpoint o prove.
- [Order Direction](https://docs.kalshi.com/getting_started/order_direction):
  `use_yes_price: true` esplicito, non il default soggetto a migrazione.
  Il pin lo definisce in
  `components.schemas.subscribeCommandPayload.properties.params.properties.use_yes_price`
  per snapshot e delta. Il lato NO sul wire va dalla scala YES a quella dei bid NO tramite
  complemento esatto. La vista etichetta gli ask derivati e non inventa
  livelli. Importi in microdollari e centesimi di contratto interi, senza
  dipendere dal contesto Decimal. Questa qualifica non afferma supporto
  a conflation, canali account, più mercati, o comandi di modifica.

## Recupero e limiti

`seq` è progressivo per il SID/epoca; non va confrontato dopo reconnect.
L'exchange `clock` vale per lo stesso mercato, ha salti e può ripetersi
per delta distinti. I delta inclusi dallo snapshot non vengono applicati
una seconda volta. Un replay non aggiorna freschezza; conflitti, gap,
identità diversa, regressione locale o dati malformati ritirano l'epoca
e celano i prezzi. Il recupero richiede l'apertura esplicita di una nuova
sessione e uno snapshot WS coerente; una ripetizione del subscribe sulla
sessione precedente o una lettura REST R104 non ricrea una sequenza WS.

Il checkpoint è un oggetto immutabile che l'host può conservare come
fence (scope, UUID, clock positivo); non contiene quote né SID. Non è
installato alcun servizio di persistenza o rotazione automatica. Un nuovo book deserializzato
da un fence non è fresco. Il clock exchange può azzerarsi/regredire
durante manutenzione: nessun reset automatico basato sul semplice
reconnect; richiede una procedura qualificata separata. Il clock locale
osserva l'età di ricezione, non latenza o tempo server provati; il
checkpoint non attesta un intervallo H24 o l'assenza di lacune.

Evidenza solo `KALSHI_WS_FIXTURE`: autorizzazione fixture, snapshot/delta,
gap/replay e sostituzione concorrente, soglia di freschezza, limiti
fissi, precisione e isolamento Demo/produzione. La precedente GET
pubblica Demo U34 è evidenza separata; handshake autentico, disponibilità
WS, credenziali, H24, Demo esecutivo U36, MCP e tokenizzazione restano
`NOT_RUN`. Nessun fallback, firma o ordine.
