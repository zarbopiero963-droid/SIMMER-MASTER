# SIMMER MASTER

## Simmer Master Project

**Project:** SIMMER MASTER — Trading prediction market AI agent on $SIM venue  
**Model:** primeclaws/minimax-m2.5 (FREE)  
**Host:** fixed-npm (VPS)  
**Created:** 2026-12-02  

## Structure

| Percorso | Componenti |
| --- | --- |
| `src/simmer_master/` | Adattatori REST e SDK, gateway MCP STDIO/HTTP, esecuzione, rischio, replay e persistenza |
| `config/`, `ops/` | Profili operatore, avvio locale, hosting e installazione portabile |
| `contracts/`, `roadmap/` | Schemi, schede e criteri di qualifica |
| `tests/`, `audit/`, `evidence/` | Suite di collaudo, censimenti e registri nominativi |

## Key Artifacts

| Path | Description |
|------|-------------|
| `audit/` | Full audit reports: Phase 4, 4-bis, 5, 5a, 5b |
| `docs/` | Simmer documentation, llms-full.txt, skill.md |
| `config/set-simmer-key.sh` | API key management script |
| `config/simmer-mcp-wrapper.sh` | MCP wrapper |

## Architettura: Simmer nativo, estensioni locali
## Historical status (2026-12-02; not current certification)

Usare MCP, SDK o REST ufficiali quando preservano esattamente il contratto richiesto. Strategie, dutching, cashout, rischio, backtest, H24, multi-agente e persistenza restano responsabilità di SIMMER MASTER. Rimuovere i gateway e i controlli locali solo quando nessuna protezione o funzionalità viene persa. Vedi la [direttiva e la matrice delle decisioni](docs/SIM_NATIVE_ARCHITECTURE.md).

## Condizione di rilascio: DEMO SIM autentico

Il rilascio non è completo senza BUY e SELL realmente eseguiti tramite SIMMER MASTER MCP sul saldo virtuale Simmer. Vedi i [criteri di accettazione e le evidenze richieste](docs/SIM_CONFIGURATION_POLICY.md#criterio-di-rilascio-demo-sim-autentico). Letture API, mock, anteprime e CI non soddisfano questa condizione.

## Modalità operativa e configurazione

I tetti locali di replay e osservazione del rischio possono usare una [policy gerarchica v1](docs/SIM_CONFIGURATION_POLICY.md#policy-gerarchica-locale-v1). La gerarchia restringe limiti esistenti: non abilita trading o modifica permessi.

- **Nessuna modalità predefinita.** L’operatore sceglie esplicitamente `SIM` o `LIVE`. Una scelta mancante, incoerente con la venue o non autorizzata viene rifiutata. L’indicazione `LIVE` non abilita ordini reali.
- **SIM e LIVE non si sostituiscono mai.** Il profilo attuale resta LIVE OFF. Per gli ordini SIM, indicare esplicitamente `venue: "sim"`; un timeout o un esito incerto non cambia la modalità e non autorizza il reinvio.
- **I massimali sono scelti dall’operatore, entro quelli del fornitore.** L’adattatore SIM accetta `SimOrderLimits.from_mapping({"max_buy_sim": "25", "max_sell_shares": "100"})` nel punto di configurazione fidato che costruisce `SimOrders`. I numeri sono un esempio: l’importo BUY è in SIM, il limite SELL è in quote. Se un massimale locale è omesso, non viene sostituito con un tetto arbitrario. Restano vincoli di precisione, identità, provider e autorizzazione. I parametri MCP non cambiano la policy. In un’integrazione fidata, `SimOrders.from_operator_config()` legge il [profilo JSON esplicito](config/sim-operator.example.json), validato prima di costruire l’adattatore. Non attribuisce permessi né attiva il provider.
- **Stato corrente:** qualificazione in corso, non rilascio. L’entrypoint STDIO distingue l’intento singolo dal grant persistente della strategia. Entrambi richiedono un profilo proprietario e superano il preflight Simmer prima di inviare. Il collaudo autentico rimane aperto.

I profili SIM si importano/esportano in JSON v1 senza segreti. Il backtest locale accetta un budget di scenari e finestra; il monitor locale SIM accetta soglie, stato di sospensione e freschezza espliciti. Questi controlli non inviano ordini.

Vedi [politica di configurazione](docs/SIM_CONFIGURATION_POLICY.md), [matrice per modulo](docs/SIM_CONFIGURATION_MATRIX.md) e [percorso SIM del fornitore](docs/SIM_PROVIDER_TRANSPORT.md).

## See Also

- [PROJECT_STATE.md](PROJECT_STATE.md) — Full project state
- [MEMORY.md](docs/MEMORY.md) — Long-term memory
- [memory/2026-12-02.md](docs/memory/2026-12-02.md) — Daily log

## Registro di certificazione MCP (PR #87)

[137 contratti](evidence/provider-coverage-20261209/MCP_137_QUALIFICATION.csv), [24 gate HARD REAL](evidence/provider-coverage-20261209/HARD_REAL_24_QUALIFICATION.csv) e [prove e piani](evidence/provider-coverage-20261209/QUALIFICATION_SCOPE_AND_TIERS.md). Inventario, scoperta, invocazione e certificazione sono stati distinti tra loro. Nessuna prova locale o mock è promossa a HARD REAL.

HARD REAL: **9/24**, limitati agli ambienti e agli SHA indicati nel [registro nominativo](evidence/provider-coverage-20261209/HARD_REAL_CERTIFICATION_REGISTER.json). HRM-08 riguarda due letture native STDIO; non certifica client remoti o scritture SIM. HRM-12 dimostra quote separate tra due autorizzazioni locali di sola lettura nello stesso processo.

[MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88) governa la roadmap e il [registro documentale](evidence/provider-coverage-20261209/MASTER_TRACEABILITY.md). La PR #87 conserva le certificazioni.

**Integrazione e rilascio sono distinti.** Si integra una sola PR operativa delimitata alla volta dopo CI e revisione indipendente sullo SHA esatto. Il DEMO autentico rimane obbligatorio per il rilascio, non per ogni merge di sviluppo. Le verifiche non conflittuali procedono in parallelo e sono registrate nella [MASTER CONTROL #88](https://github.com/zarbopiero963-droid/SIMMER-MASTER/issues/88).

La riconciliazione aritmetica SIM confronta il budget BUY con il totale addebitato, commissione inclusa, e richiede un riscontro univoco nel registro. Il [manuale di qualifica](docs/SIM_AUTHENTIC_QUALIFICATION.md) descrive le evidenze necessarie per un verdetto sul provider.

I grant SIM consentono limiti cumulativi distinti per spesa BUY e quote SELL. Con contabilità attiva, STDIO confronta anche la posizione con lo storico dopo la ricevuta. La corrispondenza delle quote lascia aperta la verifica di saldo e commissioni.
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
