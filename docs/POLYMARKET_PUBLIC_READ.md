# U38 C111-INDEP: Polymarket diretto, letture pubbliche per PAPER

Unità U38, [#111](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/111)
e [#113 M06](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113).
Il profilo `PAPER_PUBLIC` delimita l'uso dei dati; non dichiara che il
provider stia simulando, che i dati siano ordini o che la sorgente sia
abilitata per LIVE. Non usa Simmer o un altro provider come fallback.

| Operazione | Origine esatta | Contratto ristretto |
|---|---|---|
| `events` | Gamma `GET /events/keyset` | Versione singola v1/v2, stato chiuso/aperto, ID/slug/titolo, cursore |
| `markets` | Gamma `GET /markets/keyset` | Stesso filtro, con `condition_ids` opzionale (un solo condition); `closed=any` solo se condizionato |
| `games` | Gamma `GET /markets/keyset` | Mercati sportivi aperti di una lega (`tag_id`) e di un tipo (`sports_market_types`); lega e tipo riscontrati su ogni riga; inizio del mercato e degli eventi, o assente |
| `game` | Gamma `GET /markets/keyset` | Un solo mercato: etichette, partita in corso o no, punteggio, minuto e ora di aggiornamento dell'evento; ciò che non è chiaro resta assente |
| `book` | CLOB `GET /book` | Asset di un Market PAPER Polymarket, condition e asset riscontrati; profondità e timestamp nativi |
| `price` | CLOB `GET /price` | Asset e lato BUY/SELL espliciti, prezzo decimale; l'API non ripete gli identificativi; `REQUEST_ONLY` e campi `requested_*` non li attestano |
| `trades` | Data API `GET /v2/trades` | Un condition, taker-only esplicito, cursore; senza profili, wallet o selettori utente |
| `resolution` | Data API `GET /v2/resolutions` | Un condition; stato e prove fornite dal provider, nessuna deduzione da book, prezzo o flag Gamma |

Fonti: [Gamma Discover Markets](https://docs.polymarket.com/market-data/discover-markets),
[identità per protocollo](https://docs.polymarket.com/market-data/market-details),
[CLOB book](https://docs.polymarket.com/api-reference/market-data/get-order-book),
[CLOB price](https://docs.polymarket.com/api-reference/market-data/get-market-price),
[OpenAPI Data API v2](https://data-api.polymarket.com/v2/openapi.json) e
[regole di migrazione](https://docs.polymarket.com/migrate/data-api-v1-to-v2).

## Utilizzo controllato

La costruzione non esegue traffico, e nessun processo o client MCP pubblica
automaticamente strumenti. Un chiamante privato può optare per
`PolymarketPublicRead.direct()` o fornire `PolymarketPublicRead(transport, clock)`
per fixture. Il callback riceve solo metodo GET, URL fisso e coppie query
separate. Per l'opt-in HTTPS: TLS verificato, nessun proxy/config d'ambiente,
cookie riutilizzato, bearer, redirect o retry; client nuovo per richiesta,
timeout I/O, deadline controllata sulla ricezione e massimo 8 MiB decodifica
(escluse risposte compresse). Nessun fallback in seguito a diniego, risposta
malformata o ambiente non qualificato. Il clock di ricezione è locale, non
sostituisce un timestamp del provider né prova la freschezza.

- Gamma: identificatori selezionati dalla **versione restituita**: array JSON
  in `clobTokenIds` v1 o array nativo `positionIds` v2. Se disponibili,
  si associano per indice agli esiti e al condition. Un record incompleto
  resta leggibile ma non genera un'identità utilizzabile per il book. Non si
  presume che due asset omonimi o versioni diverse siano intercambiabili.
  Flag Gamma chiuso/aperto ed eventuale quotazione non attestano risoluzione.
- Book: si conserva l'ordine dei livelli fornito dal servizio, anche quando
  vuoti. I numeri sono `Decimal`; non si calcola uno spread né si dichiara
  eseguibilità. Il [decoder ufficiale e i relativi esempi SDK](https://github.com/Polymarket/py-sdk/blob/8d7f6a75524375a5fcbf08cea9d137c0d262021a/tests/unit/test_clob_actions.py#L197-L201)
  attestano la variante prezzo stringa decimale oltre al numero della referenza;
  nessun passaggio via float. Nello [stesso SDK](https://github.com/Polymarket/py-sdk/blob/8d7f6a75524375a5fcbf08cea9d137c0d262021a/tests/unit/test_clob_actions.py#L347-L395)
  timestamp assente o nullo e ultimo prezzo assente, nullo o vuoto significano
  dato non disponibile. Si conserva l'assenza, non si scrivono orario inventato
  o zero. Un mismatch tra asset/condition del book e Gamma è un errore,
  non un permesso per cercare un mercato alternativo.
- Paginazione: 1–100 righe per richiesta (limite locale), 50 per `events`: oltre, dal
  28/12/2026 risulta che il provider risponde 406 e serve solo pagine compresse, qui rifiutate; token opaco legato a
  profilo/operazione/filtri originari. Gamma invia `after_cursor`, Data v2
  invia `cursor` con gli stessi filtri (mai offset). Nessun ciclo automatico;
  un cursore identico a quello richiesto è rifiutato. Una pagina Data v2
  terminale può omettere il campo opzionale `next_cursor`; se `has_more` è
  vero serve un token non vuoto.
- Trade: si conserva l'identità di mercato, l’asset storico, lato, indice,
  timestamp, importi e hash della transazione, non gli identificativi del
  partecipante. L'hash non è un ID univoco di fill. Non si deduce un outcome
  dal sentinel nativo 999, non si reinterpreta l'asset come versione corrente
  e non si convertono null/assenze in zero.
- Risoluzione: una lista vuota è **UNKNOWN**, non aperto o chiuso. Uno stato
  di lifecycle non terminale è **UNRESOLVED**; solo `resolved` dichiarato
  tramite la risorsa documentata è **RESOLVED**. Conservati, quando presenti,
  tempi, blocco e provenienza nativi, e payout per indice in micro-USDC.
  Per `last_update_timestamp` nelle righe filtrate per condition, la [specifica
  Data v2](https://data-api.polymarket.com/v2/openapi.json) indica RFC3339; una
  lettura pubblica ha osservato invece una stringa di 10 cifre in secondi Unix.
  Si preservano entrambi i formati originali, senza inferire lo stato dal tempo.
  La variante in secondi non è ammessa per gli altri campi temporali. Nessun
  vincitore, regolamento, riscatto, contabilità o posizione è inferito.

## Evidenze e separazione

I test in `tests/test_polymarket_public.py` sono solo fixture e confini
HTTP simulati. Dato iniettato e origine HTTPS restano distinguibili. Nessuna
chiamata autentica, accesso al conto, firma, ordine, credenziale, WebSocket,
programma H24, pubblicazione remota o certificazione REAL. Le prove autentiche,
se eseguite, vanno registrate separatamente con SHA, operazione e limitazioni.
Socket/recovery e ponte PAPER/MCP sono U39, non attività già implementate da U38.
