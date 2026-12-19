# SX Bet V3 — Toronto, autorizzazioni e continuità del feed (SX4)

Solo fonti pubbliche. Verifiche di accesso e prove H24: **NOT_RUN**. Non sono stati usati account, fondi, credenziali, wallet, connessioni ai feed o firme.

## Toronto e mainnet

| Dimensione | Toronto documentata | Mainnet documentata | Vincolo progettuale da verificare |
|---|---|---|---|
| Conto e chiave API | App toronto.sx.bet, chiave specifica della rete | App sx.bet, chiave specifica della rete | Profili espliciti, segreti distinti; rifiuto della configurazione incrociata, senza fallback |
| API / WebSocket | api.toronto.sx.bet, realtime.toronto.sx.bet | api.sx.bet, realtime.sx.bet | Allowlist per ambiente per REST, token, rinnovo, riconnessione e subscription |
| Rete / RPC | Chain ID 79479957, RPC Toronto | Chain ID 4162, RPC produzione | Match chain ID, asset ed escrow ufficiali; non considerare verificato il binding solo per il nome dell'host |
| Proxy, wallet, USDC, escrow | Deployment e finanziamento del proxy su Toronto; asset e contratti della rete test | Deployment e finanziamento separati; asset e contratti di produzione | Separare identità, indirizzi, nonce, riferimenti, signer e ledger; una chiave o un proxy di test non prova l'esistenza della controparte mainnet |
| Minimo indicativo | 1 USDC test | 5 USDC | Non codificare come costante operativa; confrontare con `limits.orderSizeMinimumBaseUnits` in `/metadata/obv3` del profilo scelto |
| Saldo e collaudo | 200 USDC virtuali riferiti dal proprietario, non riletti | Nessuna lettura o scrittura autorizzata qui | Il test futuro può riusare i componenti applicativi, non configurazioni, stato, DB o credenziali; nessuna promozione automatica |

Fonte: [Testnet & Mainnet](https://docs.sx.bet/developers/testnet-and-mainnet), sezioni setup, configurazione e checklist. La guida descrive l'analogia funzionale; non garantisce identico catalogo, liquidità, fee, scope o uptime. La matrice è documentata; nessun prerequisito dell'account viene promosso a verificato.

## Confini di autorizzazione e riscontri sul pin SX2

- [Authentication](https://docs.sx.bet/developers/authentication) separa REST pubblico, API key e operazioni con firma. La classificazione è per metodo: per esempio, la creazione ordini richiede firma EIP-712, mentre cancellazioni e heartbeat non la richiedono nella tabella. Non usare l'assenza di una firma come indicatore di sola lettura. Deploy proxy e preparazione di transazioni non vanno esposti come letture. Trasferimento al proxy ed esecuzione Safe hanno contratti di firma distinti.
- [API key permissions](https://docs.sx.bet/developers/api-key-permissions), 11 famiglie account: market data read, orders read/create/cancel, account read/write, wallet read/deposit/withdraw/transfer/admin; più due famiglie create/read per partner approvati. `/heartbeat/v3` dipende dallo scope di cancellazione; non confondere con `POST /heartbeat` legacy del pin. Nessuna autorizzazione partner inferita per Toronto.
- Nel pin SX2 `GET /orders-v3/public` e `GET /orders-v3/public/user` dichiarano SxApiKey e la guida li assegna a market data read. «Public» descrive i dati, non l'accesso anonimo. Snapshot market/event e best odds ricadono nello stesso scope. Conservare `showTakerPerspective` nella lettura; lo snapshot evento documenta anche `nextKey`.
- `GET /user/realtime-token-v3/api-key` e `GET /positions-v3/settled/pnl` compaiono nella guida permessi ma non fra le 60 operazioni indicizzate dal pin SX2. Sono riferimenti documentati fuori pin, non due operazioni OpenAPI in più né prove invocabili. La guida attribuisce al token accesso con qualsiasi API key valida, senza scope aggiuntivo; non ne consegue che tutti i canali account siano autorizzati. Verificare in futuro diritti su token, canali account, scadenza, revoca e rinnovo; mai pubblicare un token.

## WebSocket e checkpoint

| Aspetto | Contratto documentato | Criteri futuri, non collaudati |
|---|---|---|
| Trasporto e client | Centrifugo, WS; token V3. SDK Centrifuge per JS, Python, Go, Dart, Swift, Java e C#; non equivalgono a SDK di trading SX | Token e socket nello stesso profilo; verificare connettività, rinnovo e account matching senza caricare credenziali in questo audit |
| Canali mercato | Book per mercato ed evento, best odds, trade pubblici, creazione/variazione mercato, cambi linea, fixture/score e RFQ | Catalogo versionato e prova di payload per canale, non dichiarare certi limiti o esiti da dati del solo handshake |
| Canali account | Ordini, scommesse e fill con token dell'account corrispondente | Dedupe del flusso e riconciliazione con REST; non desumere esecuzione da notifica o da solo stato del socket |
| Retention | Book singolo: ultima pubblicazione, cache 6h senza history lato client. Book evento, account, tape, fixture: 100/5min; market: 1000/5min; main line: 500/5min. Best odds e RFQ senza history | Esplicitare gap non recuperabili RFQ; dedurre freschezza dai dati validi, non dal ping. Timeout nel gap RFQ non giustifica nuova richiesta automatica |
| Recovery | Conferma tramite `wasRecovering/recovered`; se non recuperato o avvio pulito, nuovo seed REST. `history()` usa `limit`, `since.offset`, `since.epoch`, `reverse`; 108 senza history | Prove con perdita entro e oltre history, cambio epoch, concorrenza REST/WS e riavvio. Distinguere riconnessione dal recupero effettivo |
| Duplicati e versioni | `ctx.tags.messageId` per pubblicazioni ripetute; per book confrontare `version` come stringa per singolo `marketHash`; i salti non sono di per sé perdita dati | Isolare per ambiente/mercato; dopo subscribe, snapshot e WS passano per la stessa regola così una risposta REST lenta non ripristina dati più vecchi. Non riusare i timestamp Polymarket come sequenza SX |
| Limiti documentati | 512 sottoscrizioni per connessione, 1000 elementi history e 1000 recuperabili per riconnessione, ping 30 s, timeout pong 8 s, coda 1 MB | Testare capacità, ritardi e backpressure in futuro; non prescrivere apertura illimitata di socket |

Fonti: [Initialization](https://docs.sx.bet/developers/realtime-initialization), [Channel and limit reference](https://docs.sx.bet/developers/realtime-reference), [Recovery & reliability](https://docs.sx.bet/developers/realtime-reliability), [Book versioning](https://docs.sx.bet/developers/book-versioning). La verifica V3 di settlement, custodia/recovery Safe e la parità campo per campo restano aperte. Le finestre #111 non sono state modificate.
