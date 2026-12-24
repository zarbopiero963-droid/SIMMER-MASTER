# P2 — profili pubblici di produzione, tranche locale in sola lettura

Base verificata: main 6158bd616738e1d07ab5614392d9591eb47001c9. DAG P2 progressiva 69.
Non abilita LIVE: "LIVE" qui è soltanto l'identità di un profilo di osservazione.
Nessun ordine, firma, gestione fondi, account, credenziale, fallback, servizio
pubblico o installazione. Tutti i test di questa tranche sono offline con fixture.
Nessuna certificazione di produzione, E2E, H24 o disponibilità venue.

| Profilo esplicitamente selezionato | Superficie STDIO locale | Limiti evidenziati |
|---|---:|---|
| SX Bet Mainnet | 12 GET pubblici del pin V3 | origin api.sx.bet, chain e domain 4162 verificati; book/quote scoped, chiavi/account esclusi |
| Kalshi Production | 8 GET Predictions V2 | root production separata da Demo; riusa validazione R104; status di disponibilità UNKNOWN |
| Polymarket diretto | 6 GET pubblici Gamma/CLOB/Data | profilo distinto da PAPER anche con ID nativi uguali; book/price da catalogo fresco identificato |
| Simmer produzione | 1 health GET | solo raggiungibilità HTTP; non verifica venue, account o mercati autenticati |

