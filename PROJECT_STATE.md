# PROJECT_STATE.md — SIMMER MASTER

**Ultimo aggiornamento:** 2026-12-02 19:03 UTC  
**Stato:** Fase 0C — Documentazione Ufficiale Simmer in corso  
**Sessione:** webchat | canale: diretto | modello: primeclaws/minimax-m2.5

---

## 0. MANDATO AGGIUNTIVO PERMANENTE

### Obiettivo: MCP Universale SIMMER MASTER

Il progetto SIMMER MASTER evolve in un server MCP personalizzato, universale e indipendente.

| Campo | Valore |
|-------|--------|
| **Repository Ufficiale** | https://github.com/zarbopiero963-droid/SIMMER-MASTER |
| **Archiviazione Documentazione** | GitHub (repository privato `zarbopiero963-droid/SIMMER-MASTER`) |
| **Architettura** | MCP STDIO + Streamable HTTP + REST API + WebSocket |
| **Client Supportati** | ChatGPT, Claude, Codex, Cursor, VS Code, OpenClaw, Hermes, ... |
| **Protocolli** | MCP, REST, WebSocket, SDK Python |
| **Funzionalità MCP** | Ricerca mercati, inventario, trading YES/NO, cashout, dutching, batch, SL/TP, portafoglio, P&L, ... |
| **Deployment** | PrimeClaws VPS → GitHub → Riproducibile su qualsiasi ambiente |

### Roadmap Mandato

| Fase | Descrizione | Stato |
|------|-------------|-------|
| Fase 0A | GitHub Repository Setup | ✅ Completato |
| Fase 0B | Google Drive Setup | ❌ Soppressa (mandato permanente) |
| Fase 0C | Documentazione Ufficiale Simmer | 🔄 In corso | Acquisizione da docs.simmer.markets |
| Fase 0D | Traduzione Documentazione Italiana | ⏸️ Da avviare | Dopo completamento 0C |
| Fase 1-5 | Audit Completati | ✅ Completato | Già effettuati |
| Fase 6 | MCP Universale - Sviluppo | ⏸️ Da iniziare | Dopo completamento Fase 0 |
| Fase 7 | PrimeClaws Deployment | ⏸️ Da iniziare | Installazione riproducibile da GitHub |
| Fase 8 | Sicurezza MCP Remoto | ⏸️ Da implementare | HTTPS, Auth, Rate limit, Kill switch |
| Fase 9 | CI/CD Pipeline | ⏸️ Da implementare | Test, Security scan, Build release |

### Regole Permanenti

- ✅ Modalità SIM-only (nessun denaro reale)
- ✅ Nessun wallet, deposito, upgrade
- ✅ Nessuna integrazione Telegram
- ✅ Nessun motore di pronostici
- ✅ Single concurrent operation
- ✅ Rispondere sempre in italiano
- ✅ Google Drive soppresso da requisiti (mandato permanente)
- ✅ GitHub repository privato è l'archivio ufficiale unico
- ❌ Non iniziare Fase 6 prima di completare Fase 0
- ❌ Non acquisire documentazione ufficiale prima di Fase 0C
- ❌ Non tradurre prima di Fase 0D

### Credenziali e Sicurezza

- **SIMMER_API_KEY:** in ~/.simmer/secrets.env (600 perms) — MAI in repo pubblici
- **Test Agent ID:** 855336ad-0bec-4e5f-b92f-3ca0336b75a7
- **Budget:** max 100 SIM per collaudo (1% di 10.000)
- **Trading Paused:** true

---

## 1. IDENTITÀ E AMBIENTE

| Campo | Valore |
|-------|--------|
| Nome agente | Atlas (IDENTITY.md) |
| Versione OpenClaw | 2026.4.23 (commit a979721) |
| Node.js | v22.23.5 |
| Python | 3.12.3 + venv ~/simmer-venv |
| Simmer SDK | 0.27.3 (venv + system) |
| Simmer MCP | 3.5.13 |
| SIMMER_MCP_ALLOW_LIVE | false (enforced) |
| Swap | 2GB /swapfile persistente |
| Test Agent ID | 855336ad-0bec-4e5f-b92f-3ca0336b75a7 |
| Budget | max 100 SIM per collaudo (1% di 10.000 SIM) |

---

## 2. PERCORSI ARTEFATTI E SCRIPT

### ~/simmer-audit/ — Directory principale di audit

### phase-4/ (completata)
- `REPORT_FINALE_FASE4.md` — Report finale Fase 4 (10,922 bytes)
- `SUMMARY.txt` — Sintesi Fase 4

### phase-4-bis/ (completata, correttiva)
- `REPORT.md`
- `SUMMARY.txt`

### phase-5/ (completata)
- `REPORT.md`, `REPORT_FASE5.md`
- `SUMMARY.md`, `STATE_CHECK.md`
- `SL_TP_INVESTIGATION.md`, `DUTCHING_INVESTIGATION.md`
- `CHECKPOINT.md`
- `safety_check.md`

### phase-5a/ (completata — market inventory)
- `all_markets.json` — 580 mercati totali
- `football_markets.json` — 202 mercati "football" (inclusi falsi positivi)
- `market_inventory.csv` — CSV completo
- `summary.txt`, `checkpoint.json`
- `inventory_scan.py`, `optimized_inventory_scan.py`

