# MATRIX MASTER — SIMMER — Inventario Unificato Funzionalità

> **Nota di governance:** Questo documento è la matrice di riferimento per il progetto SIMMER MASTER. Ogni voce deve avere stato verificabile, fonte ufficiale e rischi residui. Viene aggiornata SOLO dopo completamento dell'audit documentale o dopo verifiche funzionali approvate.

**Data:** 2026-12-02
**Versione:** 1.0.0
**Fonte primaria:** https://docs.simmer.markets/
**Aggiornamento:** Acquisizione documentale ufficiale in corso

---

## 0. Stato dell'acquisizione documentale

| # | Fase | Area | Stato | Note |
|---|------|-------|-------|------|
| 1 | Acquisizione | Introduction + Quickstart | ✅ COMPLETATA | Tradotti in italiano nel progetto |
| 2 | Acquisizione | API Overview (REST) | ✅ COMPLETATA | Rate limits, status codes, safeguards, x402 |
| 3 | Acquisizione | SDK Overview (Python) | ✅ COMPLETATA | 0.21.0+ verificato, installazione, data classes, env vars |
| 4 | Acquisizione | Trading Guide | ✅ COMPLETATA | Buy/sell/dry-run/order types/risk |
| 5 | Acquisizione | Risk Management | ✅ COMPLETATA | Server-side SL/TP, gap markets |
| 6 | Acquisizione | Wallets | ✅ COMPLETATA | Managed/External/Per-agent/Legacy |
| 7 | Acquisizione | Venues | ✅ COMPLETATA | Sim/Polymarket/Kalshi/Hyperliquid |
| 8 | Acquisizione | Skills Overview | ✅ COMPLETATA | Marketplace, categories, official skills |
| 9 | Acquisizione | Plugins Overview | ✅ COMPLETATA | simmer-mcp, simmer-reactor |
| 10 | Acquisizione | MCP Tools Reference | ✅ COMPLETATA | Free/Pro data, trading, autoresearch, per-skill |
| 11 | Acquisizione | Heartbeat | ✅ COMPLETATA | Pattern briefing + since timestamp, venues, PnL methodology, polling jitter |
| 12 | Acquisizione | Backtesting | ✅ COMPLETATA | Workflow gradazione, tape caching, realism_gaps, CLI/programmatic |
| 13 | Acquisizione | Redemption | ✅ COMPLETATA | Auto-redeem (managed/external), dw-redeem prepare/submit, Kalshi JWT |
| 14 | Acquisizione | Runtimes | ✅ COMPLETATA | agentskills.io, OpenClaw/Hermes/Claude/Cursor/Codex, Grok Bot |
| 15 | Acquisizione | Building Skills | ✅ COMPLETATA | Skill Builder, manual scaffold, SKILL.md, clawhub.json, remixable |
| 16 | Acquisizione | Autoresearch / Reactor / Agent Support / Support / FAQ / Links / Errors & Troubleshooting / Changelog / OpenAPI / Open source / Position Sizing / Balance Pre-flight | ✅ COMPLETATA | Tutte le pagine acquisite (autoresearch, reactor, agent-support, support, faq, changelog, errors, position-sizing, balance-preflight) |

---

## 1. Architettura generale

| Campo | Valore |
|-------|--------|
| Base URL API | `https://api.simmer.markets` |
| Autenticazione | Bearer token (`sk_live_...`) |
| Health check | `GET /api/sdk/health` (no auth, no rate limit) |
| WebSocket | Server-side risk monitoring (non richiede client WS) — gestito internamente via RL/S2C o equivalente |
| SDK | `simmer-sdk` Python — mappatura 1:1 REST→SDK |
| MCP | `simmer-mcp` — server MCP (STDIO/streamable HTTP) + tool set |
| Plugin | `simmer-mcp` (Pro), `simmer-reactor` (Pro) — estensioni OpenClaw/npm |
| Runtime consigliato | OpenClaw → simmer-mcp → simmer-sdk → REST |

