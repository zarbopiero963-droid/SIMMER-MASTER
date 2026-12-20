# E-COV3 — SDK pin 0.27.3 e confini della parità

[Crosswalk per simbolo](E_PINNED_SDK_ASSIGNMENT.csv). 223 ID univoci nel pin ufficiale archiviato: 63 metodi client e 160 altri simboli tra helper, protocolli, operazioni condizionali e componenti locali. La cifra 249 del file storico è 223 SDK + 26 righe MCP (24 strumenti più 2 voci trasporto), non 249 metodi SDK. Non si può riprodurre 248 metodi pubblici con quel perimetro.

- 223/223 collegati alle osservazioni storiche sullo SHA 5f618579: client-review e quattro SDK_FAMILIES. Storico conservato in colonna distinta. I riferimenti esprimono proprietà del gap/decisione, non richiesta di esporre 223 tool.
- Su main 8e0814a, [guarded SDK](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/adapters/sdk_read.py#L296-L435) contiene 13 metodi di lettura opzionali ammessi per route/query. Per esempio offset mercati, status posizioni, agent_id storico e hours/interval non sono provati come parametri SDK stock: il sender già autorizzato mantiene i filtri wire. Il body originale arriva al proiettore progetto. Una route non mappata resta REST-only preclassificata, non fallback dopo errore SDK.
- Il briefing storico nel test fixture non prevale sull’attuale diniego di egress. Il guard SIM con sender iniettato è distinto dallo stock, dal simulatore SDK locale e dalle ricevute REST storiche. Nessuna chiamata out-of-scope, prova autentica o promozione.
- Simulatore, sizing, replay, protocolli e helper riservati hanno vincoli diversi: riusare i concetti quando pertinenti, non rendere pubblici internals o firmare. Responsabili E verificati, nessuna nuova unità.

Resta da verificare la copertura semantica delle guide fuori OpenAPI e le eccezioni trasversali prima della revisione indipendente. La stima 39 + 5 era storica; fa fede il [DAG corrente](E_EXECUTION_DAG_CANDIDATE.md).
