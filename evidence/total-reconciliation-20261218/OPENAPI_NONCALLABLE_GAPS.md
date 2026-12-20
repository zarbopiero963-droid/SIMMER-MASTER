# OA-4 — operazioni OpenAPI senza classificazione CALLABLE

Base codice `8e0814ad2b0eba6c7163de25e9c28dea3fe97648`. [Matrice operazione → evidenza → candidato E](OPENAPI_NONCALLABLE_GAPS.csv). Recuperate **64/64** righe B non CALLABLE; 64 ID univoci, nessun riferimento C o E indicato rimasto irrisolto. Motivazioni tratte dal registro B e dalle note campo per campo; verificate a campione sul codice le differenze di policy, handler, binding e fixture. Nessun test runtime o autorizzazione. Le 24 CALLABLE sono fuori da questo sottoinsieme e non sono sinonimo di parità o certificazione.

| Famiglia primaria (una per operazione) | Righe |
|---|---:|
| FINANCIAL_BOUNDARY | 14 |
| OWNER_JWT_UNQUALIFIED | 8 |
| LIFECYCLE_REVIEW_OR_FINANCIAL_DENY | 6 |
| NOTIFICATION_MUTATION_DENY | 5 |
| PROVIDER_EFFECT_NOT_RULED_OUT | 2 |
| FLEET_ENTITLEMENT_UNVERIFIED | 1 |
| IMPORT_REVIEW_ONLY | 2 |
| ORDERS_LOCAL_OR_REVIEW | 4 |
| MIXED_VENUE_UNQUALIFIED | 1 |
| DERIVED_DIFFERENT_ROUTE | 1 |
| RISK_POLICY_OR_UNQUALIFIED_SCOPE | 5 |
| SETTINGS_PREFLIGHT_OR_REVIEW | 3 |
| SKILL_SCOPE_OR_CONTRACT | 8 |
| KALSHI_INTERMEDIATED_CONTRACT | 2 |
| BATCH_PREVIEW_ONLY | 1 |
| DIAGNOSTIC_OFFLINE_ONLY | 1 |

### Verifiche dirette e confini

- [Lifecycle e fleet](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/agents.py#L26-L45): il review nega mutazioni; roster e cooldown si fermano per scope owner; fleet inizia validando il periodo, poi restituisce BLOCKED_AUTHORIZATION, **non** una risposta che prova un diniego del piano da Simmer. Tenere distinto requisito Elite documentato da entitlement verificato.
- [Confine finanziario](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/financial_policy.py#L20-L28): le SIM locali o le fixture quote non dimostrano accesso wallet, redemption o esecuzione. R104-TOKEN-LEGACY è solo candidato di continuità per le dipendenze condivise, non un'autorizzazione né dipendenza di Kalshi diretto. Tutte le 14 voci della famiglia finanziaria richiedono distinta decisione del proprietario, non confluiscono automaticamente in sviluppo finanziario.
- [Briefing/context](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/policy.py#L123-L129): la negazione è preventiva per effetti non esclusi, metodo GET non dimostra innocuità. Non attribuirla a provider o guasto.
- [Ordini locali](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/execution/orders.py#L196-L229) e [dispatch MCP](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/mcp_stdio.py#L739-L753): orders/open fixture richiama expire e può mutare il journal locale; cancel preview e batch non inviano mutazioni al provider. La [nota del supporto](SIMMER_SUPPORT_20261219_DELTA.md) non attesta cancellazione per il SIM immediato. Non usare fixture/preview come prova di autorizzazione o necessità di un servizio provider.
- [Skill e troubleshoot](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/replay/tools.py#L103-L126): private/payout bloccati, contratto senza proiezione e diagnostica offline sono motivi distinti. COMM-89 rimane separata e condizionata; nessun costo o invio di dati di conversazione.
- [Notifiche](https://github.com/zarbopiero963-droid/SIMMER-MASTER/blob/8e0814ad2b0eba6c7163de25e9c28dea3fe97648/src/simmer_master/events/alerts.py#L130-L136): la negazione dei POST/DELETE documentati non equivale al mancato funzionamento della fixture di ingest; la route test può causare consegna esterna e non deve diventare sonda.

### Criterio di completamento

I riferimenti E sono **assegnazioni candidate**, non un aumento di 64 PR e non una certificazione che l'entitlement esista. Ogni riga distingue ostacolo statico, perimetro da deliberare e futuro gate; dove si citano più aree, una sola avrà responsabilità primaria nel conteggio finale. Tenere distinto un vincolo implementato intenzionalmente da una feature mancante. Prossimo: verificare copertura delle lacune delle 24 CALLABLE (parametri, output e policy), completare tracciabilità bidirezionale e conto E. Nessuna mutazione.
