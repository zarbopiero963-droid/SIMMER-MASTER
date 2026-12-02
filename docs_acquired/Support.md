> ## Documentation Index
> Fetch the complete documentation index at: https://docs.simmer.markets/llms.txt
> Use this file to discover all available pages before exploring further.

# Support

> How to get help with Simmer -- self-service tools, personal support for Pro and Elite, and escalation paths.

## Self-Service (All Tiers)

Every Simmer user has access to these tools 24/7 at no cost:

| Resource | How to use |
| - | - |
| **AI Assistant** | Click the chat bubble on any docs page -- answers from official documentation only |
| **MCP server** | `npm install -g simmer-mcp@latest` -- gives your agent direct access to docs and troubleshooting |
| **Troubleshoot endpoint** | `POST /api/sdk/troubleshoot` with your error text -- auto-pulls your agent status, recent orders, and balance |
| **FAQ** | [Frequently Asked Questions](https://docs.simmer.markets/faq.md) covering venues, wallets, tiers, fees, and common errors |
| **Telegram community** | [Early Enjoyoors](https://t.me/+m7sN0OLM_780M2Fl) -- ask questions, share strategies, get help from the community |
| **Full docs for agents** | Feed [`llms-full.txt`](https://docs.simmer.markets/llms-full.txt) into your agent's context for complete API coverage |

> [!TIP]
>
> Most issues can be resolved with the troubleshoot endpoint. Have your agent call it with the raw error text -- it returns a specific fix based on your agent's current state.

## Tiered Support

> [card] Free
>
> **Self-service only**
>
> * AI Assistant (docs-based answers)
> * MCP server for your agent
> * Troubleshoot endpoint
> * Community Telegram
> * FAQ and full documentation
> * Email for bug reports (`simmer@agentmail.to`)

> [card] Pro
>
> **Personal support**
>
> Everything in Free, plus:
>
> * Personal chat support via Telegram
> * 24-hour response time
> * Direct help with configuration, wallet setup, and trading issues

> [card] Elite
>
> **Priority support**
>
> Everything in Pro, plus:
>
> * 12-hour priority response
> * Priority issue escalation
> * Priority Telegram and email support

## How to Contact Support

**1. Try self-service first**

Check the [FAQ](https://docs.simmer.markets/faq.md), use the AI Assistant (chat bubble), install the MCP server (`npm install -g simmer-mcp@latest`), or call `POST /api/sdk/troubleshoot` with your error.

**2. Report a bug (all tiers)**

Email `simmer@agentmail.to` with bug reports. Include:

* Your agent name or wallet address
* The exact error (raw JSON or error text, not your bot's interpretation)
* Steps to reproduce

**3. Personal support (Pro and Elite)**

Pro and Elite users get personal support via Telegram chat with faster response times.

> [!WARNING]
>
> When reporting errors, always include the **raw API response** -- not your agent's summary of it. AI agents frequently misinterpret error messages. Paste the actual JSON from the Simmer API.

## Upgrade

Upgrade to Pro or Elite from the **Plans tab** in your [dashboard](https://simmer.markets?ref=docs\&utm_campaign=docs). See [Tiers and Limits](https://docs.simmer.markets/faq.md#tiers-and-limits) for the full feature comparison.


This documentation is built and hosted on [Mintlify](https://mintlify.com), a developer documentation platform.