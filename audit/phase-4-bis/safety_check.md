# VERIFICA SICUREZZA - FASE 4 BIS

## CONFIGURAZIONE SICUREZZA
- SIMMER_MCP_ALLOW_LIVE: false (verificato openclaw.json)
- maxConcurrent: 1 (verificato)
- Trading Paused: True (da verificare via SDK)
- SDK Real Trading: False (da verificare via SDK)
- Wallet reale: nessuno collegato

## FAIL-CLOSED TEST
Deve rifiutare qualsiasi operazione su venue != SIM
Deve rifiutare operazioni se Trading Paused = True