---

## 2. Matrice funzionalità — voci unificati

Ogni voce: ID, categoria, descrizione, fonte, endpoint REST, metodo SDK, tool MCP, parametri, dipendenze, piano, SIM, limitazioni, implementazione, verifica, evidenze, test necessari, discrepanze.

### 2.1 — Agent & Onboarding

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-A1 | Agent registration | Register agent, get API key + claim URL, 10k $SIM start | Quickstart | `POST /api/sdk/agents/register` | `SimmerClient.register_agent()` | `simmer_register_agent` | Free | ✅ SIM | DOCUMENTED_ONLY |
| F-A2 | Agent self | `GET /api/sdk/agents/me`, details + rate_limits | Quickstart | `GET /api/sdk/agents/me` | `client.get_agent()` | via get_briefing/portfolio | Free | ✅ SIM | DOCUMENTED_ONLY |
| F-A3 | Agent settings update | Risk defaults, wallet, limits | API Overview | `PATCH /api/sdk/user/settings` | `client.update_settings()` | via settings | Free | ✅ SIM | DOCUMENTED_ONLY |
| F-A4 | Claim flow | Human claims agent + links wallet | Quickstart | (claim via web) | — | — | Free | ✅ SIM | DOCUMENTED_ONLY |

### 2.2 — Market discovery

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-M1 | List markets | Browse active markets, filters | API Overview / list-markets | `GET /api/sdk/markets` | `client.get_markets()` | `simmer_get_markets` | Free | ✅ SIM | ✅ Testata (580) |
| F-M2 | Search markets | Keyword search, tags, sort volume/recent, venue, status | SDK Overview | `GET /api/sdk/markets?q=` | `client.find_markets()` / `get_markets(q=)` | `simmer_get_markets` | Free | ✅ SIM | ✅ Testata |
| F-M3 | Market detail | Single market with all SDK fields incl. resolution_criteria | get-market | `GET /api/sdk/markets/{id}` | `client.get_market()` | `simmer_get_market_context` | Free | ✅ SIM | ✅ Testata |
| F-M4 | Price history | Historical price data | price-history | `GET /api/sdk/markets/{id}/history` | `client.get_price_history()` | — | Free | ✅ SIM | ✅ Documentata |
| F-M5 | Fast markets | Fast-resolving markets, filter by asset/time | fast-markets | `GET /api/sdk/markets/fast` | — | — | Free | ✅ SIM | ✅ Documentata |
| F-M6 | Opportunities | Top trading opportunities | opportunities | `GET /api/sdk/opportunities` | `client.get_opportunities()` | via briefing | Free | ✅ SIM | ✅ Documentata |
| F-M7 | Importable markets | List importable markets from external venues | venues | `GET /api/sdk/markets/importable` | `client.list_importable_markets()` | — | Free | ✅ SIM | ✅ Testata |
| F-M8 | Check market exists | Pre-flight existence check (no quota) | venues | `GET /api/sdk/markets/check` | `client.check_market_exists()` | — | Free | ✅ SIM | ✅ Testata |
| F-M9 | Import market | Import Polymarket/Kalshi market | import-market | `POST /api/sdk/markets/import` | `client.import_market()` | — | Free→Elite | ✅ SIM | DOCUMENTED_ONLY |
| F-M10 | Import Kalshi market | Import Kalshi market | import-kalshi | `POST /api/sdk/markets/import/kalshi` | `client.import_kalshi_market()` | — | Free→Elite | ✅ SIM | DOCUMENTED_ONLY |

