# SX Bet V3 — baseline campo per campo (SX7)

Pin ufficiale riacquisito e identico a SX2. Il confronto strutturale produce **60/60 sezioni operazione**, 716 nodi diretti di schema e 34 componenti referenziati tracciati separatamente. I nodi includono rami, oggetti e puntatori e non vanno contati come funzionalità uniche.

| Area | Operazioni | Nodi diretti | Documento |
|---|---:|---:|---|
| Catalogo, discovery e metadati | 11 | 95 | [Discovery](SX_BET_OPENAPI_FIELDS_DISCOVERY.md) |
| Ordini, book e heartbeat | 16 | 204 | [Ordini](SX_BET_OPENAPI_FIELDS_ORDERS.md) |
| Trade, fill e posizioni | 6 | 91 | [Trade](SX_BET_OPENAPI_FIELDS_TRADES.md) |
| Account, wallet, ledger, partner | 27 | 326 | [Account](SX_BET_OPENAPI_FIELDS_ACCOUNT.md) |

Il [dizionario schemi](SX_BET_OPENAPI_FIELDS_SCHEMAS.md) evita conteggi duplicati. Sono conservati posizione, obbligatorietà, tipi, default, nullability e altri vincoli dichiarati, media type, stati e sicurezza effettivamente dichiarata; sono solo segnalate le occorrenze degli esempi, non trascritti gli esempi. Lo snapshot non basta per dedurre vincoli in prosa o runtime.

## Riscontri semantici mirati nel pin

- **Stato ordini:** `GET /orders-v3` espone gli ACTIVE, senza parametro `status`, non è uno storico. Look-up per ID e client ID può esporre inattivi soltanto nella finestra approssimativa documentata di 10–20 minuti; il 404 non dimostra che un ordine non sia mai esistito. Batch di lettura fino a 100 ID, gli assenti vengono omessi. Non certificare recovery con la sola lista degli ACTIVE.
- **Annullamenti:** `DELETE /orders-v3` per ID distingue tre esiti del lotto; market/event/all risultano asincroni anche con HTTP 200. Un esito HTTP non conferma rimozione dal book. Nessuna cancellazione eseguita.
- **Heartbeat:** V3 consente zero per disarmare un timer e calcola `expiresAt`; mutazione obbligatoriamente fuori da questo audit. La rotta legacy `POST /heartbeat` dichiara vincolo e codice differenti: non assimilare i due contratti.
- **Consuntivo:** BET in `/trades-v3`, LEG in `/fills-v3`, MARKET in `/positions-v3`; `status` richiesto per posizioni private. Usare le granularità per scopi distinti; sommarle duplica importi. Tape pubblico limitato a LOCKED lato taker secondo pin, non sostituisce ledger/fill privati. Public orders/positions mostrano solo righe deanonimizzate al momento della creazione, non tutto il book; funding address e profitto realizzato non sono deducibili da tali viste.
- **Limite della baseline:** restano il confronto semantico guida per guida, `main`/MCP per capacità, parametri scartati al trasporto se applicabile e contratti fuori OpenAPI (token/realtime, RFQ e altri). Il registro non promuove nessuna verifica a PASS operativo. Le 154 fonti raccolte non sono ancora integralmente riconciliate.
