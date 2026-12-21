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

**Aperti prima della chiusura B1:** campi e metadati della configurazione guidata, duplicazione/archiviazione/eliminazione confermata, riepilogo associato alla revisione esatta e conferma invalidata dalle modifiche, prova di crash separata dall'errore transazionale, backup/ripristino con evidenze. M1 gestirà l'esposizione MCP nel perimetro autorizzato; T1 è distinto. Nessuna attestazione ChatGPT/Claude, credenziale, rete o sistema H24 qui.

Test: `PYTHONPATH=src python -m unittest discover -s tests -p test_b1_strategy_drafts.py`.
