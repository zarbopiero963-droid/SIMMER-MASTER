# SIMMER MASTER

## Simmer Master Project

**Project:** SIMMER MASTER — Trading prediction market AI agent on $SIM venue  
**Model:** primeclaws/minimax-m2.5 (FREE)  
**Host:** fixed-npm (VPS)  
**Created:** 2026-12-02  

## Structure

```
SIMMER-MASTER/
├── src/              # Source code for agents
├── mcp/             # MCP server integration
├── sdk/             # Python SDK scripts
├── rest/            # REST API clients
├── execution/       # Execution orchestration
├── risk/            # Risk analysis & monitoring
├── markets/         # Market data & inventory
├── tests/           # Test suites
├── benchmarks/      # Performance benchmarks
├── automation/      # Automation scripts
├── audit/           # Audit reports (Phase 4, 4-bis, 5, 5a, 5b)
├── docs/            # Documentation (Simmer docs, memory logs)
├── config/          # Configuration files
└── .github/workflows/  # CI/CD pipelines
```

## Key Artifacts

| Path | Description |
|------|-------------|
| `audit/` | Full audit reports: Phase 4, 4-bis, 5, 5a, 5b |
| `docs/` | Simmer documentation, llms-full.txt, skill.md |
| `config/set-simmer-key.sh` | API key management script |
| `config/simmer-mcp-wrapper.sh` | MCP wrapper |

## Condizione di rilascio: DEMO SIM autentico

Il rilascio non è completo senza BUY e SELL realmente eseguiti tramite SIMMER MASTER MCP sul saldo virtuale Simmer. Vedi i [criteri di accettazione e le evidenze richieste](docs/SIM_CONFIGURATION_POLICY.md#criterio-di-rilascio-demo-sim-autentico). Letture API, mock, anteprime e CI non soddisfano questa condizione.

## Modalità operativa e configurazione

I tetti locali di replay e osservazione del rischio possono usare una [policy gerarchica v1](docs/SIM_CONFIGURATION_POLICY.md#policy-gerarchica-locale-v1). La gerarchia restringe limiti esistenti: non abilita trading o modifica permessi.

- **Nessuna modalità predefinita.** L’operatore sceglie esplicitamente `SIM` o `LIVE`. Una scelta mancante, incoerente con la venue o non autorizzata viene rifiutata. L’indicazione `LIVE` non abilita ordini reali.
- **SIM e LIVE non si sostituiscono mai.** Il profilo attuale resta LIVE OFF. Per gli ordini SIM, indicare esplicitamente `venue: "sim"`; un timeout o un esito incerto non cambia la modalità e non autorizza il reinvio.
- **I massimali sono scelti dall’operatore, entro quelli del fornitore.** L’adattatore SIM accetta `SimOrderLimits.from_mapping({"max_buy_sim": "25", "max_sell_shares": "100"})` nel punto di configurazione fidato che costruisce `SimOrders`. I numeri sono un esempio: l’importo BUY è in SIM, il limite SELL è in quote. Se un massimale locale è omesso, non viene sostituito con un tetto arbitrario. Restano vincoli di precisione, identità, provider e autorizzazione. I parametri MCP non cambiano la policy. In un’integrazione fidata, `SimOrders.from_operator_config()` legge il [profilo JSON esplicito](config/sim-operator.example.json), validato prima di costruire l’adattatore. Non attribuisce permessi né attiva il provider.
- **Stato corrente:** qualificazione in corso, non rilascio. Il trasporto SIM autentico resta bloccato alla registrazione finché non è qualificato; non c’è un’opzione CLI per abilitarlo. Nessuna modifica alla pausa o alle impostazioni Simmer. I risultati storici Atlas non certificano la configurazione corrente.

I profili SIM si importano/esportano in JSON v1 senza segreti. Il backtest locale accetta un budget di scenari e finestra; il monitor locale SIM accetta soglie, stato di sospensione e freschezza espliciti. Questi controlli non inviano ordini.

Vedi [politica di configurazione](docs/SIM_CONFIGURATION_POLICY.md), [matrice per modulo](docs/SIM_CONFIGURATION_MATRIX.md) e [percorso SIM del fornitore](docs/SIM_PROVIDER_TRANSPORT.md).

## See Also

- [PROJECT_STATE.md](PROJECT_STATE.md) — Full project state
- [MEMORY.md](MEMORY.md) — Long-term memory
- [memory/2026-12-02.md](memory/2026-12-02.md) — Daily log

## Registro di certificazione MCP (PR #87)

[137 contratti](evidence/provider-coverage-20261209/MCP_137_QUALIFICATION.csv), [24 gate HARD REAL](evidence/provider-coverage-20261209/HARD_REAL_24_QUALIFICATION.csv) e [prove e piani](evidence/provider-coverage-20261209/QUALIFICATION_SCOPE_AND_TIERS.md). Inventario, scoperta, invocazione e certificazione sono stati distinti tra loro. Nessuna prova locale o mock è promossa a HARD REAL.

HARD REAL: **9/24**, limitati agli ambienti e agli SHA indicati nel [registro nominativo](evidence/provider-coverage-20261209/HARD_REAL_CERTIFICATION_REGISTER.json). HRM-08 riguarda due letture native STDIO; non certifica client remoti o scritture SIM. HRM-12 dimostra quote separate tra due autorizzazioni locali di sola lettura nello stesso processo.

[MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) governa la roadmap e il [registro documentale](evidence/provider-coverage-20261209/MASTER_TRACEABILITY.md). La PR #87 conserva le certificazioni.

**Integrazione e rilascio sono distinti.** Si integra una sola PR operativa delimitata alla volta dopo CI e revisione indipendente sullo SHA esatto. Il DEMO autentico rimane obbligatorio per il rilascio, non per ogni merge di sviluppo. Le verifiche non conflittuali procedono in parallelo e sono registrate nella [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88).

La riconciliazione aritmetica SIM confronta il budget BUY con il totale addebitato, commissione inclusa, e richiede un riscontro univoco nel registro. Il [manuale di qualifica](docs/SIM_AUTHENTIC_QUALIFICATION.md) descrive le evidenze necessarie per un verdetto sul provider.