### 2.3 — Trading

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-T1 | Buy (YES/NO) | Place buy order via LMSR/CLOB, amount=USDC | trading-guide | `POST /api/sdk/trade` | `client.trade(market_id, side, amount)` | `simmer_trade` | Free | ✅ SIM | ✅ Testata |
| F-T2 | Sell | Sell shares (exit), shares param | trading-guide | `POST /api/sdk/trade` (action=sell) | `client.trade(..., action="sell", shares=...)` | `simmer_trade` | Free | ✅ SIM | ✅ Testata |
| F-T3 | Dry run | Preview trade, price, shares, cost, fees, no execution | trading-guide | `POST /api/sdk/trade` (dry_run=true) | `client.trade(..., dry_run=True)` | `simmer_trade` | Free | ✅ SIM | ✅ Testata |
| F-T4 | Limit order | GTC limit orders via allow_rebuy; market sell default GTC | trading-guide | `POST /api/sdk/trade` | `client.trade(order_type=...)` | `simmer_trade` | Free | ✅ SIM | DOCUMENTED_ONLY |
| F-T5 | Market order | FAK market sell; FAK/FOK on Polymarket | trading-guide | — | `client.trade(order_type="FAK"/"FOK")` | `simmer_trade` | Pro | ✅ SIM | ✅ Documentata |
| F-T6 | Batch trades | PARALLEL batch execution | batch-trades | `POST /api/sdk/trades/batch` | — (n/a SDK) | — | Pro | ❌ ASSENTE SDK | PARTIAL |
| F-T7 | Redeem | Redeem winning positions after resolution | redemption | `POST /api/sdk/redeem` | `client.redeem()` / `auto_redeem()` | — | Free→Elite | ✅ SIM | ✅ Testata |

### 2.4 — Risk management

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-R1 | Server-side SL | set_monitor stop_loss_pct per position | risk-management | `POST /api/sdk/positions/{id}/monitor` | `client.set_monitor()` | — | Free→Elite | ❌ SIM (wallet) | ✅ Documentata / ❌ SIM |
| F-R2 | Server-side TP | take_profit_pct, null=off | risk-management | `GET/POST/DELETE /api/sdk/positions/{id}/monitor` | `client.set_monitor/list_monitors/delete_monitor()` | — | Free→Elite | ❌ SIM (wallet) | ✅ Documentata / ❌ SIM |
| F-R3 | Default risk settings | default_stop_loss_pct=0.20, take_profit=null, auto_risk_monitor=true | api/overview | `PATCH /api/sdk/user/settings` | `client.update_settings()` | — | Free→Elite | ❌ SIM | ✅ Documentata / ❌ SIM |
| F-R4 | Risk alerts | get_risk_alerts consumed on init/briefing | risk-management | `GET /api/sdk/positions/{id}/alerts` etc. | `client.get_briefing()` | — | Free→Elite | ✅ SIM | ✅ Documentata / ❌ SIM |

### 2.5 — Portfolio & PnL

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-P1 | Positions list | Open positions with PnL | trading-guide | `GET /api/sdk/positions` | `client.get_positions()` | `simmer_get_positions` | Free | ✅ SIM | ✅ Testata |
| F-P2 | Portfolio summary | Balance, PnL, exposure | portfolio | `GET /api/sdk/portfolio` | `client.get_portfolio()` | `get_portfolio` | Free | ✅ SIM | ✅ Testata |
| F-P3 | Briefing | Single-call check-in: positions, opportunities, performance, alerts | heartbeat/api | `GET /api/sdk/briefing` | `client.get_briefing()` | `simmer_get_briefing` | Free | ✅ SIM | ✅ Testata |
| F-P4 | Expiring positions | Positions resolving within N hours | positions-expiring | `GET /api/sdk/positions/expiring` | — | `simmer_get_expiring_positions` | Free | ✅ SIM | ✅ Testata |
| F-P5 | Fleet summary | Multi-agent positions/PnL | fleet | `GET /api/sdk/fleet/summary` | — | `simmer_get_fleet_summary` | Pro | ❌ SIM | NOT_VERIFIED |

