# SX Bet Toronto — riconciliazione degli ordini singoli

Tranche L1 (#115, #181), voce 2 della sequenza. Modulo: `simmer_master.multiprovider.sx_toronto_reconcile`.

Rilegge dal provider gli ordini già presenti nel [registro](SX_TORONTO_SINGLE_JOURNAL.md) e gli consegna le evidenze. **Usa solo richieste GET** con la chiave di lettura (`read.env`): non invia, non annulla e non reinvia. Stato: **OFFLINE** con provider simulato; la prova autentica è `NOT_RUN` e L1 resta **RESIDUA**.

## Uso

```
python -m simmer_master.multiprovider.sx_toronto_reconcile --read-env FILE/read.env --journal FILE.sqlite3
```

Esegue un solo giro e stampa un rapporto JSON senza indirizzi né chiavi. La frequenza la decide chi lo avvia. Un registro inesistente viene rifiutato, non creato. Codice di uscita: 0 se ogni ordine è stato letto, 1 se almeno uno non lo è stato o il registro non ha accettato la sua evidenza (`NOT_ACCEPTED` o un codice di errore), 2 se il giro non è partito o il registro è diventato inutilizzabile a metà: in quel caso il rapporto manca, ma gli ordini già letti restano aggiornati. `FILLS_INCOMPLETE` e `ORDER_NOT_FOUND` escono con 0: la lettura è riuscita, manca ancora la prova dell'esito. Un secondo giro contemporaneo su registri della stessa cartella viene rifiutato. Il blocco è sulla cartella: tenere il registro in una cartella dedicata, perché un altro programma che la blocca fa rifiutare il giro. Protegge il comando e `run`, non una chiamata diretta a `reconcile`.

## Un giro

1. Ricava il titolare dalla chiave di lettura e verifica che la rete sia Toronto. Considera solo gli intenti di quell'account non ancora definitivi (`unresolved`), a partire dagli ordini non ancora chiusi.
2. Cerca ogni ordine con il suo identificativo o, se manca, con il `clientOrderId`.
3. Legge poi **tutte** le pagine dei fill di quell'ordine. L'ordine viene letto prima: se è già chiuso, i fill non possono più aumentare.
4. Consegna ordine e fill a `observe`, con l'orario preso prima della prima richiesta. Stati e contabilità li decide il registro.

| Campo `read` | Significato |
|---|---|
| `READ` | Evidenza completa accettata dal registro. Non significa ordine eseguito: vale `status` |
| `ORDER_NOT_FOUND` | Il provider non restituisce l'ordine. Non prova nulla: dopo 10–20 minuti dalla chiusura risponde allo stesso modo di un ordine mai esistito. I fill, se l'identificativo è noto, vengono letti comunque |
| `FILLS_INCOMPLETE` | L'ordine, o il suo ultimo stato accettato se il provider l'ha dimenticato, dichiara più eseguito dei fill pubblicati, oppure manca un fill già visto. Nessun esito viene chiuso: si riprova al giro successivo. Un fill già noto e nel frattempo cambiato può rendere l'esito incerto fino ad allora |
| `NOT_ACCEPTED` | Vista completa ma non accettata dal registro: orario precedente all'ultima vista accettata, motivo di chiusura sconosciuto o conti che non tornano, per esempio per un fill eseguito fra le due letture. Quest'ultimo caso si risolve solo rileggendo l'ordine: se il provider lo dimentica prima, l'esito resta incerto e serve un esame manuale. Vale anche se l'ordine già chiuso non è più restituito |
| `NOT_READ` | Giro interrotto prima: chiave rifiutata, limite di richieste o servizio non disponibile |
| Altri codici | Lettura non riuscita o evidenza rifiutata: il registro non cambia |

Un errore su un ordine non ferma gli altri. Con 401 e 429 il giro si interrompe subito; con 403, 503 o rete assente si interrompe se l'errore si ripete sull'ordine successivo. Le richieste sono distanziate di almeno un secondo.

## Limiti

- Il contratto non dice se un fill `FAILED` restituisce la sua parte a `remainingSize`. Un fill fallito quindi non spiega nulla: se i conti non tornano senza di esso, l'intento resta aperto finché non esistono evidenze autentiche, anche quando l'ordine era già chiuso ed è stato dimenticato.
- Un ordine `FILLED` con `remainingSize` zero può aver scartato un residuo inferiore al minimo del book. Una differenza così piccola viene accettata, ma non se c'è un fill `FAILED`: potrebbe mancare il suo sostituto, quindi l'intento resta aperto; un fill arrivato dopo riapre i conti solo se l'intento non è ancora definitivo.
- Se i due ordini più vecchi vengono sempre rifiutati con 403 o 503, i successivi non vengono letti: il rapporto e il codice di uscita lo mostrano.
- Servono almeno due secondi per ordine: con circa 300 intenti aperti un giro dura quanto la memoria minima del provider.
- Se un ordine si chiude e il provider lo dimentica prima del primo giro utile, il registro conserva i fill ma non può provare la chiusura: l'intento resta aperto, con lo stake impegnato, e serve un esame manuale. Conviene un giro almeno ogni pochi minuti finché esistono ordini aperti.
- Un giro con `FILLS_INCOMPLETE` non è un giro utile: la chiusura vista con fill mancanti non viene registrata.
- Al massimo 20 pagine, cioè circa 2.000 fill per ordine. Oltre, l'ordine non viene riconciliato e il codice è `TOO_MANY_FILL_PAGES`.
- Se un fill fallisce dopo la chiusura dell'ordine, l'esito può restare incerto anche con dati coerenti.
- Un rifiuto esplicito all'invio (HTTP 400) o un ordine mai trovato restano incerti: la regola per chiuderli richiede evidenze autentiche.
- Un fill regolato con commissione non pubblicata (`settleFeeAmount` nullo) resta non definitivo.
- Gli ordini presenti sul conto ma assenti dal registro non vengono cercati né modificati. Gli intenti registrati con un account diverso dal titolare della chiave non vengono riconciliati.
- Restano fuori: strumenti MCP, scheduler, realtime, parlay e quarter-line.
