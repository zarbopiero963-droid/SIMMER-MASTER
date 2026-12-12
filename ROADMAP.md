# ROADMAP.md — SIMMER MASTER

## Roadmap del Progetto

> **Aggiornamento permanente (2026-12-02 19:03 UTC):** Google Drive **NON** è più un requisito obbligatorio. Il repository privato GitHub `zarbopiero963-droid/SIMMER-MASTER` è l'**archivio ufficiale unico** per documentazione originale Simmer, traduzione italiana, API Reference, Python SDK, MCP Reference, schemi JSON/OpenAPI, Matrice MASTER, Manifest SHA-256, report di audit, codice sorgente, test, benchmark, roadmap, Issue e Pull Request. La documentazione originale è conservata rispettando le licenze applicabili. PrimeClaws rimane l'ambiente di sviluppo ed esecuzione.

### Fasi Completate

| Fase | Descrizione | Stato |
|------|-------------|-------|
| Bootstrap | Creazione IDENTITY.md, USER.md, TOOLS.md; eliminazione BOOTSTRAP.md | ✅ |
| Audit tecnico | Verifica CPU/RAM/disk/swap/permessi | ✅ |
| Installazione | pip, venv, simmer-sdk 0.27.3, simmer-mcp 3.5.13 | ✅ |
| Sicurezza | SIMMER_API_KEY in ~/.simmer/secrets.env (600), SIMMER_MCP_ALLOW_LIVE=false | ✅ |
| Fase 4 | Trading SIM: BUY YES/NO, Cashout 25/50/100%, SL/TP bloccato | ✅ |
| Fase 4 BIS | Correzione audit incompleto | ✅ |
| Fase 5 | Dutching parziale, order types, batch assente | ✅ |
| Fase 5a | Market inventory: 580 mercati totali | ✅ |
| Fase 5A BIS + 5B | Riconciliazione inventario (137 soccer reali) + analisi Correct Score | ✅ |
| Fase 0A — GitHub | Repository privato SIMMER-MASTER creato e pushato | ✅ |

### Fase Attuale

| Fase | Descrizione | Stato |
|------|-------------|-------|
| Fase 0B — Google Drive | **Soppressa** — non più obbligatoria | ❌ Soppressa |
| Fase 0C — Documentazione Ufficiale Simmer | Acquisizione in corso | 🔄 In corso |
| Fase 0D — Traduzione Documentazione Italiana | Da avviare dopo 0C | ⏸️ In attesa |

### Fasi Future (Mandato Permanente)

| Fase | Descrizione | Stato | Note |
|------|-------------|-------|------|
| Fase 0C | Documentazione Ufficiale Simmer | 🔄 In corso | Acquisizione da docs.simmer.markets |
| Fase 0D | Traduzione Documentazione Italiana | ⏸️ In attesa | Dopo completamento 0C |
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

Per PR-09 e PR-10, la tranche R33 verifica offline il limite BUY comprensivo di commissioni e rifiuta i conteggi di registro mancanti o duplicati. Rimane aperto il collegamento della verifica al riscontro contabile autentico.

PR #90 in corso. Il controllo automatico delle quote dopo il POST richiede ancora una prova autentica con registro completo, commissioni osservate e P&L verificabile.
