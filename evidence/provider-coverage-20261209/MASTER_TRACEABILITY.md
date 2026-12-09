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

### Prima convergenza di A, B e C

- [Matrice MASTER unica](MASTER_CAPABILITY_MATRIX.csv): 137 raggruppamenti ereditati, uno per ID; non il denominatore finale. 2 proprietà già assegnate, 72 proposte non confermate, 52 conflitti da risolvere, 11 non assegnate. Le prove sono conservate per superficie, non sommate come capacità.
- [REST](REST_88_CAP_TRACE.csv): 88 operazioni mappate, 86 raggruppamenti provvisori. Dieci osservazioni storiche a perimetro ristretto e [campione REST diretto del catalogo](REST_MARKETS_DIRECT_OBSERVATION.json) separato: nessuna parità aggiuntiva. Le 57 risposte 200 senza proprietà specificate non garantiscono uno schema effettivo.
- [SDK / MCP](SDK_MCP_INVENTORY_249.tsv): 223 dichiarazioni SDK e 26 record MCP/trasporto, non 249 funzionalità. [17 claim SDK prioritari](SDK_MCP_PRIORITY_DOCUMENT_CLAIMS.tsv), con verifica statica. SDK `ensure_can_trade` può usare un saldo legacy in assenza del saldo della venue e saltare il controllo fuori Polymarket: non equivale a un’autorizzazione e non è `preflight`.
- [Guide](GENERAL_GUIDE_CLAIMS.csv): 19 pagine, 258 sezioni, 171 con classificazione e 87 ancora da rivedere; le 266 righe includono mappature multiple. I 21 nuovi ID sono proposte da riconciliare, non conteggiati. Due guide con collisione storica sono riconciliate con gli heading ufficiali, non con una copia standalone attribuita erroneamente.

Riprodurre: `python audit/merge_master_capabilities.py --summary` e `python audit/merge_master_capabilities.py`. Il controllo locale ha generato 137 ID distinti e 88/249/266/17 record di provenienza; nessuna promozione semantica o operativa. Resta aperto il conteggio funzionale definitivo.

### Seconda convergenza: sezioni e proprietà

Le [87 sezioni in attesa](GENERAL_GUIDE_REVIEW_87_DELTA.csv) del campione precedente sono ora classificate (88 righe, una sezione con due funzioni); [sette ulteriori guide](GENERAL_GUIDE_ADDITIONAL_PAGES.csv) portano il perimetro a 26 pagine / 311 righe. Changelog selettivo, non esaustivo. Rimangono da validare le distinzioni semantiche e gli ulteriori claim SDK, non il campione appena sostituito. Le 24 proposte di ID nelle guide e le 7 nel [riesame SDK](SDK_SEMANTIC_SPLIT_REVIEW.csv) potrebbero sovrapporsi e non sono sommate o promosse.

[52 conflitti di responsabilità risolti](MASTER_OWNER_DECISIONS.csv); 11 gruppi prima senza scheda instradati. Il [registro per tutte le 26 schede](MASTER_CARD_ASSIGNMENTS.md) mostra 65 assegnazioni di governo e 72 proprietari unici ancora proposti per i 137 gruppi ereditati. Nessun gruppo di questa matrice è privo di assegnazione o candidato univoco. Questo non chiude nessuna scheda, non risolve automaticamente gli accorpamenti semantici e non dimostra l’assenza di lacune per l’intero ecosistema. Verifica meccanica locale riprodotta, 7/24 HARD REAL invariati.

Il riepilogo storico resta sopra per tracciabilità; il riferimento operativo è la matrice più recente e non la somma di conteggi di righe.

### Riesame individuale delle proposte semantiche