### phase-5b/ (completata — FASE 5A BIS + 5B Correct Score)
- `REPORT_5A_5B.md` — Report finale integrale
- `reconciliation_5a.json` — Dati strutturati riconciliazione
- `correct_score_analysis_5b.json` — Analisi 5 mercati CS
- `soccer_markets_5a.csv` — CSV 137 mercati soccer
- `fase5ab.py` — Script riconciliazione 5A BIS
- `analyze_5b.py` — Script analisi 5B (non eseguito completamente)
- `reconcile_5a.py` — Script riconciliazione precedente
- `correct_score_markets.json` — Dati CS mercato
- `soccer_markets_detailed.json` — Dettaglio soccer
- `.gitkeep`

### ~/simmer-docs/ — Documentazione Simmer
- `llms.txt`, `llms-full.txt` (7581 righe), `skill.md`
- `FASE2_ANALISI.md`

### ~/simmer-venv/ — Virtualenv Python con simmer-sdk 0.27.3

### ~/set-simmer-key.sh, ~/simmer-mcp-wrapper.sh — Script gestione chiave API
### ~/.simmer/secrets.env (600 perms) — Chiave SIMMER_API_KEY cifrata

### ~/simmer-audit/phase-4-bis/REPORT.md — Rapporto Fase 4 BIS

---

## 2. STATO PROCESSI E POSIZIONI SIM

**Verifica richiesta: nessun processo attivo, tutte le posizioni SIM chiuse.**

- Ultima verifica nota: "System state verified: no active processes, 55 skills installed, no gateway errors"
- Portfolio: pulito, posizioni chiuse, balance ~9.999,45 $SIM
- Nessun test di trading in corso
- `SIMMER_MCP_ALLOW_LIVE=false` enforced
- Trading Paused=true (postura di sicurezza mantenuta)

---

## 3. STATO GITHUB — SIMMER MASTER

### Repository

| Campo | Valore |
|-------|--------|
| **URL** | https://github.com/zarbopiero963-droid/SIMMER-MASTER |
| **Visibilità** | Privato |
| **Branch** | master |
| **Stato** | COMPLETATO — Push riuscito |

### Struttura

```
SIMMER-MASTER/
├── src/              # Source code
├── mcp/              # MCP server
├── sdk/              # Python SDK
├── rest/             # REST API
├── execution/        # Orchestration
├── risk/             # Risk analysis
├── markets/          # Market data
├── tests/            # Test suites
├── benchmarks/       # Performance
├── automation/       # Automation scripts
├── audit/            # Audit reports (Fasi 4-5b)
├── docs/             # Documentation, memory
├── config/           # Configuration
└── .github/workflows/  # CI/CD
```

### File nel Repository

- `README.md`, `ROADMAP.md`, `PROJECT_STATE.md`, `CHANGELOG.md`, `SECURITY.md`
- `audit/phase-4/`, `audit/phase-4-bis/`, `audit/phase-5/`, `audit/phase-5a/`, `audit/phase-5b/`
- `docs/` — llms-full.txt, skill.md, workspace files
- `config/set-simmer-key.sh`, `config/simmer-mcp-wrapper.sh`
- `~/.simmer/secrets.env` (600 perms) — **MAI** nel repo pubblico

### Credenziali e Sicurezza

- `~/.simmer/secrets.env` contiene la chiave API reale: **NON** caricato su GitHub
- `.gitignore` esclude `*.env`, `secrets.env`, chiavi API
- `simmer-mcp-wrapper.sh` sourcing secrets.env — sicuro se secrets.env non nel repo
- Token GitHub in `~/.config/gh/hosts.yml` (locale, non nel repo)

---

## 3. FASE 0B — GOOGLE DRIVE

### Stato: **SOPRESSA** (non più obbligatoria)

**Motivo:** Google Drive non è più un requisito obbligatorio. L'archivio ufficiale è GitHub.

**Cosa fare:**  
- Eliminare script di setup Google Drive (se esistono)  
- Eliminare riferimenti a Google Drive nel README, ROADMAP e PROJECT_STATE  
- Mantenere solo GitHub come archivio ufficiale

---

## 4. FASE 0C — DOCUMENTAZIONE UFFICIALE SIMMER

### Stato attuale: **IN CORSO**

- Acquisizione documentazione ufficiale da `docs.simmer.markets`
- Attività in corso: lettura, catalogazione, validazione
- Stata di acquisizione: PARZIALE (in corso)
- Priorità: completare l'acquisizione prima di procedere a Fase 0D

---

## 5. NOTA SICUREZZA

- `~/.simmer/secrets.env` contiene la chiave API reale: **NON** caricato su GitHub  
- `.gitignore` esclude `*.env`, `secrets.env`, chiavi API  
- `simmer-mcp-wrapper.sh` sourcing secrets.env — sicuro se secrets.env non nel repo  
- Token GitHub in `~/.config/gh/hosts.yml` (locale, non nel repo)  
- **Tutte le modifiche documentate sono state applicate e salvate**  

---

## 6. CHECKPOINT SALVATO

**Tutte le modifiche documentate sono state applicate e salvate.**  
**GitHub repository `fix/matrix-review-v1` è pronto per la revisione.**  
**Non è stata creata alcuna MASTER ISSUE.**  
**Attività terminata — il modello OpenRouter può essere configurato.**

---
*Stato aggiornato: 2026-12-02 19:03 UTC. Tutti i file di sistema aggiornati e sincronizzati.*