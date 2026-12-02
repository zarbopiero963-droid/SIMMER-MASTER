# ROADMAP.md — SIMMER MASTER

## Roadmap del Progetto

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

### Fase Attuale

| Fase | Descrizione | Stato |
|------|-------------|-------|
| Fase 0A — GitHub | Salvare tutto il codice su GitHub privato SIMMER-MASTER | 🔄 IN CORSO |

### Prossimi Passi (Opzionali)

1. Reset portfolio a esattamente 10.000 SIM
2. Completare inventario mercato oltre 580 (paginazione oltre 500)
3. Implementare logica SL/TP locale (monitoraggio Python + sell manuale)
4. Custom Simmer MCP (ufficiale + Python SDK + REST API)
5. Verifica Over/Under, BTTS, Handicap, Corners, Cards su catalogo completo
6. Trasferimento progetto su Google Drive

### Credenziali e Sicurezza

- **SIMMER_API_KEY:** in ~/.simmer/secrets.env (600 perms) — MAI in repo pubblici
- **Test Agent ID:** 855336ad-0bec-4e5f-b92f-3ca0336b75a7
- **Budget:** max 100 SIM per collaudo (1% di 10.000)
- **Trading Paused:** true
