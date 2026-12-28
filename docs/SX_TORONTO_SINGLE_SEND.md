# SX Bet Toronto — invio di un ordine singolo di prova

Tranche L1 (#115, #181). Moduli: `sx_toronto_signing` (firma) e `sx_toronto_send` (invio), in `simmer_master.multiprovider`.

Invia **un** ordine singolo alla rete di prova Toronto, **una sola volta**. Vale solo per fondi virtuali: host, chain, contratto escrow e token di Toronto sono fissati nel codice e non sono parametri. L1 resta **RESIDUA**.

**Stato delle prove: OFFLINE.** Il provider è simulato, la firma e il registro sono reali. Nessun ordine autentico è stato inviato: la prova sul provider è `NOT_RUN`.

## Prerequisiti dell'operatore

1. Account Toronto con proxy wallet pubblicato e fondi di prova.
2. File privato `orders.env` (`0600`, in una cartella `0700`), separato da `read.env`:
   - `SX_TORONTO_ORDERS_API_KEY`: chiave API di Toronto con permesso sugli ordini;
   - `SX_TORONTO_SIGNING_KEY`: chiave privata del portafoglio **di prova**. Il provider richiede la firma EIP-712 per ogni ordine; la sola chiave API non basta.
3. Kill switch inizializzato con `python -m simmer_master.execution.kill_switch FILE --resume`. `--halt` ferma i nuovi invii, `--status` mostra lo stato. Un file assente o non valido vale come fermo.
4. Budget virtuale della strategia (`open_budget`) e un permesso `SendGrant`: strategia, numero massimo di ordini, stake massimo per ordine e totale, scadenza.

Usare un portafoglio creato solo per le prove. La chiave non compare in rapporti, errori, argomenti dei processi o file scritti dal programma, ma resta nella memoria del processo.

## Sequenza di `send`

1. Kill switch, corrispondenza fra chiave e intento, metadati pubblici di Toronto, minimo, `min_resting` uguale a quello pubblicato e griglia delle quote. Se il ritardo di scommessa non è pubblicato l'invio è rifiutato.
2. Ordine firmato in memoria. L'identificativo dell'ordine è l'impronta firmata: si conosce **prima** dell'invio.
3. `claim`: in una sola transazione legge l'orario, controlla scadenza del permesso e dell'ordine (oltre il ritardo più lungo pubblicato, più due secondi), limiti, budget e unicità, registra l'intento e l'identificativo, poi ricontrolla il kill switch. L'attesa del registro avviene prima di leggere l'orario.
4. Una sola richiesta HTTPS, senza redirect né ripetizioni.
5. La risposta viene registrata come codice.

| Risultato | Significato |
|---|---|
| Eccezione `SendRefused` | RIFIUTATO prima dell'invio: nulla è partito. Di norma nulla è stato consumato; se il disco segnala un errore proprio mentre salva la prenotazione, il permesso può restare consumato e lo stesso intento non riparte |
| `INVIATO` | Il provider ha accettato la richiesta. Non è un'esecuzione |
| `ESITO_INCERTO` | Nessuna risposta, errore HTTP o risposta non riferita a questo ordine |
| `ESITO_NON_REGISTRATO` | La richiesta è partita, ma il registro non ha potuto conservare la risposta. L'esito resta incerto e il permesso consumato |

Dopo il passo 3 il permesso è consumato, anche se il processo si interrompe subito. Lo stesso intento non può più partire: resta la [riconciliazione](SX_TORONTO_RECONCILE.md), che cerca l'ordine con il suo identificativo. Il provider dichiara di rifiutare un identificativo già inviato (`DUPLICATE`), ma il programma non si affida a questa garanzia.

**Identità.** L'account deve essere quello canonico delle letture Toronto: proxy wallet in minuscolo, come account e come portafoglio, valuta `USDC`. Un identificativo di intento o un `clientOrderId` già presente nel registro non può essere inviato, qualunque sia l'account con cui è stato registrato, anche a posteriori con `record_intent`. Il permesso si conta sull'intero registro: non riparte cambiando account.

`cancel` chiede l'annullamento di un ordine registrato, firmato dalla stessa chiave. Funziona anche con il kill switch attivo, perché riduce soltanto l'esposizione. La conferma non chiude l'ordine: serve l'osservazione.

## Limiti

- Non si può revocare un singolo permesso: finisce con la scadenza o con il kill switch, che ferma tutto. Il registro ne fissa i termini al primo uso, ma non prova che venga dall'operatore: chi collegherà uno scheduler dovrà garantirlo.
- Il registro chiede al sistema di salvare su disco la prenotazione prima della richiesta. La garanzia vale per un disco locale che rispetta la richiesta, non per file system di rete.
- Il kill switch ferma i nuovi invii. Non annulla gli ordini già presenti e non può richiamare una richiesta appena partita. Fra l'ultimo controllo e la richiesta c'è solo il salvataggio del registro, che un altro lettore può rallentare di qualche secondo. Vale anche per le scadenze: in quella finestra il permesso o l'ordine può scadere.
- Un rifiuto esplicito del provider (HTTP 400) resta `ESITO_INCERTO`, con il codice in `send_answer` e lo stake impegnato, finché la riconciliazione non definisce una regola basata su evidenze autentiche.
- La scadenza usa il ritardo più lungo pubblicato, quindi può essere più severa del necessario per un singolo mercato.
- Le garanzie valgono per un solo file di registro. Due registri non condividono intenti, budget e permessi: usarne uno solo per ogni chiave.
- Il wallet dichiarato non viene verificato rispetto al firmatario: un wallet sbagliato non duplica l'invio, ma impedisce la riconciliazione.
- L'orario è quello del computer: un orologio sbagliato falsa le scadenze.
- Restano fuori: strumenti MCP, collegamento allo scheduler, parlay, quarter-line e bet credit.
