# U21 SX-V3-ORDER — Singole e riconciliazione su fixture

Perimetro: **solo codice locale puro e fixture offline**. Nessun trasporto di rete,
payload firmabile, credenziale, account reale, invio/cancellazione, scommessa (anche
virtuale), fallback, mutazione del ledger o nuova esposizione MCP. `TOR-SINGLES`
autentico resta `NOT_RUN`, nelle unità SX-MCP e SX-TORONTO-CERT secondo il DAG.

| Contratto e fonte primaria | Verifica U21 offline |
|---|---|
| [Posting orders](https://docs.sx.bet/developers/posting-orders), [client order ID](https://docs.sx.bet/developers/client-order-id), [pin API ordini](SX_BET_OPENAPI_FIELDS_ORDERS.md) | ACK sintetici distinti per ID locale e ID provider; batch con esiti misti per riga. SUBMITTED, FAILED, TIMEOUT e outcome non autorizzano reinvii, non provano fondi bloccati, e non sono una chiave d'idempotenza provider. |
| [Time in force](https://docs.sx.bet/developers/time-in-force) e [lifecycle ordini](https://docs.sx.bet/developers/order-lifecycle) | GTC può riposare, IOC/FOK no; FOK parziale è un conflitto. IOC con NO_LIQUIDITY può avere un fill parziale. FILLED è un motivo di INACTIVE; solo gli importi dei fill spiegano le quantità eseguite, e il dust documentato non è contabilizzato come fill. IOC/FOK accettano solo fill taker; GTC ammette maker e taker, salvo post-only. Le commissioni non sono inferite dal TIF. |
| [Cancel](https://docs.sx.bet/developers/cancelling-orders) | ACK per ID separato da terminalità. “unconfirmed”, CANCEL_PENDING e CANCEL_AFTER_MATCH restano in attesa; anche un annullo confermato non sostituisce le evidenze di fill. Nessuna cancellazione eseguita; i tre endpoint di annullo asincrono bulk non fanno parte del riduttore per singola. |
| [Lifecycle bet](https://docs.sx.bet/developers/bet-lifecycle), [schemi API](SX_BET_OPENAPI_FIELDS_SCHEMAS.md) | MATCHED non prova lock. LOCKED e SETTLED sono distinti; FAILED non movimenta denaro. Le fixture escludono parlay, quarter-line, bet credit e grani incompleti: non sono prove per queste superfici. |
| [Capital efficiency](https://docs.sx.bet/developers/capital-efficiency) | Proiezioni intere dei fill: ricavo di settlement più refund già netto meno stake, senza sottrarre di nuovo fee o reclaim. Refund fee e reclaim conservati separatamente. Dati mancanti non dichiarati come P&L completo; quando una riga cambia, la differenza sostituisce, non somma, la vecchia proiezione. |

`SingleBinding` contiene solo metadati fidati dell'harness: profilo/account/
portafoglio/valuta e chain Toronto, intent, order e client-order ID, wallet,
mercato, esito e stake. La completezza e il tempo della lettura sono input
espliciti dell'harness, non dedotti da un HTTP 200, da un ACK, o dall'assenza
dell'ordine in una lista. Un caller operativo futuro dovrà dimostrare integrità
del binding, paginazione coerente, freschezza e provenienza per entrambe le
viste sul provider; qui non si dichiara che il server fornisca tale snapshot
atomico. La fixture di order e fill corrisponde al grano V3 ma include campi
identitari necessari alla riconciliazione; non è lo schema esaustivo di scrittura.

La data di arrivo della fotografia non è la revisione del dato. Per ogni
OrderV3 e FillV3 si richiede `updatedAt` con fuso esplicito, normalizzato in
UTC, con precisione esatta fino a sei decimali; altre precisioni non vengono
troncate né accettate. Se una revisione manca, è invalida o precede l'ultima
accettata, la fotografia non avanza e non produce differenze. La stessa revisione
con campi normalizzati discordanti è un conflitto. L'uguaglianza è riferita
alla proiezione tipizzata del riduttore, non ai campi del server che non usa.
Le revisioni ordine e fill sono confrontate separatamente e non garantiscono
una sequenza condivisa o atomicità tra endpoint.

Il riduttore confronta snapshot cumulativi, non ha I/O e non applica effetti.
Le differenze locali non sono istruzioni contabili dispatchabili; lo stake in
base unit non viene trasformato in quote/posizioni di AttributionLedger. Un
futuro consumo con persistenza deve mettere checkpoint ed effetto autorizzato
nella stessa transazione e dimostrare esclusione concorrente e recovery; il
replay con lo stesso checkpoint accettato è nullo, ma due caller con checkpoint
vecchi non hanno una garanzia exactly-once. Nessun reinvio possibile attraverso
queste API. Un conflitto mantiene l'ultimo checkpoint e non emette differenze.

| Residuo | Stato |
|---|---|
| Chiamate create/cancel e fill autentici, verifica credenziali/ambiente e ledger del provider | NOT_RUN; SX-MCP e SX-TORONTO-CERT per i rispettivi sottogate, LIVE OFF |
| RFQ e multiple | SX-RFQ; non testati né esposti qui |
| P&L posizioni aggregate, riconciliazione economica completa, persistenza atomica e H24 | Prove dedicate della roadmap; le differenze fixture non le certificano |
