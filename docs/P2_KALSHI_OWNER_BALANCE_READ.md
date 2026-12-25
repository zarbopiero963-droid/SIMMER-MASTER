# P2 — saldo Kalshi Production del proprietario, sola lettura

Tranche P2 di sola consultazione. Nessun ordine, trasferimento, server HTTP o
servizio permanente. LIVE OFF. P2 resta PARTIAL.

## Contratto ufficiale

[GET /portfolio/balance](https://docs.kalshi.com/api-reference/portfolio/get-balance)
e [chiavi API](https://docs.kalshi.com/getting_started/api_keys), OpenAPI 3.42.0,
letti il 24/12/2026. Le [regole degli ambienti REST](https://docs.kalshi.com/getting_started/api_environments)
indicano `https://external-api-read.kalshi.com` per le letture Production,
anche autenticate. Il lettore usa solo questo host HTTPS: non segue redirect
e non ripiega sull'host di trading, neppure in caso di errore o limite.

## Che cosa viene firmato

Kalshi non accetta una chiave in chiaro: ogni richiesta autenticata, anche una
lettura, porta una firma di data, metodo e percorso. Qui metodo e percorso sono
costanti: il programma può firmare soltanto `GET /trade-api/v2/portfolio/balance`.
Non è una firma di transazione e non può autorizzare ordini o trasferimenti.

## Chiave dedicata

- **Permesso sufficiente:** solo `read::portfolio_balance`.
- **Attenzione:** una chiave creata senza indicare i permessi riceve `read` e
  `write`, cioè accesso completo. Non usarla qui.
- **Permessi non verificati dal programma:** `key_scope` è sempre `NOT_CHECKED`.
  Kalshi pubblica i permessi di ogni chiave con
  [GET /api_keys](https://docs.kalshi.com/api-reference/api-keys/get-api-keys), ma
  quella richiesta esige `read`, più ampio del permesso consigliato qui, ed elenca
  tutte le chiavi del conto. Questo lettore non la invia.
- Le chiavi Demo e Production sono separate; nomi e file Demo non vengono letti.

## Avvio locale esplicito

```text
python -m simmer_master.multiprovider.kalshi_owner_balance_stdio --credentials-file /PERCORSO/PRIVATO/kalshi-production-read.env
```

Nella stessa cartella servono due file:

- `kalshi-production-read.env`, con la sola riga `KALSHI_PRODUCTION_READ_KEY_ID=...`;
- `kalshi-production-read.key`, la chiave privata PEM senza password, Ed25519 o
  RSA di almeno 2048 bit.

Tenere la cartella fuori da qualunque copia del repository. File 0600 e cartella 0700 dello stesso utente, percorso assoluto senza link
simbolici in nessun componente; Linux. L'orologio deve essere sincronizzato:
Kalshi rifiuta uno scarto superiore a 30 secondi.

Controllo locale del file, senza contattare il provider: `--check-private-read KALSHI_OWNER_BALANCE`
([guida](PRODUCT_SETUP_TORONTO_READONLY.md#letture-private-del-proprietario)).

## Tool

Solo `sm_kalshi_owner_balance_read`, senza parametri.

- **Importi:** stringhe in dollari, come pubblicate. Nessuna conversione o somma.
- **Assente e `null`** sono stati distinti e significano non disponibile, mai zero.
- **I due saldi hanno ambiti diversi.** `balance_dollars` e
  `portfolio_value_dollars` riguardano il conto principale, oppure il solo
  sottoconto a cui la chiave è limitata; `balance_breakdown` somma invece i
  saldi di tutti i sottoconti. I totali possono quindi non coincidere: non è un errore.
- **`balance_breakdown`:** saldo per indice, sommato su tutti i sottoconti. È
  assente quando la chiave è limitata a un sottoconto.
- **`updated_ts`:** valore del provider, senza conversione.
- **Identità:** la risposta non nomina il conto. Il programma non può dimostrare a
  chi appartenga: `account_identity` è sempre `NOT_PUBLISHED_BY_PROVIDER`.
- **Omessi:** campi deprecati o ripetuti in centesimi e campi non elencati.

## Limiti di chiamata

Nessun nuovo tentativo automatico; almeno 2 secondi tra due letture. Dopo un 429,
o un 503 con `Retry-After`, il processo attende almeno 60 secondi e rispetta
l'indicazione del provider. Non aggirarlo riavviando.
`PROVIDER_RATE_LIMIT` indica sia un vero limite del provider sia una lettura
arrivata durante una di queste attese: non prova da solo un blocco del provider.

## Prove

Test offline con chiavi create al momento e dati sintetici; avvio reale del
processo senza richieste al provider. La [prova REST diretta del 24/12](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113#issuecomment-8045664846)
sull'host di lettura ha ottenuto HTTP 200; non è una prova tramite questo processo
MCP e non attesta identità completa o ambito della chiave.
**Lettura autentica MCP: NOT_RUN.**
