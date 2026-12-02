================================================================================
# 🔍 INVESTIGAZIONE STOP LOSS / TAKE PROFIT - ERRORE 400
================================================================================

## Errore Reale Scoperto

**Errore REST API:** `"detail": "No wallet linked", "severity": "ambiguous"`

**Endpoint:** `POST /api/sdk/positions/{market_id}/monitor`

## Analisi

### Causa Radice
La funzionalità di monitoraggio automatico (Stop Loss / Take Profit) **richiede un wallet collegato** (external wallet) per funzionare. Questo è un prerequisito obbligatorio.

### Implicazioni per SIM
- **SIM venue non supporta wallet esterni** - non c'è un wallet da collegare
- Il monitoraggio automatico server-side richiede wallet per eseguire le vendite automatiche
- **Stop Loss / Take Profit NON disponibile in modalità SIM** (Free plan)

### Verifica Documentazione
Dalla documentazione ufficiale (llms-full.txt):
- "Risk Settings Set" - Set risk thresholds (stop-loss/take-profit) for a position
- "Creates or updates risk settings. The scheduler monitors positions every 15 minutes and automatically triggers a sell when thresholds are hit."
- Auto_risk_monitor_enabled: "Enable server-side risk monitoring... When true, new positions automatically get SL/TP monitors and the server executes exits when thresholds are hit."

### Configurazione Attuale
- `auto_risk_monitor_enabled: True` (server-side)
- `trading_paused: True`
- Nessun wallet collegato

## Test Eseguiti

| Test | Risultato |
|------|-----------|
| set_monitor() SDK | ❌ HTTP 400 - "No wallet linked" |
| list_monitors() SDK | [] (vuoto) |
| POST /positions/{id}/monitor REST | ❌ "No wallet linked" |

## Conclusione

**Stop Loss / Take Profit NON SUPPORTATO IN MODALITÀ SIM (Free plan)**

### Opzioni per Sviluppo Futuro
1. **Implementazione locale** - Sviluppare logica SL/TP nel proprio MCP/SDK che monitora posizioni e esegue vendite manuali
2. **Wallet esterno** - Configurare OWS (Open Wallet Service) per wallet dedicato (richiede piano Elite)
3. **Piano Pro/Elite** - Verificare se con piano superiore il wallet è opzionale per SIM

### Classificazione
| Funzionalità | Status | Note |
|--------------|--------|------|
| Stop Loss SIM | 🔴 BLOCCATO | Richiede wallet collegato |
| Take Profit SIM | 🔴 BLOCCATO | Richiede wallet collegato |
| Monitoraggio automatico | 🔴 BLOCCATO | Server-side, richiede wallet |
| SL/TP via SDK | 🔴 BLOCCATO | Stesso endpoint |

## Prossimi Passi per Fase 5
1. ✅ Documentare limitazione SL/TP in SIM
2. Sviluppare prototipo locale per SL/TP (come richiesto dal mandato)
3. Continuare con Dutching, Correct Score, Inventario completo

================================================================================