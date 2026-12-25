# P2 — posizioni Polymarket dell'indirizzo proprietario, sola lettura

Tranche P2 di sola consultazione. Nessun ordine, firma, chiave, wallet
collegato, server HTTP o servizio permanente. P2 resta PARTIAL.

## Contratto ufficiale

[GET /v2/positions](https://docs.polymarket.com/api-reference/wallet/list-positions-for-a-user-or-market)
e [convenzioni Data API](https://docs.polymarket.com/api-reference/data-api/overview),
letti il 24/12/2026. SHA-256 della pagina Markdown dell'endpoint:
`44e7e63d7cf46c5bdbd7cf9ace0b0f564823be94413394f31b0f81eb8d6b8c62`.
La lettura è pubblica e non richiede autenticazione.

## Avvio locale esplicito

```text
python -m simmer_master.multiprovider.polymarket_owner_positions_stdio --wallet-file /PERCORSO/PRIVATO/wallet
```

Il file contiene un solo indirizzo `0x` con 40 cifre esadecimali: il **proxy
wallet** che detiene le posizioni. File 0600 e cartella 0700, dello stesso
utente, percorso assoluto; né il file né la sua cartella possono essere link
simbolici, le cartelle superiori non sono controllate. Linux o altro sistema POSIX.
Il checksum maiuscole/minuscole dell'indirizzo non è verificato: ricontrollarlo.

L'indirizzo non è un parametro del tool e non compare in risposte, errori o log
del processo. Viene invece inviato a Polymarket nella richiesta.
Un testo del provider che ripete l'indirizzo, anche senza `0x`, è rifiutato; una
forma trasformata (codificata, abbreviata, con spazi) non è riconosciuta.
**Una risposta valida non prova la proprietà del wallet**: chiunque può leggere
le posizioni di qualsiasi indirizzo.

Controllo locale del file, senza contattare il provider: `--check-private-read POLYMARKET_OWNER_POSITIONS`
([guida](PRODUCT_SETUP_TORONTO_READONLY.md#letture-private-del-proprietario)).

## Tool

Solo `sm_polymarket_owner_positions_read`, una pagina per chiamata:

| Parametro | Valori |
|---|---|
| `status` | `OPEN` (predefinito, include le riscattabili), `REDEEMABLE`, `CLOSED` |
| `include_archived` | predefinito `false`; non ammesso con `CLOSED` |
| `limit` | da 1 a 100, predefinito 20 |
| `cursor` | identificativo locale restituito dalla pagina precedente, **da solo** |

- **Continuazione:** il server ripete da sé indirizzo e filtri della prima
  pagina: il cursore non contiene tutti i filtri e ometterne uno può ampliare il
  risultato. Il cursore del provider
  non viene mostrato. Una pagina vuota non indica la fine: conta `next_cursor`
  nullo. Identificativi validi 15 minuti, al massimo 16 insieme.
- **Mai un portafoglio completo:** le pagine non sono uno snapshot atomico, e
  una posizione può ripetersi o mancare se l'ordine cambia tra due letture. I
  mercati inattivi sono sempre esclusi dal provider; gli archiviati salvo
  richiesta. Aperte e chiuse sono letture distinte. In `OPEN` e `REDEEMABLE` il
  provider omette le posizioni sotto 0,1 quote; le posizioni combo hanno un altro
  endpoint, non letto da questo strumento.
- **Una risposta vuota** non prova l'assenza di posizioni: può dipendere anche
  da un indirizzo sbagliato.
- **Valori:** importi e quantità sono stringhe decimali esatte. Campo assente e
  `null` restano tali e significano non disponibile, mai zero. Valori speciali
  del provider lasciati invariati: `end_date` `1970-01-01` = nessuna data,
  `first_entry_at` e `last_event_at` 0 = non registrato, `outcome_index` 999 =
  esito senza etichetta. I prezzi non sono probabilità.
- **Non restituiti:** indirizzo, nome e immagini del profilo, percentuali,
  metadati e ogni campo non elencato nel codice.

## Rifiuti

Una riga con un altro indirizzo rifiuta tutta la pagina (`OWNER_WALLET_MISMATCH`).
Sono rifiutati anche stati non coerenti con il filtro, duplicati nella pagina,
cursori ripetuti, righe archiviate non richieste (tranne in `CLOSED`, dove il
provider non documenta il filtro) e l'indirizzo ripetuto in un testo.

**`CLOSED` con più wallet:** se l'indirizzo è il wallet attivo di un account che
ne possiede altri, il provider restituisce le posizioni chiuse di tutti, ciascuna
con il proprio indirizzo. In quel caso `OWNER_WALLET_MISMATCH` è il comportamento
previsto, non un guasto: la lettura delle chiuse può non essere disponibile, e una
prima pagina riuscita non garantisce le successive.

## Trasporto

Un solo GET HTTPS verso l'indirizzo fisso, TLS verificato, senza proxy
d'ambiente, reindirizzamenti, cookie o credenziali; al massimo 2 MiB. Nessun
nuovo tentativo automatico. Una volta connessa, la lettura si interrompe a
10 secondi dall'inizio, intestazioni comprese. Resta esclusa la fase di
connessione, che può superare i 10 secondi: la risoluzione del nome non ha un limite
proprio; ogni indirizzo provato e l'handshake TLS hanno 3 secondi ciascuno. Dopo un 429, o un 503 con
`Retry-After`, il processo attende almeno 60 secondi e rispetta `Retry-After`; il
limite è per processo, non aggirarlo riavviando.

## Prove

Test offline con dati sintetici e trasporto sostituito; avvio reale del
processo senza richieste al provider.

**Lettura autentica locale MCP: PASS a campione, 25/12/2026.** Il
[collaudo sulla VPS](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113#issuecomment-8048974422)
ha usato il pacchetto Linux/Python 3.11 sigillato di #214
(`8750affd28c62febf5273c2fbc43c6a864b761e8`), con installazione offline
isolata, pin pubblico temporaneo e un solo `tools/call` OPEN via STDIO.
La fonte restituita era `POLYMARKET_PUBLIC_REST_HTTPS`; la pagina era
coerente con la precedente lettura REST, non contestuale, e il cursore
risultava esaurito. Il lettore, il trasporto, la compatibilità SDK, la
guida e l'installer sono stati confrontati con main #216: blob identici
al momento della prova. Non si tratta di un build completo di #216.
La [revisione indipendente](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/113#issuecomment-8049467426)
è positiva nel solo perimetro documentato.

Il pin pubblico era stato confermato attraverso il profilo pubblico, non
una prova di titolarità. Nessuna chiave, firma, operazione finanziaria,
servizio remoto o installazione permanente è stata utilizzata. Non sono
certificati completezza globale, altre categorie/pagine di posizioni,
accesso remoto, H24, saldo, ordini aperti o storico CLOB. **P2 resta PARTIAL.**
