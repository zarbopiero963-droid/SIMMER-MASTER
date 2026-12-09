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

## Status

- **State:** COMPLETED (Fase 5A BIS + 5B Correct Score)
- **Trading:** Paused (SIMMER_MCP_ALLOW_LIVE=false enforced)
- **Positions:** All closed, portfolio ~9,999.45 $SIM

## See Also

- [PROJECT_STATE.md](PROJECT_STATE.md) — Full project state
- [MEMORY.md](MEMORY.md) — Long-term memory
- [memory/2026-12-02.md](memory/2026-12-02.md) — Daily log

## Registro di certificazione MCP (PR #87)

[137 contratti](evidence/provider-coverage-20261209/MCP_137_QUALIFICATION.csv), [24 gate HARD REAL](evidence/provider-coverage-20261209/HARD_REAL_24_QUALIFICATION.csv) e [prove e piani](evidence/provider-coverage-20261209/QUALIFICATION_SCOPE_AND_TIERS.md). Inventario, scoperta, invocazione e certificazione sono stati distinti tra loro. Nessuna prova locale o mock è promossa a HARD REAL.

HARD REAL: **8/24**, limitati agli ambienti e agli SHA indicati nel [registro nominativo](evidence/provider-coverage-20261209/HARD_REAL_CERTIFICATION_REGISTER.json). HRM-08 riguarda due letture native STDIO; non certifica client remoti o scritture SIM. HRM-12 dimostra quote separate tra due autorizzazioni locali di sola lettura nello stesso processo.

[MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) governa la roadmap e il [registro documentale](evidence/provider-coverage-20261209/MASTER_TRACEABILITY.md). La PR #87 conserva le certificazioni.
