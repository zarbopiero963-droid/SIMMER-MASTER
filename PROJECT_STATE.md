# PROJECT_STATE.md — SIMMER MASTER

**Ultimo aggiornamento:** 2026-12-02 18:07 UTC  
**Stato:** Fase 0B — Google Drive Setup in corso  
**Sessione:** webchat | canale: diretto | modello: primeclaws/minimax-m2.5

---

## 0. MANDATO AGGIUNTIVO PERMANENTE

### Obiettivo: MCP Universale SIMMER MASTER

Il progetto SIMMER MASTER evolve in un server MCP personalizzato, universale e indipendente.

| Campo | Valore |
|-------|--------|
| **Repository Ufficiale** | https://github.com/zarbopiero963-droid/SIMMER-MASTER |
| **Architettura** | MCP STDIO + Streamable HTTP + REST API + WebSocket |
| **Client Supportati** | ChatGPT, Claude, Codex, Cursor, VS Code, OpenClaw, Hermes, ... |
| **Protocolli** | MCP, REST, WebSocket, SDK Python |
| **Funzionalità MCP** | Ricerca mercati, inventario, trading YES/NO, cashout, dutching, batch, SL/TP, portafoglio, P&L, ... |
| **Deployment** | PrimeClaws VPS → GitHub → Riproducibile su qualsiasi ambiente |

### Roadmap Mandato

| Fase | Descrizione | Stato |
|------|-------------|-------|
| 0A | GitHub Repository Setup | ✅ Completato |
| 0B | Google Drive Setup | 🔄 In corso |
| 0C | Documentazione Ufficiale Simmer | ⏸️ Bloccata (attende approvazione) |
| 0D | Traduzione Documentazione Italiana | ⏸️ Bloccata (attende approvazione) |
| 1-5 | Audit Completati | ✅ Completato |
| 6 | MCP Universale - Sviluppo | ⏸️ Da iniziare dopo Fase 0 |
| 7 | PrimeClaws Deployment | ⏸️ Da iniziare |
| 8 | Sicurezza MCP Remoto | ⏸️ Da implementare |
| 9 | CI/CD Pipeline | ⏸️ Da implementare |

### Regole Permanenti

- ✅ Modalità SIM-only (nessun denaro reale)
- ✅ Nessun wallet, deposito, upgrade
- ✅ Nessuna integrazione Telegram
- ✅ Nessun motore di pronostici
- ✅ Single concurrent operation
- ✅ Rispondere sempre in italiano
- ❌ Non iniziare Fase 6 prima di completare Fase 0
- ❌ Non acquisire documentazione ufficiale prima di Fase 0C
- ❌ Non tradurre prima di Fase 0D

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

## 3. RISULTATI VERIFICATI

### Trading SIM (solo lettura/dry-run, nessun denaro reale)
| Test | Esito | Note |
|------|-------|------|
| BUY YES | PASS | 10 SIM, latency 8-10s |
| BUY NO | PASS | Dopo cooldown, 10 SIM |
| Cashout 25% | PASS | 5.32s, 467 shares NO |
| Cashout 50% | PASS | 5.66s, 701 shares NO |
| Cashout 100% | PASS | 5.03s, balance restored 10.000 SIM |
| SL/TP set_monitor() | BLOCKED | HTTP 400 "No wallet linked" — permanente SIM |
| Market inventory | PASS | 580 mercati, >50 limite |
| Security fail-closed | PASS | polymarket rifiutato senza live mode |
| Dutching | PARTIAL | Cashout ok, full dutching bloccato rate limit 120s |
| Order types GTC | PASS | con allow_rebuy=True |
| Order types GTD/FAK/FOK | BLOCKED | Rate limit 1 YES/120s per mercato |
| Batch trading | BLOCKED | Nessun metodo batch_* in SDK |

