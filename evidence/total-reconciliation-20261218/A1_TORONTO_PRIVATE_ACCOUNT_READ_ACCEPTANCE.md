# A1 (#145) — risorsa privata account Toronto, software in sola lettura

Base main: `98536155b2061089fd5f6188ddbd7e4675be8de7`.
DAG 61/A1; software e collaudi offline, **non** installazione, ingress
pubblico, qualifica cliente, attivazione operativa o certificazione autentica.

## Perimetro verificabile

La risorsa distinta `/mcp/account` (metadata RFC 9728
`/.well-known/oauth-protected-resource/mcp/account`) usa il confine
HTTP stateless già verificato per #144, con issuer, audience esatta,
subject proprietario, scadenza, revoca verificata per richiesta,
scope minimo `toronto:account:read`, scope additivo
`toronto:orders:read`. Scope e audience catalogo #144 non bastano.
Nessuna scelta account/ambiente/host o credenziale dai parametri.
L'assembly non apre porte, non crea clienti OAuth, non esegue GET
all'avvio/list: serve configurazione locale esplicita, file read.env
protetto (700/600), proxy Toronto atteso fissato dall'operatore.
Il perimetro non estende la risorsa /mcp #144 ed il suo inventario.

Per ogni nuova osservazione la catena Toronto (79479957) e il proxy
esatto vengono ricontrollati tramite GET metadata e user/proxy. Nessuna
chiave nei tool, log, schema o parametri URL; provider key echo viene
respinta, dati e indirizzi non necessari sono proiettati/server-side.
La risorsa privata serializza le richieste prima dell’introspezione,
quindi una lettura ancora in coda non usa un grant revocato/scaduto.
Il bearer non può essere inoltrato nel body, nemmeno con escape JSON.
Una lettura già ammessa e in corso non può essere richiamata retroattivamente. Non si autorizza
nessuna scrittura o invio. Le pagine storiche sono dichiarate tali.
Le credenziali effettive e gli scope provider non sono provati dal
software. Permessi ufficiali Account:read / Wallet:read (preflight)
e Orders:read distinti, da verificare sulla chiave del titolare.

| Scope OAuth | GET provider | Tool MCP privato |
|---|---|---|
| account | /user/balance-v3 | sm_sx_toronto_owner_get_user_balance_v3 |
| account | /user/fees-v3 | sm_sx_toronto_owner_get_user_fees_v3 |
| account | /trades-v3 | sm_sx_toronto_owner_get_trades_v3 |
| account | /trades-v3/{tradeId} | sm_sx_toronto_owner_get_trade_v3_by_id |
| account | /user/privacy-v3 | sm_sx_toronto_owner_get_user_privacy_v3 |
| account | /fills-v3 | sm_sx_toronto_owner_get_fills_v3 |
| account | /positions-v3 | sm_sx_toronto_owner_get_positions_v3 |
| account | /ledger-v3 | sm_sx_toronto_owner_get_ledger_v3 |
| account + orders | /orders-v3 | sm_sx_toronto_owner_orders_active |
| account + orders | /orders-v3/{orderId} | sm_sx_toronto_owner_order_by_id |
| account + orders | /orders-v3/batch | sm_sx_toronto_owner_orders_by_ids |
| account + orders | /orders-v3/client/{clientOrderId} | sm_sx_toronto_owner_order_by_client_id |