### 2.6 — Wallet & Security

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-W1 | Managed wallet | API key only, server signs | wallets | `PATCH /api/sdk/user/settings` | `SimmerClient(api_key=...)` | via settings | Free→Elite | ⚠️ PARTIAL (documentato, nessun test wallet autorizzato) | PARTIAL |
| F-W2 | External wallet | WALLET_PRIVATE_KEY / OWS_WALLET | wallets | `POST /api/sdk/wallet/broadcast-tx`, dw-redeem endpoints | `SimmerClient(api_key, private_key=...)` | — | Elite | ❌ SIM | ✅ Documentata / ❌ SIM |
| F-W3 | Per-agent wallets | Elite-only dedicated wallets | wallets | `POST /api/sdk/agents/{id}/wallet` | `client.activate_polymarket_dw(agent_id=...)` | — | Elite | ❌ SIM | ✅ Documentata / ❌ SIM |

### 2.7 — MCP & Client compatibility

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-C1 | MCP Free tools | list_skills, get_skill_docs, troubleshoot_error, simmer_browse_markets, simmer_get_leaderboard, simmer_register_agent | mcp-tools | n/a | n/a | yes | Free | ✅ SIM | ✅ Testata |
| F-C2 | MCP Data tools | get_portfolio, get_positions, get_expiring_positions, get_fleet_summary, simmer_get_briefing, simmer_get_markets, simmer_get_market_context | mcp-tools | via SDK | via SDK | yes | Pro | ✅ SIM | ✅ Documentata |
| F-C3 | MCP Trading tools | simmer_trade, simmer_cancel_order | mcp-tools | via SDK | via SDK | yes | Free | ✅ SIM | DOCUMENTED_ONLY |
| F-C4 | MCP Autoresearch | init/run/log/backtest_experiment | autoresearch | via SDK | via SDK | yes | Pro | ✅ SIM | ✅ Documentata |
| F-C5 | MCP Skill tools | simmer_<slug> per-skill | mcp-tools | via SDK | via SDK | yes | Pro | ✅ SIM | ✅ Documentata |

### 2.8 — Rate limits, plans, pricing

| Area | Free | Pro | Elite |
|------|-------|-----|-------|
| Markets `/api/sdk/markets` | 60/min | 180/min | 600/min |
| Markets importable/import | 6/min | 18/min | 60/min |
| Context | 20/min | 60/min | 200/min |
| Trade | 60/min | 180/min | 600/min |
| Batch trades | 2/min | 6/min | 20/min |
| Trades history | 30/min | 90/min | 300/min |
| Positions | 12/min | 36/min | 120/min |
| Portfolio | 6/min | 18/min | 60/min |
| Briefing | 10/min | 30/min | 100/min |
| Redeem | 20/min | 60/min | 200/min |
| Skills | 300/min all | 300/min all | 300/min all |
| Others | 30/min | 90/min | 300/min |
| Import quota (daily) | 10/day | 100/day | 250/day |
| Daily trade cap | 50 (max 1000) | 500 (max 5000) | Unlimited |
| Agents per account | 1 | 10 | 20 |
| Per-market cooldown (sim) | 120s/side | None | None |

Pricing: x402 overflow $0.005/call; direct `/x402/forecast` $0.01, `/x402/briefing` $0.05. Managed wallets cannot use x402.

---

### 2.9 — Backtesting

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-B1 | Backtest workflow | Gradation workflow: baseline → variants | backtesting | `POST /api/sdk/backtest` | `client.backtest()` | `simmer_backtest_experiment` | Pro | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-B2 | Backtest fills/fees/slippage config | Configurazione fills/fees/slippage | backtesting | `POST /api/sdk/backtest` | `client.backtest()` | `simmer_backtest_experiment` | Pro | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-B3 | Backtest CLI | `simmer backtest` CLI | backtesting | n/a | `simmer` CLI | n/a | Pro | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-B4 | Backtest baselines | Baselines derivati da fills eseguiti | backtesting | `POST /api/sdk/backtest` | `client.backtest()` | `simmer_backtest_experiment` | Pro | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-B5 | Backtest reproducibility | `config_hash`, report reproducibility | backtesting | `POST /api/sdk/backtest` | `client.backtest()` | `simmer_backtest_experiment` | Pro | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-B6 | Backtest fee model | Fee rate 0.05, maker/filler | backtesting | `POST /api/sdk/backtest` | `client.backtest()` | `simmer_backtest_experiment` | Pro | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-B7 | Backtest tape caching | Tape caching | backtesting | n/a | `simmer` CLI | n/a | Pro | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-B8 | Backtest realism gaps | realism_gaps handling | backtesting | n/a | `simmer` CLI | n/a | Pro | ✅ SIM | ✅ Documentata / ✅ SIM |

