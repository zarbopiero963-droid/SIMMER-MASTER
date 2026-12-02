# Google Drive Setup - SIMMER MASTER

## Fase 0B: Configurazione Google Drive

### Struttura Cartelle Richieste

```
SIMMER MASTER DOCUMENTATION/
├── 00_MASTER_INDEX/
├── 01_OFFICIAL_DOCUMENTATION/
├── 02_DOCUMENTAZIONE_ITALIANA/
├── 03_MCP/
├── 04_SDK_PYTHON/
├── 05_REST_API/
├── 06_MARKETS/
├── 07_TRADING/
├── 08_RISK_MANAGEMENT/
├── 09_SECURITY/
├── 10_BENCHMARK/
├── 11_AUDIT_REPORTS/
├── 12_CHECKPOINTS/
└── 13_MANIFEST/
```

### Passi per l'Upload

1. **Configura Google Drive API** tramite Google Cloud Console
2. **Autorizza** l'applicazione tramite OAuth 2.0
3. **Esegui** lo script di setup:
   ```bash
   cd /home/primeclaws_com/.openclaw/workspace/SIMMER-MASTER
   python3 google_drive_setup.py
   ```
4. **Verifica** l'upload tramite Google Drive web interface
5. **Aggiorna** PROJECT_STATE.md con l'URL della cartella Google Drive

### Script di Setup (Eseguibile)

Lo script `google_drive_setup.py`:
- Crea la struttura cartelle su Google Drive
- Calcola SHA-256 per ogni file
- Carica tutti i file di documentazione
- Genera MANIFEST.md con hash e dimensioni
- Verifica l'integrità dei file caricati

### Output Atteso

- URL della cartella Google Drive (root)
- Numero di sottocartelle create
- Numero di file caricati
- Dimensione totale dei file
- SHA-256 del MANIFEST.md
- Verifica rilettura remota dei file caricati

### Sicurezza

- Nessuna credenziale esposta su GitHub
- Nessuna chiave API nel MANIFEST.md
- Tutti i file rimangono locali sulla VPS

### Prossimi Passi

- **Fase 0C:** Acquisizione documentazione ufficiale Simmer
- **Fase 0D:** Traduzione documentazione in italiano
- **Fase 0E:** Implementazione MCP personalizzato

---
*Guida completa per la Fase 0B - Google Drive Integration*