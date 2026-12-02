#!/bin/bash
# Wrapper per caricare secrets.env prima di avviare simmer-mcp
set -a
source ~/.simmer/secrets.env
set +a
export SIMMER_MCP_ALLOW_LIVE=false
exec npx -y simmer-mcp
