"""Conservative classification of the archived OpenAPI inventory; never dispatch."""
SENSITIVE = {
    "/api/sdk/agents": "LISTS_OTHER_AGENTS_IN_ACCOUNT",
    "/api/sdk/agents/{agent_id}/cooldowns": "AGENT_SCOPE_AND_COOLDOWN_DATA",
    "/api/sdk/agent-wallets": "ACCOUNT_WALLET_ADDRESSES",
    "/api/sdk/agent-wallet/{agent_id}/pnl": "PER_AGENT_WALLET_FINANCIAL_DATA",
    "/api/sdk/positions": "PORTFOLIO_VENUE_AND_OWNERSHIP_NOT_QUALIFIED",
    "/api/sdk/positions/expiring": "POSITIVE_VENUE_SCOPE_NOT_DOCUMENTED",
    "/api/sdk/portfolio": "MIXED_VENUE_BUCKETS_AND_LEGACY_TOTALS",
    "/api/sdk/user/settings": "ACCOUNT_TRADING_AND_RISK_SETTINGS",
    "/api/sdk/user/sim-positions": "POOLED_WALLET_MULTI_AGENT_SCOPE",
    "/api/sdk/user/sim-trades": "POOLED_WALLET_MULTI_AGENT_SCOPE",
    "/api/sdk/user/sim-resolved": "POOLED_SETTLEMENT_MULTI_AGENT_SCOPE",
    "/api/sdk/agents/{agent_id}/sim-positions": "PINNED_AGENT_AND_VENUE_PROJECTION_NOT_QUALIFIED",
    "/api/sdk/agents/{agent_id}/sim-trades": "PINNED_AGENT_AND_TRADE_HISTORY_NOT_QUALIFIED",
    "/api/sdk/agents/{agent_id}/sim-resolved": "PINNED_AGENT_AND_SETTLEMENT_SCOPE_NOT_QUALIFIED",
    "/api/sdk/orders/open": "ORDER_SCOPE_MAY_INCLUDE_REAL_VENUES",
    "/api/sdk/positions/monitors": "RISK_MONITOR_ACCOUNT_SCOPE",
    "/api/sdk/risk-alerts": "RISK_ALERT_ACCOUNT_SCOPE_NOT_SDK_INIT",
    "/api/sdk/settings": "ACCOUNT_TRADING_WALLET_AND_LIMITS",
    "/api/sdk/alerts": "PRIVATE_ACCOUNT_ALERTS",
    "/api/sdk/alerts/triggered": "PRIVATE_TRIGGERED_ACCOUNT_ALERTS",
    "/api/sdk/webhooks": "PRIVATE_SUBSCRIPTION_CONFIGURATION",
    "/api/sdk/fleet/summary": "AGGREGATES_MULTIPLE_AGENTS",
    "/api/sdk/wallet/{wallet_address}/positions": "THIRD_PARTY_WALLET_SCOPE",
    "/api/sdk/wallet/credentials/check": "WALLET_CREDENTIAL_SCOPE",
    "/api/sdk/skills/mine": "PRIVATE_CREATOR_SCOPE",
    "/api/sdk/skills/mine/metrics": "PRIVATE_CREATOR_METRICS",
    "/api/sdk/skills/mine/metrics/{slug}/trend": "PRIVATE_CREATOR_METRICS_AND_SKILL_SLUG",
    "/api/sdk/skills/mine/metrics/{slug}/insights": "PRIVATE_CREATOR_METRICS_AND_SKILL_SLUG",
    "/api/sdk/skill-rewards": "PRIVATE_CREATOR_PAYOUT_HISTORY",
    "/api/sdk/trades": "TRADE_HISTORY_OWNERSHIP_AND_VENUE_NOT_QUALIFIED",
    "/api/sdk/outcomes": "OUTCOME_FINANCIAL_SCOPE_AND_SKILL_SLUG",
}
SIDE_EFFECT = {
    "/api/sdk/briefing": "READ_MAY_TRIGGER_PROVIDER_REDEMPTION",
    "/api/sdk/context/{market_id}": "READ_EFFECTS_NOT_RULED_OUT",
    "/api/sdk/wallet/link/challenge": "ISSUES_WALLET_LINK_NONCE_NOT_A_PURE_READ",
}
INPUTS = {
    "/api/sdk/markets/check": "NEEDS_VERIFIED_CONDITION_ID_OR_TICKER",
    "/api/sdk/markets/{market_id}/executable-price": "NEEDS_REAL_VENUE_MARKET_AND_REVIEWED_QUOTE_SCOPE",
}
UNVERIFIED_SCHEMA = {
    "/api/sdk/health", "/api/sdk/version-check", "/api/sdk/markets",
    "/api/sdk/fast-markets", "/api/sdk/markets/opportunities",
}


def entry(op, previous, selected):
    method, path = op["method"], op["path"]
    required = ",".join(p["name"] for p in op["contract"].get("parameters", []) if p.get("required"))
    if method != "GET":
        group, reason = "METHOD_NON_GET", {
            "POST": "POST_OUTSIDE_READ_ONLY_ALLOWLIST",
            "PATCH": "PATCH_CHANGES_STATE",
            "DELETE": "DELETE_CHANGES_STATE",
        }.get(method, "METHOD_OUTSIDE_READ_ONLY_ALLOWLIST")
    elif path in SIDE_EFFECT:
        group, reason = "PROVIDER_SIDE_EFFECT_RISK", SIDE_EFFECT[path]
    elif path in SENSITIVE:
        group, reason = "SENSITIVE_LAB_GUARD", SENSITIVE[path]
    elif path in INPUTS:
        group, reason = "INPUT_OR_SCOPE_REQUIRED", INPUTS[path]
    elif path in selected:
        group, reason = "READ_ALLOWLIST", selected[path]
    elif path in UNVERIFIED_SCHEMA:
        group, reason = "SCHEMA_NOT_AVAILABLE", "EMPTY_RESPONSE_SCHEMA_NO_FULL_PASS"
    else:
        group, reason = "NOT_REVIEWED_FOR_DISPATCH", "NO_AUTOMATIC_CALL"
    return {"method": method, "path_template": path, "openapi_pointer": op["source_pointer"],
            "prior_block_reason": previous or "", "review_category": group, "reason": reason,
            "required_parameters": required, "plan_evidence": "NO_PLAN_DENIAL_ESTABLISHED"}
