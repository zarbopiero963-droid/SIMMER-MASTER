# HARD · Certificazione matematica e robustezza (SM-DEC-0009)

**Stato: nuovi gate NOT_RUN.** Il piano non equivale a test implementati o a certificazione. Le fixture già presenti sono evidenze software di portata limitata; non provano formule, commissioni o esecuzioni del fornitore. Questa estensione non modifica la baseline e non sostituisce [HARD_REAL_MCP](HARD_REAL_MCP.md).

| Suite permanente | Gate di accettazione |
| --- | --- |
| HARD_MATHEMATICAL | Verificatore indipendente: calcoli attesi separati dall’implementazione, inclusi casi limite, esiti scoperti, costi e arrotondamenti. |
| HARD_ADVERSARIAL | Verifiche difensive e isolate di input, dati e ricevute non affidabili, replay, revoca, scope, prompt injection come dato e rifiuto LIVE senza inoltro. |
| HARD_REGRESSION | Conservare casi riproducibili, inclusi tutti i controesempi effettivi. Nessun salto silenzioso di test o rimozione di controlli esistenti. |
| HARD_TIMEOUT | Distinguere timeout di connessione/lettura/scrittura, DNS, TLS, limiti HTTP e disconnessioni. Retry e backoff solo nei casi sicuri e autorizzati; esiti ambigui da riconciliare. |
| HARD_CONCURRENCY | Verificare limiti, scadenze, idempotenza e scoping per agente/strategia su richieste e completamenti concorrenti. Nessuna doppia allocazione. |
| HARD_RECOVERY | Fault injection locale su arresto, DB bloccato e disco esaurito, replica con ripristino da checkpoint. Riavvio VPS reale solo nel collaudo autorizzato; nessun reinvio ambiguo. |
| HARD_PROVIDER_PARITY | Fonti ufficiali versionate per mercato, venue, modello commissionale, unità e limiti. Confronto autentico e redatto con feed/risposte e ricevute autorizzate; se non disponibile, indicare il blocco, senza assimilare un test locale. |
| HARD_PROPERTY_BASED | Almeno 100.000 combinazioni matematiche sintetiche distinte e riproducibili sul corpus Dutching e contabilità, con copertura esplicita per entrambi, conteggi per famiglia e seed registrati. Ripetizioni dei medesimi input non contribuiscono al minimo. |
| HARD_FUZZING | Corpus riproducibile, esecuzione isolata, verifica delle invarianti e rifiuto controllato degli input non validi; conservare i controesempi minimi. |
| HARD_STRESS | Carico e durate documentati, capacità e quote applicabili, nessun accesso esterno non autorizzato. Misurare tail latency, memoria, stabilità e assenza di doppio conteggio. |

## Separazione delle evidenze

1. **Oracolo indipendente:** non importa la funzione applicativa né condivide il suo algoritmo di allocazione. Verificare casi piccoli a mano o con enumerazione discreta; nei casi ampi verificare vincoli e P&L netto per ogni esito con unità e tolleranze dichiarate. Confrontare prima/dopo fill e conservare separatamente residuo, slippage, arrotondamenti, fee e costi ignoti. Non assumere né l'esaustività dai nomi dei mercati né l'atomicità del batch. Se non esiste allocazione ammissibile, mostrarlo esplicitamente.
2. **Modello tariffario:** la formula di anteprima PR08 è locale. Prima della parità, associare fonte, data/versione, mercato e venue, valuta, base di calcolo e precisione a ciascuna commissione. Nessuna fee mancante diventa zero per default. Nessuna promessa di profitto se la copertura, i costi o gli eseguiti sono incompleti.
3. **CI e prove esterne:** integrare test offline riproducibili nelle GitHub Actions senza segreti, con seed ed esiti per job. Tenere separati i test indipendenti, i guasti iniettati e le prove provider autentiche; queste ultime si eseguono soltanto nell’ambiente e con le autorizzazioni previsti da HARD_REAL_MCP. Vietati nuovi costi e operazioni reali; le operazioni SIM autentiche richiedono approvazione specifica. LIVE OFF.
4. **Report per caso:** ID, SHA, input o riferimento redatto, formula e versione, atteso, osservato, errore, tolleranza motivata, evidenza, provenienza e stato PASS/FAIL/BLOCKED/NOT_SUPPORTED/NOT_RUN. Per corpus generati: versione generatore, seed, conteggio verificato, hash dei manifest e link sicuro alla regressione dei controesempi. Nessuna certificazione finale finché non sono risolti i difetti e superati i casi applicabili; incompatibilità del provider provate e riportate separatamente.

PR24–PR26 continuano in sequenza. Implementazione completa delle suite e parità tariffaria nel consolidamento funzionale, non solo aggiornamento documentale. [Decisione integrale](../MASTER_DECISIONI_DEL_PROPRIETARIO.md#sm-dec-0009--certificazione-matematica-e-test-avversariali).
