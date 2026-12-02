# MEMORY.md — Memoria a Lungo Termine di Atlas

## Identità
- **Nome:** Atlas ⚙️
- **Tipo:** Agente IA tecnico e sviluppatore software
- **Lingua:** Italiano
- **Creato:** 2026-12-02

## Ambiente
- **Host:** fixed-npm (VPS)
- **OS:** Linux 6.8.0-111-generic (x64)
- **OpenClaw:** 2026.4.23 (commit a979721)
- **Node.js:** v22.23.5, npm 10.9.9
- **Python:** 3.12.3 + venv ~/simmer-venv
- **Modello attivo:** primeclaws/minimax-m2.5 (FREE)
- **Workspace:** /home/primeclaws_com/.openclaw/workspace
- **Swap:** 2GB /swapfile (persistente)

## Progetto SIMMER MASTER — Stato: COMPLETO

### Fasi completate
1. **Bootstrap** — IDENTITY.md, USER.md, TOOLS.md creati, BOOTSTRAP.md eliminato
2. **Audit tecnico** — CPU/RAM/disk/swap/permessi verificati
3. **Installazione** — python3-pip, venv, simmer-sdk 0.27.3, simmer-mcp 3.5.13
4. **Sicurezza** — SIMMER_API_KEY in ~/.simmer/secrets.env (600), SIMMER_MCP_ALLOW_LIVE=false
5. **Fase 4** — Trading SIM testato: BUY YES/NO, Cashout 25/50/100%, SL/TP bloccato
6. **Fase 4 BIS** — Correzione audit incompleto
7. **Fase 5** — Dutching parziale, order types, batch assente
8. **Fase 5a** — Market inventory: 580 mercati totali
9. **Fase 5A BIS + 5B** — Riconciliazione inventario (137 soccer reali) + analisi Correct Score

### Risultati chiave
- **580 mercati** totali accessibili (superato limite 50)
- **137 soccer reali** (riclassificati da 202 "football" con falsi positivi)
- **5 mercati "correct_score"** analizzati: sono Moneyline binari, non CS tradizionali
- **SL/TP bloccato** permanentemente in SIM (richiede wallet esterno)
- **Batch trading assente** nel SDK Python
- **GTD/FAK/FOK rate-limited** (1 trade/120s per mercato)

### Artefatti principali
- `~/simmer-audit/phase-4/` — Report Fase 4
- `~/simmer-audit/phase-4-bis/` — Report Fase 4 BIS
- `~/simmer-audit/phase-5/` — Report Fase 5
- `~/simmer-audit/phase-5a/` — Inventario mercato (580 mercati)
- `~/simmer-audit/phase-5b/` — Riconciliazione 5A BIS + Analisi 5B
- `~/simmer-docs/` — Documentazione Simmer (llms-full.txt, skill.md)
- `PROJECT_STATE.md` — Stato completo progetto
- `memory/2026-12-02.md` — Log giornaliero

### Credenziali e sicurezza
- **SIMMER_API_KEY:** in ~/.simmer/secrets.env (600 perms), MAI in repo pubblici
- **Test Agent ID:** 855336ad-0bec-4e5f-b92f-3ca0336b75a7
- **Budget:** max 100 SIM per collaudo (1% di 10.000)
- **Trading Paused:** true (dopo completamento audit)

### Prossimi passi (opzionali)
1. Reset portfolio a 10.000 SIM esatti
2. Completare inventario oltre 580 mercati
3. Implementare SL/TP locale (monitoraggio Python)
4. Custom MCP combinando ufficiale + SDK + REST API
5. Verificare Over/Under, BTTS, Handicap, Corners, Cards
6. Trasferimento progetto su GitHub/Google Drive

## Preferenze operative
- Rispondere sempre in italiano
- Eseguire autonomamente operazioni di sola lettura
- Richiedere conferma per operazioni distruttive/finanziarie
- Non esporre credenziali
- Modalità SIM/Dry-run enforced
- Single concurrent operation

## Note tecniche
- pip installato via apt (python3-pip)
- Docker/Chromium/uv NON installati
- 55 skills installate in OpenClaw
- Nessun canale Telegram configurato
- Heartbeat disabilitato

---
*Ultimo aggiornamento: 2026-12-02 17:50 UTC*