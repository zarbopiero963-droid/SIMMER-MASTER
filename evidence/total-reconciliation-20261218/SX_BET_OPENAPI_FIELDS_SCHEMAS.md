# SX Bet — componenti OpenAPI referenziati

Pin: [OpenAPI SX Bet](https://docs.sx.bet/openapi.json), SHA-256 `35528932da1211442c9d9af60fffd39c1d337a4fe3cf282d297ef67451b3be1a`.

Estrazione strutturale ripetibile, non lettura semantica completa e non certificazione. Nome, obbligatorietà, tipi, default, vincoli e codici dichiarati; gli esempi sono indicati senza riportarne i valori. Per i modelli richiamati, seguire il puntatore in [schemi comuni](SX_BET_OPENAPI_FIELDS_SCHEMAS.md). `—` = non pertinente come indicatore di obbligatorietà. Una risposta tipizzata o una chiave dichiarata non prova il comportamento reale. Tutte le operazioni: runtime NOT_RUN.

## BalanceV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.userAddress` | no | `type="string"` |
| `root.wallet` | no | `type="string"` |
| `root.tokenAddress` | no | `type="string"` |
| `root.escrowAddress` | no | `type="string"` |
| `root.availableAmount` | no | `type="string"` |
| `root.pendingAvailableAmount` | no | `type="string"` |
| `root.escrowedAmount` | no | `type="string"` |
| `root.pendingEscrowAmount` | no | `type="string"` |

## BestOddsV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.marketHash` | no | `type="string"` |
| `root.outcomeOne` | no | `nullable=true` |
| `root.outcomeOne.allOf[0]` | — | `#/components/schemas/BestOddsLevel` |
| `root.outcomeTwo` | no | `nullable=true` |
| `root.outcomeTwo.allOf[0]` | — | `#/components/schemas/BestOddsLevel` |

## BestOddsLevel

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.percentageOdds` | no | `type="string"` |
| `root.size` | no | `type="string"` |

## CancelByIdItem

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.orderId` | no | `type="string"` |
| `root.commandId` | no | `type="string"` |
| `root.reason` | no | `type="string"` |

## CreateOrderItem

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"; required=["marketHash","maker","totalBetSize","percentageOdds","salt","expiry","baseToken","isMakerBettingOutcomeOne","timeInForce","orderSignature"]` |
| `root.marketHash` | yes | `type="string"` |
| `root.maker` | yes | `type="string"` |
| `root.totalBetSize` | yes | `type="string"` |
| `root.percentageOdds` | yes | `type="string"` |
| `root.salt` | yes | `type="string"` |
| `root.expiry` | yes | `type="integer"; example declared` |
| `root.baseToken` | yes | `type="string"` |
| `root.isMakerBettingOutcomeOne` | yes | `type="boolean"` |
| `root.timeInForce` | yes | `type="string"; enum=["GTC","IOC","FOK"]` |
| `root.orderSignature` | yes | `type="string"` |
| `root.clientOrderId` | no | `type="string"` |
| `root.externalUserId` | no | `type="string"` |
| `root.useBetCredits` | no | `type="boolean"` |
| `root.postOnly` | no | `type="boolean"` |

## CreateOrderResult

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"; required=["orderId","status","commandId"]; example declared` |
| `root.orderId` | yes | `type="string"` |
| `root.status` | yes | `type="string"; enum=["SUBMITTED","FAILED"]` |
| `root.failureReason` | no | `type="string"; enum=["BETTING_PAUSED","TEMPORARILY_UNAVAILABLE","DUPLICATE"]` |
| `root.commandId` | yes | `type="string"` |
| `root.clientOrderId` | no | `type="string"` |
| `root.externalUserId` | no | `type="string"` |
| `root.outcome` | no | `#/components/schemas/CreateOrderOutcome` |

## CreateOrderOutcome

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"; required=["state"]; example declared` |
| `root.state` | yes | `type="string"; enum=["RESTED","FULLY_FILLED","PARTIAL_FILL_DONE","PARTIAL_FILL_RESTED","CANCELLED","TIMEOUT"]` |
| `root.remainingAmount` | no | `type="string"` |
| `root.fillAmount` | no | `type="string"` |
| `root.blendedOdds` | no | `type="string"` |
| `root.matchIds` | no | `type="array"` |
| `root.matchIds[]` | — | `type="string"` |
| `root.tradeId` | no | `type="string"` |
| `root.cancelReason` | no | `type="string"; enum=["NO_LIQUIDITY","INTERNAL_ERROR","ENGINE_SHUTDOWN","EXPIRED","INSUFFICIENT_BALANCE","POST_ONLY_WOULD_CROSS"]` |

## ErrorNest

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.message` | no | `type="string"; example declared` |
| `root.error` | no | `type="string"; example declared` |
| `root.statusCode` | no | `type="integer"; example declared` |

## ErrorNestArray

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.message` | no | `type="array"; example declared` |
| `root.message[]` | — | `type="string"` |
| `root.error` | no | `type="string"; example declared` |
| `root.statusCode` | no | `type="integer"; example declared` |

## ErrorOrderRule

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.message` | no | `type="string"; example declared` |
| `root.marketHash` | no | `type="string"` |
| `root.minimum` | no | `type="string"` |
| `root.maker` | no | `type="string"` |
| `root.parlayExpiry` | no | `type="integer"` |
| `root.parentMarketHash` | no | `type="string"` |
| `root.legMarketHash` | no | `type="string"` |
| `root.legStatus` | no | `type="string"` |

## FillV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.id` | no | `type="string"` |
| `root.matchId` | no | `type="string"` |
| `root.orderId` | no | `type="string"` |
| `root.tradeId` | no | `type="string"` |
| `root.marketHash` | no | `type="string"` |
| `root.quarterlineMarketHash` | no | `type="string"; nullable=true` |
| `root.isParlay` | no | `type="boolean"` |
| `root.userAddress` | no | `type="string"` |
| `root.wallet` | no | `type="string"` |
| `root.fillAmount` | no | `type="string"` |
| `root.fillOdds` | no | `type="string"` |
| `root.returnAmount` | no | `type="string"` |
| `root.netReturnAmount` | no | `type="string"` |
| `root.isBettingOutcomeOne` | no | `type="boolean"` |
| `root.isMaker` | no | `type="boolean"` |
| `root.status` | no | `type="string"; enum=["MATCHED","LOCKED","SETTLED","FAILED"]` |
| `root.txHash` | no | `type="string"; nullable=true` |
| `root.ceRefundAmount` | no | `type="string"` |
| `root.ceRefundFeeAmount` | no | `type="string"` |
| `root.usedBetCredits` | no | `type="boolean"` |
| `root.clientOrderId` | no | `type="string"` |
| `root.externalUserId` | no | `type="string"` |
| `root.createdAt` | no | `type="string"` |
| `root.updatedAt` | no | `type="string"` |
| `root.settlement` | no | `nullable=true` |
| `root.settlement.allOf[0]` | — | `#/components/schemas/FillV3Settlement` |

## FillV3Settlement

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.outcome` | no | `type="integer"` |
| `root.settleReturnAmount` | no | `type="string"` |
| `root.settleTxHash` | no | `type="string"; nullable=true` |
| `root.settleFeeAmount` | no | `type="string"; nullable=true` |
| `root.settleCeRefundAmount` | no | `type="string"` |

## Fixture

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.participantOneName` | no | `type="string"` |
| `root.participantTwoName` | no | `type="string"` |
| `root.participants` | no | `type="array"` |
| `root.participants[]` | — | `type="string"` |
| `root.externalEventId` | no | `type="string"` |
| `root.startDate` | no | `type="string"` |
| `root.status` | no | `type="number"` |
| `root.leagueId` | no | `type="number"` |
| `root.leagueLabel` | no | `type="string"` |
| `root.sportId` | no | `type="number"` |
| `root.eventId` | no | `type="string"` |

## League

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.leagueId` | no | `type="integer"; example declared` |
| `root.label` | no | `type="string"; example declared` |
| `root.sportId` | no | `type="integer"; example declared` |
| `root.active` | no | `type="boolean"; example declared` |

## LiveScore

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.currentPeriod` | no | `type="string"` |
| `root.extra` | no | `type="string"` |
| `root.leagueId` | no | `type="integer"` |
| `root.periodTime` | no | `type="string"` |
| `root.periods` | no | `type="array"` |
| `root.periods[]` | — | `type="object"` |
| `root.periods[].label` | no | `type="string"` |
| `root.periods[].isFinished` | no | `type="boolean"` |
| `root.periods[].teamOneScore` | no | `type="string"` |
| `root.periods[].teamTwoScore` | no | `type="string"` |
| `root.sportId` | no | `type="integer"` |
| `root.teamOneScore` | no | `type="integer"` |
| `root.teamTwoScore` | no | `type="integer"` |
| `root.sportXeventId` | no | `type="string"` |
| `root.createdAt` | no | `type="string"` |
| `root.updatedAt` | no | `type="string"` |

## Market

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.status` | no | `type="string"` |
| `root.marketHash` | no | `type="string"` |
| `root.outcomeOneName` | no | `type="string"` |
| `root.outcomeTwoName` | no | `type="string"` |
| `root.outcomeVoidName` | no | `type="string"` |
| `root.teamOneName` | no | `type="string"` |
| `root.teamTwoName` | no | `type="string"` |
| `root.type` | no | `type="integer"` |
| `root.gameTime` | no | `type="number"` |
| `root.line` | no | `type="number"; nullable=true` |
| `root.sportXeventId` | no | `type="string"` |
| `root.liveEnabled` | no | `type="boolean"` |
| `root.sportLabel` | no | `type="string"` |
| `root.sportId` | no | `type="number"` |
| `root.leagueId` | no | `type="number"` |
| `root.leagueLabel` | no | `type="string"` |
| `root.mainLine` | no | `type="boolean"` |
| `root.isQuarterLineMarket` | no | `type="boolean"` |
| `root.hasVolume` | no | `type="boolean"` |
| `root.group1` | no | `type="string"` |
| `root.chainVersion` | no | `type="string"; example declared` |
| `root.__type` | no | `type="string"; example declared` |
| `root.legs` | no | `type="array"` |
| `root.legs[]` | — | `#/components/schemas/Market` |
| `root.group2` | no | `type="string"` |
| `root.teamOneMeta` | no | `type="object"` |
| `root.teamTwoMeta` | no | `type="object"` |
| `root.marketMeta` | no | `type="object"` |
| `root.reportedDate` | no | `type="number"` |
| `root.outcome` | no | `type="integer"` |
| `root.teamOneScore` | no | `type="number"` |
| `root.teamTwoScore` | no | `type="number"` |

## MetadataObv3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.chainId` | no | `type="integer"; example declared` |
| `root.domain` | no | `type="object"` |
| `root.domain.name` | no | `type="string"; example declared` |
| `root.domain.version` | no | `type="string"; example declared` |
| `root.domain.chainId` | no | `type="integer"; example declared` |
| `root.domain.verifyingContract` | no | `type="string"; example declared` |
| `root.activeAsset` | no | `type="object"` |
| `root.activeAsset.symbol` | no | `type="string"; example declared` |
| `root.activeAsset.baseToken` | no | `type="string"` |
| `root.activeAsset.escrowAddress` | no | `type="string"` |
| `root.activeAsset.decimals` | no | `type="integer"; example declared` |
| `root.transferToProxyExecutorAddress` | no | `type="string"; example declared` |
| `root.oddsLadderStepSize` | no | `type="integer"; example declared` |
| `root.limits` | no | `type="object"` |
| `root.limits.orderSizeMinimum` | no | `type="string"; example declared` |
| `root.limits.orderSizeMinimumBaseUnits` | no | `type="string"; example declared` |
| `root.limits.minRestingOrderSize` | no | `type="string"; example declared` |
| `root.limits.minRestingOrderSizeBaseUnits` | no | `type="string"; example declared` |
| `root.limits.maxCreateOrders` | no | `type="integer"; example declared` |
| `root.limits.maxCancelOrders` | no | `type="integer"; example declared` |
| `root.bettingDelay` | no | `type="object"` |
| `root.bettingDelay.liveMsDefault` | no | `type="integer"; example declared` |
| `root.bettingDelay.pregameMsDefault` | no | `type="integer"; example declared` |
| `root.bettingDelay.sportIdToMs` | no | `type="object"; additionalProperties=<schema>; example declared` |
| `root.bettingDelay.sportIdToMs.*` | — | `type="number"` |
| `root.bettingDelay.leagueIdToMs` | no | `type="object"; additionalProperties=<schema>; example declared` |
| `root.bettingDelay.leagueIdToMs.*` | — | `type="number"` |

## OrderV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.id` | no | `type="string"` |
| `root.marketHash` | no | `type="string"` |
| `root.userAddress` | no | `type="string"` |
| `root.wallet` | no | `type="string"` |
| `root.isBettingOutcomeOne` | no | `type="boolean"` |
| `root.percentageOdds` | no | `type="string"` |
| `root.totalBetSize` | no | `type="string"` |
| `root.remainingSize` | no | `type="string"` |
| `root.expiry` | no | `type="string"; format="date-time"; nullable=true` |
| `root.status` | no | `type="string"; enum=["PENDING","ACTIVE","INACTIVE"]` |
| `root.inactiveReason` | no | `type="string"; nullable=true` |
| `root.eventId` | no | `type="string"` |
| `root.clientOrderId` | no | `type="string"` |
| `root.externalUserId` | no | `type="string"` |
| `root.createdAt` | no | `type="string"` |
| `root.updatedAt` | no | `type="string"` |

## OrderbookLevel

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.percentageOdds` | no | `type="string"` |
| `root.size` | no | `type="string"` |
| `root.newestOrderCreatedAtMs` | no | `type="integer"; format="int64"` |

## OrderbookVersion

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="string"; example declared` |

## PartnerAttestation

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"; required=["domain","types","primaryType","message"]` |
| `root.domain` | yes | `type="object"; required=["name","version","chainId"]` |
| `root.domain.name` | yes | `type="string"; example declared` |
| `root.domain.version` | yes | `type="string"; example declared` |
| `root.domain.chainId` | yes | `type="integer"; example declared` |
| `root.types` | yes | `type="object"; additionalProperties=<schema>` |
| `root.types.*` | — | `type="array"` |
| `root.types.*[]` | — | `type="object"` |
| `root.types.*[].name` | no | `type="string"` |
| `root.types.*[].type` | no | `type="string"` |
| `root.primaryType` | yes | `type="string"; example declared` |
| `root.message` | yes | `type="object"; required=["partnerId","account"]` |
| `root.message.partnerId` | yes | `type="string"; example declared` |
| `root.message.account` | yes | `type="string"` |

## PartnerUser

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"; required=["address","email","proxyWalletAddress","status","proxyDeployed","createdAt"]` |
| `root.address` | yes | `type="string"` |
| `root.email` | yes | `type="string"; nullable=true` |
| `root.proxyWalletAddress` | yes | `type="string"` |
| `root.status` | yes | `type="string"; enum=["ACTIVE","SUSPENDED"]` |
| `root.proxyDeployed` | yes | `type="boolean"` |
| `root.createdAt` | yes | `type="integer"` |

## PositionV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.marketHash` | no | `type="string"` |
| `root.market` | no | `#/components/schemas/Market` |
| `root.totalStake` | no | `type="string"` |
| `root.maxWin` | no | `type="string"` |
| `root.netMaxWin` | no | `type="string"` |
| `root.maxLoss` | no | `type="string"` |
| `root.isOutcomeOneMaxWin` | no | `type="boolean"` |
| `root.odds` | no | `type="object"` |
| `root.odds.outcomeOne` | no | `type="string"` |
| `root.odds.outcomeTwo` | no | `type="string"` |
| `root.pnl` | no | `type="string"; nullable=true` |
| `root.tradeCount` | no | `type="integer"` |
| `root.betTime` | no | `type="string"` |
| `root.updatedAt` | no | `type="string"` |

## PreparedSafeTx

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.safeAddress` | no | `type="string"` |
| `root.safeTxHash` | no | `type="string"` |
| `root.typedData` | no | `type="object"; additionalProperties=true` |
| `root.safeTransactionData` | no | `#/components/schemas/SafeTransactionData` |

## PublicOrderV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.id` | no | `type="string"` |
| `root.marketHash` | no | `type="string"` |
| `root.userAddress` | no | `type="string"` |
| `root.isBettingOutcomeOne` | no | `type="boolean"` |
| `root.percentageOdds` | no | `type="string"` |
| `root.totalBetSize` | no | `type="string"` |
| `root.remainingSize` | no | `type="string"` |
| `root.expiry` | no | `type="string"; nullable=true` |
| `root.status` | no | `type="string"` |
| `root.eventId` | no | `type="string"` |
| `root.createdAt` | no | `type="string"` |
| `root.updatedAt` | no | `type="string"` |

## PublicPositionV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.marketHash` | no | `type="string"` |
| `root.market` | no | `#/components/schemas/Market` |
| `root.totalStake` | no | `type="string"` |
| `root.maxWin` | no | `type="string"` |
| `root.maxLoss` | no | `type="string"` |
| `root.isOutcomeOneMaxWin` | no | `type="boolean"` |
| `root.odds` | no | `type="object"` |
| `root.odds.outcomeOne` | no | `type="string"` |
| `root.odds.outcomeTwo` | no | `type="string"` |
| `root.tradeCount` | no | `type="integer"` |
| `root.betTime` | no | `type="string"` |
| `root.updatedAt` | no | `type="string"` |

## PublicTradeV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.tradeId` | no | `type="string"` |
| `root.marketHash` | no | `type="string"` |
| `root.userAddress` | no | `type="string"` |
| `root.username` | no | `type="string"` |
| `root.isBettingOutcomeOne` | no | `type="boolean"` |
| `root.isParlay` | no | `type="boolean"` |
| `root.totalStake` | no | `type="string"` |
| `root.totalReturn` | no | `type="string"` |
| `root.weightedAverageOdds` | no | `type="string"` |
| `root.betTime` | no | `type="string"` |
| `root.gameTime` | no | `type="string"` |
| `root.outcomeLabel` | no | `type="string"` |
| `root.teamOneName` | no | `type="string"` |
| `root.teamTwoName` | no | `type="string"` |
| `root.type` | no | `type="integer"` |
| `root.leagueLabel` | no | `type="string"` |
| `root.sportId` | no | `type="integer"` |
| `root.eventId` | no | `type="string"` |

## SafeInfo

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.safeAddress` | no | `type="string"` |
| `root.owners` | no | `type="array"` |
| `root.owners[]` | — | `type="string"` |
| `root.threshold` | no | `type="integer"` |
| `root.nonce` | no | `type="integer"` |
| `root.pendingTransaction` | no | `nullable=true` |
| `root.pendingTransaction.allOf[0]` | — | `#/components/schemas/PendingSafeTx` |

## PendingSafeTx

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.safeTxHash` | no | `type="string"` |
| `root.nonce` | no | `type="integer"` |
| `root.to` | no | `type="string"` |
| `root.value` | no | `type="string"` |
| `root.data` | no | `type="string"` |
| `root.operation` | no | `type="integer"` |
| `root.kind` | no | `type="string"; enum=["withdraw","transfer","approveAsset","add-signer","remove-signer","set-threshold","unknown"]` |
| `root.confirmedBy` | no | `type="array"` |
| `root.confirmedBy[]` | — | `type="string"` |
| `root.confirmationsRequired` | no | `type="integer"` |
| `root.isExecutable` | no | `type="boolean"` |
| `root.typedData` | no | `type="object"; additionalProperties=true` |

## SafeTransactionData

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"; additionalProperties=true` |
| `root.to` | no | `type="string"` |
| `root.value` | no | `type="string"` |
| `root.data` | no | `type="string"` |
| `root.operation` | no | `type="integer"` |
| `root.nonce` | no | `type="integer"` |

## SafeTxProgress

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.safeTxHash` | no | `type="string"` |
| `root.confirmedBy` | no | `type="array"` |
| `root.confirmedBy[]` | — | `type="string"` |
| `root.signedCount` | no | `type="integer"` |
| `root.requiredThreshold` | no | `type="integer"` |
| `root.isReadyToExecute` | no | `type="boolean"` |
| `root.isExecuted` | no | `type="boolean"` |
| `root.executionTxHash` | no | `type="string"; nullable=true` |

## Sport

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.sportId` | no | `type="integer"; example declared` |
| `root.label` | no | `type="string"; example declared` |

## TradeV3

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.tradeId` | no | `type="string"` |
| `root.userAddress` | no | `type="string"` |
| `root.wallet` | no | `type="string"` |
| `root.marketHash` | no | `type="string"` |
| `root.isBettingOutcomeOne` | no | `type="boolean"` |
| `root.isMaker` | no | `type="boolean"` |
| `root.isParlay` | no | `type="boolean"` |
| `root.totalStake` | no | `type="string"` |
| `root.totalReturn` | no | `type="string"` |
| `root.netTotalReturn` | no | `type="string"` |
| `root.weightedAverageOdds` | no | `type="string"` |
| `root.ceRefundAmount` | no | `type="string"` |
| `root.ceRefundFeeAmount` | no | `type="string"` |
| `root.usedBetCredits` | no | `type="boolean"` |
| `root.fillCount` | no | `type="integer"` |
| `root.ownOrderIds` | no | `type="array"` |
| `root.ownOrderIds[]` | — | `type="string"` |
| `root.status` | no | `type="string"; enum=["MATCHED","LOCKED","SETTLED","FAILED"]` |
| `root.externalUserId` | no | `type="string"` |
| `root.betTime` | no | `type="string"` |
| `root.gameTime` | no | `type="string"` |
| `root.createdAt` | no | `type="string"` |
| `root.updatedAt` | no | `type="string"` |
| `root.settlement` | no | `nullable=true` |
| `root.settlement.allOf[0]` | — | `#/components/schemas/TradeV3Settlement` |

## TradeV3Settlement

| Campo / posizione | Obbligatorio | Contratto dichiarato |
|---|---|---|
| `root` | — | `type="object"` |
| `root.outcome` | no | `type="integer"` |
| `root.settleReturnAmount` | no | `type="string"` |
| `root.settleFeeAmount` | no | `type="string"` |
| `root.settleCeRefundAmount` | no | `type="string"` |
| `root.settleDate` | no | `type="string"` |
