# VERIFICA SICUREZZA - FASE 5

## CONFIGURAZIONE SICUREZZA
- SIMMER_MCP_ALLOW_LIVE=false (verificato openclaw.json)
- maxConcurrent=1 (verificato)
- Trading Paused=true (verificato SDK)
- SDK Real Trading=false (verificato SDK)
- Wallet reale: nessuno collegato

## FAIL-CLOSED TEST
Deve rifiutare qualsiasi operazione su venue != SIM
Deve rifiutare operazioni se Trading Paused = True
