# V3 ↔ MASTER CONTROL #88 — registro di lavoro

> Stato corrente: 26 V3 e 26 MASTER CONTROL distinti, 71 righe requisito/variante con tracciabilità inversa. [Assegnazioni e stato della verifica](DOC_FUNCTIONAL_COMPLETENESS_INDEX.md); le tranche sottostanti sono storiche. Il riscontro indipendente resta necessario.


Mandato 19/12 22:37 CET. [Indice delle 52 schede sorgente](V3_MASTER_CONTROL_SOURCE_INDEX.csv), 26 V3 e 26 #88, senza equivalenze per numero. Lo snapshot di ciascuna fonte mantiene i propri ID; il contatore non è una dichiarazione di 52 schede riconciliate.

Il registro per singolo requisito dovrà preservare descrizione, fonti bilaterali, decisioni successive, codice su main, stato implementazione, MCP, test/certificazione, lacuna, issue e unità E, evidenza e motivazione. Classi: EQUIVALENTE, PARZIALMENTE EQUIVALENTE, ESTESO, SOSTITUITO, SUPERATO CON EVIDENZA, DUPLICATO, ESCLUSIVO V3, ESCLUSIVO MASTER CONTROL, MANCANTE, IN CONFLITTO, DA CHIARIRE. Le relazioni sono molti-a-molti; conservare requisiti esclusivi e registrare conflitti insolubili per l'owner. Verificare anche collisioni e lacune analoghe negli altri registri.

Seguono delta E prima/dopo con conteggio non vincolato a 39, 13 milestone ricalcolate e gate Toronto per client, quindi sei nuove review sullo stesso SHA. Niente applicazione, credenziali, firme o operazioni provider. [Registro delle review](INDEPENDENT_REVIEW_FINDINGS_9379ec5.csv).

## Tranche CW1

[15 righe tracciate](V3_MASTER_CONTROL_REQUIREMENTS_CROSSWALK.csv) da #88 PR-01–06 e dalle V3 corrispondenti. L’insieme non è ancora riconciliato all’inverso; resta da associare la lista storica dei 137 gruppi assegnati e i delta dei commenti. `DA_SCOPARE_ADMIN_98` indica lacuna esplicita, non un’unità E già contata. Riferimenti a codice e collaudi storici non promuovono lo stato attuale.

## Tranche CW2

Altre 16 righe su #88 PR-07–14: portafoglio/custodia, posizioni, ordini, cashout/riscatto, dutching, monitor, replay e sizing/preflight. Totale 31 righe tracciate, riferite a 14 schede canoniche. Non equivale a completare 14 schede o contare 31 funzionalità uniche. Registrati distintamente ACK, fill, dust, scope ed eredità HARD REAL.

## Tranche CW3

Altre 17 righe da #88 PR-15–26; 48 righe per tutti i 26 ID canonici #88 ora toccati. Reactor/Autoresearch nativi restano vincolati al piano, senza confonderli con equivalenti proprietari. E restano da delimitare controllo amministrativo #98 e manuale multiprovider #88-26; non assegnati automaticamente a letture o gateway review. Questa è la prima copertura documentale dal lato #88, non il completamento: verifica inversa V3, gruppi/decisioni tardive e completezza al livello dei vincoli ancora aperte.

## Tranche CW4 — verifica inversa V3

15 righe di differenza dalla fonte V3: inclusi Atlas opzionale sotto #113, soglie numeriche di restore e benchmark, webhook con provenienza, review wallet e ricevuta sandbox. 63 righe con ID distinti e tutte le 26 V3 e 26 #88 presenti; questo non prova copertura di tutti i requisiti o gruppi storici. Import mutativo SIM resta lacuna delimitata da assegnare se supportata e autorizzata, separata dalla sola lettura. Prossimi controlli: 137 gruppi di partenza e decisioni tardive, correzioni E e revisione indipendente.

### Verifica dalle fonti

[V3-01–06](V3_01_06_INVENTORY_REVERSE_TRACE.md), [V3-07–16](V3_07_16_INVENTORY_REVERSE_TRACE.md), [V3-17–26](V3_17_26_INVENTORY_REVERSE_TRACE.md); [#88 PR-01–13](MC88_01_13_REVERSE_TRACE.md) e [#88 PR-14–26](MC88_14_26_REVERSE_TRACE.md). Il registro corrente ha 71 righe per requisiti/varianti e non è il denominatore funzionale. In attesa di controllo delta e revisione indipendente.

### Criteri fuori inventario V3

[Registro dei criteri originali e loro assegnazione](V3_ACCEPTANCE_AND_OUTSIDE_INVENTORY_TRACE.csv): 26 soglie numeriche, 26 delta normativi V3.1 e 3 gate aggiuntivi (V3-02, V3-15, V3-18). Queste 55 righe non si sommano alle 71 varianti o alle 367 voci inventario. Ciascuna punta alla clausola su main e a PR responsabile; le istruzioni FAST/HARD/negative/recovery, esempi schema-only, quote storiche e protocollo comune restano identificati nella tracciatura inversa delle singole schede. Nessun criterio storico costituisce un'autorizzazione attuale o un PASS.
