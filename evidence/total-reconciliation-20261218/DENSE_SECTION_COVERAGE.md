# Seconda verifica: sottosezioni delle guide dense Simmer

I 92 record in SIMMER_SOURCE_FUNCTIONAL_REVIEW.csv attestano lettura e nota per fonte. Questa seconda verifica, più granulare, per ora copre **solo gli intervalli indicati** e non certifica ogni sottosezione, capacità o eccezione delle 92 fonti. Righe del bundle `docs/llms-full.txt` sul main di riferimento. Prove provider NOT_RUN. Le istruzioni d'installazione e gli esempi non sono stati eseguiti.

| Fonte e righe | Dettaglio funzionale / eccezione | Conseguenza per il progetto |
|---|---|---|
| 84 · 5164–5250 | AgentSkills metadata piatti; ClawHub requires.env, primaryEnv, envVars distinti | Presenza skill non prova entitlement o invocabilità; governance esterna. |
| 84 · 5341–5396 | Cap 1000 prima dell'offset, total limite di finestra, truncated e capped_at_limit | Restringere la ricerca prima di paginare; non equiparare browse pubblico e query autenticata. |
| 84 · 5397–5468, 5511–5530 | Viste portfolio/context per venue; il flat legacy può perdere origine; condition_id nullable nei mercati associati; CLOB YES/NO token non è l'argomento holders | `sm_market_holders` CONTRACT_ONLY in C e nessuna operazione holders nell'OpenAPI 88; `sm_get_context_market_id` bloccata. |
| 84 · 5563–5818 | Pubblicazione/distribuzione, scanner e metadata pubblico | Stato di pubblicazione non misura parità provider o diritti. |
| 89 · 6273–6358 | Context con più viste, possibili effetti; Kalshi non supporta la stessa preview REST, SDK >=0.25.2 nega, POST quote genera transazione non firmata | Non usare context o quote come probe puro; quote Polymarket senza book non implicano dato fresco. |
| 89 · 6406–6535,6572–6646 | BUY amount / SELL shares, step/precisione, FAK/GTC/FOK/GTD, submitted non implica fill; la nota confirmed diverge da filled nell'enum; sell/redeem/exit distinti | Postazione e receipt in 102-C; nessuna prova di un eseguito da success o costo pending zero. |
| 90 · 6690–6800,6904–7000 | Collaterale e account V1/V2, cutover vs wrap; EOA e deposit wallet con gas/relay diversi. Struct/exchange/domain EIP712 cambiati | Confini M01/M02: specifiche di firma e custody non sono primitive universali o prove MCP. |
| 91 · 7016–7027,7070–7178,7234–7339 | HIP-4 read-only; Gamma ID, condition ID, token CLOB, Simmer UUID e Kalshi ticker distinti; SIM server LMSR persiste, dry-run no, SDK PAPER locale | Canonicalizzare per tipo e provenienza senza tradurre per somiglianza; PAPER non prova SIM. |
| 92 · 7373–7458,7459–7530,7530–7579 | External vs legacy/managed e auto-exit; UUPS storico vs BeaconProxy più recente; dedicated wallet Elite e regole OWS storiche; switch/KYC toccano account | #113 M01/M02: confinare custodia/credenziali; nessun tentativo operativo utile per l'audit read-only. |
