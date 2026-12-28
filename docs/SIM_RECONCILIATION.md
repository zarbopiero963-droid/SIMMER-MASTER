# Riconciliazione persistente degli ordini SIM (102-B, issue #102)

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Modulo: `src/simmer_master/sim_reconciliation.py` (`SimReconciler`).
Journal: `src/simmer_master/storage/journal.py`.
Percorso degli ordini: `src/simmer_master/execution/sim_order.py`.

Questa PR copre la riconciliazione **offline**: test OFFLINE e FIXTURE. Un `CONFERMATO` ottenuto in corsia fixture resta una prova offline e non certifica il provider. La prova autentica è la **102-C**, che richiede una nuova autorizzazione SIM_WRITE dell'owner.

## Stati (AGENTS.md §11) e journal

| Stato | Journal | Riferimento al trade | Significato |
| --- | --- | --- | --- |
| RIFIUTATO | `PREPARED` (seq 0) | nessuno | Nessun tentativo consumato, quindi nessun POST. |
| INVIATO | `AMBIGUOUS` (seq 1) | `ACKNOWLEDGED`: ricevuta accettata e legata in modo esclusivo | Richiesta inviata, esecuzione non confermata. |
| ESITO INCERTO | `AMBIGUOUS` (seq 1) | `UNCERTAIN`, `CONFLICTED` o nessuno | Esito non determinabile. |
| CONFERMATO | `CONFIRMED` (seq 2), con digest dell'osservazione | come sopra | Esecuzione verificata dallo storico e dalla contabilità. |

Lo stato `REJECTED` del journal non viene mai scritto dal riconciliatore: l'assenza di una riga nello storico non prova la mancata esecuzione. Se un `REJECTED` è già registrato, viene riportato com'è (`RECORDED`).

## Riferimenti al trade
Sulla corsia provider (`ProviderSimPost`) i riferimenti si gestiscono così:
- **Risposta accettata:** `SimOrders` lega la ricevuta al tentativo nel journal (`bind_sim_acknowledgement`) prima di restituirla. Una ricevuta già legata a un altro tentativo produce `AMBIGUOUS_COMMIT`.
- **Risposta non accettata** (HTTP 200 con `trade_id` valido ma campi incompatibili): il riferimento viene conservato come `UNCERTAIN` (`record_sim_uncertain_receipt`). È solo una chiave di ricerca, mai una ricevuta né un permesso di reinvio.
- **Riferimento non esclusivo:** un digest presente per due tentativi, in qualunque tabella o nell'elenco dei conflitti, è `CONFLICTED` per tutti e due.
  - Due risposte non accettate con lo stesso `trade_id`, o un tentativo che riceve un secondo `trade_id` diverso, registrano il conflitto in modo durevole (`sim_receipt_conflicts`); il tentativo che lo rileva conserva un marcatore di conflitto. Il conflitto non si annulla con una nuova segnalazione identica e sopravvive al riavvio.
  - Il controllo è simmetrico (follow-up F-R1): `bind_sim_acknowledgement` consulta anche i riferimenti incerti. Un `trade_id` già conservato come incerto per un altro tentativo, o un riferimento diverso o in conflitto già conservato per lo stesso tentativo, rende la ricevuta non esclusiva e registra tutti i digest coinvolti nell'elenco dei conflitti, in qualunque ordine arrivino. Vale anche sullo stesso tentativo nell'ordine inverso: una ricevuta incerta diversa da quella già confermata con ack rende in conflitto entrambi i digest (finding F2 della revisione di `3123868`).
- **Nessun riferimento** (timeout, errore HTTP, risposta senza `trade_id`): l'ordine resta ESITO INCERTO con `NO_UNIQUE_PROVIDER_REFERENCE`. È un **limite del contratto del provider**: lo storico non espone la chiave di idempotenza, quindi senza `trade_id` non esiste un'associazione univoca. Una riga simile per mercato, importo o orario non è mai una prova.

La corsia fixture (`SimPost`) è invariata: conferma solo con l'attestazione offline.

