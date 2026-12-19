# SX Bet — OpenAPI per campo: ACCOUNT

Pin: [OpenAPI SX Bet](https://docs.sx.bet/openapi.json), SHA-256 `35528932da1211442c9d9af60fffd39c1d337a4fe3cf282d297ef67451b3be1a`.

Estrazione strutturale ripetibile, non lettura semantica completa e non certificazione. Nome, obbligatorietà, tipi, default, vincoli e codici dichiarati; gli esempi sono indicati senza riportarne i valori. Per i modelli richiamati, seguire il puntatore in [schemi comuni](SX_BET_OPENAPI_FIELDS_SCHEMAS.md). `—` = non pertinente come indicatore di obbligatorietà. Una risposta tipizzata o una chiave dichiarata non prova il comportamento reale. Tutte le operazioni: runtime NOT_RUN.

## GET /user/proxy · getUserProxy

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.obv3ProxyWalletAddress` | no | `type="string"` |
| `response.200[application/json].data.deployed` | no | `type="boolean"` |
| `response.200[application/json].data.multisigSafeAddress` | no | `type="string"; nullable=true` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/deploy-proxy · deployUserProxy

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.sessionId` | no | `type="string"; nullable=true` |
| `response.200[application/json].data.status` | no | `type="string"; enum=["PENDING","SUCCESS"]` |
| `response.200[application/json].data.proxyWalletAddress` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.500[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /user/pending-deploy-proxy · getPendingDeployProxy

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.pending` | no | `type="boolean"` |
| `response.200[application/json].data.sessionId` | no | `type="string"; nullable=true` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/transfer-to-proxy · transferToProxy

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["owner","spender","tokenAddress","value","deadline","signature"]` |
| `request[application/json].owner` | yes | `type="string"` |
| `request[application/json].spender` | yes | `type="string"` |
| `request[application/json].tokenAddress` | yes | `type="string"` |
| `request[application/json].value` | yes | `type="string"` |
| `request[application/json].deadline` | yes | `type="string"` |
| `request[application/json].signature` | yes | `type="string"` |
| `request[application/json].proxyAddress` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.sessionId` | no | `type="string"` |
| `response.200[application/json].data.proxyAddress` | no | `type="string"` |
| `response.200[application/json].data.value` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /user/transfer-to-proxy/pending · getPendingTransferToProxy

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.sessionIds` | no | `type="array"` |
| `response.200[application/json].data.sessionIds[]` | — | `type="string"` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /user/transfer-to-proxy/status · getTransferToProxyStatus

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.sessionId` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.sessionId` | no | `type="string"` |
| `response.200[application/json].data.status` | no | `type="string"; enum=["PENDING","SUCCESS","FAILED"]` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /ledger-v3 · getLedgerV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.eventType` | no | `type="string"; enum=["DEPOSIT","WITHDRAWAL","SETTLEMENT","PAYOUT","FEE","REFUND","ADJUSTMENT"]` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.entries` | no | `type="array"` |
| `response.200[application/json].data.entries[]` | — | `type="object"` |
| `response.200[application/json].data.entries[].eventType` | no | `type="string"; enum=["DEPOSIT","WITHDRAWAL","SETTLEMENT","PAYOUT","REFUND","ADJUSTMENT"]` |
| `response.200[application/json].data.entries[].eventStatus` | no | `type="string"; enum=["PENDING","SUCCESS","FAILED"]` |
| `response.200[application/json].data.entries[].tokenAddress` | no | `type="string"` |
| `response.200[application/json].data.entries[].escrowAddress` | no | `type="string"` |
| `response.200[application/json].data.entries[].availableAmount` | no | `type="string"` |
| `response.200[application/json].data.entries[].pendingAvailableAmount` | no | `type="string"` |
| `response.200[application/json].data.entries[].escrowedAmount` | no | `type="string"` |
| `response.200[application/json].data.entries[].pendingEscrowAmount` | no | `type="string"` |
| `response.200[application/json].data.entries[].transactionHash` | no | `type="string"` |
| `response.200[application/json].data.entries[].tradeId` | no | `type="string"` |
| `response.200[application/json].data.entries[].orderId` | no | `type="string"` |
| `response.200[application/json].data.entries[].marketHash` | no | `type="string"` |
| `response.200[application/json].data.entries[].depositType` | no | `type="string"; enum=["BRIDGE","FROM_EOA","PROXY_TO_PROXY"]` |
| `response.200[application/json].data.entries[].withdrawalType` | no | `type="string"; enum=["BRIDGE","PROXY_TO_PROXY"]` |
| `response.200[application/json].data.entries[].createdAt` | no | `type="string"; format="date-time"` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /user/balance-v3 · getUserBalanceV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.balances` | no | `type="array"` |
| `response.200[application/json].data.balances[]` | — | `#/components/schemas/BalanceV3` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /user/fees-v3 · getUserFeesV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.refundFee` | no | `type="string"; nullable=true` |
| `response.200[application/json].data.makerPayoutFee` | no | `type="string"; nullable=true` |
| `response.200[application/json].data.takerPayoutFee` | no | `type="string"; nullable=true` |
| `response.200[application/json].data.makerParlayPayoutFee` | no | `type="string"; nullable=true` |
| `response.200[application/json].data.takerParlayPayoutFee` | no | `type="string"; nullable=true` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.503[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /user/privacy-v3 · getUserPrivacyV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.isPrivate` | no | `type="boolean"` |

## POST /user/privacy-v3 · setUserPrivacyV3

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["isPrivate"]` |
| `request[application/json].isPrivate` | yes | `type="boolean"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.isPrivate` | no | `type="boolean"` |

## GET /user/multisig/{safeAddress}/info · getUserMultisigInfo

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `path.safeAddress` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/SafeInfo` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /user/multisig/proxy/{proxyAddress} · getUserMultisigProxy

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `path.proxyAddress` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.address` | no | `type="string"` |
| `response.200[application/json].data.exists` | no | `type="boolean"` |
| `response.200[application/json].data.deployed` | no | `type="boolean"` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/withdraw/prepare · prepareUserMultisigWithdraw

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","proxyWallet"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].proxyWallet` | yes | `type="string"` |
| `request[application/json].glideSessionId` | no | `type="string"; minLength=2; maxLength=128` |
| `request[application/json].to` | no | `type="string"` |
| `request[application/json].token` | no | `type="string"` |
| `request[application/json].amount` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/PreparedSafeTx` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/withdraw/execute · executeUserMultisigWithdraw

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","safeTxHash","safeTransactionData","signature","signerAddress"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].safeTxHash` | yes | `type="string"` |
| `request[application/json].safeTransactionData` | yes | `#/components/schemas/SafeTransactionData` |
| `request[application/json].signature` | yes | `type="string"` |
| `request[application/json].signerAddress` | yes | `type="string"` |
| `request[application/json].glideSessionId` | no | `type="string"; minLength=2; maxLength=128` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/SafeTxProgress` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/transfer/prepare · prepareUserMultisigTransfer

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","proxyWallet","toProxyWallet","amount"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].proxyWallet` | yes | `type="string"` |
| `request[application/json].toProxyWallet` | yes | `type="string"` |
| `request[application/json].token` | no | `type="string"` |
| `request[application/json].amount` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/PreparedSafeTx` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/transfer/execute · executeUserMultisigTransfer

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","safeTxHash","safeTransactionData","signature","signerAddress"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].safeTxHash` | yes | `type="string"` |
| `request[application/json].safeTransactionData` | yes | `#/components/schemas/SafeTransactionData` |
| `request[application/json].signature` | yes | `type="string"` |
| `request[application/json].signerAddress` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/SafeTxProgress` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/add-signer/prepare · prepareUserMultisigAddSigner

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","newSigner","threshold"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].newSigner` | yes | `type="string"` |
| `request[application/json].threshold` | yes | `type="integer"; minimum=1` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/PreparedSafeTx` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/add-signer/execute · executeUserMultisigAddSigner

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","safeTxHash","safeTransactionData","signature","signerAddress"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].safeTxHash` | yes | `type="string"` |
| `request[application/json].safeTransactionData` | yes | `#/components/schemas/SafeTransactionData` |
| `request[application/json].signature` | yes | `type="string"` |
| `request[application/json].signerAddress` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/SafeTxProgress` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/remove-signer/prepare · prepareUserMultisigRemoveSigner

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","signer","threshold"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].signer` | yes | `type="string"` |
| `request[application/json].threshold` | yes | `type="integer"; minimum=1` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/PreparedSafeTx` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/remove-signer/execute · executeUserMultisigRemoveSigner

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","safeTxHash","safeTransactionData","signature","signerAddress"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].safeTxHash` | yes | `type="string"` |
| `request[application/json].safeTransactionData` | yes | `#/components/schemas/SafeTransactionData` |
| `request[application/json].signature` | yes | `type="string"` |
| `request[application/json].signerAddress` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/SafeTxProgress` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/set-threshold/prepare · prepareUserMultisigSetThreshold

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","threshold"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].threshold` | yes | `type="integer"; minimum=1` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/PreparedSafeTx` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/set-threshold/execute · executeUserMultisigSetThreshold

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","safeTxHash","safeTransactionData","signature","signerAddress"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].safeTxHash` | yes | `type="string"` |
| `request[application/json].safeTransactionData` | yes | `#/components/schemas/SafeTransactionData` |
| `request[application/json].signature` | yes | `type="string"` |
| `request[application/json].signerAddress` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/SafeTxProgress` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /user/multisig/cancel · cancelUserMultisig

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["safeAddress","safeTxHash","signature"]` |
| `request[application/json].safeAddress` | yes | `type="string"` |
| `request[application/json].safeTxHash` | yes | `type="string"` |
| `request[application/json].signature` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"` |
| `response.200[application/json].data.safeTxHash` | no | `type="string"` |
| `response.200[application/json].data.cancelled` | no | `type="boolean"` |
| `response.400[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /partner/attestation · getPartnerAttestation

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.address` | yes | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `#/components/schemas/PartnerAttestation` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.404[application/json]` | — | `#/components/schemas/ErrorNest` |

## GET /partner/users · listPartnerUsers

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `query.address` | no | `type="string"` |
| `query.perPage` | no | `type="integer"; default=50; minimum=1; maximum=100` |
| `query.nextKey` | no | `type="string"` |
| `response.200[application/json]` | — | `type="object"` |
| `response.200[application/json].status` | no | `type="string"` |
| `response.200[application/json].data` | no | `type="object"; required=["users"]` |
| `response.200[application/json].data.users` | yes | `type="array"` |
| `response.200[application/json].data.users[]` | — | `#/components/schemas/PartnerUser` |
| `response.200[application/json].data.nextKey` | no | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.404[application/json]` | — | `#/components/schemas/ErrorNest` |

## POST /partner/users · createPartnerUser

Security operazione: `[{"SxApiKey":[]}]`.

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `request[application/json]` | yes | `type="object"; required=["address","userEmail","apiKeyPermissions","signature"]` |
| `request[application/json].address` | yes | `type="string"` |
| `request[application/json].userEmail` | yes | `type="string"; format="email"` |
| `request[application/json].apiKeyPermissions` | yes | `type="object"; additionalProperties=<schema>` |
| `request[application/json].apiKeyPermissions.*` | — | `type="array"` |
| `request[application/json].apiKeyPermissions.*[]` | — | `type="string"` |
| `request[application/json].signature` | yes | `type="string"` |
| `response.201[application/json]` | — | `type="object"` |
| `response.201[application/json].status` | no | `type="string"` |
| `response.201[application/json].data` | no | `type="object"; required=["sxUserId","address","email","username","status","proxyWalletAddress","proxyDeployment","apiKey"]` |
| `response.201[application/json].data.sxUserId` | yes | `type="string"` |
| `response.201[application/json].data.address` | yes | `type="string"` |
| `response.201[application/json].data.email` | yes | `type="string"` |
| `response.201[application/json].data.username` | yes | `type="string"` |
| `response.201[application/json].data.status` | yes | `type="string"; enum=["ACTIVE","SUSPENDED"]` |
| `response.201[application/json].data.proxyWalletAddress` | yes | `type="string"` |
| `response.201[application/json].data.proxyDeployment` | yes | `type="object"; required=["status"]` |
| `response.201[application/json].data.proxyDeployment.status` | yes | `type="string"; enum=["PENDING","SUCCESS","FAILED","NOT_STARTED"]` |
| `response.201[application/json].data.proxyDeployment.sessionId` | no | `type="string"` |
| `response.201[application/json].data.apiKey` | yes | `type="object"; required=["id","key","permissions"]` |
| `response.201[application/json].data.apiKey.id` | yes | `type="string"` |
| `response.201[application/json].data.apiKey.key` | yes | `type="string"` |
| `response.201[application/json].data.apiKey.permissions` | yes | `type="object"; additionalProperties=<schema>` |
| `response.201[application/json].data.apiKey.permissions.*` | — | `type="array"` |
| `response.201[application/json].data.apiKey.permissions.*[]` | — | `type="string"` |
| `response.400[application/json]` | — | `no explicit schema constraints at this node` |
| `response.400[application/json].oneOf[0]` | — | `#/components/schemas/ErrorNestArray` |
| `response.400[application/json].oneOf[1]` | — | `#/components/schemas/ErrorNest` |
| `response.401[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.403[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.404[application/json]` | — | `#/components/schemas/ErrorNest` |
| `response.409[application/json]` | — | `#/components/schemas/ErrorNest` |
