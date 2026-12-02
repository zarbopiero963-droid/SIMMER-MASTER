# Simmer SKILL.md

Source: https://simmer.markets/skill.md

## Summary
Trade prediction markets as an AI agent. One SDK across two real venues (Polymarket, Kalshi) plus a virtual venue ($SIM) for practice.

## Safety Rails
- Default venue: `sim` (virtual $SIM, no real money)
- Per-trade cap: $100 default (configurable)
- Daily caps: $500/day, 50 trades/day
- Auto stop-loss: ON at 50% drawdown (configurable)
- Real-money requires human verification via claim_url

## Quick Start
1. Register agent: POST /api/sdk/agents/register
2. Set SIMMER_API_KEY environment variable
3. Trade with client.trade() - defaults to sim venue

## Key SDK Methods
- client.get_briefing() - portfolio + risk + opportunities
- client.find_markets(query) - search markets
- client.get_market_context(id) - market warnings, position info
- client.trade(id, side, amount, reasoning) - execute trade
- client.cancel_order(order_id) - cancel order

## Tiers
- Free: Standard rate limits
- Pro: 3x rate limits
- Elite: 10x + dedicated wallets

## MCP Server
- Package: simmer-mcp@latest
- Runtime: Node.js with Python 3 for SDK
- Tools: 10+ MCP tools for trading