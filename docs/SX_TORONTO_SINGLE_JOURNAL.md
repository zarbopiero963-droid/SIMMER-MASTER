# SX Bet Toronto — registro durevole dell'ordine singolo

Tranche L1 (#115, #181). Modulo: `simmer_master.multiprovider.sx_single_journal`. L'invio è descritto in [SX_TORONTO_SINGLE_SEND.md](SX_TORONTO_SINGLE_SEND.md), la rilettura dal provider in [SX_TORONTO_RECONCILE.md](SX_TORONTO_RECONCILE.md).

Il registro conserva a posteriori gli intenti di ordine singolo e ciò che viene osservato dopo, con contabilità separata per strategia. **Non è esecutivo:** non firma, non costruisce un payload, non contatta il provider, non reinvia e non espone strumenti MCP. Con `claim` consuma, una sola volta e prima dell'invio, il permesso dell'operatore. Accetta solo account con profilo Toronto. L1 resta **RESIDUA**.

## Uso

1. `open_budget`: budget virtuale fisso per strategia. Non è un deposito né il saldo del provider.
2. `record_intent`: registra un intento consegnato altrove all'istante `sent_ms`. Nasce ESITO_INCERTO e impegna l'intero stake. Ripetere la stessa registrazione non cambia nulla; due intenti con parametri uguali e identificativi diversi sono entrambi ammessi. Un fatto si registra anche se supera il budget: in quel caso `available` diventa negativo.
3. `record_create_ack`, `record_cancel_ack`: conservano le risposte. Non muovono importi.
4. `observe`: riduce la vista di ordine e fill con `reconcile_fixture` e salva insieme checkpoint e valori contabili.
5. `intent`, `strategy`, `unresolved`: rapporti, senza indirizzi. `unresolved` elenca ciò che non ha ancora esito e contabilità definitivi; non è una lista di reinvio.

| Stato | Quando |
|---|---|
| ESITO_INCERTO | Nessuna evidenza, ACK `FAILED` (anche se seguito o preceduto da un'accettazione), viste in conflitto, evidenze non spiegate da un ordine chiuso |
| INVIATO | ACK di accettazione, oppure ordine osservato aperto o in attesa di lock |
| CONFERMATO | Ordine terminale con esecuzione totale o parziale osservata |
| CHIUSO_SENZA_ESECUZIONE | Ordine terminale osservato senza fill validi |

RIFIUTATO (AGENTS.md §11) riguarda i blocchi prima dell'invio, che questo registro non tratta.

## Garanzie locali

- **Crash.** Ogni metodo è una sola transazione: un'interruzione lascia lo stato precedente. Il recupero avviene con il `clientOrderId`, obbligatorio: `observe` associa l'ordine solo se coincidono identificativo client, mercato, lato, wallet, stake e quota.
- **Deduplicazione.** Identificativo client e identificativo dell'ordine sono unici per account provider, anche fra portafogli diversi.
- **Contabilità.** Impegnato, P&L e commissioni sono valori assoluti ricalcolati dal checkpoint, quindi un replay non li conta due volte. `accounting_complete` è vero solo con ordine terminale, viste coerenti e tutti gli importi pubblicati; fino ad allora l'intento resta in `unresolved`.
- **Evidenze.** Ogni ordine e fill valido fornito viene ricordato con il suo `orderId` e con la revisione più recente, anche se la vista è parziale, vecchia o contraddittoria. Una riga senza data vale meno di una datata; una data con più di sei decimali non è leggibile e conta come assente. In una vista parziale le righe ripetute seguono la stessa regola; in una vista completa e altrimenti utilizzabile sono rifiutate, anche se identiche, quindi il chiamante deve prima unire le pagine sovrapposte. Un secondo ordine con lo stesso `clientOrderId` non può spiegare le evidenze del primo: se il primo non è ancora stato accettato, l'intento resta aperto, anche in modo permanente e con esame manuale se viene accettato il secondo; se era già accettato, la vista del secondo è rifiutata con un'eccezione e lo stato non cambia. Un esito è accettato solo se la vista contiene tutto ciò che è già stato visto, con lo stesso contenuto o con una revisione successiva. A parità di revisione, contenuti diversi richiedono una revisione successiva.
- **Conflitti.** Se due viste si contraddicono, o se un ordine chiuso non spiega più un'evidenza ricevuta, lo stato torna ESITO_INCERTO: l'intero stake è di nuovo impegnato e P&L e commissioni sono sospesi. Dopo una contraddizione serve inoltre una vista reale dell'ordine, successiva: un ordine assente, un replay o una vista in ritardo non la chiudono.
- **Fill tardivi.** Un fill dopo la chiusura viene registrato.
- **Regolamento.** Il provider conserva gli ordini inattivi per circa 10–20 minuti. Con uno stato terminale già **accettato**, `observe(order=None, …)` riusa quello stato e aggiorna solo i fill. Senza stato terminale accettato, un ordine assente non prova nulla.

Sono garanzie del registro locale, non un'idempotenza del provider. Lo schema 2 aggiunge la tabella dei permessi consumati. Un registro dello schema 1 viene aggiornato all'apertura, nella stessa transazione, senza modificare i dati; le versioni precedenti del programma rifiutano poi il file aggiornato. Il file deve essere privato (`0600`), di proprietà del processo e senza collegamenti simbolici o fisici. Anche la cartella deve essere privata: il registro non la controlla.

## Limiti e lavoro residuo

- Provenienza, completezza e freschezza delle viste sono dichiarate dal chiamante: `evidence` vale `CALLER_SUPPLIED`. Le prove sono **OFFLINE** con dati sintetici; quelle autentiche sono `NOT_RUN`.
- Un ACK `FAILED`, o un ordine mai ritrovato, resta incerto e mantiene l'impegno. La regola per chiuderlo richiede evidenze autentiche del comportamento del provider e non è inventata qui.
- Uno stato incerto resta tale se il provider non conserva più l'ordine, non ripubblica i fill già visti, oppure conferma una versione incompatibile con l'ultimo stato terminale accettato. Lo stesso vale per un ordine `FILLED` i cui fill risultano poi `FAILED`, e per uno stato terminale visto solo in viste non accettate. Serve un esame manuale, non previsto da questa tranche.
- Una vista o un ACK rifiutati con un'eccezione non lasciano evidenze: il chiamante deve gestire l'errore. `observed_ms` deve crescere a ogni lettura diversa.
- Transizioni impossibili e cambi d'identità di un fill sono contestati solo rispetto a una vista accettata; fra viste non accettate prevale la revisione successiva.
- Una data di revisione errata e futura fa rifiutare le viste successive. Un file danneggiato dopo l'apertura può produrre un errore SQLite.
- L'ACK di creazione associa l'`orderId` con il solo identificativo client. Un `orderId` errato, o con maiuscole diverse dalla vista successiva, fa rifiutare le viste e non è correggibile.
- Un ordine terminale senza fill chiude a zero anche se un ACK dichiarava un'esecuzione o se `remainingSize` è inferiore allo stake: vale la vista che il chiamante dichiara completa. Un fill tardivo viene comunque registrato.
- `min_resting` e la griglia delle quote dipendono dai metadati dinamici: li valida `sx_toronto_send`, non il registro.
- L'impegno copre l'intero stake fino al regolamento e non anticipa i rimborsi di capital efficiency.
- Restano fuori: strumenti MCP, collegamento allo scheduler, parlay, quarter-line e bet credit.
