# SIMMER MASTER · registro documentale e funzionale

La [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) contiene la coda e le 26 schede iniziali; la PR #87 conserva i collaudi. L’Issue #2 resta cronologia, non una seconda coda.

## Fonte verificata, non copertura applicativa

- [Registro di 92 pagine](MASTER_DOCUMENT_SOURCES.csv): tutti i digest della baseline ufficiale del 9 dicembre coincidono con l’acquisizione originale del 2 dicembre. Il verificatore ha riletto e ricalcolato i byte di 90 copie singole e del bundle; 2 vecchie collisioni di nome sono riferite alle sezioni identificate nel bundle, non a file singoli inesistenti. Nessun nuovo download upstream per questa riconciliazione.
- 367 record base e 137 gruppi provvisori (116 candidati funzionali, 16 supporto, 5 piano di controllo) sono input, non una misura dell’intero ecosistema. I 505 record del precedente overlay e i 545 della matrice estesa hanno denominatori diversi. Nessun totale definitivo delle capacità è dichiarato.
- [Esempi di tracciabilità](MASTER_FUNCTIONS_SEED.csv): un ID semantico, una riga di prova per superficie. Conservare nuove relazioni come EXACT_WIRE, SEMANTIC_ONLY, SUPPORT_CONTEXT, NO_EXECUTABLE_MAPPING o UNRESOLVED. Le sezioni non operative si archiviano senza aumentare il totale funzionale; le integrazioni di progetto vanno marcate separatamente dalle funzioni native.

## Riproduzione e qualità

Dalla root del checkout: `python audit/reconcile_master_sources.py --summary` e `python audit/reconcile_master_sources.py`. Non usa rete o credenziali. Prova locale: 92 voci e 90 copie singole, due riferimenti bundle; copia di test coerente accettata, cambio di un byte e pagina mancante rifiutati. Non è CI, test di prodotto o HARD REAL. Per nuovi snapshot usare il sincronizzatore già esistente e revisionare solo le differenze.

Una cella senza prova rimane in attesa; non inferire completezza da un AST, dal nome di un tool o dall’archiviazione di una pagina. Per ogni ID registrare file/funzione, implementazione reale, caratteristiche native o composte, piano, permessi, prove per superficie, SHA e revisione.

### Convergenza degli audit paralleli

Guide, REST e SDK/MCP producono collegamenti al medesimo ID semantico; i collaudi indipendenti allegano ricevute senza modificare il conteggio. Usare `python audit/reconcile_master_functions.py --assignments evidence/provider-coverage-20261209/MASTER_CARDS_SEED.csv`: verifica proprietà univoca, origini, fonte e presenza di ricevuta, rifiuta prove di superficie duplicate. Valida il nucleo attuale (2 capacità, 4 righe di superficie, due assegnazioni), non la completezza o l’equivalenza semantica. Per citare più sezioni sulla stessa prova, usare ` | ` in `document_claim`. Aggiungere nuovi ID solo con definizione e provenienza esplicite; il denominatore rimane aperto.
