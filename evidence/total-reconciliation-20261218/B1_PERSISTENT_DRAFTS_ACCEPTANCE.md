# B1 / 57 · prima tranche locale

Base: `4534b2838bc7ffc945a9f9799b695c9cb0b5f141`. Requisiti: #101, #88, #97 e DAG approvato. Nessuna esecuzione o attivazione, nessun accesso di rete o MCP, nessuna nuova configurazione di produzione.

| Requisito | Stato della tranche |
|---|---|
| Bozza anche incompleta | Archivio SQLite dedicato; ogni risposta impone `DRAFT` e `executable=false`. L'archivio non è letto dal motore di esecuzione. |
| Isolamento | Chiave di namespace soggetto, provider, ambiente e account. Le identità provengono dal chiamante fidato, non da auth remota. Database locale privato in directory controllata. |
| Salvataggio e ripresa | Scrittura e ricevuta nella stessa transazione durevole; il chiamante riceve il risultato solo dopo commit. Recupero di revisione corrente o storica, anche riaprendo l'archivio. |
| Risposta persa | Ritentare con lo stesso ID, revisione e contenuto restituisce la ricevuta originale, non la versione più recente. Modificare la richiesta produce conflitto. |
| Edit concorrenti | Due richieste con stessa revisione attesa non sovrascrivono silenziosamente: una vince. Due copie della stessa richiesta condividono la ricevuta. |
| Limiti | Oggetto JSON e dimensioni limitate; numeri esatti come interi o stringhe. L'archivio rifiuta file non privati o database applicativi estranei. |

| Elenco e cronologia | Ricerca esatta per sottostringa dell'ID, pagine limitate nello stesso namespace; pagine live per ID, non snapshot del catalogo. Confronto tipizzato tra due revisioni immutabili. |
| Ripristino | Il ripristino crea una nuova revisione CAS. La ricevuta distingue salvataggio e ripristino, inclusa la revisione sorgente anche quando il contenuto coincide. Migrazione v1→v2 senza riscrivere le ricevute. |

| Riepilogo e conferma | Il callback locale fidato convalida la bozza; il riepilogo è congelato per revisione e scope. La prima conferma rifiuta una revisione non più corrente, una ripetizione esatta restituisce la sola ricevuta storica. SAVED non attiva né pubblica nel ConfigStore. |
| Recupero | Arresti del processo prima del commit e dopo il commit prima dell'ACK, backup SQLite privato con ripristino di revisioni e ricevute. Non prova perdita di alimentazione né migrazione VPS. |

| Wizard assistito | Bozza incompleta riprendibile senza inventare valori. Due percorsi espliciti: legacy con capacità fidate e R1_REPLAY_V1 con lo stesso compilatore del backtest, senza conversioni legacy. L'AST originale incluse stringhe decimali e ordine dei rami viene conservato. Il riepilogo è derivato soltanto dalla configurazione validata; note e selezioni del wizard restano nelle bozze, non nel riepilogo confermato. Nessun dato/provider o esecuzione verificata dal validatore offline. |
| Ciclo di vita | Copia di una revisione esatta nello stesso namespace, senza conferme originarie. Archivio e rimozione sono nuove revisioni non eseguibili. Conferma di rimozione distinta e vincolata al draft/revisione. Rimozione logica: sparisce dalle viste correnti, storico e vecchie ricevute restano nel database privato; nessun riuso ID e nessuna cancellazione fisica. Timestamp nuovi in UTC, ignoti per record migrati. |

**Esito pre-revisione:** 21 B1, 12 R1 e 7 R101 backtest PASS offline. I riepiloghi pendenti v4 sono invalidati in migrazione v5 e vanno ripresentati; le ricevute già confermate restano storiche. Il limite JSON di profondità 32 copre l'envelope di AST R1 annidati; restano i limiti anti-abuso di 4.096 valori / 65.536 byte indipendenti dal compilatore. R1 è una ricetta di backtest, non prova una capacità del provider né abilita l'esecuzione. M1 gestirà l'esposizione MCP nel perimetro autorizzato; T1 è distinto. Nessuna attestazione ChatGPT/Claude, credenziale, rete o sistema H24 qui. In attesa di nuova revisione indipendente e CI sullo SHA esatto.

Test: `PYTHONPATH=src python -m unittest discover -s tests -p test_b1_strategy_drafts.py`.