## Condizioni per CONFERMATO
Servono tutte:
1. un riferimento `ACKNOWLEDGED` o `UNCERTAIN`, esclusivo del tentativo;
2. un'osservazione contabile privata presa **prima del claim** (`SimReconciler.before_claim`, o l'hook `before_claim` del server MCP quando la contabilità provider è abilitata), legata al tentativo nel journal (`record_sim_accounting_before`);
3. uno storico **completo** del mercato, con tutte le pagine (`HISTORY_INCOMPLETE` altrimenti), che contenga **esattamente una** riga con quell'`id`. La riga deve avere mercato, lato e azione dell'intento, e `shares`, `cost` e `created_at` espliciti;
4. una seconda osservazione contabile, presa alla riconciliazione. La riga deve stare tra le due osservazioni e lo storico completo della finestra, su tutti i mercati, non deve contenere altri trade dell'agente (`COMPETING_ACTIVITY`);
5. la posizione prima dell'invio, ricavata dallo storico completo del mercato, deve coincidere con ogni posizione osservata. Almeno una delle due posizioni deve essere osservata direttamente; un lato non elencato non è mai trattato come zero;
6. delta del saldo e delta delle quote esattamente coerenti con la riga (`reconcile_fill`). La commissione SIM è 0 secondo la documentazione ufficiale (`docs_acquired/Trading_Venues.md`: "$SIM … no fees"), quindi il saldo deve variare esattamente del `cost`.

Esecuzioni parziali: un BUY con `cost` minore dell'importo, o un SELL con meno quote, è `CONFERMATO` come `partial` (`complete_request = false`). La parte mancante non viene mai reinviata.

Il prezzo medio `cost / shares` è riportato solo come `DERIVED`.

## Codici di mancata risoluzione
Lo stato resta INVIATO o ESITO INCERTO, il journal non cambia e `retry_permitted` è sempre `false`.

- **Riferimento:**
  - `NO_UNIQUE_PROVIDER_REFERENCE`;
  - `REFERENCE_CONFLICT`;
  - `CONFIRMATION_CONTESTED` (solo per un tentativo già `CONFIRMED` nel journal: vedi sotto).
- **Osservazioni contabili:**
  - `ACCOUNTING_BEFORE_MISSING`;
  - `ACCOUNTING_BEFORE_INVALID`;
  - `LANE_MISMATCH`;
  - `ACCOUNTING_OUT_OF_ORDER`;
  - `OBSERVATION_WINDOW_UNSUPPORTED`.
- **Lettura dal provider:**
  - `PROVIDER_READ_UNAVAILABLE`, anche per timeout;
  - `PROVIDER_READ_INVALID`.
- **Storico:**
  - `HISTORY_INCOMPLETE`;
  - `NOT_OBSERVED_IN_HISTORY` (storico in ritardo: riprovare la sola lettura più tardi);
  - `HISTORY_AMBIGUOUS`;
  - `HISTORY_CONFLICT`;
  - `HISTORY_INSUFFICIENT`;
  - `OUTSIDE_OBSERVATION_WINDOW`;
  - `COMPETING_ACTIVITY`.
- **Posizioni e saldo:**
  - `POSITION_UNOBSERVED`;
  - `POSITION_MISMATCH`;
  - `BALANCE_UNOBSERVED`;
  - `ACCOUNTING_NOT_DECIMAL`;
  - `ACCOUNTING_MISMATCH`.

