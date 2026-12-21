# U20 SX-SAFE — Confine Toronto in sola lettura

**Ambito:** fixture offline e lettura tipizzata con callback iniettato. Nessun trasporto di rete installato, nessun accesso all'account, nessuna abilitazione MCP.

## Contratto e fonti

- [Permessi API key](https://docs.sx.bet/developers/api-key-permissions), sezione Wallet: read, e [Testnet & Mainnet](https://docs.sx.bet/developers/testnet-and-mainnet). Scope separato da account, market data, lettura ordini e mutazioni wallet. Solo origine `https://api.toronto.sx.bet` e chain ID Toronto `79479957`; ambiente LIVE/chain `4162` rifiutati prima del callback.
- Il [pin operazioni](SX_BET_OPENAPI_OPERATION_INDEX.csv), le [forme account](SX_BET_OPENAPI_FIELDS_ACCOUNT.md) e gli [schemi Safe](SX_BET_OPENAPI_FIELDS_SCHEMAS.md) sono la prova documentale della superficie. I test confrontano metodo, percorso e requisito API key delle sei operazioni contro l'indice.
- Il [registro custodia/recupero](SX_BET_SAFE_CUSTODY_RECOVERY.md) e [l'audit Safe](SX_BET_SAFE_REFERENCE_AUDIT.md) rimangono riferimenti: leggere proprietari, soglia o nonce non prova possesso delle chiavi, quorums raggiungibili, firma, finalità, accesso al servizio né recuperabilità.

| GET | Dati osservati | Confine |
|---|---|---|
| `/user/proxy` | Proxy dell'account, deployment e Safe eventualmente noto | Conto/portfolio e rete esatti; identità restituita confrontata con quella configurata quando nota |
| `/user/pending-deploy-proxy` | Flag e ID sessione eventualmente presenti | Nessun polling automatico o deploy |
| `/user/transfer-to-proxy/pending` | Lista osservata, distinta dal campo assente | Nessuna deduzione di completamento quando la lista è vuota |
| `/user/transfer-to-proxy/status` | ID e stato `PENDING`, `SUCCESS` o `FAILED` se presente | Sessione storica fornita dal contesto fidato; echo identico obbligatorio. Un ID non entra nell'allowlist tramite risposta |
| `/user/multisig/proxy/{proxyAddress}` | Indirizzo, `exists` e `deployed` distinti | La [rotta registry](https://docs.sx.bet/api-reference/get-user-multisig-proxy) può verificare un destinatario proposto: indirizzo valido, risposta correlata, nessuna prova di proprietà |
| `/user/multisig/{safeAddress}/info` | Proprietari/soglia/nonce e metadati pending; `UNKNOWN` se assente, `NONE` se null esplicito, `PRESENT` se oggetto | Solo Safe già associato al contesto fidato. Nessuna esposizione di calldata, typedData o firme. `isExecutable` è un'osservazione del provider, non un'autorizzazione |

Un attributo assente o non disponibile non viene sostituito con zero, false o una lista vuota. Identità richiesta senza echo, risposta malformata, HTTP di errore o trasporto indisponibile producono un errore distinto, non «nessun saldo/posizione». Non si tenta fallback o retry. I campi HTTP non previsti dalla proiezione non vengono pubblicati. Il nonce informativo non è riservato o aggiornato localmente.

Il callback è un confine fidato del futuro host: deve appartenere all'account esatto, non seguire redirect e non scegliere credenziali usando parametri di richiesta. Le risposte ufficiali non contengono sempre un'identità di conto, quindi i test non costituiscono attestazione delle credenziali, rete o permessi effettivi. Le fixture validate non promuovono automaticamente account, indirizzi o sessioni osservate.

## Evidenze e limiti

- **Software/offline:** sei GET su fixture separata; rifiuti prima dell'I/O per profilo, account, portfolio, valuta, chain, accesso Safe e sessione errati; controlli dei percorsi, ritorni ufficiali/equivoci, dati pending e non esposti, soli GET e nessun fallback.
- **TOR-SAFE-READ:** evidenza software offline; controllo autentico del provider **NOT_RUN**. Non muta il registro delle certificazioni.
- **TOR-SAFE-PREPARE:** **NOT_RUN**; una preparazione può sostituire stato pending: fuori perimetro e richiede nuova autorizzazione.
- **TOR-SAFE-EXECUTE:** **OWNER_RESERVED / NOT_RUN**; nessuna firma, deposito, prelievo, trasferimento, liquidazione, movimento, uso credenziali o chiamata provider.
- Nessuna dimostrazione di fondi disponibili, custodia, recupero autonomo, capacità di monitoraggio H24 o compatibilità di client esterni.
