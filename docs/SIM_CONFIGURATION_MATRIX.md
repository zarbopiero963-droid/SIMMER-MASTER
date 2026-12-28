# Matrice di configurabilità SIMMER MASTER

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md). Il [censimento strutturale](#censimento-strutturale) e il suo comando di rigenerazione restano in uso.

Attuazione di [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7603326750). Base del riesame semantico: `513bc17e9c64fbc69b45a649e63f2af6c6768aef`. Le 18 famiglie richieste sono mappate alle schede, **non dichiarate completate**. La qualifica del codice, la configurazione realmente disponibile e la prova operativa sono stati separati.

| Famiglia | Schede #88 | Ingresso osservato | Vincolo o lavoro residuo |
| --- | --- | --- | --- |
| SIM/LIVE | 04, 09, 19, 21 | `operating_mode.select_profile(mode, venue)`; profilo SIM per le letture esplicitamente limitate | La scelta non attribuisce permessi. LIVE riconosciuto, non attivo; verificare assenza di selezione implicita e fallback in ogni percorso. |
| Stake e sizing | 09, 12, 14 | `SimOrderLimits`, profilo JSON esplicito nell'adattatore fidato | Tetto 500 rimosso; non c'è ancora caricamento nel CLI. Separare limiti utente, precisione e limiti provider. |
| BUY/SELL | 09, 14, 21 | `Order.parse/wire`, `SimOrders`, `ProviderSimPost` | Trasporto autentico bloccato; verifica ordine, identità, timeout e riconciliazione noti solo nei limiti delle prove documentate. |
| Dutching | 11, 14, 19 | `execution/dutching.quote_plan`, `quote_plan_maximin`, `ScorePreview.preview` | Budget, esiti e strategie di distribuzione da qualificare; preview non equivale a ordine. |
| Coperture | 08, 11, 12 | Primitivi di preview, riconciliazione e allocazione del rischio | Strategia di copertura e routing autonomo non verificati; definire esposizione, obiettivo e commissioni. |
| Cashout | 07, 08, 10 | `settlement_sim.SimClose.call`: quote o chiusura totale | Configurazione e contabilità fixture; serve prova con ordini e ricevute autentiche. |
| Stop-loss | 04, 12, 21, 22 | `risk/monitors.observe` e monitor fixture | Soglia configurabile nel calcolo; automazione autentica non attestata. Verificare identità e riavvio sicuro. |
| Take-profit | 04, 12, 21, 22 | Stesso monitor, soglia separata | Qualificare soglie disattivate, confini e segnali conflittuali; nessun avvio automatico da SDK. |
| Strategie | 11, 12, 14, 20 | `StrategyJobs`: quote wallet/agente/strategia, scheduling con digest e venue | Allocazione locale non è un motore completo di regole e ingressi/uscite governato dall'utente. |
| Mercati | 05, 06, 07, 08, 17 | `CatalogReads`: filtri, paginazione, storico e dettaglio | Separare filtri scelti da quote, budget di pagina e limiti provider; nessuna completezza dedotta dai campioni. |
| Backtesting | 06, 13, 22 | `replay.backtest.replay`, `replay.experiments.compare` | Riesaminare i tetti locali, inclusi scenari e finestra; distinguere limiti tecnici da quelli operativi. |
| Reactor | 15, 17, 19 | Roadmap ed entitlement documentali | Individuare ingressi ufficiali e limiti di piano; replay locale non è prova Reactor. |
| Autoresearch | 16, 17, 19 | Roadmap ed entitlement documentali | Separare esperimenti proprietari dal servizio nativo; integrazione e qualifica da comprovare. |
| Multi-agente | 04, 07, 08, 20, 21 | `AgentViews`, `strategy_report`, profilo fixture per grant | Provare profili, allocazioni, isolamento e recovery del grant effettivo, non solo il ledger. |
| Automazioni H24 | 15, 22, 23, 24 | `ReplayWorker`: piano, pausa, ripresa e checkpoint | Configurazione autentica di cadenza e condizioni e prova H24 separate. Collector attuale invariato. |
| REST, SDK e MCP | 04, 17–20 | `SimmerRestReads`, adattatore SDK lettura, HTTP e STDIO | Matrice per route, profilo, piano e permesso. Nessuna equivalenza di SDK, client remoto o scrittura presunta. |
| Persistenza e recovery | 22, 23 | `storage/checkpoint`, snapshot con SHA e scope, flag di recovery | Configurabilità di percorso, cadenza e conservazione distinta dalle invarianti journal e replay; provare host e backend. |
| Gestione rischio | 08, 12, 14, 20, 21 | `ReserveBook`: cap, budget per agente/strategia e halt | Classificare i limiti numerici interni e le unità; verificare profili e limiti effettivi senza allentare la contabilità. |

Schede trasversali: **01** fonti; **02** identità funzionale senza doppio conteggio; **03** audit codice e hardcode; **24** prove autentiche; **25** revisione indipendente sullo SHA; **26** README, AGENTS, schema ed esempi coerenti. La tabella copre così tutti i 26 riferimenti, non tutti i parametri runtime.

## Censimento strutturale

Il [censimento CSV](../evidence/provider-coverage-20261209/CONFIG_MODULE_CENSUS.csv) elenca i file tracciati nelle superfici `src/`, `adapters/`, `scripts/`, `ops/`, `labs/`, `config/` e gli entrypoint di packaging root `pyproject.toml` e `Dockerfile`. Include file di supporto e test presenti in tali directory, senza contarli come capacità. Test generali, workflow, audit storici e fonti archiviate sono verifiche o documenti separati: non entrano nel denominatore dei file runtime/supporto.

Ogni riga ha SHA-256 dei byte, superficie, tipo e stato `PENDING_SEMANTIC_REVIEW`. La scansione AST individua **candidati**: definizioni pubbliche, argomenti con valori predefiniti e assegnazioni numeriche a livello modulo. Non interpreta i valori, non censisce automaticamente parametri richiesti, variabili ambientali, vincoli nelle funzioni, controlli delle controparti o opzioni in JSON/notebook/JavaScript. È un indice di lavoro; non misura il 100% di configurabilità.

Rigenerazione dopo aver aggiunto o rimosso sorgenti dall'indice Git: `python audit/configuration_inventory.py --output evidence/provider-coverage-20261209/CONFIG_MODULE_CENSUS.csv`. Classificare i candidati uno per uno: limite operatore, vincolo documentato/osservato provider, limite tecnico motivato, invariante di sicurezza oppure restrizione arbitraria da sostituire. La [policy condivisa](SIM_CONFIGURATION_POLICY.md) resta la regola di accettazione.

## Parametri collegati in questa tranche

| ID | File/funzione | Parametro e uso | Precedenza e vincoli | Test |
| --- | --- | --- | --- | --- |
| CFG-13-01 | `replay/experiments.py:compare/main` | `max_scenarios` / `--max-scenarios` | L'operatore può ridurre il soffitto locale di 8; non si tagliano scenari in silenzio. | `residual_r13_experiments_test`: gate prima del caricamento, CLI e digest. |
| CFG-13-02 | `replay/experiments.py:compare/main` | `max_window_seconds` / `--max-window-seconds` | L'operatore può ridurre il soffitto locale di 31 giorni; digest invariato se ammissibile. | `residual_r13_experiments_test`. |
| CFG-12-01/02 | `risk/monitors.py:observe_fixture_position` | `stop_loss`, `take_profit` nella policy | Frazioni esatte, policy o parametri diretti, non entrambi; trigger locale. | `test_sim_observation_config`. |
| CFG-12-03/04 | `risk/monitors.py:observe_fixture_position` | `halted`, `max_age_seconds` | Scelta esplicita nella policy; rifiuto di dati futuri o obsoleti; confini esistenti invariati. | `test_sim_observation_config`. |
| CFG-09-01 | `execution/sim_order.py:parse_sim_operator_config/export_sim_operator_config` | `schema_version`; import legacy e export canonico | Versioni sconosciute e chiavi estranee rifiutate; non concede permessi. | `test_sim_operator_configuration`. |

Per questi parametri il collegamento è implementato e testato offline; non si tratta di certificazioni di routing, trading, esecuzione automatica o servizio del provider.

| CFG-19 | PR-12/13/26 | Policy locale v1; tetti replay e freschezza locale | `operator_policy.OperatorPolicy`, `replay.experiments.compare/main`, `risk.monitors` | Python/CLI replay; Python rischio fixture | Tetti cumulativi, export/import canonico; non provider | `test_operator_policy` |
| CFG-20 | PR-13/22/26 | Capienza journal replay locale | `ops.cli`, `ops.replay_worker`, `ops.rollback` | Manifest fidato v2 / CLI | Limite persistente, rifiuto mismatch in resume/step/restore; migrazione v1 | `fast.test_pr17_journal_policy` |