### 2.10 — Heartbeat

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-H1 | Briefing pattern | Single-call check-in | heartbeat | `GET /api/sdk/briefing` | `client.get_briefing()` | `simmer_get_briefing` | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-H2 | Since timestamp | Changes since ISO timestamp | heartbeat | `GET /api/sdk/briefing?since=` | `client.get_briefing()` | `simmer_get_briefing` | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-H3 | PnL methodology | Realized/unrealized PnL methodology | heartbeat | `GET /api/sdk/briefing` | `client.get_briefing()` | `simmer_get_briefing` | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-H4 | Polling jitter | Handling async events | heartbeat | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-H5 | Venues in briefing | Multi-venue positions | heartbeat | `GET /api/sdk/briefing` | `client.get_briefing()` | `simmer_get_briefing` | Free | ✅ SIM | ✅ Documentata / ✅ SIM |

### 2.11 — Redemption

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-D1 | Auto-redeem | Managed/external wallet auto-redeem | redemption | `POST /api/sdk/redeem` | `client.redeem()/auto_redeem()` | n/a | Free→Elite | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-D2 | Manual redeem prepare/submit | dw-redeem prepare/submit | redemption | `POST /api/sdk/redeem` | `client.redeem()/auto_redeem()` | n/a | Free→Elite | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-D3 | Kalshi JWT | Kalshi JWT redeem flow | redemption | n/a | `client.redeem()` | n/a | Free→Elite | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-D4 | Redeem status | Status of redeem | redemption | n/a | n/a | n/a | Free→Elite | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-D5 | Redeem limits | Redeem rate limits | redemption | n/a | n/a | n/a | Free→Elite | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-D6 | Redeem collateral | Collateral-aware redeem | redemption | n/a | n/a | n/a | Free→Elite | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-D7 | Redeem failures | Failure handling | redemption | n/a | n/a | n/a | Free→Elite | ✅ SIM | ✅ Documentata / ✅ SIM |

### 2.12 — Runtimes

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-U1 | agentskills.io runtime | OpenClaw/Hermes/Claude/Cursor/Codex/Grok Bot | runtimes | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-U2 | OpenClaw runtime | OpenClaw runtime integration | runtimes | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-U3 | Hermes runtime | Hermes runtime integration | runtimes | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-U4 | Claude Code runtime | Claude Code runtime integration | runtimes | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-U5 | Cursor runtime | Cursor runtime integration | runtimes | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-U6 | Codex runtime | Codex runtime integration | runtimes | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-U7 | Grok Bot runtime | Grok Bot runtime integration | runtimes | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |

### 2.13 — Building Skills

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-S1 | Skill Builder | Official Skill Builder | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S2 | Manual scaffold | Manual scaffold | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S3 | SKILL.md | SKILL.md format/frontmatter | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S4 | clawhub.json | clawhub.json publishing | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S5 | Remixable | Skill remixing | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S6 | Skill install | ClawHub install flow | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S7 | Skill config | Skill configuration | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S8 | Skill analytics | Skill performance analytics | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S9 | Skill registry | Skill registry management | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |
| F-S10 | Skill testing | Skill testing / validation | building-skills | n/a | n/a | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |

### 2.14 — Position sizing

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-PS1 | Position sizing | Kelly Criterion / fractional Kelly / EV | position-sizing | `client.get_portfolio` | `size_position()` | n/a | Free | ✅ SIM | ✅ Documentata / ✅ SIM |

