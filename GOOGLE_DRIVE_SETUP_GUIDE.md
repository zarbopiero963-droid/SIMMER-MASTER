# Google Drive Setup Guide for SIMMER MASTER

## Fase 0B: Collegamento Google Drive

### Prerequisiti

1. **Google Cloud Console** accesso
2. **OAuth 2.0 Client ID** configurato
3. **Python gspread** library installata

### Procedura di Autorizzazione Sicura

#### Passo 1: Configurazione Google Cloud Console

1. Vai su [Google Cloud Console](https://console.cloud.google.com/)
2. Seleziona il tuo progetto o creane uno nuovo
3. Attiva l'API **Google Drive API**
4. Vai su **Credentials** → **Create Credentials** → **OAuth client ID**
5. Scegli **Desktop app** come tipo
6. Scarica il file JSON e salvalo come `~/.config/gspread/credentials.json`

#### Passo 2: Autenticazione Locale

1. Esegui il setup script:
   ```bash
   cd /home/primeclaws_com/.openclaw/workspace/SIMMER-MASTER
   python3 google_drive_setup.py
   ```

2. Si aprirà una finestra del browser per l'accesso a Google
3. Autorizza l'applicazione ad accedere al tuo Google Drive
4. Riceverai un codice di autorizzazione da copiare

#### Passo 3: Verifica Connessione

1. Dopo l'autenticazione, lo script creerà la struttura cartelle
2. Conferma la creazione cartelle nella console

### Struttura Cartelle Richieste

```
SIMMER MASTER DOCUMENTATION/
├── 00_MASTER_INDEX/          # Indice master dei documenti
├── 01_OFFICIAL_DOCUMENTATION/  # Documentazione ufficiale Simmer
├── 02_DOCUMENTAZIONE_ITALIANA/ # Documentazione tradotta in italiano
├── 03_MCP/                  # Configurazione MCP personalizzato
├── 04_SDK_PYTHON/           # SDK Python e script
├── 05_REST_API/             # API REST endpoints
├── 06_MARKETS/              # Inventario mercati
├── 07_TRADING/              # Log e risultati trading
├── 08_RISK_MANAGEMENT/      # Analisi rischio esposizione
├── 09_SECURITY/             # Security reports e manifest
├── 10_BENCHMARK/            # Benchmark e performance
├── 11_AUDIT_REPORTS/        # Report audit completi
├── 12_CHECKPOINTS/          # Checkpoint di stato
└── 13_MANIFEST/             # Manifest SHA-256
```

### File da Caricare (Priorità)

#### Alta Priorità (Subfolder 00-02)
- README.md, ROADMAP.md, PROJECT_STATE.md
- CHANGELOG.md, SECURITY.md
- MEMORY.md, ARCHITECTURE.md

#### Media Priorità (Subfolder 03-07)
- Documentazione Simmer ufficiale (llms-full.txt, skill.md)
- Report audit (phase-4, phase-4-bis, phase-5, phase-5a, phase-5b)
- Inventario mercati CSV
- Script Python e configurazioni

#### Bassa Priorità (Subfolder 08-13)
- Benchmark e performance data
- Manifest SHA-256
- Checkpoint di stato
- File vari

### Upload Script (Dopo Autorizzazione)

Una volta autorizzato, eseguire:

```bash
cd /home/primeclaws_com/.openclaw/workspace/SIMMER-MASTER
python3 google_drive_setup.py
```

Lo script eseguirà:
1. ✅ Creazione struttura cartelle su Google Drive
2. ✅ Calcolo SHA-256 per ogni file
3. ✅ Upload dei file di documentazione
4. ✅ Generazione MANIFEST.md con hash e dimensioni
5. ✅ Verifica rilettura remota dei file caricati

### Output Atteso

Al termine dello script riceverai:

| Output | Descrizione |
|--------|-------------|
| **URL cartella Google Drive** | URL del root folder "SIMMER MASTER DOCUMENTATION" |
| **Numero sottocartelle** | 14 cartelle (00-13) |
| **Numero file caricati** | X file di documentazione (es. 34 files) |
| **Dimensione totale** | Somma byte di tutti i file caricati |
| **Manifest SHA-256** | Hash del file MANIFEST.md |
| **Verifica rilettura** | Conferma lettura remota successfull |

### Sicurezza

- **Nessuna credenziale** scritta nei file caricati
- **Nessuna chiave API** esposta su Google Drive
- **Manifest** contiene solo hash SHA-256 e dimensioni, non chiavi
- I file originali rimangono invariati sulla VPS

### Risoluzione Problemi

| Problema | Soluzione |
|----------|-----------|
| Errore "invalid credential" | Verifica che `~/.config/gspread/credentials.json` sia corretto |
| Errore "access not configured" | Attiva Google Drive API in Google Cloud Console |
| Errore "quota exceeded" | Ridurre il numero di file uploadati in una sessione |
| Cartella non creata | Controlla di avere il permesso di creazione cartelle |

### Prossimi Passi (Dopo Fase 0B)

- **Fase 0C:** Acquisizione documentazione ufficiale Simmer (bloccata fino a approvazione)
- **Fase 0D:** Traduzione documentazione in italiano (bloccata fino a approvazione)
- Continuare con le funzionalità del MCP personalizzato

---
*Guida creata per SIMMER MASTER - Fase 0B Google Drive Integration*