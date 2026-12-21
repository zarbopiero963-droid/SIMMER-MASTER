# SX-V3-REALTIME · U19

Perimetro: è un adattatore locale di ricezione per il [book per mercato](https://docs.sx.bet/api-reference/channel-orderbook-v3), non un client Centrifugo, un servizio H24 o una prova Toronto autentica. L'harness fidato inietta frame, orologio monotono, epoch/cursore, metadati di scadenza del grant e il lettore U18 (nessun socket creato qui). Non gestisce token, credenziali o scritture.

- [Versioni di market](https://docs.sx.bet/developers/book-versioning) stringa, ordinamento lessicografico; le versioni non devono essere consecutive. Ogni pubblicazione è un book maker completo, non delta. I livelli maker devono risultare best-first: implied maker decrescente, equivalente a implied taker crescente secondo la formula documentata. Si conserva l’ordine originale con stringhe native, senza floating point. Livelli invertiti o ripetuti sono rifiutati. Versione uguale e profondità economica uguale è replay; il metadato opzionale del più recente ordine non è una prova di freschezza. Stessa versione e profondità divergente chiude la generazione.
- Offset ed epoch sono distinti dalla versione. Il contratto dell'ingresso fixture fornisce offset per un singolo stream. Divergenza di epoch o offset con salto fa chiudere quella generazione conservando il fence per mercato. Nessuna pretesa di ricostruire la history: esplicito riavvio di sessione e re-seed da snapshot completo. Stale, token scaduto, errore di frame o regressione dell'orologio non espongono valori utilizzabili. Un replay non rinnova la freschezza.
- Il fallback REST è un GET maker della stessa identità Toronto. La risposta lenta non può sovrascrivere una versione maggiore; una richiesta vecchia oltre finestra non rinnova la freschezza. Una vista REST è marcata REST_SEED e non modifica un offset. Nessuna selezione di un provider, account o ambiente alternativo.
- Dopo riavvio il chiamante può fornire il fence già persistito nel proprio archivio fidato (stato di versione e digest soltanto), non un book né un'autorizzazione o cursore restituiti. Questa PR non installa un driver di persistenza o un rinnovo reale; anche un controllo di freschezza intra-flusso non prova assenza di ritardi a monte.

## Confini di canale

| Pattern | Stato locale |
|---|---|
| orderbook_v3:marketHash | Implementato su fixture |
| orderbook_v3_event:eventId | Non connesso: offset condiviso, payload per mercato, seed paginato distinto; nessuna eredità di PASS |
| best_odds_v3, orders_v3:market, recent_trades_v3 | Non connessi; dati quote/tape non sono un book |
| markets, main_line, fixtures e live_scores | Non connessi; contratti di catalogo/punteggio distinti |
| parlay_markets | U22; no replay garantito |
| account:orders_v3, account:trades_v3, account:fills_v3 | Non connessi; richiedono binding di soggetto e riconciliazione specifica |

Riferimenti: [realtime reference](https://docs.sx.bet/developers/realtime-reference), [crosswalk SX9](../evidence/total-reconciliation-20261218/SX_BET_REALTIME_PAYLOAD_CROSSWALK.md). Test: `PYTHONPATH=src python -m unittest discover -s tests -p test_sx_realtime.py`. Toronto autentica, socket/recovery Centrifugo, H24 e MCP: NOT_RUN.

Il driver `TorontoFixtureSubscription` esercita le fasi connect → subscribe →
seed sul subscriber iniettato, con un tentativo esplicito per generazione.
In caso di gap si chiude il precedente subscriber e si ricomincia senza
applicare callback rimaste in volo. Il fence dato al costruttore può essere
conservato dal chiamante, ma non è un watermark R103 persistito
automaticamente: le regole del cursore Centrifugo e del book SX non
corrispondono a quelle del collector R103.

Lifecycle: un lock protegge esclusivamente il proprietario della sessione.
Connect, subscribe, callback e chiusura del subscriber sono fuori da quel
lock. La rotazione o close invalida subito la generazione; se connect o
subscribe è ancora in corso, il tentativo ritirato chiude solo il proprio
risultato al rientro. Il subscriber iniettato deve fornire un handle nuovo
e una chiusura non bloccante, chiamabile anche dal proprio callback.
Una notifica GAP, CONFLICT o INACTIVE o un frame invalido ritira unicamente
la generazione che l'ha ricevuta; un callback vecchio non chiude quella nuova.
