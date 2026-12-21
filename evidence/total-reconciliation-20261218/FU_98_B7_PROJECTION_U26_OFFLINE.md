# U26 FU-98-B7-PROJECTION — Proiezioni di lettura già autorizzate

Perimetro: [DAG U26](E_EXECUTION_DAG_CANDIDATE.csv), [piano E](E_MASTER_PR_EXECUTION_PLAN.csv),
[confini](E_GUIDE_CAPABILITY_BOUNDARIES.md), [pin SDK](E_PINNED_SDK_ASSIGNMENT.csv),
[registro B](B_PROVIDER_OPERATIONS.csv), [registro C](C_MCP_UNIVERSAL_TOOLS.csv),
[gap OpenAPI](OPENAPI_FIELD_GAPS.md). Solo fixture; credenziali reali, rete provider,
MCP nativo, accesso ChatGPT/Claude, disponibilità e certificazione autentica: **NOT_RUN**.
Il pin Python 0.27.3 viene usato nel receiver vincolato, non come prova di parità
nativa. Gli schemi pubblici MCP e le allowlist di target/scopi non cambiano.

| GET e tool | Wire e proiezione offline | Limite mantenuto |
|---|---|---|
| `/api/sdk/fast-markets` · `sm_get_fast_markets` | `asset,window,venue,limit,sort,market_status`; il receiver SDK non accetta `venue`, che rimane nel singolo GET REST esatto già autorizzato; nessun fallback. `has_fresh_venue_price` / `sim_tradeable` documentati si mantengono nei campi già tipizzati: assente omesso, null esplicito, false/true booleani. Nessun default dalla classe SDK. | L'apertura del book esterno, la finestra live, la freschezza e il flag SIM non sono equivalenti. Output OpenAPI 200 non tipizzato; osservazioni, non autorizzazione di ordini. |
| `/api/sdk/markets` · `sm_market_catalog` | Filtri ammessi e offset preservati; verifica della coerenza di una pagina non vuota con il `total` della finestra, non con un totale globale. | Paginazione/cap preesistenti; schema chiuso non include flags di discovery, venue metadata o `seconds_to_resolution`. Nessun allargamento di include o di venue. |
| `/api/sdk/markets/{market_id}`, `/history`, `/executable-price` · tool catalogo omonimi | Regressioni su proiezioni esistenti, con source/scope invariati. | Storia `hours/interval` resta sul wire REST; nessuna reinterpretazione della quotazione Polymarket come capacità SIM. Campi non espressi non promossi. |
| `/api/sdk/markets/opportunities` · `sm_get_markets_opportunities` | Flags nullable con tipo esatto; dato malformato non viene reinterpretato. | Nessun segnale, raccomandazione o azione. |
| `/api/sdk/markets/check`, `/api/sdk/markets/importable` · tool omonimi | Regressioni di selettore unico, parametri proiettati e separazione della lettura. | Non attestano quota/entitlement né operazione di import. Nessun endpoint di preview import pubblicamente invocabile qualificato in questo perimetro; POST di import escluso. |
| `/api/sdk/portfolio` · `sm_portfolio` | GET letterale SIM e agent pin invariati; eventuale echo agent_id deve coincidere. Timestamp as-of validato e trasmesso come dato, non prova di freschezza. | Lo schema preesistente del portafoglio richiede campi monetari/count: assente e null restano la stessa rappresentazione sconosciuta in questi campi, mai zero. Misti, legacy e altro venue non sono sostituti. |
| `/api/sdk/positions` · `sm_positions`, `sm_positions_expiring` | Wire SIM active documentato, echo di identità opzionale verificato; envelope di scope e bucket estranei rivalidati anche per derivazione. Comparazione UTC esatta alla finestra di scadenza, incluso nanosecondo senza round-trip float. | `source`, stato e venue ulteriori non autorizzati; finestra e pagina sono locali, non cursore provider. Scadenza ignota non equivale ad assenza delle posizioni. |
| `/api/sdk/trades` · `sm_get_trades` | Wire vincolato ad agente, SIM, filtri validati, offset/cursore locale. Per shares/cost/created_at: assente omesso, null esplicito, zero monetario esatto. Timestamp malformato non si converte in ignoto; nella finestra il timestamp è obbligatorio. | `include_failed` e scope extra non autorizzati; 200 non tipizzato nel pin. La proiezione non deduce fill, saldo o stato confermato da valori ignoti. |

Non si alterano esposizione o politica di briefing, contesto, heartbeat, wallet,
impostazioni o scritture. I test MCP usano un processo STDIO con fixture; la
prova SDK fa eseguire il metodo del sorgente hash-verificato con socket negato
e controlla il solo invio al trasporto di fixture. Confronti originari:
[guida discovery](https://docs.simmer.markets/api-reference/list-markets),
[fast markets](https://docs.simmer.markets/api-reference/get-fast-markets),
[OpenAPI](https://docs.simmer.markets/openapi.json),
[SDK 0.27.3](https://pypi.org/project/simmer-sdk/0.27.3/).
