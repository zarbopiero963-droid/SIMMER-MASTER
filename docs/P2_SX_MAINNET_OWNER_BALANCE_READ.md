# P2 — saldo SX Bet Mainnet del proprietario, sola lettura

Tranche P2 di sola consultazione. Nessun ordine, firma, deposito, prelievo,
server HTTP o servizio permanente. MAINNET WRITE OFF. P2 resta PARTIAL.

## Contratto ufficiale

[GET /user/balance-v3](https://docs.sx.bet/api-reference/get-user-balance-v3),
[permessi delle chiavi](https://docs.sx.bet/developers/api-key-permissions) e
[ambienti](https://docs.sx.bet/developers/testnet-and-mainnet), letti il
24/12/2026. Mainnet: `https://api.sx.bet`, chain 4162.

## Chiave dedicata

- **Permesso sufficiente:** solo *Account: read*. Non concedere permessi su
  ordini, scrittura o wallet. *Account: read* consente al provider anche altre
  letture del conto; questo programma chiama soltanto il saldo.
- **Mai la chiave Toronto:** le chiavi valgono per un solo ambiente. Il programma
  legge soltanto i due nomi qui sotto, senza alternative né variabili d'ambiente.
- **Attenzione:** secondo la [guida alle chiavi](https://docs.sx.bet/api-reference/api-key)
  è attiva una sola chiave per volta e generarne una nuova **disattiva la
  precedente**. Verificare prima se una chiave Mainnet è già in uso altrove.

## Avvio locale esplicito

```text
python -m simmer_master.multiprovider.sx_mainnet_owner_balance_stdio --credentials-file /PERCORSO/PRIVATO/mainnet-read.env
```

Il file deve chiamarsi `mainnet-read.env` e contenere soltanto:

```text
SX_MAINNET_READ_API_KEY=...
SX_MAINNET_EXPECTED_PROXY_ADDRESS=0x...
```

File 0600 e cartella 0700 dello stesso utente, percorso assoluto senza link
simbolici in nessun componente; Linux. L'indirizzo è il **proxy** Mainnet, non
l'indirizzo personale. Se manca, il programma non parte.
Chi conosce solo l'indirizzo **Safe** usa la
[consultazione del conto](P2_SX_MAINNET_OWNER_ACCOUNT_READ.md), che ricava il proxy.

Controllo locale del file, senza contattare il provider: `--check-private-read SX_MAINNET_OWNER_BALANCE`
([guida](PRODUCT_SETUP_TORONTO_READONLY.md#letture-private-del-proprietario)).

## Tool

Solo `sm_sx_mainnet_owner_balance_read`, senza parametri. Ogni lettura:

1. controlla che `/metadata/obv3` dichiari la chain 4162, **senza inviare la chiave**;
2. legge il saldo con la chiave;
3. rifiuta tutto se una riga appartiene a un altro proxy (`OWNER_PIN_MISMATCH`).

- **Importi:** stringhe in unità base, come pubblicate; `asset_decimals` indica i
  decimali quando token ed escrow coincidono con i metadati Mainnet, altrimenti
  la riga è `UNVERIFIED`. Nessuna conversione, somma o totale.
- **Importi in attesa:** `pendingAvailableAmount` e `pendingEscrowAmount` sono
  variazioni con segno.
- **Assente e `null`** sono stati distinti e significano non disponibile, mai zero.
- **Nessuna riga:** normale per un conto mai finanziato. In quel caso il proxy non
  è verificabile dalla risposta: `NOT_CHECKED_NO_ROWS`.
- **Non restituiti:** chiave, proxy, indirizzo personale e campi non elencati.
  Il saldo non è un portafoglio completo.

## Limiti di chiamata

Le stesse regole valgono per entrambe le richieste, ognuna con scadenza di 10 secondi e risposta di 256 KiB al massimo.
Nessun nuovo tentativo automatico; almeno 2 secondi tra due letture. Dopo un 429,
o un 503 con `Retry-After`, il processo attende almeno 60 secondi e rispetta
l'indicazione del provider. Non aggirarlo riavviando.
`PROVIDER_RATE_LIMIT` indica sia un vero limite del provider sia una lettura
arrivata durante una di queste attese: non prova da solo un blocco del provider.

## Prove

Test offline con dati sintetici; avvio reale del processo senza richieste al
provider. **Lettura autentica: NOT_RUN.**
