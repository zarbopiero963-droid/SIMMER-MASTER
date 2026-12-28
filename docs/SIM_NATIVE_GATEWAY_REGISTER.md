# Registro quantitativo: gateway e controlli locali

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Baseline: [d8bbcdcda733d46bc8fe6d4b00d14d7bcada129a](https://github.com/zarbopiero963-droid/SIMMER-MASTER/commit/d8bbcdcda733d46bc8fe6d4b00d14d7bcada129a), PR #90. Unità contata: una **famiglia di controllo al confine**, non un file, un singolo `if` o una certificazione. Le 24 famiglie censite qui sono un denominatore provvisorio: le sezioni aperte possono produrre sottofamiglie ulteriori. Non equivale ai 24 gate HARD REAL. I path in tabella sono relativi a `src/simmer_master/` salvo quelli esplicitamente esterni.

| Indicatore | Conteggio |
| --- | ---: |
| Famiglie censite | 24 |
| Analizzate e con decisione | 18 |
| Ridondanze dimostrate | 1 |
| Ridondanze già eliminate | 1 |
| Necessarie da mantenere | 17 |
| Ancora da analizzare | 6 |
| Copertura del registro attuale | 18/24 (75%) |
| Parità del percorso di scrittura MCP | Non dimostrata |

Il 75% misura solo la chiusura delle righe di questo inventario; non significa completamento dell’audit integrale, eliminazione del gateway o certificazione del DEMO. Più ruoli nello stesso file sono contati solo quando c’è una diversa decisione/possibilità di sostituzione. Limiti wallet non previsti per SIM e l’obbligo del flag agente false erano già rimossi prima della baseline: non ricontati come nuova eliminazione.

## Confronto riproducibile con MCP 3.5.13

- Versione npm `3.5.13`, upstream [fe049c2a6318bac4bbe36265cf4d05936d0d3c25](https://github.com/SpartanLabsXyz/simmer-sdk/tree/fe049c2a6318bac4bbe36265cf4d05936d0d3c25/mcp), confermata sul pacchetto installato su Agent37. Il test esegue le **funzioni ufficiali** installer-side, senza riscrivere il preflight o il trade. La rete è sostituita da un fetch chiuso su un dominio riservato .invalid e non legge credenziali.
- `node audit/sim_native_mcp_parity.mjs /percorso/node_modules/simmer-mcp`: **6/6 PASS OFFLINE**. Il preflight incorporato nel trade legge identità, briefing, posizioni, non le impostazioni. Con una pausa segnalata nella fixture, restituisce comunque true; true anche quando le tre fixture rispondono 503. Il backend può comunque rifiutare.
- La registrazione di `simmer_trade` espone importi e quote come Number, ma non espone idempotency_key. `executeTrade` non trasferisce la chiave al [Trade REST](https://docs.simmer.markets/api-reference/sdk-trade/trade), che la documenta. BUY/SELL espliciti in SIM condividono endpoint e campi base con SIMMER MASTER; non l’intera semantica. Il nativo trasforma inoltre un input LIVE non abilitato in anteprima SIM, comportamento diverso dal rifiuto esplicito di SIMMER MASTER. Sostituire oggi il trasporto in blocco perderebbe garanzie richieste.
- [Semantica della pausa](https://docs.simmer.markets/api/overview#settings), [venue SIM senza wallet](https://docs.simmer.markets/venues), [SDK 0.27.3 fissato](https://github.com/SpartanLabsXyz/simmer-sdk/blob/f973118b5931bc8f2f38a4972fba5375bb25508b/simmer_sdk/client.py). L’SDK e REST già usati sono implementazioni ufficiali, non un’autorizzazione a dedurre il comportamento reale dal test offline. Nessun ordine, modifica account o nuovo pass HARD REAL.

## Matrice

| ID | Confine | Codice nella baseline | Confronto ufficiale | Decisione | Motivazione | Regressione |
| --- | --- | --- | --- | --- | --- | --- |
| G01 | Pausa, secondo check sintetico | execution/sim_order.py:193–219 | Impostazioni REST account; il preflight nativo non legge settings | ELIMINATO | d8bbcdc elimina solo la ricontrollata sul valore costruito dal lettore; conserva le due risposte distinte | test_provider_sim_transport |
| G02 | Pausa globale e conflitto SDK | execution/sim_order.py (`_read_sim_write_settings`) | Gateway provider /user/settings; nessuna verifica equivalente in preflight-gate.js:79–94 | MODIFICATO (PR-A) | Simmer Support 15/12/2026 (#88): `trading_paused` non blocca BUY/SELL SIM né le uscite automatiche SIM. La pausa non è più un gate SIM; resta il conflitto sul flag LIVE eventualmente esposto da /user/settings. Lo stop locale delle automazioni SIM è `execution/sim_kill_switch.py` | test_provider_sim_transport; test_pr_a_sim_live_matrix |
| G03 | Profilo SDK LIVE OFF | execution/sim_order.py (`_require_live_disabled`) | MCP allowLive delimita il client, non imposta né attesta il flag SDK remoto | MANTENERE (ripristinato in PR-A) | Blocco strutturale LIVE: `GET /api/sdk/settings` `sdk_real_trading_enabled` deve essere esattamente `false`; mancante, null, non booleano, true o illeggibile = rifiuto prima di identità e POST. Era stato rimosso da #93 | test_provider_sim_transport; test_pr_a_sim_live_matrix |
| G04 | Identità agente e credenziale | execution/sim_order.py:211–241,414–442 | agents/me; il preflight nativo non confronta un pin SIM | MANTENERE | L’autenticazione remota non protegge dall’uso della credenziale di un altro agente configurato | test_provider_sim_transport |
| G05 | Selezione modalità e venue | operating_mode.py:6–33; execution/sim_order.py:52–85 | trade-primitives.js:17–55 normalizza alcuni input e converte LIVE non autorizzato in anteprima SIM | MANTENERE | L’utente richiede modo esplicito, senza passaggio automatico in nessun senso | prova nativa 5; test_sim_operator_configuration |
| G06 | Wire, precisione e idempotenza provider | execution/sim_order.py:52–85,262–303 | mcp-server.js:715–732; trade-primitives.js:50–64; api.js:149–160; REST Trade | MANTENERE | Il wrapper nativo non trasferisce idempotency_key, usa Number e risposta JSON formattata; REST è già un percorso ufficiale | prove native 3–4; test_provider_sim_transport |
| G07 | Trasporto, timeout e isolamento fixture | execution/sim_order.py:228–309 | api.js:24–42,149–160; fetch senza redirect:error esplicito | MANTENERE | Mock separato, destinazione fissa, niente redirect, niente retry e limiti lettura del corpo non sono equivalenti | test_provider_sim_transport |
| G08 | Grant, limiti scelti e claim | execution/sim_order.py:89–117,414–469; storage/journal.py:356–450 | Limiti provider e EXPOSURE_CAP_USD non sostituiscono consenso revocabile, scope o claim | MANTENERE | Autorizzazione per strategia e consumo durevole precedono ogni scrittura | test_sim_strategy_grants; test_sim_order_cross_process |
| G09 | Risposta ambigua, evidenze e riconciliazione | execution/sim_order.py:317–374,470–493; mcp_stdio.py:133–460 | Il MCP nativo restituisce l’oggetto REST in testo; non dimostra l’esecuzione | MANTENERE | Nei timeout e nei casi ambigui nessun reinvio; la ricevuta non certifica il saldo | prova nativa 6; test_sim_ledger_reconciliation_oracle |
| G10 | Esposizione strumenti e profili STDIO | mcp_stdio.py:475–756,1017–1180 | mcp-server.js registra strumenti nativi; tool-registry.js non conosce sm_*, fixture o permessi locali | MANTENERE | Cambiare discovery o startup può modificare disponibilità e confini degli strumenti | test_sim_provider_mcp_gate |
| G11 | Ingresso MCP HTTP/loopback e OAuth | mcp/http.py:48–61,122–354; mcp/oauth.py:22–132 | Server ufficiale STDIO; nessun equivalente OAuth HTTP nel pacchetto esaminato | MANTENERE | Audience e scope client a monte distinti dalla API key usata verso Simmer | hard.test_pr16_http |
| G12 | Quote e binding dei grant HTTP | mcp/http.py:71–121,204–333; mcp/request_context.py:14–52; mcp/strategy_grant.py:33–93 | Quote REST per chiave non equivalgono a quote/ammissione per grant HTTP | MANTENERE | Isolamento client/account e consumo delle quote locali | hard.test_private_sim_route_policy_contract |
| G13 | Letture effetti e scope | policy.py:76–135; rest_reads.py:352–405,526–545 | Il preflight usa GET briefing; GET non è sinonimo di assenza di effetti | MANTENERE | Non rimpiazzare la protezione del profilo read-only con il solo verbo GET | prova nativa 1; hard.test_sdk_startup_boundary |
| G14 | Adattatore SDK ufficiale esistente | adapters/sdk_read.py:327–385 | SDK 0.27.3 per query supportate; REST ufficiale per forme non supportate | MANTENERE | Riuso nativo già attivo, con forma selezionata prima della chiamata | r02_sdk_routes_test |
| G15 | Strumenti finanziari fuori profilo | financial_policy.py:38–73; financial-deny-v1.json | allowLive del MCP non è l’allowlist finanziaria della distribuzione SIMMER MASTER | MANTENERE | Assenza esplicita di capability solo-LIVE o di spesa nel profilo corrente | hard.test_private_sim_route_policy_contract |
| G16 | Proiezione SIM e registro circoscritto | portfolio.py:94–105,161–210; rest_reads.py:425–516 | Trade history ufficiale disponibile; il preflight usa posizioni non circoscritte alla venue | MANTENERE | Pin, intervallo e paginazione sono necessari a non mescolare evidenze | pr07_portfolio_runtime_test |
| G17 | Registry, schema ed effetti applicativi | mcp/registry.py:18–88; mcp/resources.py:12–33 | Il registry ufficiale espone propri tools; non garantisce contratti e metadata sm_* | MANTENERE | Il modello degli effetti e gli schemi pubblici applicativi restano separati | hard.test_pr16_http |
| G18 | Anteprima e ricevute locali | mcp/review_gateway.py:45–146; execution/sim_preview.py:68–110 | Una preview nativa stima una richiesta; non sostituisce ricevuta fixture privata | MANTENERE | Custodia e attestazione locale non rappresentano esecuzione provider | PR26 review gateway |
| G19 | Catalogo, importazione, book ed export | catalog.py; markets/import_review.py; sim_catalog_*.py | List Markets e import nativi | DA_ANALIZZARE | Verificare entrypoint, filtri, archivio e equivalenza schema per ciascun percorso | Da associare |
| G20 | Wallet, settlement e redeem | wallet/*.py; settlement/*.py; settlement_sim.py | Wallet/redeem nativi soggetti a permessi e possibile esecuzione | DA_ANALIZZARE | Separare revisione locale e chiamate native con effetti | Da associare |
| G21 | Risk, cashout, dutching e batch | risk/*.py; execution/orders.py; execution/batches.py; execution/dutching*.py | Risk Settings, Trade e Batch Trades ufficiali | DA_ANALIZZARE | Separare calcolo/strategia, fencing e trasporto; non presumere parità | Da associare |
| G22 | Eventi, webhook e ripresa | events/*.py; storage/checkpoint.py | Alerts/Webhooks ufficiali | DA_ANALIZZARE | Tracciare effetti, autenticazione, checkpoint e filtri | Da associare |
| G23 | Persistenza, monitor H24 e portabilità | ops/*.py; storage/portable_*.py; sim_history_collector.py; replay/*.py | Skill ufficiali e REST di lettura non equivalgono al backtest o al recovery | DA_ANALIZZARE | Verificare ogni processo e frontiera di persistenza | Da associare |
| G24 | Lab/CLI, adattatori di venue e configurazione | labs/colab; scripts; venues/*.py; operator_policy.py | CLI/SDK/MCP ufficiali | DA_ANALIZZARE | Verificare i percorsi effettivamente installabili, i profili e le precedenze | Da associare |

Per le decisioni a livello di singola responsabilità e le nuove deleghe effettive, vedi il [registro granulare](SIM_NATIVE_RESPONSIBILITY_REGISTER.md).
