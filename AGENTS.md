# SIMMER MASTER: istruzioni del repository

Segui la MASTER ISSUE #2 e la PR attiva. Le certificazioni richiedono un registro nominativo con procedura, esito atteso e osservato, numero di chiamate, timestamp UTC, SHA esatto, CI, ricevute redatte, limiti effettivi del piano e revisione indipendente. Usa PASS, FAIL, BLOCKED, NOT_APPLICABLE o NOT_RUN; non promuovere prove parziali. Mantieni i [137 contratti](evidence/provider-coverage-20261209/MCP_137_QUALIFICATION.csv), le 88 operazioni REST, le 505 voci e i [24 gate](evidence/provider-coverage-20261209/HARD_REAL_24_QUALIFICATION.csv) distinti. Non pubblicare credenziali, identità private, payload account o dati di wallet; niente x402, costi, upgrade o ordini reali. LIVE OFF. Un esito commerciale deve essere documentato o osservato esplicitamente, non inferito da un diniego del gateway.

## Scelta della modalità

- Per le operazioni sensibili alla modalità, esigere la selezione esplicita. `sim` è la sola modalità operativa autorizzata; `live` è un'intenzione riconoscibile ma non eseguibile. Niente alias impliciti, conversione di modalità, fallback su timeout, errore o dati mancanti.
- Due letture autenticate espressamente SIM, portafoglio e posizioni attive, usano solamente le GET con filtro SIM esatto e verifica d'identità. Il flag generale dell'agente non autorizza altri strumenti e non annulla queste due letture. Se il provider dichiara un ambito incompatibile, rifiutare la risposta, non sostituire i totali.
- Mantenere separati i controlli sulle scritture e sulle letture non esplicitamente qualificate. Non inoltrare alcun ordine LIVE; nessuna prova dispositiva senza l'isolamento effettivo della venue virtuale. Registrare casi negativi e prove autentiche separatamente con SHA, ricevuta e revisione.