## Persistenza, riavvio e concorrenza
- **Prima del journal:** il record dell'osservazione (`sim-reconcile-<op>-<digest>.json`, privato 0600, immutabile, con lane ed `evidence_class`) viene scritto e sincronizzato su disco. Solo dopo il journal passa a `CONFIRMED` con lo stesso digest.
- **Dopo un riavvio:** una nuova istanza riporta il risultato registrato senza letture di rete.
- **Crash tra record e journal:** il tentativo resta `AMBIGUOUS` e la riconciliazione successiva ricomincia dalle sole letture.
- **Riconciliazioni concorrenti:** il passaggio a seq 2 è atomico (`BEGIN IMMEDIATE`). Chi arriva dopo riporta il verdetto già registrato.
- **Esclusività al commit (N-R1):** `confirm_sim_reconciliation` ricalcola il riferimento nella stessa transazione di scrittura del passaggio a `CONFIRMED`. Se nel frattempo è stato registrato un conflitto, il commit fallisce (`SimReferenceChanged`) e il risultato è `REFERENCE_CONFLICT`, senza conferma. Lo stato riportato segue il riferimento durevole attuale, non quello valutato prima del conflitto: un riferimento `CONFLICTED` è sempre ESITO INCERTO, alla prima lettura come alle successive (finding F1 della revisione di `3123868`).
- **Record orfano (limite noto, F3):** il record immutabile `sim-reconcile-…json` viene scritto prima del commit. Se il commit fallisce resta un file non referenziato dal journal; non viene mai letto come evidenza, perché `_recorded` cerca solo il digest registrato nel journal.
- **Conferma idempotente stantia (B1, N-R1):** una seconda conferma con lo stesso `observation_hash` è idempotente solo se il riferimento valutato è ancora esclusivo. Se dopo la prima conferma un altro tentativo ha preso lo stesso `trade_id`, anche il commit identico fallisce (`SimReferenceChanged`) e il riconciliatore riporta `ESITO_INCERTO` / `CONFIRMATION_CONTESTED`, mai `CONFERMATO`. Nessuna scrittura nel journal, nessun nuovo POST, `retry_permitted = false`.
- **Conflitto scoperto dopo la conferma (N-R1):** il journal è append-only e resta `CONFIRMED`; il record dell'osservazione non viene riscritto. Il riconciliatore riporta però `ESITO_INCERTO` con motivo `CONFIRMATION_CONTESTED` (`journal_status = CONFIRMED`, `retry_permitted = false`), a ogni lettura e dopo un riavvio, senza letture di rete. Una conferma contestata non è mai evidenza di certificazione.
- **Osservazione contabile preliminare (F-R2):** `record_sim_accounting_before` lega un solo riferimento `sha256:` per tentativo, solo in stato `PREPARED` e per l'intento esatto. Un riferimento identico è idempotente; uno diverso, malformato, di un altro intento o successivo al claim viene rifiutato.

## Idempotenza: garanzie locali e del provider
- **Locale (verificata):** il journal lega ogni chiave di richiesta a un solo intento e consuma il tentativo una sola volta, prima di qualunque POST, anche dopo un timeout.
- **Ordini intenzionali con parametri identici:** hanno chiavi diverse, quindi sono tentativi diversi. Ciascuno si riconcilia solo con il proprio `id`.
- **Provider:** il POST invia una `idempotency_key` derivata, ma la deduplicazione lato server **non è dichiarata**: non c'è evidenza autentica (`DOCS_UNVERIFIED`).

## Evidenze
- **Classi:** `local_sim_reconciliation_fixture` (corsia fixture) e `local_sim_reconciliation_provider_read` (letture autentiche).
- **Separazione:** le classi non si mescolano. Una prova OFFLINE o FIXTURE non diventa mai READ_ONLY o SIM_WRITE.

## Limiti residui (per la 102-C)
- L'equivalenza tra il `trade_id` del POST e l'`id` dello storico non è provata, così come la semantica di `cost` nelle righe SELL (ricavo lordo o netto). Se i dati autentici non soddisfano le condizioni, l'ordine resta non risolto e non viene mai confermato in modo improprio.
- Gli orari del provider e quelli locali vengono confrontati senza tolleranza. Uno scostamento di orologio può lasciare un ordine non risolto (`OUTSIDE_OBSERVATION_WINDOW`), mai confermarlo.
- Il saldo può cambiare per eventi che non compaiono nello storico dei trade, per esempio la risoluzione di un mercato. In quel caso l'ordine resta non risolto (`ACCOUNTING_MISMATCH`).
- Il riconciliatore non è ancora esposto come tool MCP: la 102-C lo usa dalla suite di certificazione. L'esposizione MCP universale resta in #98.
