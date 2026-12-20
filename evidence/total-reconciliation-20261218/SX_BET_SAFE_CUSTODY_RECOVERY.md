# SX Bet V3 — wallet, custodia, Safe e recupero (SX6)

Verifica documentale. [OpenAPI](https://docs.sx.bet/openapi.json) riacquisito con hash SHA-256 identico a SX2: `35528932da1211442c9d9af60fffd39c1d337a4fe3cf282d297ef67451b3be1a`. Nessun dato di conto, credenziale, firma o interazione operativa.

| Aspetto | Stato | Evidenza e implicazione |
|---|---|---|
| Identità e wallet personale | DOCUMENTATO | [Accounts](https://docs.sx.bet/developers/accounts) distingue EOA, proxy che detiene i fondi di trading e Safe associato. Wallet esterno e onboarding non-custodial via Magic sono percorsi distinti. La chiave API non è la chiave EOA; accesso, esportazione e recupero dell'identità vanno verificati separatamente. |
| Safe, firmatari e soglia | DOCUMENTATO, account NOT_RUN | `GET /user/proxy` distingue deployment e `multisigSafeAddress`, nullable. `GET /user/multisig/{safeAddress}/info` espone `owners[]`, `threshold`, `nonce` e `pendingTransaction` nullable. [Safe info](https://docs.sx.bet/api-reference/get-user-multisig-info) documenta al più un pending e distingue proxy non deployato. Nessuna soglia 1/1 presunta o attestata per l'account. |
| Firma e nonce | DOCUMENTATO | Ordine EIP-712, transazione Safe con nonce Safe, autorizzazione di deposito EIP-2612 con nonce token e `DeleteRequest` sono contesti distinti. Non scambiare nonce, ID di transazione e idempotenza delle richieste. Vincolare ambiente/rete/contratto/ruolo nelle future prove. |
| Deposito, trasferimento, uscita | DOCUMENTATO contratto, NOT_RUN | [Funding](https://docs.sx.bet/developers/funding): EOA verso proxy con permit, sessione e controllo successivo del saldo, o modalità bridge/proxy-to-proxy. Bridge di prelievo con `glideSessionId` nel pin: alternativo a destinazione/importo espliciti, non prova del supporto in Toronto. Trasferimento Safe verso un altro proxy registrato, deployato e distinto. Né il 200 di preparazione né la prima firma equivalgono a fondi spostati. |
| Safe Transaction Service / intermediari | PARZIALE | [Safe Transaction Service](https://docs.safe.global/core-api/transaction-service-overview) documenta tracking e raccolta firme off-chain in generale, non prova quale servizio o installazione sia gestita da SX. Le rotte SX dimostrano dipendenza dalla sua API per il flusso documentato di preparazione e coordinamento. Operatore effettivo e alternative ufficiali SX in caso di cessazione: non verificati. |
| Recupero autonomo | NON VERIFICATO | [Safe execTransaction](https://docs.safe.global/reference-smart-account/transactions/execTransaction) è un meccanismo generico, non una via d'uscita validata per questo proxy. Verifiche future: deployment e codice specifici, owners/soglia, moduli e guard, percorso contrattuale dei fondi, RPC e costi, collateral libero vs escrow, disponibilità del settlement e payout. |
| Continuità dei fondi e delle posizioni | PARZIALE | Distinguere EOA, proxy spendibile, pendenti, escrow, ricevute/fill, regolamento e bridge. Un ledger locale preserva la storia locale; non sostituisce liquidità, oracle o settlement on-chain e non crea diritto di prelievo. |

## Riscontro delle 21 rotte wallet/ledger nel pin

«rich.» è il flag di schema, non tutte le condizioni documentate. Gli stati sono dichiarazioni, non risposte osservate. Sottoinsieme delle 60 operazioni.

| Rotta | Input dichiarato | Dati 200 | Stati |
|---|---|---|---|
| `GET /user/proxy` | — | `obv3ProxyWalletAddress`, `deployed`, `multisigSafeAddress` | 200, 401, 503 |
| `POST /user/deploy-proxy` | — | `sessionId`, `status`, `proxyWalletAddress` | 200, 400, 401, 500, 503 |
| `GET /user/pending-deploy-proxy` | — | `pending`, `sessionId` | 200, 401 |
| `POST /user/transfer-to-proxy` | `owner` (rich.), `spender` (rich.), `tokenAddress` (rich.), `value` (rich.), `deadline` (rich.), `signature` (rich.), `proxyAddress` | `sessionId`, `proxyAddress`, `value` | 200, 400, 401 |
| `GET /user/transfer-to-proxy/pending` | — | `sessionIds` | 200, 401, 503 |
| `GET /user/transfer-to-proxy/status` | `query:sessionId` (rich.) | `sessionId`, `status` | 200, 400, 401, 503 |
| `GET /ledger-v3` | `query:eventType`, `query:perPage`, `query:nextKey` | `entries`, `nextKey` | 200, 400, 401, 503 |
| `GET /user/balance-v3` | — | `balances` | 200, 401, 503 |
| `GET /user/multisig/{safeAddress}/info` | `path:safeAddress` (rich.) | `SafeInfo` | 200, 400, 401, 403, 409 |
| `GET /user/multisig/proxy/{proxyAddress}` | `path:proxyAddress` (rich.) | `address`, `exists`, `deployed` | 200, 400, 401 |
| `POST /user/multisig/withdraw/prepare` | `safeAddress` (rich.), `proxyWallet` (rich.), `glideSessionId`, `to`, `token`, `amount` | `PreparedSafeTx` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/withdraw/execute` | `safeAddress` (rich.), `safeTxHash` (rich.), `safeTransactionData` (rich.), `signature` (rich.), `signerAddress` (rich.), `glideSessionId` | `SafeTxProgress` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/transfer/prepare` | `safeAddress` (rich.), `proxyWallet` (rich.), `toProxyWallet` (rich.), `token`, `amount` (rich.) | `PreparedSafeTx` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/transfer/execute` | `safeAddress` (rich.), `safeTxHash` (rich.), `safeTransactionData` (rich.), `signature` (rich.), `signerAddress` (rich.) | `SafeTxProgress` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/add-signer/prepare` | `safeAddress` (rich.), `newSigner` (rich.), `threshold` (rich.) | `PreparedSafeTx` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/add-signer/execute` | `safeAddress` (rich.), `safeTxHash` (rich.), `safeTransactionData` (rich.), `signature` (rich.), `signerAddress` (rich.) | `SafeTxProgress` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/remove-signer/prepare` | `safeAddress` (rich.), `signer` (rich.), `threshold` (rich.) | `PreparedSafeTx` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/remove-signer/execute` | `safeAddress` (rich.), `safeTxHash` (rich.), `safeTransactionData` (rich.), `signature` (rich.), `signerAddress` (rich.) | `SafeTxProgress` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/set-threshold/prepare` | `safeAddress` (rich.), `threshold` (rich.) | `PreparedSafeTx` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/set-threshold/execute` | `safeAddress` (rich.), `safeTxHash` (rich.), `safeTransactionData` (rich.), `signature` (rich.), `signerAddress` (rich.) | `SafeTxProgress` | 200, 400, 401, 403, 409 |
| `POST /user/multisig/cancel` | `safeAddress` (rich.), `safeTxHash` (rich.), `signature` (rich.) | `safeTxHash`, `cancelled` | 200, 400, 401, 403, 409 |

### Strutture e guardie ancora da certificare

- `PendingSafeTx`: hash e nonce, destinazione, valore, dati, operazione, tipo, conferme e dati tipizzati. Un valore `kind=approveAsset` o `unknown` non dimostra l'esistenza di una rotta pubblica corrispondente.
- `PreparedSafeTx`: hash, `typedData` e `safeTransactionData` (`to`, `value`, `data`, `operation`, `nonce`). `typedData` è un oggetto non completamente tipizzato nel pin. La firma e il signer autenticato si associano alla preparazione corrispondente. Non confondere campo non richiesto nello schema con campo che il server accetta mancante: nel ramo prelievo diretto `to` e `amount` sono condizionali alla scelta di non usare il bridge. Token omesso non equivale a USDC.
- `SafeTxProgress`: `confirmedBy`, `signedCount`, `requiredThreshold`, `isReadyToExecute`, `isExecuted`, `executionTxHash` nullable: soglia raggiunta, invio e conferma non sono equivalenti. Cancel riguarda il pending non ancora inviato e la firma del proponente, non un rollback on-chain, un annullamento di scommessa o un'inversione di trasferimento.
- `BalanceV3`: `availableAmount`, `pendingAvailableAmount`, `escrowedAmount`, `pendingEscrowAmount` sono bucket distinti. `LedgerEntryV3` aggiunge tipo/stato, riferimenti transazione/trade/ordine/mercato, tipo di deposito/prelievo e data. Preservare importi stringa, assente/null/zero, paging e separazione per ambiente. Risposta saldo proxy non prova saldo EOA.

Candidati senza autorizzazione: SX-SAFE (custodia/recupero), SX-V3-READ/MP-LEDGER (saldi), SX-TORONTO-CERT (prove future). Nessuna nuova operazione autorizzata.