[21 ID originali](GENERAL_GUIDE_ORIGINAL_21_SEMANTIC_REVIEW.csv): 9 candidati distinti, 9 esclusioni motivate, 2 alias, 1 caso senza contratto verificato. [3 aggiunte](GENERAL_GUIDE_ADDED_3_SEMANTIC_REVIEW.csv): 2 azioni manuali/esterne escluse dal conteggio e 1 alias verso il candidato SDK di sizing. Le esclusioni possono essere limiti attuali di esecuzione o azioni del proprietario, non affermazioni di inesistenza del provider. In particolare Hyperliquid resta un catalogo di sola lettura con metadati differenti, non è un'opzione di esecuzione; il collegamento al catalogo non certifica alcuna route o sua copertura.

Il [registro delle decisioni provvisorie](MASTER_PROPOSAL_RESOLUTION.csv) unisce questi filoni alle proposte SDK/REST, controlla la destinazione degli alias e conta 33 disposizioni (18 candidati distinti, 11 esclusioni, 3 alias, 1 non deciso). **Nessun candidato entra automaticamente nel totale funzionale**: restano da verificare la copertura di fonte complessiva, i gruppi ereditati e gli esiti di implementazione. Riprodurre con `python audit/merge_master_proposals.py --summary`. Prova di integrità su dati documentali statici, non un test HARD REAL.

### Copertura per pagina dei tre filoni

Il [registro di copertura](MASTER_PAGE_COVERAGE.csv) associa una corsia documentale a **92/92 pagine** dell’archivio: 26 guide, 61 pagine API e 5 pagine SDK/MCP, senza pagine doppie o mancanti. Questo dice quali fonti sono state lavorate, non che tutte le affermazioni siano equivalenti, operative o certificate; il Changelog resta esaminato in modo selettivo.

- [API Reference](API_REFERENCE_PAGE_CROSSWALK.csv): 59 pagine con 59 metodi e path OpenAPI espliciti; due pagine di supporto. Per 29 operazioni OpenAPI non c’è un riferimento primario nell’indice analizzato. Il controllo della definizione incorporata non cancella le incongruenze di prosa su verbi, quote, batch e monitor rischio.
- [SDK/MCP](SDK_MCP_DOCUMENT_SECTIONS_56.csv): 56 heading, 38 con contenuto operativo e 18 descrittivi; collegamenti all’inventario esistente senza duplicare i contatori. Parità SDK e gestione errori generalizzate, backstop di sell e parità MCP generale non dimostrati.

Riprodurre: `python audit/reconcile_master_page_lanes.py --summary`. I soli conteggi del controllo sono 92 pagine, 0 mancanti, 0 sovrapposte, 311/61/56 righe per corsia. Nessun nuovo PASS o denominatore funzionale. Prossimo: verificare i gruppi semantici e le incongruenze prima di dichiarare implementato o certificato un comportamento.

### Responsabilità confermate per tutti i gruppi già inventariati

Le due partizioni [1–36](FIRST36_OWNER_DECISIONS.csv) e [37–72](OWNER_REVIEW_37_72.csv) sono state confrontate con le schede #88. **51 assegnazioni confermate, 21 corrette**; ora 137/137 gruppi già censiti hanno un responsabile, nessun orfano o conflitto di assegnazione. [Schede aggiornate](MASTER_CARD_ASSIGNMENTS.md). `audit/finalize_master_owner_partitions.py` verifica digest, partizioni disgiunte, responsabilità pregresse e una sola assegnazione per ID. Nessuna scissione o nuovo PASS da questa operazione.

Il [runner gestito delle skill](MANAGED_RUNNER_SCOPE_DISPOSITION.json) risulta descritto come prodotto, ma non emerge un contratto pubblico verificato per governarne il ciclo di vita. Resta bloccato l’adattatore, non il prodotto: non inferire piano, negazione o assenza della funzione e non avviare alcuna strategia. [Riesame indipendente dei nove candidati](GUIDE_NINE_INDEPENDENT_89d97cef.csv): sette documentali senza endpoint pubblico o metodo dedicato verificato, un registro paper locale SDK, un ramo preview esplicito di un’operazione già inventariata. Non sono nove contratti aggiuntivi né nuove certificazioni. Il denominatore finale rimane aperto.
