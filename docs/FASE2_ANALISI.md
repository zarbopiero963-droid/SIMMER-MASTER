# SIMMER FASE 2 - ANALISI TECNICA

> **Ritirato il 28/12/2026.** Il provider Simmer è stato eliminato dal progetto (#262, #263, #264). Questa pagina resta come fonte storica: comandi, moduli e procedure descritti qui possono non esistere più. Vedi il [registro di ritiro](../evidence/total-reconciliation-20261218/SIMMER_RETIREMENT_20261228.md).

## Endpoint API REST PRINCIPALI

| Metodo | Endpoint | Descrizione |
|--------|----------|-------------|
| POST | /api/sdk/agents/register | Registra nuovo agente |
| GET | /api/sdk/agents/me | Dati agente corrente |
| GET | /api/sdk/markets | Lista mercati |
| GET | /api/sdk/markets/{id} | Dettaglio mercato |
| POST | /api/sdk/trade | Esegui trade |
| POST | /api/sdk/batch | Trade multipli |
| GET | /api/sdk/positions | Posizioni aperte |
| GET | /api/sdk/portfolio | Portafoglio |
| GET | /api/sdk/briefing | Briefing heartbeat |
| GET | /api/sdk/context/{id} | Contesto mercato |
| DELETE | /api/sdk/orders/{id} | Cancella ordine |
| GET | /api/sdk/trades | Storico trade |
| GET | /api/sdk/settings | Impostazioni utente |

## FUNZIONALITA' TRADING

### Acquisti e Vendite
- ✅ client.trade() - acquisto
- ✅ client.trade(..., action='sell') - vendita
- ✅ Stake personalizzato (amount USD)
- ✅ Cashout totale e parziale (shares)

### Tipi di Ordine
- FAK (Fill-As-Much, Kill-Rest) - default per buy
- FOK (Fill-Or-Kill)
- GTC (Good-Till-Cancel) - default per sell
- GTD (Good-Till-Date)

### Mercati
- PRE-MATCH (pre-evento)
- LIVE (durante evento)
- Fast-resolving markets

### Funzionalità Avanzate
- Dutching (multi-outcome)
- Correct Score
- Batch trading
- Stop Loss (configurabile)
- Take Profit (configurabile)
- Ordini multipli

## PIANO FREE - LIMITI

| Risorsa | Limite Free |
|---------|-------------|
| Rate API | Standard |
| Import mercati | 10/min, 10/day |
| Trade | $100/trade, $500/giorno |
| Skill installabili | Limitato |

## DIFFERENZE MCP vs SDK vs REST

| Funzionalità | MCP | SDK | REST |
|--------------|-----|-----|------|
| Trading | ✅ | ✅ | ✅ |
| Portfolio | ✅ | ✅ | ✅ |
| Posizioni | ✅ | ✅ | ✅ |
| Mercati | ✅ | ✅ | ✅ |
| Backtest | ❌ | ✅ | ❌ |
| Autoresearch | ✅ | ✅ | ❌ |
| Skill execution | ✅ | ✅ | ❌ |
| Context avanzato | ❌ | ✅ | ✅ |

## SICUREZZA

- SIMMER_MCP_ALLOW_LIVE=false ✓
- Venue default: sim ✓
- No wallet reale ✓
- No depositi ✓

## NOTE

MCP fornisce 10 tool base. SDK Python e REST API offrono funzionalità avanzate.