### Market Inventory (FASE 5A BIS)
| Metrica | Valore |
|---------|--------|
| Mercati totali | 580 |
| Soccer reali (riclassificati) | 137 |
| Football JSON originale | 202 (falsi positivi inclusi) |
| American Football | 28 |
| Basketball | 27 |
| Esports | 21 |
| Tennis | 6 |
| Politics | 132 |
| Crypto/Tech | 49 |
| Entertainment | 9 |
| Weather | 3 |
| Other | 168 |
| Mercati LIVE | 0 |
| Mercati PRE-MATCH | 580 |
| Venue import | polymarket, kalshi |

### Campionati Rilevati (Soccer)
- Premier League (Inghilterra)
- La Liga (Spagna)
- Serie A (Italia)
- UEFA Champions League (Europa)
- UEFA Europa League (Europa)

### FASE 5B — Correct Score (risultato critico)
| Mercato | Tipo reale | Dato chiave |
|---------|-----------|-------------|
| Chelsea vs Crystal Palace | Moneyline YES/NO | YES 0.6050, NO 0.3950, 2026-12-02 |
| Man City vs Leeds | Moneyline YES/NO | YES 0.5850, NO 0.4150, 2026-12-02 |
| Barcelona vs Atletico Madrid | Moneyline YES/NO | YES 0.6950, NO 0.3050, 2026-12-02 |
| Liverpool vs (tbd) | Moneyline YES/NO | data 2026-12-02 |
| SS Lazio vs Atalanta | Moneyline YES/NO | YES 0.4850, NO 0.5150, 2026-12-06 |

**Nessuno è un mercato Correct Score tradizionale (1-0, 2-0, ecc.). Tutti sono mercati binari "squadra vince".**  
Spread e liquidità non disponibili via SDK 0.27.3.

---

## 4. DISCREPANZE RILEVATE

| # | Discrepanza | Spiegazione |
|---|------------|-------------|
| 1 | 114 vs 202 vs 137 soccer | 202 include falsi positivi (NFL, NBA, esports, tennis). 137 sono i veri soccer dopo riclassificazione. |
| 2 | Mercati "correct_score" non sono CS tradizionali | Sono Moneyline binari YES/NO, non esiti 1-0/2-0. |
| 3 | Spread/liquidità mancanti | SDK 0.27.3 non espone book depth/spread. |
| 4 | SL/TP bloccato | set_monitor() richiede wallet esterno, non disponibile in SIM. |
| 5 | Batch trading mancante | Nessun metodo batch_* in SDK Python. |
| 6 | GTD/FAK/FOK rate-limited | 1 YES trade/120s per mercato (Free plan). |
| 7 | Over/Under, BTTS, Handicap, Corners, Cards | Non emersi nei 580 mercati analizzati. Non è possibile dichiararli assenti senza catalogo completo. |

---

## 5. FUNZIONALITÀ ANCORA DA COLLAUDARE (OPZIONALI)

1. Reset portfolio a esattamente 10.000 SIM (attualmente ~9.999,45 SIM)
2. Inventario mercato completo oltre 580 (paginazione oltre 500)
3. Logica SL/TP locale (monitoraggio Python + sell manuale)
4. Custom Simmer MCP combinando ufficiale MCP + Python SDK + REST API
5. Verifica Over/Under, BTTS, Handicap, Corners, Cards su catalogo completo
6. Import ufficiale endpoint (se esiste oltre a polymarket/kalshi)

---

## 7. STATO PROCESSI E POSIZIONI SIM

**Verifica richiesta: nessun processo attivo, tutte le posizioni SIM chiuse.**

- Ultima verifica nota: "System state verified: no active processes, 55 skills installed, no gateway errors"
- Portfolio: pulito, posizioni chiuse, balance ~9.999,45 $SIM
- Nessun test di trading in corso
- `SIMMER_MCP_ALLOW_LIVE=false` enforced
- Trading Paused=true (postura di sicurezza mantenuta)

---

## 7. GITHUB — SIMMER MASTER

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

## 8. NOTA SICUREZZA

- `~/.simmer/secrets.env` contiene la chiave API reale: **NON caricato su GitHub**
- `.gitignore` esclude `*.env`, `secrets.env`, chiavi API
- `simmer-mcp-wrapper.sh` sourcing secrets.env — sicuro se secrets.env non nel repo
- Token GitHub in `~/.config/gh/hosts.yml` (locale, non nel repo)

