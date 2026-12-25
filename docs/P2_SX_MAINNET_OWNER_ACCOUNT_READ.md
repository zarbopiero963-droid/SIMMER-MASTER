# P2 — consultazione del conto SX Bet Mainnet, sola lettura

Tranche P2 di sola consultazione. Nessun ordine, cancellazione, firma, deposito,
prelievo, server HTTP o servizio permanente. MAINNET WRITE OFF. P2 resta PARTIAL.

## Contratto ufficiale

Pagine lette il 24/12/2026, tutte `GET` su `https://api.sx.bet` (chain 4162):
[proxy](https://docs.sx.bet/api-reference/get-user-proxy),
[saldo](https://docs.sx.bet/api-reference/get-user-balance-v3),
[posizioni](https://docs.sx.bet/api-reference/get-positions-v3),
[ordini](https://docs.sx.bet/api-reference/get-orders-v3),
[scommesse](https://docs.sx.bet/api-reference/get-trades-v3),
[movimenti](https://docs.sx.bet/api-reference/get-ledger-v3).

## File privato e avvio locale

```text
python -m simmer_master.multiprovider.sx_mainnet_owner_account_stdio --credentials-file /PERCORSO/PRIVATO/mainnet-account-read.env
```

Il file deve chiamarsi `mainnet-account-read.env` e contenere soltanto:

```text
SX_MAINNET_READ_API_KEY=...
SX_MAINNET_EXPECTED_SAFE_ADDRESS=0x...
```

In alternativa, senza copiare la chiave, indicare il file originale
`sxbet real key.txt`, tra virgolette per gli spazi: il programma legge anche
`sxbet safe wallet.txt` nella stessa cartella. Ognuno contiene solo il valore, su
una riga. Valgono gli stessi controlli; se manca o non è sicuro uno dei due, non
parte nulla.

In questo formato manca l'etichetta: un testo con almeno 40 cifre esadecimali di
seguito, anche separate da punteggiatura o con altro testo attorno, è rifiutato. Potrebbe
essere un indirizzo o la **chiave privata di un wallet**, da non inviare mai. SX non pubblica il formato delle sue chiavi API:
se quella vera avesse questa forma, usare il file con etichetta.

- **Indirizzo:** il **Safe** del conto, non il proxy e non l'indirizzo personale.
- **File e cartella:** 0600 e 0700 dello stesso utente, percorso assoluto senza
  link simbolici; Linux. È diverso da `mainnet-read.env` del
  [solo saldo](P2_SX_MAINNET_OWNER_BALANCE_READ.md): i due lettori rifiutano l'uno
  il file dell'altro.
- **Chiave:** quella già esistente, mai quella Toronto. Non generarne una nuova:
  [disattiva la precedente](https://docs.sx.bet/api-reference/api-key).
- **Permessi della chiave:** [tre, tutti di lettura](https://docs.sx.bet/developers/api-key-permissions):
  *Wallet: read* per l'identità, quindi per ogni tool; *Account: read* per saldo,
  posizioni, scommesse e movimenti; *Orders: read* per gli ordini. Con permessi più
  ampi il programma chiama comunque solo gli indirizzi `GET` elencati sopra, ma il file
  consentirebbe altro a chi lo legge: non usarlo per un servizio permanente.

Controllo locale del file, senza contattare il provider:
`--check-private-read SX_MAINNET_OWNER_ACCOUNT`
([guida](PRODUCT_SETUP_TORONTO_READONLY.md#letture-private-del-proprietario)).

## Identità

Ogni lettura fa tre richieste, in quest'ordine:

1. `/metadata/obv3` **senza chiave**: deve dichiarare la chain 4162;
2. `/user/proxy`: il Safe deve essere quello del file e il proxy risultare
   distribuito; altrimenti `OWNER_PIN_MISMATCH`, prima di chiedere dati del conto;
3. la pagina richiesta. Dove il provider pubblica `wallet` (saldo, ordini,
   scommesse) ogni riga deve appartenere al proxy ricavato.

Posizioni e movimenti non pubblicano il wallet: il legame con il conto deriva
dalla stessa chiave usata al punto 2.

## Tool

| Tool | Argomento | Contenuto |
|---|---|---|
| `sm_sx_mainnet_account_balance_read` | nessuno | saldo |
| `sm_sx_mainnet_account_positions_read` | `view`: `OPEN`, `SETTLED`, `FAILED` (obbligatorio) | una riga per mercato |
| `sm_sx_mainnet_account_orders_read` | nessuno | solo ordini attivi ora, non lo storico |
| `sm_sx_mainnet_account_trades_read` | `status` facoltativo | scommesse, dalla più recente |
| `sm_sx_mainnet_account_ledger_read` | `event_type` facoltativo | movimenti, dal più recente |

- **Pagine:** 50 righe. Per la successiva passare solo `cursor` con il valore di
  `next_cursor`; vale 10 minuti e solo nello stesso processo.
- **`page_state`:** `MORE_PAGES`, `LAST_PAGE`, oppure `END_NOT_PROVEN` se il
  provider pubblica un cursore nullo invece di ometterlo.
- **Tra una pagina e l'altra il conto può cambiare.** `rows_repeated_from_earlier_pages`
  conta le righe già viste: non sommarle due volte. Per i movimenti è `null`,
  perché il provider non pubblica un identificativo.
- **Importi:** stringhe in unità base, come pubblicate. Nessuna conversione, somma o totale.
- **Nomi:** squadre, campionati ed esiti restano come pubblicati, compresi eventuali
  tabulazioni o a capo.
- **`null` e assente:** `null` è il valore pubblicato; i campi assenti sono elencati
  in `not_returned`, quelli interni con il punto (`odds.outcomeTwo`). Nessuno dei
  due significa zero. Per la scadenza degli ordini vale `expiryState`; nel saldo
  ogni importo ha uno stato: `VALUE`, `NULL` o `MISSING`.
- **`market_link` nelle posizioni:** `DIFFERENT_HASH` se il mercato incorporato ha un
  hash diverso dalla riga, come può accadere per un gruppo outright; `NOT_PROVIDED`
  se manca. Altri campi in un formato non previsto rifiutano l'intera pagina.
- **`line`:** numero se intero, testo se decimale, per non arrotondarla.
- **Non restituiti:** chiave, Safe, proxy, indirizzo personale, hash delle
  transazioni e campi non elencati. Il cursore del provider è sostituito da un token locale.

## Codici di errore

| Codice | Significato |
|---|---|
| `OWNER_PIN_MISMATCH` | il conto della chiave non è quello del file, il proxy non è distribuito, oppure una riga appartiene a un altro wallet |
| `OWNER_READ_SCOPE_DENIED` | tool o argomento non previsto: nessuna richiesta inviata |
| `CURSOR_UNAVAILABLE` | cursore scaduto o di un altro tool: ripartire dalla prima pagina |
| `PAGINATION_DRIFT` | il provider ha ripetuto un cursore: ripartire dalla prima pagina |
| `PROVIDER_UNAUTHENTICATED`, `PROVIDER_DENIED` | chiave rifiutata, oppure permesso mancante |
| `PROVIDER_BAD_REQUEST` | richiesta rifiutata; a metà lettura il cursore può non essere più valido: ripartire dalla prima pagina |
| `PROVIDER_RATE_LIMIT` | limite del provider o pausa in corso: vedi «Limiti di chiamata» |
| `PROVIDER_UNAVAILABLE`, `PROVIDER_NOT_FOUND`, `PROVIDER_HTTP_ERROR` | il provider non ha fornito la pagina |
| `TRANSPORT_TIMEOUT`, `TRANSPORT_FAILED` | connessione scaduta o non riuscita |
| `OWNER_READ_UNAVAILABLE` | errore imprevisto del programma: segnalare solo il codice |
| `INVALID_RESPONSE` | risposta fuori dal contratto: nessun dato mostrato |
| `PRODUCTION_CHAIN_MISMATCH` | ambiente diverso da Mainnet: chiave non inviata |

`OWNER_READ_CONFIGURATION_DENIED` compare invece all'avvio, su stderr con uscita 2:
percorso, nome, permessi o contenuto del file non validi, oppure ambiente non in
modalità SIM. Nessuna richiesta inviata. `--check-private-read` indica quale
controllo del file non è passato. Lo stesso codice compare anche interrompendo il
lettore con Ctrl+C: in quel caso possono esserci state letture precedenti.

## Limiti di chiamata

Ogni richiesta ha scadenza di 10 secondi e risposta di 1 MiB al massimo. Nessun
nuovo tentativo automatico; almeno 2 secondi tra due letture, contati insieme per
tutti i tool. Dopo un 429, o un 503 con `Retry-After`, il processo attende almeno
60 secondi. Non aggirarlo riavviando. `PROVIDER_RATE_LIMIT` indica anche una
lettura arrivata durante una di queste attese.

## Prove

Test offline con dati sintetici; avvio reale del processo senza richieste al
provider. **Lettura autentica tramite questi tool: NOT_RUN.**
