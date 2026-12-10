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

## Historical status (2026-12-02; not current certification)

- **State:** COMPLETED (Fase 5A BIS + 5B Correct Score)
- **Trading:** Paused (SIMMER_MCP_ALLOW_LIVE=false enforced)
- **Positions:** All closed, portfolio ~9,999.45 $SIM

## See Also

- [PROJECT_STATE.md](PROJECT_STATE.md) — Full project state
- [MEMORY.md](MEMORY.md) — Long-term memory
- [memory/2026-12-02.md](memory/2026-12-02.md) — Daily log

## Governance permanente — sviluppo sequenziale

Mandato del proprietario, 11 dicembre 2026. Fonte operativa: [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7604132327).

- Una sola PR operativa aperta alla volta, con perimetro delimitato, criteri di accettazione, test, revisione indipendente sullo SHA esatto e merge prima della successiva.
- Integrare la PR #87 alla prima occasione tecnicamente idonea; non accumulare tutte le 26 schede nella stessa PR. Registrare i residui in #88.
- Il DEMO autentico via MCP, con BUY/SELL virtuali, identificativi provider e riconciliazione di saldo, posizioni e registro, è requisito obbligatorio del rilascio finale, non di ogni singola PR. Se non completato in #87, è priorità della prima PR successiva.
- Non dichiarare PASS per prove non eseguite; nessun merge con regressioni o controlli di sicurezza falliti. Attività non conflittuali di ricerca e test possono procedere in parallelo.
- Conservare la governance in AGENTS.md, README, roadmap e manuale operativo anche sui rami di sviluppo e nelle future integrazioni sul ramo principale.
- Budget reale €0, LIVE OFF, solo $SIM autorizzati, nessuna modifica della pausa o dei permessi, nessuna interferenza FUTODDS. Rispettare le restrizioni effettive del provider.