---

## 8. MEMORIA PERSISTENTE (MEMORY.md)

I risultati sono registrati in:
- `MEMORY.md` (workspace principale)
- `memory/2026-12-02.md` (log giornaliero)
- `PROJECT_STATE.md` (questo file)

---

## 9. FASE 0B — GOOGLE DRIVE

### Stato: IN CORSO

**Obiettivo:** Creare repository documentale permanente su Google Drive con struttura organizzata per fasi.

#### Struttura Richiesta

```
SIMMER MASTER DOCUMENTATION/
├── 00_MASTER_INDEX/           # Indice generale
├── 01_OFFICIAL_DOCUMENTATION/ # Doc ufficiale Simmer
├── 02_DOCUMENTAZIONE_ITALIANA/# Traduzioni italiane
├── 03_MCP/                    # Configurazione MCP
├── 04_SDK_PYTHON/             # SDK e script Python
├── 05_REST_API/               # API REST
├── 06_MARKETS/                # Inventario mercati
├── 07_TRADING/                # Log e risultati trading
├── 08_RISK_MANAGEMENT/        # Gestione rischio
├── 09_SECURITY/               # Sicurezza
├── 10_BENCHMARK/              # Benchmark
├── 11_AUDIT_REPORTS/          # Report audit
├── 12_CHECKPOINTS/            # Checkpoint
└── 13_MANIFEST/               # Manifest SHA-256
```

#### Script di Setup

- `google_drive_setup.py` — Script Python per autenticazione e upload
- `GOOGLE_DRIVE_SETUP_GUIDE.md` — Guida completa per l'utente
- `SETUP_GOOGLE_DRIVE.md` — Guida semplificata

#### Cosa Fare

1. **Utente:** Configurare Google Cloud Console + OAuth 2.0
2. **Utente:** Autorizzare l'applicazione tramite browser
3. **Script:** Creare struttura cartelle su Google Drive
4. **Script:** Calcolare SHA-256 per ogni file
5. **Script:** Caricare file di documentazione
6. **Script:** Generare MANIFEST.md con hash e dimensioni
7. **Script:** Verificare rilettura remota dei file caricati

#### Output Atteso

| Output | Descrizione |
|--------|-------------|
| URL cartella Google Drive | URL del root folder "SIMMER MASTER DOCUMENTATION" |
| Numero sottocartelle | 14 cartelle (00-13) |
| Numero file caricati | X file di documentazione |
| Dimensione totale | Somma byte di tutti i file |
| Manifest SHA-256 | Hash del file MANIFEST.md |
| Verifica rilettura | Conferma lettura remota dei file |

#### Sicurezza

- Nessuna credenziale esposta su GitHub
- Nessuna chiave API nel MANIFEST.md
- Tutti i file rimangono locali sulla VPS
- Autenticazione tramite OAuth 2.0 standard Google

#### Prossimi Passi

- **Fase 0C:** Acquisizione documentazione ufficiale Simmer
- **Fase 0D:** Traduzione documentazione in italiano
- **Fase 0E:** Implementazione MCP personalizzato

---

## 10. NUOVA SESSIONE — CONFERMA

**✅ È possibile aprire una nuova sessione senza perdere il lavoro.**

Motivi:
- Tutti i risultati sono salvati su disco in `~/simmer-audit/` e `~/simmer-docs/`
- `PROJECT_STATE.md` contiene lo stato completo del progetto
- `MEMORY.md` e `memory/2026-12-02.md` contengono la continuità operativa
- Nessun processo in esecuzione da preservare
- Chiave API in `~/.simmer/secrets.env` (persistente, 600 perms)
- **Repository GitHub SIMMER-MASTER creato e pushato**

### Prima azione consigliata in nuova sessione
Leggere `PROJECT_STATE.md` e `MEMORY.md` per ripristinare il contesto, poi eventualmente procedere con le funzionalità opzionali da collaudare (sezione 7).

---
*Stato aggiornato: 2026-12-02 18:00 UTC. Repository GitHub completato e pushato.*