Fonti ufficiali da cui derivano i profili, verificate nel checkpoint P2 del
22 dicembre: [SX testnet/mainnet](https://docs.sx.bet/developers/testnet-and-mainnet),
[permessi API SX](https://docs.sx.bet/developers/api-key-permissions),
[changelog SX](https://docs.sx.bet/changelog),
[Kalshi public read](https://docs.kalshi.com/getting_started/making_your_first_request),
[Polymarket SDK](https://docs.polymarket.com/migrate/clob-sdk-to-unified-sdk),
[Polymarket market details](https://docs.polymarket.com/market-data/market-details),
[Simmer health](https://docs.simmer.markets/api-reference/health),
[Simmer markets](https://docs.simmer.markets/api-reference/list-markets).
Conservati i contratti ufficiali versionati e i comportamenti precedenti.

Avvio locale esplicito, non collegato al gateway standard:
`python -m simmer_master.multiprovider.production_public_stdio --production-public-read sx_bet`
(o `kalshi`, `polymarket`, `simmer`). Senza scelta esplicita rifiuta l'avvio.
Il processo espone esclusivamente i tool del profilo scelto; nessuna selezione
provider da parametri, redirect, credenziale o profilo di fallback. TLS verificato,
client HTTP fresco senza proxy ambientali, cookie persistenti o Authorization;
timeout e dimensione risposta limitati. Risposta oversize: errore esplicito,
ridurre la pagina; nessuna troncatura. 429: nessun retry automatico; pausa
locale non inferiore a 60 s e rispetto di Retry-After (secondi o data HTTP)
nelle quattro istanze direct; nessun tentativo mentre il gate è attivo.
Il limite è locale al processo, non distribuito. Non aggirare il rate limit
con riavvio o istanze parallele. Il clock di ricezione non prova freschezza del
dato provider. I cursori MCP sono opachi, isolati per processo, profilo, operazione
e filtri; TTL 15 minuti e cache LRU di 128 handle (non 128 pagine totali).
Un input cursor è conservato per retry in caso di risposta persa; scadenza,
evizione o riavvio richiedono riavviare la scansione. Cicli di continuazione
e duplicati di ID documentati tra pagine sono rifiutati esplicitamente;
al limite di 4096 token o 65536 ID per scansione, oppure al budget locale
conservativo di 16 MiB per lo stato dei cursori MCP, viene restituito
TRAVERSAL_LIMIT_INCOMPLETE: restringere il filtro, nessun falso completamento.
Il tape Poly non ha una chiave di trade univoca provata dal contratto e non
promuove record a identità uniche. Nessun token provider
ritornato come handle MCP. Non è prova di snapshot completo dell'intero provider.

P2 resta RESIDUA: prove dirette autentiche, valutazione delle risposte reali e dei
limiti dei provider; letture production private solo con autorizzazione
specifica; quote SX con scope e mercati Simmer autenticati non eseguiti;
integrazione con D1, P1 e MCP remoto non dichiarata. Nessun aumento del conteggio
delle unità completate. API REST/SDK precedenti conservate. La costruzione
di un profilo non significa che sia abilitato all'esecuzione.

Test mirati R3: 24 casi P2, 27/27 descrittori effettivamente chiamati via
SDK MCP in memoria, regressioni dei tre reader preesistenti, 130 pagine
consecutive fixture, cursori, cross-profile, guard negative, source e
separazione. SX: pageSize esplicito 25 di default; parent/event/league/sport,
duplicati normalizzati e page bounds con rifiuto fail-closed; stato fixture,
score, trades pubblici e filtri verificati. Le due grafie osservate/documentate
di sportXeventId sono accettate soltanto se non in conflitto. Un cursore
vuoto non è una prova di fine scansione. Le letture SX proiettano
esclusivamente campi pubblici tipizzati dal pin, inclusi campi nested
documentati; oggetti team/marketMeta non tipizzati e campi sconosciuti
omessi (non certificati); searchEvents verifica le chiavi obbligatorie
e la struttura league. Nessun campo account/credenziale estraneo inoltrato.
PublicTradeV3 conserva userAddress/username pubblicati ufficialmente,
non credenziali. Il filtro marketHash del tape con hash gruppo outright
rimane non verificato: non si presume l'equivalenza con i singoli membri.
Per active markets type e gameTime sono verificati, mainLine falso è
contraddittorio quando presente sotto onlyMainLine; non inferire i flag
assenti dei mercati senza linee. liveEnabled falso contraddice liveOnly;
true non dimostra lo stato in-play corrente. betGroup non è dedotto da
group1/group2. L'output filter_evidence esplicita queste distinzioni.
Fonti: https://docs.sx.bet/api-reference/get-markets-active e
https://docs.sx.bet/developers/markets-and-events. Nessun grado di
completezza globale dichiarato per una pagina non atomica.
La revisione indipendente e CI devono verificare lo SHA esatto prima del merge.

## Campione autentico di lettura pubblica, 24 dicembre 2026

Main `c645d9a200d48acc38cf6f6bfbd74778a4e44619`, 10:23 UTC. 14 GET pubbliche
e anonime, una alla volta, senza ripetizioni, con arresto del profilo al primo
429. Nessuna credenziale, scrittura o servizio avviato. Lettori integrati
chiamati direttamente, **non** tramite MCP. Il trasporto è stato adattato nel
solo script di prova: il container di sviluppo esce da un proxy, che i lettori
ignorano per scelta. Trasporto `direct()` originale: BLOCKED in questo
container, provato una volta su health di Simmer con esito `TRANSPORT_FAILED`,
che non dice nulla sul provider. Quel tentativo non rientra nelle 14 GET.
Impronte delle risposte nel commento 8029831700 della PR #194.

| Profilo | Risposta autentica accettata | Non provato |
|---|---|---|
| SX Bet Mainnet | metadata (chain 4162), mercati attivi (3), mercato per hash (1), trade pubblici (3) | altre 8 operazioni, pagine successive |
| Polymarket diretto | eventi v2 (2), mercati v2 (5), book, prezzo | trade: 429 alla prima richiesta; risoluzione; v1; pagine successive |
| Simmer produzione | health HTTP 200 | venue e mercati autenticati |
| Kalshi Production | nessuna: 429 alla prima richiesta | tutte le 8 operazioni |

I 429 possono dipendere dall'indirizzo di uscita condiviso del container: non
provano un limite del provider per l'installazione dell'utente.

Osservazioni, nessun difetto dimostrato:
- SX restituisce `maintenancePostOnlyMode`, `limits.rfqRequestTtlSeconds`,
  `binaryOnly` e `tradingModes`, assenti dalle pagine ufficiali consultate
  ([mercati](https://docs.sx.bet/api-reference/get-markets-active),
  [metadata](https://docs.sx.bet/api-reference/get-metadata-obv3)), e
  `participantOneId`/`participantTwoId`, ritirati dalla documentazione il
  23 novembre 2026 ([changelog](https://docs.sx.bet/changelog)). La proiezione
  li omette, come previsto per i campi non documentati.
- Polymarket ha restituito prezzo `0` per un book vuoto su entrambi i lati. Il
  lettore conserva il valore del provider: chi lo usa non deve leggerlo come
  una quota negoziabile.

Il campione non prova completezza, freschezza, disponibilità continuativa o
idoneità all'esecuzione. P2 resta RESIDUA.

## Kalshi GetSeriesList: contratto e limiti, 24 dicembre 2026

La verifica autentica (#113, commento 8033796440) ha accettato 26 strumenti
su 27. `get_series_list` è stato rifiutato con `INVALID_RESPONSE`, anche con
un filtro; una diagnostica dello stesso endpoint ha superato il limite di 16 MiB.

Contratto ufficiale ([GET /series](https://docs.kalshi.com/api-reference/market/get-series-list),
OpenAPI 3.42.0, SHA-256 `3f5186f26b75e1c1248e2c653e1f1314f932f82600259daf70396f4e42dff2e3`,
letto il 24/12/2026; il pin del codice resta quello precedente):
- filtri `category`, `tags`, `min_updated_ts`; **nessun cursore né `limit`**.
  La risposta è unica e non si può dividere in pagine;
- `category` è esatto e distingue le maiuscole; una serie può avere più
  categorie e `categories` può essere vuoto. L'unione delle categorie contiene
  duplicati e **non prova la completezza**;
- `min_updated_ts` seleziona solo le serie modificate dopo l'istante indicato;
- `tags` è obbligatorio ma **annullabile**.

Difetto corretto: una sola serie con `tags: null` faceva rifiutare l'intera
risposta. Ora il valore resta `null`, distinto da un elenco vuoto. È una causa
possibile, non dimostrata, del rifiuto con filtro. Per il client nulla cambia
negli errori: una risposta oltre il limite resta `INVALID_RESPONSE`. La causa
`RESPONSE_TOO_LARGE` è solo diagnostica locale (`ReadError.detail`) per chi
chiama il lettore in Python: non è inviata tramite MCP né registrata dal
processo STDIO. In Kalshi è sempre presente; in SX e Simmer solo quando il
limite scatta nel trasporto diretto; in Polymarket non esiste.

Un a capo o una tabulazione in un titolo o nelle regole faceva rifiutare
l'intera risposta, caso non osservato finora in dati autentici. Il contratto
non li esclude: nei soli testi descrittivi ora sono conservati come pubblicati.
Gli altri caratteri di controllo ASCII, e qualsiasi carattere di controllo ASCII
in identificativi, categorie ed etichette, restano rifiutati.

Un testo che UTF-8 non può codificare (surrogato Unicode isolato, possibile con
gli escape JSON) terminava il processo STDIO: riprodotto con Kalshi e SX, mai
osservato in dati autentici. Ora il confine di uscita comune ai quattro profili
risponde `INVALID_RESPONSE` e il processo continua a servire.

Limiti invariati: 16 MiB in lettura e 2 MiB in uscita MCP. L'elenco senza filtri
resta rifiutato finché la risposta supera il limite. Anche una categoria letta
per intero può superare l'uscita MCP (`RESULT_TOO_LARGE_REDUCE_PAGE`), e questo strumento non ha una pagina da
ridurre: residuo aperto.

Lettura autentica con filtro dopo la correzione di `tags`, eseguita da Dot su
main `15786be` ([#113](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113#issuecomment-8035683504)):
PASS su una sola categoria, 474 serie distinte, 44 con `tags` nullo. Non prova
la completezza globale né la causa esatta del rifiuto precedente. Con la
conservazione degli a capo: NOT_RUN.

## Criteri di accettazione e prove, 24 dicembre 2026

Criterio DAG: «quattro profili espliciti in GET, senza fallback; prove offline,
provenienza; autenticazione privata solo se già autorizzata». Test in
`tests/test_p2_production_public.py` (A) e `tests/test_p2_acceptance.py` (B).

| Criterio | Prova offline | Limite |
|---|---|---|
| Quattro profili espliciti | A: profili ammessi e rifiutati. B: ogni profilo avviato come processo STDIO reale espone solo i propri strumenti (12, 8, 6, 1); scelta assente o sconosciuta, uscita 2 | avvio locale, non installazione |
| Solo GET | A: metodo, host e percorso fuori elenco negati prima della rete per SX, Kalshi e Simmer; per Polymarket in `tests/test_polymarket_public.py` | trasporti fissati, non un controllo di rete del sistema |
| Senza fallback | B: per ciascuno dei 27 strumenti fallisce la lettura richiesta, con 503, 403, 404, 500, errore di rete, timeout e risposta 200 non valida; per i 13 che hanno una lettura preliminare (metadata SX, catalogo Polymarket) fallisce anche quella. URL esatti, nessuna ripetizione o sostituzione, codice esplicito, nessun dato. I trasporti fissati, dentro `RateLimitedGET` come in produzione, inviano una sola richiesta con 403, 404, 500, 503, timeout e connessione fallita; un guasto dopo un successo non restituisce il dato precedente (uno strumento per profilo) | guasti simulati |
| Provenienza | B: risposta MCP completa per uno strumento per profilo; etichetta HTTPS e ora di ricezione sui quattro trasporti fissati, con client HTTP sostituito; ora letta dopo la risposta. A: operazione corretta per i 27 strumenti | l'ora di ricezione non prova la freschezza del dato |
| Autenticazione privata | A: nessuna rotta o parametro di account; per Polymarket in `tests/test_polymarket_public.py`. B: intestazioni esattamente `Accept` e `Accept-Encoding` nei quattro trasporti, anche con una chiave sintetica nell'ambiente | letture private NOT_RUN, serve autorizzazione specifica |

Letture pubbliche autentiche via MCP: ciascuno dei 27 strumenti ha almeno una
prova di Dot, su due revisioni e campioni diversi (#113, commenti 8033796440 e
8035683504). Fuori da questi criteri e ancora aperti: letture private,
completezza globale, esercizio H24, integrazione con D1, P1 e MCP remoto. La tabella non dichiara P2 completata: lo stato resta
RESIDUA fino alla valutazione di revisione e integratore.
