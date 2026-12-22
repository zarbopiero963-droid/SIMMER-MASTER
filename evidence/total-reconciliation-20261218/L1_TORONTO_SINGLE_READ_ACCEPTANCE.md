# L1 — tranche privata di osservazione ordini Toronto (sola lettura)

Base main: `8106f2e46e6a8f9de9c1f96a518b3c95d6cb6efe`.
Unità DAG 60 / L1, stato globale **PARZIALE**, non conteggiata
come completata. Tranche indipendente di lettura per A1 (#145), che non
presuppone l'esecuzione di ordini. La PR non costituisce mandato operativo.

## Contratti ufficiali

| GET Toronto | MCP locale | Semantica |
|---|---|---|
| /orders-v3 | sm_sx_toronto_owner_orders_active | soli ordini attivi del titolare, paginazione non atomica |
| /orders-v3/{orderId} | sm_sx_toronto_owner_order_by_id | osservazione puntuale, 404 non determina lo stato |
| /orders-v3/batch | sm_sx_toronto_owner_orders_by_ids | 1–100 ID distinti, omissioni esplicite e sconosciute |
| /orders-v3/client/{clientOrderId} | sm_sx_toronto_owner_order_by_client_id | corrispondenza esatta dell'identificativo, nessuna deduzione di fill |

Fonti:
- https://docs.sx.bet/api-reference/get-orders-v3
- https://docs.sx.bet/api-reference/get-order-v3
- https://docs.sx.bet/api-reference/get-orders-v3-batch
- https://docs.sx.bet/api-reference/get-order-v3-by-client-id
- https://docs.sx.bet/developers/api-key-permissions

Il permesso provider `Orders:read` è distinto da `Account:read`;
la disponibilità effettiva nella chiave del titolare resta da verificare.
Il processo locale opzionale usa il preflight metadata/proxy Toronto già
integrato, host HTTPS fissato, GET esclusivo, TLS, limiti di richiesta,
nessun redirect/retry automatico; i test usano solo trasporto sintetico.
Non modifica il profilo MCP di default né la risorsa OAuth remota.
Il preflight e le letture condividono il medesimo gate di richieste.
Il dettaglio/batch accetta PENDING; expiry omesso, null e valore
sono distinti. La lista attiva accetta soltanto ACTIVE.

Validazione dell'identità wallet, dei valori numerici in unità originali,
del formato e delle date. Firma, chiave, indirizzi wallet/user e campi
non autorizzati non vengono restituiti. Nessun saldo o ledger implicito,
nessuna inferenza di settlement, cancellazione o esecuzione da valori
mancanti. Su 404 o omissione non dedurre l'esito di un ordine preesistente.
La pagina degli ordini attivi non è lo storico completo: il filtro
marketHash può riferirsi anche al gruppo outright. I cursor opachi sono
locali alla sessione e scadono dopo 120 secondi; una nuova richiesta
dopo scadenza deve ricominciare, non proseguire tacitamente. Un replay
della pagina già osservata è dichiarato storico. Drift rilevato comporta
arresto esplicito, non un falso completamento della traversata.
Non costituisce snapshot atomico nè conferma di assenza di ordini ulteriori.

## Criteri e risultati

- 4 route GET con validazione, proiezione minima e scope distinto
  (analisi statica + fixture).
- MCP STDIO nativo: tools/list, tools/call, schema, negazione tool non
  registrato, parametri sconosciuti rifiutati.
- Preflight chain/proxy e separazione dalla mainnet: test offline.
- Nessun dato del conto reale nell'evidenza, nessun invio, firma,
  cancellazione, modifica ordini o movimentazione fondi.
- Test mirati 14/14 (6 L1 read + 8 regressioni TOR-READ-RUNTIME).
  R2: correzioni B1, M1, M2 rilevate nella review indipendente di
  61a6ff9; prova MCP nativa sul builder, quattro letture, PENDING,
  expiry nullable/omessa, configurazione invalida, gate condiviso.
- CI e revisione indipendente sullo SHA del candidato: da eseguire.
- Prove autentiche GET: NOT_RUN su questo candidato.
- A1, HRM-05, Q1 e Q5: residui, non automaticamente completati.
- Per L1, restano non soddisfatti i requisiti del ciclo ordini mutativo
  e del collaudo operativo autentico; osservazione non equivale a
  esecuzione o certificazione. Le operazioni di scommessa rimangono
  azioni personali del titolare fuori da questa tranche. Non viene
  introdotto alcun nuovo collegamento di invio, né automatizzato
  l'inoltro di scommesse. Riconciliazione contabile autentica su
  ricevute preesistenti e prova dei client: da verificare separatamente.

LIVE OFF; MAINNET TRADING OFF; budget reale 0 EUR; nessuna esposizione
pubblica; nessuna credenziale acquisita, nessuna operazione di scommessa.
