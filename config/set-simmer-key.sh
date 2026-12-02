#!/bin/bash
# Script sicuro per inserire la chiave API Simmer
# Carica da file protetto ~/.simmer/secrets.env

set -e

CONFIG_DIR="$HOME/.simmer"
CONFIG_FILE="$CONFIG_DIR/secrets.env"

echo "=== INSERIMENTO CHIAVE API SIMMER ==="
echo ""

# Crea directory se non esiste
mkdir -p "$CONFIG_DIR"

# Input sicuro
read -p "Inserisci la tua chiave Simmer: " -s API_KEY
echo ""

# Validazione
if [[ -z "$API_KEY" ]]; then
    echo "ERRORE: Nessuna chiave inserita"
    exit 1
fi

# Scrivi nel file protetto
echo "SIMMER_API_KEY=$API_KEY" > "$CONFIG_FILE"
echo "SIMMER_MCP_ALLOW_LIVE=false" >> "$CONFIG_FILE"
chmod 600 "$CONFIG_FILE"

echo "✓ Chiave salvata in $CONFIG_FILE"
echo "✓ Permessi: 600 (solo proprietario)"
echo ""
echo "Ora riavvia OpenClaw: openclaw gateway restart"
