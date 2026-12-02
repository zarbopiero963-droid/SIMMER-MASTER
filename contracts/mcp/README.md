# Contratti MCP proposti

- [tools-01.json](tools-01.json) · 24 voci
- [tools-02.json](tools-02.json) · 30 voci
- [tools-03.json](tools-03.json) · 39 voci
- [tools-04.json](tools-04.json) · 16 voci
- [tools-05.json](tools-05.json) · 28 voci

Le voci SUPPORT_ONLY/CONTROL_PLANE documentano componenti o trasporti, non sono da pubblicare come tool autonomi. Sono esempi fittizi, non risposte osservate. Schemi di input e output sono del nostro MCP, non del provider. Gli identificativi e i payload delle rotte upstream sono collegati all’[inventario OpenAPI](../../API_INVENTORY.json); se lo schema upstream non esiste, la validazione resta un gate e la risposta non è inventata. Vedere [policy](CONTRACT_POLICY.md).

## Revisione output V3

[OUTPUT_REVIEW.csv](OUTPUT_REVIEW.csv) copre 137/137 voci (116 funzionali candidate, 21 supporto/piattaforma). Risultato: 25 output in linea, con proiezione o ibridi; 91 candidati con recupero tipizzato condizionato e 21 componenti non invocabili. Nessuna risposta autenticata osservata. [Fonti](UPSTREAM_RESPONSE_REVIEW.md).

Il [contratto proposto sm_result_read](result-reader.proposal.json) restituisce valori tipizzati e paginati, non un ulteriore handle senza dati. Il consumer ripresenta schema_id e handle opaco, con nuova autorizzazione, TTL e cursor vincolato. Finché non c'è mapping di campo verificato, nessun accesso e nessun successo provider per quel payload. Distinguere provenienza provider/fixture/derived.

## V3.1: schema MCP e policy di esecuzione

Ogni outputSchema esplicita type object alla radice, con uno schema applicativo dentro structuredContent. Gli esempi includono envelope CallToolResult con content, structuredContent e isError coerenti, oltre alle richieste JSON-RPC. I test negativi esercitano esclusività result/error, ID, tipo, fonte, modalità e semantica dei dati. Vedere [rapporto](../../V31_CORRECTIVE_AUDIT.md) e [policy](EXECUTION_POLICY_V31.json): documento e modello offline, non codice gateway.
