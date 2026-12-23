# SX Bet Toronto — registro durevole dell'ordine singolo

Tranche L1 (#115, #181). Modulo: `simmer_master.multiprovider.sx_single_journal`.

Il registro conserva a posteriori gli intenti di ordine singolo e ciò che viene osservato dopo, con contabilità separata per strategia. **È retrospettivo e non esecutivo:** non autorizza, non firma, non costruisce un payload, non contatta il provider, non reinvia e non espone strumenti MCP. Accetta solo account con profilo Toronto. L1 resta **RESIDUA**.

## Uso

1. `open_budget`: budget virtuale fisso per strategia. Non è un deposito né il saldo del provider.
2. `record_intent`: registra un intento consegnato altrove all'istante `sent_ms`. Nasce ESITO_INCERTO e impegna l'intero stake. Ripetere la stessa registrazione non cambia nulla; due intenti con parametri uguali e identificativi diversi sono entrambi ammessi. Un fatto si registra anche se supera il budget: in quel caso `available` diventa negativo.
3. `record_create_ack`, `record_cancel_ack`: conservano le risposte. Non muovono importi.
4. `observe`: riduce la vista di ordine e fill con `reconcile_fixture` e salva insieme checkpoint e valori contabili.
5. `intent`, `strategy`, `unresolved`: rapporti, senza indirizzi. `unresolved` elenca ciò che resta da riconciliare o regolare dopo un riavvio; non è una lista di reinvio.

| Stato | Quando |
|---|---|
| ESITO_INCERTO | Nessuna evidenza, ACK `FAILED` o contraddittorio, viste in conflitto |
| INVIATO | ACK di accettazione, oppure ordine osservato aperto o in attesa di lock |
| CONFERMATO | Ordine terminale con esecuzione totale o parziale osservata |
| CHIUSO_SENZA_ESECUZIONE | Ordine terminale osservato senza fill validi |

RIFIUTATO (AGENTS.md §11) riguarda i blocchi prima dell'invio, che questo registro non tratta.

## Garanzie locali

- **Crash.** Ogni metodo è una sola transazione: un'interruzione lascia lo stato precedente. Il recupero avviene con il `clientOrderId`, obbligatorio: l'ordine viene associato solo se coincidono identificativo client, mercato, lato, wallet, stake e quota.
- **Deduplicazione.** Identificativo client e identificativo dell'ordine sono unici per account provider, anche fra portafogli diversi.
- **Contabilità.** Impegnato, P&L e commissioni sono valori assoluti ricalcolati dal checkpoint, quindi un replay non li conta due volte. Se il provider non pubblica un importo, `accounting_complete` è falso.
- **Fill tardivi.** Un fill dopo la chiusura viene registrato.
- **Regolamento.** Il provider conserva gli ordini inattivi per circa 10–20 minuti. Con uno stato terminale già registrato, `observe(order=None, …)` riusa quello stato e aggiorna solo i fill. Senza stato terminale, un ordine assente non prova nulla.

Sono garanzie del registro locale, non un'idempotenza del provider. Il file deve essere privato (`0600`), di proprietà del processo e non un collegamento simbolico.

## Limiti e lavoro residuo

- Provenienza, completezza e freschezza delle viste sono dichiarate dal chiamante: `evidence` vale `CALLER_SUPPLIED`. Le prove sono **OFFLINE** con dati sintetici; quelle autentiche sono `NOT_RUN`.
- Un ACK `FAILED`, o un ordine mai ritrovato, resta incerto e mantiene l'impegno. La regola per chiuderlo richiede evidenze autentiche del comportamento del provider e non è inventata qui.
- `min_resting` e la griglia delle quote dipendono dai metadati dinamici: la validazione spetta alla tranche che costruisce l'ordine.
- L'impegno copre l'intero stake fino al regolamento e non anticipa i rimborsi di capital efficiency.
- Restano fuori: consumo unico dell'invio, grant, revoca e kill switch per Toronto, costruzione e firma dell'ordine, trasporto, strumenti MCP, collegamento allo scheduler, parlay, quarter-line e bet credit.
