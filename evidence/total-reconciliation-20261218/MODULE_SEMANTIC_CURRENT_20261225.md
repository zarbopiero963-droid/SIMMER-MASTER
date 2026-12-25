# Audit documentale dei moduli e dei candidati a parametri — 25 dicembre 2026

**Stato: classificazione statica completata sul censimento dichiarato; verifica indipendente finale ancora richiesta. Nessuna certificazione di prodotto o runtime.**

## Perimetro e provenienza

- Mandato iniziale: 285 file enumerati nel censimento di main c7a0936b1fdf7ab4caed588a8765b3851bb5ad12. Tutti i 285 hash sono stati verificati e la prima matrice è preservata sul branch di audit, commit 6f19471a739a5cca79b5deabceeec48fa0bbe89b.
- Snapshot aggiornato: main 06028f401c8f118c1c865e13d0e1ac618dc66e4c (#228); i 289 file del censimento attuale sono stati identificati univocamente e verificati SHA256; quattro aggiunti rispetto al mandato iniziale e nessuno rimosso. I delta #225, #227 e #228 sono ancorati ai blob Git originali. Il nuovo snapshot non certifica le 289 righe come funzionalità.
- 231 sorgenti Python analizzati mediante AST, 10 entrypoint dichiarati, 128 file raggiungibili dal grafo statico, 191 file con riferimenti diretti nei test. Import e riferimenti sono indizi, non prova dell'effettivo utilizzo né copertura dei test.
- Nessun sorgente del progetto importato/eseguito per questo audit; nessuna API, credenziale, ordine, firma, installazione, modifica applicativa, o prova H24 eseguita.

## Risultati documentali

| Misura | Valore |
|---|---:|
| File attuali verificati | 289/289 |
| Candidati da firme e costanti numeriche del censimento | 607 |
| File con candidati | 133 |
| Ancore statiche classificate puntualmente | 363 |
| Analisi semantiche statiche, incluse limitazioni puntuali | 293 |
| Ancore classificate solo per perimetro/sensibilità | 70 |
| Ulteriori ordinali trattenuti per sensibilità | 244 |
| Totale ordinali non verificati per motivi di perimetro/sensibilità | 314 |
| Candidati del censimento non classificati | 0 |
| Prove runtime eseguite nell'audit | 0 |

La chiusura del censimento strutturale, 607/607, **non** significa che ogni variabile, parametro dinamico, schema esterno o comportamento sia stato verificato semanticamente. Per 314 righe non si espongono dettagli operativi, nomi sensibili o modalità di accesso; sono lacune esplicite, non PASS. Per 293 righe l'analisi identifica origine semantica, consumatore e controlli, superficie di configurazione, persistenza, riferimenti ai test; l'effettiva configurabilità dall'AI non è inferita da una firma Python. La verifica di singole asserzioni e l'origine delle soglie provider sono esplicitamente NOT_VERIFIED quando mancanti. Nessuna prova autentica derivata. I file classificati PARTIAL/RESTRICTED/NON_APPLICABLE_STANDALONE non sono percentuali di completezza.

- MODULE_SEMANTIC_CURRENT_20261225.csv: una riga per file, hash esatto, note di capacità, configurazione, integrazione, persistenza, errori, test e responsabilità esistenti.
- MODULE_PARAMETER_REVIEW_20261225.csv: una riga per ordinale e hash, distinzione tra analisi statica e classificazione di perimetro. Nomi e dettagli delle righe restricted non pubblicati. Nessun valore di credenziale o istruzione di attivazione finanziaria. Il censimento nel repository mantiene i riferimenti originari.

## Riconciliazione e limiti

Le 223 fonti originali e 70 capacità distinte sono già mappate nella #226 (66 applicabili, 4 soddisfatte come software, 55 parziali e 7 non iniziate; nessuna certificazione operativa). Separare tale matrice dalla classificazione dei file. Le 8 righe precedentemente segnalate come extra work devono essere riconciliate con le unità esistenti prima di stimare nuovi interventi. Non dimostrano otto nuove PR. Le correzioni delle unità esistenti non costituiscono ampliamento del DAG.

- PRODUCT-SETUP/FU98A: nei vecchi helper shell, il file della chiave viene scritto prima del chmod e non è stata individuata un'impostazione restrittiva pre-scrittura esplicita; il wrapper legacy effettua sourcing della configurazione e ricorre a un launcher esterno senza pin esplicito nella propria sorgente. Verificare configurazione sicura e coerenza con AGENTS.md §10; nessuna fuga di dati dimostrata e nessun helper eseguito. Rotazione/revoca e ripristino delle credenziali rimangono criteri prodotti/HRM-05 da completare.
- Le soglie di byte, paginazione, freschezza e risorse non sono necessariamente configurabili: distinguere vincoli di sicurezza, contratto, limiti locali e preferenze. Non rimuovere i guardrail per ottenere più risultati; completezza effettiva non certificata.
- M10 richiede realmente una contabilità condivisa e coerente su supporti previsti: la presenza di un lettore PostgreSQL o di un ledger SQLite separato non dimostra tale parità.
- Q4: #228 è integrata e CI post 3/3, ma installazione, continuità, certificazione H24 e scope client non provati; #229 non è parte del main esaminato. Incidenti persistenti e ripristino sicuro sono criteri residui: non dichiarare certificazione dal codice o dai test sintetici.
- Simmer: 36 operazioni non richiamabili già attribuite a FU98-B7 / B7-PROJECTION / C111-AVAIL (21 GET, 15 altri metodi); 14 ulteriori operazioni esplicitamente negate per decisione proprietario. Un metodo GET può avere effetti lato provider; non autorizza automaticamente esecuzione o rilascio del diniego. Il conteggio è classificazione documentale, non nuove unità.
- La produzione reale, relativi collegamenti esecutivi e funzionalità originali non soddisfatte rimangono registrate come requisiti storici distinti; nessuna attività finanziaria o percorso di attivazione/rimozione delle protezioni è dimostrato o autorizzato da questo audit.

## Stima e prossimi gate

Ultima stima integrata nella #226: minimo 41, pianificato 47, massimo 62 PR residue, provvisorie. Questo audit non introduce nuove PR applicative o nuove unità: le lacune documentate vanno confrontate con il DAG già approvato e la matrice delle 70 capacità, e i risultati indipendenti vanno registrati prima di consolidare un nuovo conteggio. Le 78 unità principali restano 42 integrate, 36 residue incluse la sospesa U40, più 11 condizionali perseguibili e 8 sospese. La revisione indipendente sullo snapshot e sugli artefatti esatti è obbligatoria. Riallineare al main effettivo prima di un eventuale merge documentale.

LIVE OFF — MAINNET WRITE OFF — Budget reale €0.
