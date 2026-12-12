# R02 · Parità SDK 0.27.3 per le letture

Base `aeaa349273a1a98fdc935570b3cdecb1a7eebd77`; prerequisiti R01 e PR03. Nessun aggiornamento catalogo MCP, schema o autorizzazione. L'opzione locale esplicita `--pinned-sdk-sdist` instrada le forme esatte qui sotto attraverso il metodo SDK fissato, dopo i controlli esistenti di alias, identità, rotta e quote. Senza l'opzione il profilo STDIO conserva il percorso REST. Non avviare un profilo remoto o con credenziali usando questo collaudo.

| SDK | GET | Contratto documentale archiviato |
|---|---|---|
| get_market_by_id | /api/sdk/markets/{market_id} | Get_Market.md |
| check_market_exists | /api/sdk/markets/check | Check_Market_Exists.md |
| get_fast_markets | /api/sdk/fast-markets | Fast_Markets.md |
| list_importable_markets | /api/sdk/markets/importable | List_Importable_Markets.md |
| get_portfolio | /api/sdk/portfolio?venue=sim | Portfolio.md |
| get_settings | /api/sdk/user/settings | Risk_Settings_List.md |
| get_alerts | /api/sdk/alerts | List_Alerts.md |
| get_triggered_alerts | /api/sdk/alerts/triggered | Triggered_Alerts.md |
| list_webhooks | /api/sdk/webhooks | List_Webhooks.md |

Sorgenti secondarie: `docs_acquired/Python_SDK.md`, matrice #54 e sorgente di `simmer_sdk/client.py` nell'archivio di release verificato. Il ricevitore non costruisce un client SDK, non possiede sessione, portafoglio o chiave e non determina l'URL. Il suo unico GET autorizzato deve coincidere interamente con il piano di richiesta REST; la proiezione esistente valida i byte originali e non presenta i default SDK come campi del provider. Gli errori e i rate limit non attivano retry, fallback o cambi di identità.

**Non equivalenti:** `get_price_history` non accetta ore/intervallo, `get_markets` non conserva offset/default e filtri REST, `get_positions`/helper non conservano status, `get_trades` non conserva il pin `agent_id`, `get_fast_markets` non accetta il filtro venue. Queste forme restano REST-only per scelta esplicita, non sono percorsi di fallback dopo un errore. Health, versione, identità ridotta e le altre letture senza corrispondenza esatta restano invariati. Briefing autentico e context restano bloccati come R01; il vecchio briefing SDK fixture non costituisce accesso genuino. Helper, modelli e SDK scriventi non diventano tool MCP.

Le prove della PR verificano metodo, query, output normalizzato, dinieghi, ambito SIM, assenza di sessione e comportamento 401/402/429/503. PROVIDER / PRO / HARD_REAL_MCP: NOT_RUN o bloccato; zero prove autentiche. Rollback: togliere il flag SDK, mantenendo R01 e i controlli REST; non distribuire un candidato con un gate fallito.