GetTradeV3ById è una rotta puntuale esplicita, ID opaco segmento
sicuro; 404 non distingue assente e conto diverso. Stato privacy
sola lettura, nessuna modifica. La rotta /positions-v3/settled/pnl
compare nella tabella permessi ufficiale ma non nell'indice llms.txt
né nei contratti acquisiti: schema non dimostrato, NOT_RUN e non
invocata. P&L provider restituito su positions-v3?status=SETTLED
resta un dato osservato, non ricalcolato. Safe, wallet admin,
trasferimenti non esposti. Nessuna
sostituzione dell'allowlist originale di /mcp. Per ordini si riutilizza
il registro L1 #160 (non invio). Sono consentiti solo i valori dei
campi documentati; nested arbitrary, user/wallet, indirizzi escrow e
token, identificatori esterni e hash di transazione non vengono
esposti. Gli importi sono stringhe/valori originali, **nessuna**
conversione automatica; simbolo/decimali solo se token ed escrow
combacianti con metadata Toronto, altrimenti identità UNVERIFIED.
Nessun saldo, fill netto, P&L, ledger settlement o assenza di ordini
è inventato dalla mera risposta o da un campo omesso. Trade/fill/
balance che non attestano wallet atteso sono negati; positions/ledger
non presentano wallet nel contratto, sono vincolati alla chiave
tenant/proxy e non ad una corrispondenza inventata riga per riga.

## Paginazione e isolamento

Cursor opachi per operazione e processo (120s; max 128 in memoria);
si conserva il figlio restituito e il parent ancora valido; non si
reinserisce il parent scaduto né si supera la capacità.
valori upstream non esposti. Retry di una pagina restituisce
HISTORICAL_PAGE_REPLAY, non nuovo dato. Nessuna prova che la traversata
sia un singolo snapshot; un cursor ripetuto a monte è errore esplicito,
non fine dello storico. Token scaduto o revocato non riceve nemmeno
una pagina memorizzata. Finestra e cache locale distinte dal limite
perPage ufficiale 1–100; nessuna aggregazione o dichiarazione di
completezza dell'intero portafoglio. Riavvio invalida cursor di sessione,
ripartenza esplicita. 429 condiviso tra metadata/proxy e dati.

## Evidenze

- Test reali del protocollo MCP Streamable HTTP su loopback con
  fixture, senza chiamate provider e con #144 invariato: scope separati,
  discovery, 8/12 strumenti, query, proiezioni, immediato diniego dopo
  revoca, subject/audience/issuer, scadenza, host/origin, key scope
  e identificazione chain/proxy, paginazione opaca ed errori.
- Test mirati 27/27: 8 A1 (loopback nativo e boundary) + 19 regressioni
  #144/L1/TOR-READ; censimento riproducibile cmp PASS; diff --check PASS.
  R2: correzioni B1 bearer echo, B2 revoca/scadenza/scope durante coda,
  M1 limite cursor (account e ordini condivisi), M2 4/4 GET ordini
  attraverso MCP HTTP. Review R1 sullo SHA b033a48 NON APPROVABILE,
  review R2 da verificare.
- A1 software: candidato da revisionare e verificare CI.
- Agent37: file read.env presente, permessi sicuri e chiave presente;
  pin proxy atteso assente (sola verifica booleana, nessun valore letto
  nel rapporto). BLOCKED_CONFIGURATION per autentico account owner
  A1; serve pin confermato indipendentemente dal titolare, non derivato
  implicitamente dalla stessa chiave. Nessun servizio aperto.
- Autenticità: NOT_RUN sul candidato; non usare un elenco di strumenti
  come prova di saldo reale Toronto. HTTPS/OAuth effettivo, invocazione
  ChatGPT e Claude, restore su VPS e H24 restano HRM-05/Q1/Q5 e collaudi
  dedicati, nessuna esposizione prima dell'approvazione proprietario.
- Fonti: https://docs.sx.bet/developers/api-key-permissions ;
  https://docs.sx.bet/api-reference/get-trade-v3 ;
  https://docs.sx.bet/api-reference/get-user-privacy-v3 ;
  https://docs.sx.bet/llms.txt ; snapshot
  SX_BET_OPENAPI_FIELDS_ACCOUNT.md, SX_BET_OPENAPI_FIELDS_TRADES.md,
  SX_BET_OPENAPI_FIELDS_SCHEMAS.md, SX_BET_OPENAPI_FIELDS_ORDERS.md.
  Il riferimento storico non certifica disponibilità attuale.

LIVE OFF; MAINNET TRADING OFF; budget reale €0; niente credenziali
reali, firme, ordini, movimenti, servizi pubblicati o nuove spese.
