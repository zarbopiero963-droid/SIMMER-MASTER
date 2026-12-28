# SIMMER MASTER

Infrastruttura per consultare, simulare e monitorare mercati di previsione attraverso i provider ufficiali **SX Bet**, **Kalshi** e **Polymarket**, con strategie definite dal proprietario e un server MCP universale. **LIVE OFF, scritture mainnet OFF, budget reale 0 €.**

Il nome del progetto è storico. Il provider Simmer è stato eliminato il 28/12/2026: vedi il [registro di ritiro](evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

Le regole di lavoro sono in [AGENTS.md](AGENTS.md).

## Struttura

| Percorso | Contenuto |
| --- | --- |
| `src/simmer_master/` | Lettori dei provider, gateway MCP STDIO/HTTP, strategie, PAPER, replay, rischio, registri |
| `config/`, `ops/` | Profili operatore, hosting e installazione portabile |
| `integrations/polymarket-public/` | Letture pubbliche Polymarket per Node |
| `contracts/`, `roadmap/` | Schemi, schede e criteri di qualifica |
| `tests/`, `audit/`, `evidence/` | Suite di collaudo, censimenti ed evidenze, anche storiche |
| `docs/` | Guide; quelle su Simmer sono marcate come ritirate |

## Guide principali

| Argomento | Guida |
| --- | --- |
| Strategie in PAPER | [motore](docs/Q4_PAPER_ENGINE.md), [servizio](docs/Q4_PAPER_SERVICE.md), [gestione](docs/Q4_PAPER_MANAGEMENT.md) |
| Backtest | [R101_BACKTEST.md](docs/R101_BACKTEST.md) |
| SX Bet Toronto (rete di prova) | [letture](docs/SX_TORONTO_READ_RUNTIME.md), [invio singolo](docs/SX_TORONTO_SINGLE_SEND.md), [riconciliazione](docs/SX_TORONTO_RECONCILE.md) |
| SX Bet, letture e tempo reale | [SX_V3_READ.md](docs/SX_V3_READ.md), [SX_V3_REALTIME.md](docs/SX_V3_REALTIME.md) |
| Polymarket | [letture pubbliche](docs/POLYMARKET_PUBLIC_READ.md), [flusso per il PAPER](docs/POLYMARKET_PAPER_MARKET_STREAM.md) |
| Kalshi | [saldo del proprietario, sola lettura](docs/P2_KALSHI_OWNER_BALANCE_READ.md) |
| Installazione | [portabile](ops/portable/README.md), [MCP su VPS](ops/mcp-vps/README.md) |

La presenza di una guida non significa che la funzione sia certificata: lo stato è nella [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88).

## Modalità operativa e configurazione

- **Nessuna modalità predefinita.** Una scelta mancante, incoerente o non autorizzata viene rifiutata. Indicare `LIVE` non abilita ordini reali.
- **Nessun passaggio automatico** tra ambienti di prova e produzione. Un timeout o un esito incerto non autorizza il reinvio: prima si riconcilia.
- **I massimali li sceglie il proprietario**, entro quelli del fornitore. La [policy gerarchica v1](docs/SIM_CONFIGURATION_POLICY.md#policy-gerarchica-locale-v1) per replay e osservazione del rischio restringe i limiti: non abilita trading e non modifica permessi.

## Condizione di rilascio

La vecchia condizione, BUY e SELL virtuali su Simmer, è stata ritirata con il provider e non è mai stata superata. La prova autentica che la sostituisce sui provider mantenuti deve ancora essere definita dal proprietario. Test locali, letture API, anteprime e CI non certificano un rilascio.

## Altri documenti

- [PROJECT_STATE.md](PROJECT_STATE.md): stato della revisione documentale V3, storico
- [MEMORY.md](docs/MEMORY.md) e [memory/2026-12-02.md](docs/memory/2026-12-02.md): note storiche

## Registro di certificazione MCP (PR #87)

Registro storico: comprende capacità Simmer oggi ritirate.

[137 contratti](evidence/provider-coverage-20261209/MCP_137_QUALIFICATION.csv), [24 gate HARD REAL](evidence/provider-coverage-20261209/HARD_REAL_24_QUALIFICATION.csv) e [prove e piani](evidence/provider-coverage-20261209/QUALIFICATION_SCOPE_AND_TIERS.md). Inventario, scoperta, invocazione e certificazione sono stati distinti tra loro. Nessuna prova locale o mock è promossa a HARD REAL.

HARD REAL: **9/24**, limitati agli ambienti e agli SHA indicati nel [registro nominativo](evidence/provider-coverage-20261209/HARD_REAL_CERTIFICATION_REGISTER.json). HRM-08 riguarda due letture native STDIO; non certifica client remoti o scritture SIM. HRM-12 dimostra quote separate tra due autorizzazioni locali di sola lettura nello stesso processo.

[MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) governa la roadmap e il [registro documentale](evidence/provider-coverage-20261209/MASTER_TRACEABILITY.md). La PR #87 conserva le certificazioni.

**Integrazione e rilascio sono distinti.** Si integra una sola PR operativa delimitata alla volta dopo CI e revisione indipendente sullo SHA esatto. Le verifiche non conflittuali procedono in parallelo e sono registrate nella [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88).

## Governance permanente — sviluppo sequenziale

Mandato del proprietario, 11 dicembre 2026. Fonte operativa: [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88#issuecomment-7604132327).

- Al massimo due PR attive, una per autore, con merge sequenziali ([AGENTS.md](AGENTS.md)). Ogni PR ha perimetro delimitato, criteri di accettazione, test, revisione indipendente sullo SHA esatto e merge prima della successiva.
- Non dichiarare PASS per prove non eseguite; nessun merge con regressioni o controlli di sicurezza falliti. Attività non conflittuali di ricerca e test possono procedere in parallelo.
- Conservare la governance in AGENTS.md, README, roadmap e manuale operativo anche sui rami di sviluppo e nelle future integrazioni sul ramo principale.
- Budget reale €0, LIVE OFF, solo fondi virtuali autorizzati, nessuna modifica dei permessi, nessuna interferenza FUTODDS. Rispettare le restrizioni effettive del provider.
