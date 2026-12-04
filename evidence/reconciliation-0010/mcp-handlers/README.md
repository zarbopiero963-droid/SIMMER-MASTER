# SM-DEC-0010 · Punti d'ingresso MCP e limiti operativi

Perimetro sorgente: `5f618579e6e2670e592dca27076f9e8cb75700db`. Tranche di audit: né codice applicativo né contratti modificati.

Per **137 contratti canonici e 1 supplemento**, il verificatore incrocia i nomi osservati in otto profili locali con i pacchetti, il codice del gestore, l'eventuale diniego e il collegamento ai test semanticamente riesaminati. I 52 nomi assenti conservano la distinta motivazione già tracciata. Non dedurre la completezza di un tool da un nome, da un diniego verificato o da una classe correlata.

| Disposizione dei 86 nomi annunciati | Numero |
| --- | ---: |
| Lettura provider circoscritta nel codice | 21 |
| Proiezione derivata da lettura provider | 1 |
| Risultato locale: journal, replay, diagnostica o fixture | 17 |
| Diniego sul profilo CLI: policy, autorizzazione, contratto oppure componente Python non collegato | 47 |

Un diniego può essere il comportamento corretto e non implica che si debba aprire il percorso. `sm_sim_close_position` è il caso concreto in cui la CLI pubblica il nome ma nega la chiamata; esiste un adattatore Python che non è collegato a quel launcher. `sm_sim_order` nel profilo osservato è solo anteprima; `sm_sim_dutch_order` è anteprima locale con condizioni di rifiuto, non ricezione di eseguiti. Le letture circoscritte possono richiedere flag, identità o proiezioni separate, e non sono automaticamente abilitate per ogni profilo.

Per riprodurre, usare le dipendenze fissate del progetto e l'ambiente senza credenziali:

```bash
PYTHONPATH=src python audit/reconciliation_discovery.py --out /tmp/0010-handlers
python audit/reconciliation_mcp_handlers.py --out /tmp/0010-handlers
cp evidence/reconciliation-0010/mcp-handlers/generated.sha256 /tmp/0010-handlers/
(cd /tmp/0010-handlers && sha256sum --check generated.sha256)
```

L'audit verifica raggiungibilità del nome e struttura del percorso nel codice. Non invoca strumenti applicativi né provider, non è collaudo di schema completo per ogni risposta e non chiude l'analisi dei piani, wallet, prerequisiti e test. Tutti i 24 collaudi autentici restano NOT_RUN.

## Dieci suite HARD: stato e soglie di chiusura

[Registro di riesame per suite](HARD_SUITE_REVIEW.tsv) e
[stati aggiornati](../../../MASTER_TEST_COVERAGE.csv). Il riesame è statico
sullo SHA esaminato e non esegue nuovamente i test. Dei dieci requisiti,
uno ha il minimo numerico offline presente (property-based), sette hanno
copertura parziale, uno non ha un harness dedicato individuato (fuzzing),
e la parità provider autentica rimane NOT_RUN. Nessuno di questi stati è
una certificazione finale. Ogni riga conserva le fonti puntuali, lo
scenario mancante e il criterio oggettivo proposto per chiuderlo, senza
sostituire le 24 prove autentiche.

Nella matrice le altre righe restano da accertare o NOT_RUN; non si passa
allo sviluppo prima di associare tutte le lacune e pubblicare la roadmap.

## 56 voci d'inventario non REST e non SDK

[Registro per ID](OTHER_INVENTORY_REVIEW.tsv): tutte le 56 voci rimanenti
oltre alle tracce REST/SDK hanno ora una prima classificazione con
riferimento a un percorso o diniego, evidenza correlata, lacuna e criterio
di verifica. I riferimenti ai test indicano punti d'indagine e non
trasformano fixture o prove indirette in equivalenza. Per esempio, il
browse pubblico del MCP ufficiale non è la stessa rotta del catalogo SDK,
il replay durevole non costituisce WebSocket autentico e il diagnostico
offline non esegue il POST upstream. Il verificatore controlla l'unione
esatta alle 367 chiavi originali senza conteggiare due volte le voci.
