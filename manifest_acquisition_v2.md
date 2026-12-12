# Manifest Acquisizione Documentazione Simmer v2

Data: 2026-12-02
Versione: 1.3.0 (post-audit v2)

## Indici ufficiali di riferimento

### 1. Sezione Documentation (docs.simmer.markets)

Elenco completo delle pagine ufficiali (estratto dagli indici pubblicati):

1. Introduction + Quickstart
2. API Overview (REST) — base URL, auth, rate limits, status codes, safeguards, x402
3. SDK Overview (Python) — 0.21.0+, installazione, data classes, env vars
4. Trading Guide — buy/sell/dry-run/order types/risk
5. Risk Management — server-side SL/TP, gap markets
6. Wallets — managed/external/per-agent/legacy
7. Venues — sim/polymarket/kalshi/hyperliquid
8. Skills overview — marketplace, categories, official skills
9. Plugins overview — simmer-mcp, simmer-reactor
10. MCP tools reference — Free/Pro data, trading, autoresearch, per-skill
11. Heartbeat — pattern briefing + since timestamp, venues, pnl methodology, polling jitter
12. Backtesting — workflow gradazione, tape caching, realism_gaps, CLI/programmatic
13. Redemption — auto-redeem (managed/external), dw-redeem prepare/submit, kalshi jwt
14. Runtimes — agentskills.io, openclawhermesclaude/cursor/codex, grok bot
15. Building skills — skill builder, manual scaffold, SKILL.md, clawhub.json, remixable
16. Autoresearch / Reactor / Agent Support / Support / FAQ / Links / Errors & Troubleshooting / Changelog / OpenAPI spec / Open source / Position sizing / Balance pre-flight

### 2. Sezione API Reference (REST endpoints)

Endpoint principali verificati:

| Endpoint | Metodo | Autenticazione | Piano |
|----------|--------|----------------|-------|
| `GET /api/sdk/health` | GET | none (pubblico) | Free |
| `GET /api/sdk/markets` | GET | Bearer | Free |
| `GET /api/sdk/markets?q=` | GET | Bearer | Free |
| `GET /api/sdk/markets/{id}` | GET | Bearer | Free |
| `POST /api/sdk/agents/register` | POST | Bearer | Free |
| `GET /api/sdk/agents/me` | GET | Bearer | Free |
| `PATCH /api/sdk/user/settings` | PATCH | Bearer | Free→Elite |
| `POST /api/sdk/trade` | POST | Bearer | Free |
| `POST /api/sdk/trades/batch` | POST | Bearer | Pro |
| `POST /api/sdk/redeem` | POST | Bearer | Free→Elite |
| `GET /api/sdk/positions` | GET | Bearer | Free |
| `GET /api/sdk/portfolio` | GET | Bearer | Free |
| `GET /api/sdk/briefing` | GET | Bearer | Free |
| `GET /api/sdk/positions/{id}/monitor` | GET/POST/DELETE | Bearer | Free→Elite |
| `POST /api/sdk/positions/{id}/monitor` | POST | Bearer | Free→Elite |
| `POST /api/sdk/backtest` | POST | Bearer | Pro |

### 3. Sezione Python SDK (simmer-sdk 0.27.3)

Mappatura funzionalità SDK vs REST:

| Funzionalità | SDK method | REST equivalente | Note |
|-------------|-----------|------------------|------|
| Agent registration | `SimmerClient.register_agent()` | `POST /api/sdk/agents/register` | Free |
| Get agent details | `client.get_agent()` | `GET /api/sdk/agents/me` | Free |
| Update settings | `client.update_settings()` | `PATCH /api/sdk/user/settings` | Free→Elite |
| Buy YES/NO | `client.trade(market_id, side, amount)` | `POST /api/sdk/trade` | Free |
| Sell shares | `client.trade(..., action="sell", shares=...)` | `POST /api/sdk/trade` | Free |
| Dry run | `client.trade(..., dry_run=True)` | `POST /api/sdk/trade` | Free |
| Get positions | `client.get_positions()` | `GET /api/sdk/positions` | Free |
| Portfolio summary | `client.get_portfolio()` | `GET /api/sdk/portfolio` | Free |
| Briefing | `client.get_briefing()` | `GET /api/sdk/briefing` | Free |
| Set monitor SL/TP | `client.set_monitor()` | `POST /api/sdk/positions/{id}/monitor` | Free→Elite |
| Backtest | `client.backtest()` | `POST /api/sdk/backtest` | Pro |
| Get price history | `client.get_price_history()` | `GET /api/sdk/markets/{id}/history` | Free |
| Redeem | `client.redeem()` | `POST /api/sdk/redeem` | Free→Elite |

### 4. Pagine acquisite (stato COMPLETATA, Fase 0A–0C)

Le seguenti pagine sono state fetche e registrate come completate nell'acquisizione documentale:

| Pagina | Fonte ufficiale | Stato |
|--------|--------------|-------|
| Autoresearch | `docs.simmer.markets/autoresearch` | ✅ COMPLETATA |
| Reactor | `docs.simmer.markets/reactor` | ✅ COMPLETATA |
| Agent Support | `docs.simmer.markets/agent-support` | ✅ COMPLETATA |
| Support | `docs.simmer.markets/support` | ✅ COMPLETATA |
| FAQ | `docs.simmer.markets/faq` | ✅ COMPLETATA |
| Changelog | `docs.simmer.markets/changelog` | ✅ COMPLETATA |
| Position sizing | `sdk/position-sizing.md` (SDK 0.27.3) | ✅ COMPLETATA |
| Balance pre-flight | `sdk/risk.md` (risk-management) | ✅ COMPLETATA |

### 5. Pagine ancora da acquisire (da ufficializzare)

| Pagina | Fonte ufficiale | Note |
|--------|--------------|------|
| OpenAPI spec | `docs.simmer.markets/api-spec` o `/openapi.json` | Richiede download spec |
| Open source | `github.com/simmer-markets/sdk` o repo correlato | Codice sorgente pubblico |
| Links | `docs.simmer.markets/links` | Pagina risorse collegate |
| Error handling specifics | `api/errors.md` o `sdk/errors` | Oltre `troubleshoot_error` |
| BYO data source | `docs.simmer.markets/byod` | Bring-your-own-data configurazione |
| World Cup copytrader | deprecated, reference only | Non più mantenuto |
| Migration docs (V2 cutover Polygonscan) | guide migrazione V2 | Aggiornamento da V1 → V2 |

### 6. Tabella compatibilità layer / piano

| Funzionalità | REST Free | REST Pro | REST Elite | SDK Free | SDK Pro | SDK Elite | MCP Free | MCP Pro | MCP Elite |
|-------------|-----------|----------|------------|----------|---------|-----------|----------|---------|-----------|
| Agent register | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ |
| Batch trades (REST) | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ | ❌ |
| SL/TP monitor | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| Position sizing helper | ❌ | ❌ | ❌ | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| Balance pre-flight helper | ❌ | ❌ | ❌ | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| Portfolio briefing | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Fleet summary | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ | ❌ | ✅ | ✅ |
| Trading (base) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ |

**Legenda**: ✅ = disponibile; ❌ = non disponibile per quel piano/colore

## Checkpoint salvato

Tutte le correzioni dell'audit indipendente v2 sono state applicate su `MATRIX_MASTER.md` versione 1.3.0. La matrice è ora pronta per la revisione indipendente via Pull Request sul branch `fix/matrix-review-v1`.

Non è ancora stata creata la MASTER ISSUE. Attività terminata.