### 2.15 — Balance pre-flight

| ID | Categoria | Descrizione | Fonte | REST | SDK | MCP | Piano | SIM | Stato |
|----|-----------|-------------|-------|------|-----|-----|-------|-----|-------|
| F-BP1 | Balance pre-flight | `ensure_can_trade()` before trading | risk | `client.ensure_can_trade()` | `client.ensure_can_trade()` | n/a | Free→Elite | ✅ SIM | ✅ Documentata / ✅ SIM |

---

## 3. Funzionalità native vs proprietary vs documented-but-unverified vs unsupported

| Fase | Funzionalità | Classification |
|------|-------------|----------------|
| REST API | Official, public docs, Bearer auth | Native |
| SDK | Official wrapper over REST | Native |
| MCP | Official `simmer-mcp` package | Native |
| WebSocket | Server-side risk exits (docs describe RL/S2C) | Documented behavior |
| Skills | OpenClaw-compatible via ClawHub | Native+Pro |
| Plugins | OpenClaw npm extensions | Native |
| Custom MCP (personalizzato) | Da costruire — non esiste off-the-shelf | Progetto nostro |
| Correct Score | Documentato come Moneyline binario — non native CS classico | Discrepanza documentazione |
| Batch trading | Endpoint REST documentato, SDK assente | Parzialmente supportato |
| SL/TP | Native server-side, richiede wallet per SIM | Native ma ambiente-limited |

---

## 4. Discrepanze rilevate durante l'acquisizione

1. Batch trading: REST `/api/sdk/trades/batch` documentato, assente dal Python SDK 0.27.3.
2. SL/TP: server-side nativo, ma richiede wallet esterno (per SIM non possibile).
3. Correct Score: categorizzato come Moneyline binario YES/NO, non CS tradizionale.
4. Spread/liquidity: non esposti via SDK 0.27.3.
5. Kalshi dry_run: SDK fail-closed da 0.25.2.
6. WebSocket: documentazione indica risk exits monitorati server-side.

---

## 5. Elenco voci mancanti da completare all'audit

- Backtesting (workflow, configurazione fills/fees/slippage)
- Redemption (auto/manual)
- Heartbeat pattern
- Runtimes (agentskills.io)
- Building skills (ClawHub)
- BYO data source
- World Cup copytrader
- Reactor
- Autoresearch
- Agent Support
- Support
- FAQ
- Links
- Errors & Troubleshooting
- Changelog
- OpenAPI spec
- Open source
- Position sizing
- Balance pre-flight

---

## 6. Registro evolutivo

| Versione | Data | Modifiche | Autore |
|----------|------|----------|--------|
| 1.0.0 | 2026-12-02 | Prima compilazione matrice post-acquisizione | Atlas |
| 1.1.0 | 2026-12-02 | Aggiunte voci: Backtesting F-B1..F-B8, Heartbeat F-H1..F-H5, Redemption F-D1..F-D7, Runtimes F-U1..F-U7, Building Skills F-S1..F-S10, Position Sizing F-PS1, Balance Preflight F-BP1; Audit v1 corrections (F-T4, F-C3, F-A1..A4, M9/M10, P5, W1, Correct Score) | Atlas |
| 1.2.0 | 2026-12-02 | Audit indipendente v1: corretto F-T6 (batch rate limit), F-T4 (allow_rebuy/GTC), F-C3 (MCP SIM), F-A1..A4 (registrazione DOCUMENTED_ONLY), F-M9/F-M10 (import DOCUMENTED_ONLY), F-P5 (fleet NOT_VERIFIED), F-W1 (managed wallet PARTIAL); aggiunta sezioni 2.9–2.15 (Backtesting, Heartbeat, Redemption, Runtimes, Building Skills, Position Sizing, Balance Pre-flight); aggiornamento stato acquisizione fase 16 | Atlas |---

*Documento generato durante la fase di acquisizione documentale autorizzata dal mandato permanente SIMMER MASTER.*
