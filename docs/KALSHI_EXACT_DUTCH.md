# Kalshi — dutching sui risultati esatti (calcolo offline)

Unità `R104-EXACT-DUTCH` (#104, R101-19, RB20), voce 14 della sequenza. Modulo: `simmer_master.multiprovider.kalshi_exact_dutch`.

Dal catalogo e dai book già letti calcola come dividere un budget su più punteggi della stessa partita. **Non invia, non firma, non usa credenziali e non contatta Kalshi.** Non è collegato a strumenti MCP né alle strategie. L'unità resta **RESIDUA**: dipende da `R104-DEMO`, e la disponibilità di risultati esatti in Demo non è dimostrata.

## Uso

1. `review_sheet(event)`: mostra i testi pubblicati di ogni mercato dell'evento e la loro impronta. Non deduce il punteggio dal titolo.
2. `ScoreReview`: una persona dichiara il punteggio di ogni mercato, il periodo (`REGULAR_TIME` o `INCLUDING_EXTRA_TIME`) e l'eventuale esito residuale (`OTHER`), legandoli all'impronta letta.
3. `plan(...)`: calcola il piano. Servono anche il coefficiente di commissione di ogni mercato e la precisione del conto: se mancano, il piano è rifiutato.
4. `after_fills(plan, fills)`: ricalcola i risultati con gli acquisti realmente osservati, anche parziali o rifiutati.

## Regole di calcolo

- Ogni contratto YES paga 1 $: **lo stesso numero di contratti su ogni punteggio dà lo stesso risultato netto**, qualunque dei punteggi scelti si verifichi. Il piano è il numero più alto che rientra nel budget e nella liquidità; `limited_by` dice quale dei due lo ferma.
- I prezzi vengono dal book, livello per livello. Kalshi pubblica solo offerte di acquisto: il prezzo di un YES è 1 meno l'offerta sul NO. Le frazioni di contratto di un livello sono ignorate.
- Commissioni e arrotondamenti usano il modello documentale di `fee_review`, prima di eventuali rimborsi.
- `scenarios` riporta il risultato netto di ogni punteggio scelto. `UNCOVERED` è la perdita se si verifica un altro punteggio: manca solo quando esiste un esito residuale, tutti i mercati dell'evento sono stati esaminati e sono tutti nel piano.
- `loses_on_every_score` è vero quando nessun punteggio scelto porta un guadagno. Il piano viene mostrato comunque: non è un consiglio.

## Quando si ferma

Testo delle regole cambiato o assente, esclusività non pubblicata, punteggi ambigui, mercato chiuso o non binario, dati più vecchi di 30 secondi, Demo e produzione mescolate, book di un altro mercato, budget oltre 500 $ o troppo piccolo, liquidità assente.

## Limiti

- **Le gambe non sono atomiche**: ognuna può restare parziale o essere rifiutata. Una gamba senza riscontro è `unknown` e i risultati non vengono calcolati.
- Si assume un riempimento per livello. Se un livello è servito da più controparti, ogni riempimento può aggiungere un arrotondamento: il costo reale può essere più alto e superare il budget.
- Annullamenti e rinvii non sono modellati (`void`: `NOT_MODELLED`): vanno letti nelle regole.
- La correttezza della revisione umana, compreso il significato di `OTHER`, non è verificabile dal codice.
- Prove solo **OFFLINE** con risposte sintetiche. Dati reali, ordini Demo e riconciliazione autentica: `NOT_RUN`.
