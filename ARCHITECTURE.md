# ARCHITECTURE.md — SIMMER MASTER MCP Universale

## Obiettivo Architetturale

Realizzare un server MCP personalizzato, universale, completo e indipendente da OpenClaw.

## Requisiti Principali

### Client Supportati

| Client | Protocollo | Stato |
|--------|-----------|-------|
| ChatGPT | MCP STDIO | Da testare |
| ChatGPT Work | MCP STDIO | Da testare |
| Codex | MCP STDIO | Da testare |
| Claude | MCP STDIO | Da testare |
| Claude Code | MCP STDIO | Da testare |
| OpenClaw | MCP STDIO | Da testare |
| Hermes Agent | MCP STDIO | Da testare |
| Cursor | MCP STDIO | Da testare |
| VS Code | MCP STDIO | Da testare |

### Protocolli di Comunicazione

| Protocollo | Utilizzo | Stato |
|------------|----------|-------|
| MCP STDIO | Utilizzo locale | Da implementare |
| MCP Streamable HTTP | Connessioni remote | Da implementare |
| SSE | Legacy, solo se necessario | Opzionale |
| REST API | Proprietaria | Da implementare |
| WebSocket | Aggiornamenti ed eventi | Da implementare |
| SDK Python | Proprietario | Da implementare |

### Integrazione Simmer

| Componente | Stato |
|------------|-------|
| MCP ufficiale Simmer | Disponibile (non ancora integrato) |
| SDK Python ufficiale | Disponibile (0.27.3) |
| REST API ufficiale | Da integrare |
| WebSocket ufficiali | Da verificare |
| Funzionalità proprietarie | Da sviluppare |

### Funzionalità del MCP Personalizzato

| Funzionalità | Tipo | Stato |
|-------------|------|-------|
| Ricerca partite e mercati | Nativa/Propietaria | Da implementare |
| Inventario completo | Nativa | Da implementare |
| Nazioni e campionati | Nativa | Da implementare |
| PRE-MATCH / LIVE | Nativa | Da implementare |
| Correct Score | Nativa | Da implementare |
| Acquisto YES/NO | Nativa | Da implementare |
| Vendita parziale/totale | Nativa | Da implementare |
| Stake personalizzato | Nativa | Da implementare |
| Cashout parziale/totale | Nativa | Da implementare |
| Dutching | Nativa | Da implementare |
| Posizioni multiple | Nativa | Da implementare |
| Batch trading | Nativa | Da implementare |
| Market Order | Nativa | Da implementare |
| Limit Order | Nativa | Da implementare |
| FAK, FOK, GTC, GTD | Nativa | Da implementare |
| Stop Loss | Nativa | Da implementare |
| Take Profit | Nativa | Da implementare |
| Gestione ordini | Nativa | Da implementare |
| Cancellazione ordini | Nativa | Da implementare |
| Gestione esposizione | Nativa | Da implementare |
| Monitoraggio portafoglio | Nativa | Da implementare |
| P&L | Nativa | Da implementare |
| Commissioni | Nativa | Da implementare |
| Slippage | Nativa | Da implementare |
| Gestione liquidità | Nativa | Da implementare |
| Monitoraggio latenza | Nativa | Da implementare |
| Automazioni personalizzate | Nativa | Da implementare |
| Recovery dopo interruzioni | Nativa | Da implementare |

### Archiviazione Ufficiale Documentazione

> **Aggiornamento permanente:** Google Drive **NON** è più un requisito obbligatorio. Il repository privato GitHub `zarbopiero963-droid/SIMMER-MASTER` è l'**archivio ufficiale unico** per:

- Documentazione originale Simmer
- Traduzione integrale italiana
- API Reference
- Python SDK
- MCP Reference
- Schemi JSON e OpenAPI
- Matrice MASTER
- Manifest SHA-256
- Report di audit
- Codice sorgente, test e benchmark
- Roadmap, Issue e Pull Request

> **Regola:** La documentazione originale è conservata rispettando le licenze applicabili. PrimeClaws rimane l'ambiente di sviluppo ed esecuzione.

---

## Deployment su PrimeClaws

| Componente | Descrizione |
|------------|-------------|
| Installazione | Riproducibile da repository GitHub |
| Ambiente Python | Isolato (venv) |
| Dipendenze | Versioni bloccate (requirements.txt) |
| Script installazione | Da creare |
| Script aggiornamento | Da creare |
| Configurazione persistente | Da creare |
| Servizio systemd | Da creare |
| Avvio automatico | Dopo riavvio |
| Health check | Da implementare |
| Watchdog | Da implementare |
| Log persistenti | Da implementare |
| Backup | Da implementare |
| Recovery | Da implementare |
| Rollback | Alla versione precedente |

### Sicurezza MCP Remoto

| Componente | Descrizione |
|------------|-------------|
| HTTPS | Endpoint sicuro |
| Autenticazione | Conforme ai client supportati |
| Autorizzazioni | Granulari |
| Separazione | Lettura / Simulazione / Esecuzione |
| Rate limiting | Da implementare |
| Audit log | Da implementare |
| Idempotenza | Da implementare |
| Protezione ordini duplicati | Da implementare |
| Kill switch | Da implementare |
| Gestione segrete | Chiavi sul server, non trasmesse ai client |
| Revoca accessi | Da implementare |
| Fail-closed | Sempre attivo |

### CI/CD Pipeline

| Componente | Descrizione |
|------------|-------------|
| Test unitari | Da implementare |
| Test integrazione | Da implementare |
| Test MCP | Da implementare |
| Test SDK | Da implementare |
| Test REST | Da implementare |
| Test sicurezza | Da implementare |
| Scansione segreti | Da implementare |
| Scansione dipendenze | Da implementare |
| Test regressione | Da implementare |
| Test portabilità | Da implementare |
| Benchmark | Da implementare |
| Validazione configurazioni | Da implementare |
| Build release | Da implementare |

### Regole Permanenti

- Nessuna chiave API nel repository GitHub
- Nessuna credenziale nei report o checkpoint
- Credenziali Simmer solo sul server
- Nessun denaro reale (modalità SIM-only)
- Nessun wallet
- Nessun deposito
- Nessun reset portafoglio
- Nessun upgrade non collaudato

---
*Architettura definita per SIMMER MASTER - Fase 0B*