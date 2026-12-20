# CW-GROUP1 — 137 gruppi storici e owner #88

Baseline main 8e0814ad2b0eba6c7163de25e9c28dea3fe97648. Confrontati CANONICAL_CAPABILITIES.csv, evidence/provider-coverage-20261209/MASTER_CARD_ASSIGNMENTS.md e MASTER_OWNER_DECISIONS.csv, con i registri B, C, E e con il crosswalk delle due serie di schede. Il [join](V3_MASTER_CONTROL_HISTORICAL_GROUP_TRACE.csv) preserva tutti i 137 ID e la riga dell'assegnazione storica. Riporta eventuali motivazioni delle 52 righe di decisione originarie dove presenti. L'owner nella precedente tassonomia è una colonna distinta; un cambiamento di scheda non dimostra sostituzione del requisito o regressione.

- 86 gruppi hanno almeno un riscontro letterale metodo+path nel registro B, con classificazione statica e responsabili per componente. Il valore non conta operazioni uniche o equivalenze.
- Dei 51 gruppi senza quel riscontro, 31 hanno una destinazione proposta esplicita, talvolta condizionale; 20 restano in revisione semantica. Il join di un simbolo SDK o un nome MCP espone solo la traccia esistente, non supera da solo quel residuo.
- Le righe di crosswalk della stessa scheda sono contesto di verifica, non assegnazioni di equivalenza in massa. Le schede senza gruppi diretti sono trasversali e non sono eliminate.
- Le 367 voci grezze e le 505 voci di un altro inventario sono denominatori diversi dai 137 gruppi di governo; non sommarli, non attribuire le prove storiche a uno SHA nuovo, non usare conteggi nominali per certificare API/MCP.
- Priorità residua: 20 singole decisioni su venue SDK, wallet, combo, redemption, rewards e x402; separare funzioni documentate, bloccate o escluse oggi da lacune effettivamente assegnabili. Poi controllo inverso documento/requisito e ultime decisioni. A-01 resta aperto: questo checkpoint non dichiara il 100%.

Nessun test provider, nessuna nuova PR o cambio al conteggio candidato.

## CW-GROUP2

I 20 casi sopra descritti hanno ora una [disposizione individuale](V3_MASTER_CONTROL_HISTORICAL_BOUNDARY_DECISIONS.csv): registrazione documentale, limiti, responsabilità di tracciamento e condizione futura, senza abilitazione o assegnazione implicita di una nuova integrazione. Per Hyperliquid, combo, wallet, riscatto e x402 il registro distingue simboli/requisiti dalla disponibilità, dal contratto pubblico e dall’autorizzazione. 86 join esatti, 31 destinazioni ancora da verificare, 20 disposizioni condizionate. Tutte le nuove verifiche operative sono NOT_RUN. Resta la verifica inversa delle schede, dei 31 casi e della completezza storica.

## CW-GROUP3

[Controllo individuale delle 31 destinazioni](V3_MASTER_CONTROL_HISTORICAL_ASSIGNMENT_CHECK.csv): ogni assegnazione ha confine motivato e ID E esistente. Corretto il caso dei risultati esatti distinguendo Simmer da SX e Kalshi, e il cashout distinguendo PAPER da SIM. Esperimenti ospitati, lettura stato e run/log locali rimangono separati. Copertura delle assegnazioni di governo 137/137 (86 join B, 31 check documentali, 20 perimetri condizionati); non è copertura funzionale del provider né prova inversa che tutte le richieste della V3 siano rappresentate nei 137. Segue verifica inversa delle schede.
