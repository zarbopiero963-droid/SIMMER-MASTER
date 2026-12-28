"""Certification matrix: 12 groups, every case classified by execution mode.

Modes
* OFFLINE         - runs without credentials or network (CI). ``refs`` are the
                    repository suites that carry the evidence.
* READ_ONLY       - authenticated GETs only (cert_read_only.py), manual on Agent37.
* SIM_WRITE       - virtual $SIM orders (cert_sim_write.py), manual, only with an
                    owner-written authorization file. ``buys`` = BUYs consumed.
* NOT_VERIFIABLE  - cannot be proven from outside with the repository's current
                    interfaces or without provider information; ``reason`` says why.
                    Never reported as PASS.

``depends_on`` names a PR whose code the case needs (e.g. PR #99: LIVE hard block
and local kill switch). Without it the runner reports BLOCKED, never PASS.
"""
from dataclasses import dataclass, field

MODES = ("OFFLINE", "READ_ONLY", "SIM_WRITE", "NOT_VERIFIABLE")
RESULTS = ("PASS", "FAIL", "BLOCKED", "NOT_VERIFIABLE", "NOT_RUN")
GROUPS = {
    1: "Idempotenza e timeout recovery",
    2: "Batch execution e atomicità",
    3: "SIM emergency kill switch",
    4: "Isolamento SIM/REAL",
    5: "MARKET e LIMIT orders",
    6: "Cancellazione e race conditions",
    7: "Stop-loss, take-profit e cashout",
    8: "Accounting e reconciliation",
    9: "REST/SDK/MCP parity",
    10: "Free-plan limits",
    11: "Crash recovery e continuità H24",
    12: "Storico, esportazione e paginazione",
}


@dataclass(frozen=True)
class Case:
    id: str
    group: int
    mode: str
    requirement: str
    interface: str
    endpoint: str
    expected: str
    refs: tuple = ()
    reason: str = ""
    buys: int = 0
    depends_on: str = ""
    derived_from: str = ""
    optional: bool = False
    tags: tuple = field(default=())


C = Case
CATALOG = (
    # 1. Idempotency and timeout recovery
    C("C01-OFF-01", 1, "OFFLINE", "A timed-out or interrupted SIM write is never re-dispatched, also across processes",
      "LOCAL", "journal claim", "Second dispatch refused; state AMBIGUOUS",
      refs=("tests/test_sim_order_cross_process.py", "tests/test_sim_provider_restart.py")),
    C("C01-OFF-02", 1, "OFFLINE", "An idempotency key bound to another instruction is refused",
      "LOCAL", "SimOrders", "IDEMPOTENCY_CONFLICT / BLOCKED_AUTHORIZATION",
      refs=("tests/pr06_sim_order_runtime_test.py", "tests/test_sim_lifecycle.py")),
    C("SW-IDEM-01", 1, "SIM_WRITE", "Repeating the exact submitted order sends no second POST",
      "REST via SimOrders/ProviderSimPost", "POST /api/sdk/trade (not sent)",
      "Local refusal (AmbiguousOrder AMBIGUOUS_COMMIT, no provider status); zero trade-POST transports built; SIM trade history for the market unchanged; anything else FAIL",
      depends_on="PR #99"),
    C("C01-NV-01", 1, "NOT_VERIFIABLE", "Provider-side de-duplication of a duplicate POST with the same idempotency_key",
      "REST", "POST /api/sdk/trade", "-",
      reason="Needs a raw duplicate POST outside the repository's guarded no-replay path; not built. "
             "Support cites idempotency_key but did not describe replay semantics (#88, 15/12)."),
    C("C01-NV-02", 1, "NOT_VERIFIABLE", "Authentic recovery after a provider timeout",
      "REST", "POST /api/sdk/trade", "-",
      reason="A provider timeout cannot be induced safely. The procedure (no retry, reconcile via "
             "receipt_ref against GET /api/sdk/trades) is exercised by SW-RECON-01."),
    # 2. Batch
    C("C02-OFF-01", 2, "OFFLINE", "Batch plan, preview and per-leg reconciliation; atomicity never asserted",
      "LOCAL", "execution/batches.py", "Per-leg correlation, 'atomicity: not_asserted'",
      refs=("tests/pr08_dutch_test.py", "tests/pr09_orders_test.py")),
    C("C02-NV-01", 2, "NOT_VERIFIABLE", "Authentic SIM batch BUY and its atomicity",
      "REST", "POST /api/sdk/trades/batch", "-",
      reason="The repository has no provider batch write path (batches.py is preview/reconcile only). "
             "Needs a separate write PR; Support confirms batch BUY exists on Free but not its atomicity."),
    # 3. Kill switch
    C("C03-OFF-01", 3, "OFFLINE", "Local kill switch: stops automations only, fail-closed, releasable",
      "LOCAL", "execution/sim_kill_switch.py", "Matrix tests green",
      refs=("tests/test_pr_a_sim_live_matrix.py",), depends_on="PR #99"),
    C("SW-KILL-01", 3, "SIM_WRITE", "With the switch HALTED an automated (strategy-grant) order is denied before any network write",
      "LOCAL + REST reads", "POST /api/sdk/trade (not sent)",
      "POLICY_DENIED/local_kill_switch; SIM trade history unchanged", depends_on="PR #99"),
    C("SW-KILL-02", 3, "SIM_WRITE", "With the switch HALTED a manual SIM order still executes",
      "REST via SimOrders", "POST /api/sdk/trade", "SW-LIFE-01 PASS while HALTED",
      depends_on="PR #99", derived_from="SW-LIFE-01"),
    C("SW-PAUSE-01", 3, "SIM_WRITE", "SIM orders execute while the provider account is paused",
      "REST via SimOrders", "POST /api/sdk/trade", "SW-LIFE-01 PASS with trading_paused=true",
      reason="Only if the account is already paused: the suite never changes account settings.",
      depends_on="PR #99", derived_from="SW-LIFE-01"),
    C("C03-NV-01", 3, "NOT_VERIFIABLE", "Provider-side SIM SL/TP monitors stop on a local halt",
      "REST", "/api/sdk/positions/{market_id}/monitor", "-",
      reason="Support: provider SIM SL monitors keep running while paused; the local switch cannot stop them. "
             "Removing monitors is out of scope (no indiscriminate deletion)."),
    # 4. Isolation
    C("RO-ISO-01", 4, "READ_ONLY", "sdk_real_trading_enabled is the boolean false",
      "REST", "GET /api/sdk/settings", "value is False (exact type)"),
    C("RO-ISO-02", 4, "READ_ONLY", "Account settings expose no conflicting real-money flag",
      "REST", "GET /api/sdk/user/settings", "absent or False"),
    C("RO-ISO-03", 4, "READ_ONLY", "The key belongs to the pinned, claimed, non-suspended agent",
      "REST", "GET /api/sdk/agents/me", "agent_id == pin; real_trading_enabled bool (claimed); status not suspended"),
    C("RO-ISO-04", 4, "READ_ONLY", "The repository's own write preflight admits this account",
      "LOCAL + REST", "sim_order._verify_provider_sim_scope", "No exception", depends_on="PR #99"),
    C("C04-OFF-01", 4, "OFFLINE", "Venue fixed to sim; LIVE profile rejected; preflight fail-closed",
      "LOCAL", "sim_order, operating_mode", "Tests green",
      refs=("tests/test_provider_sim_transport.py", "tests/fast/test_operating_mode_boundary.py")),
    C("C04-NV-01", 4, "NOT_VERIFIABLE", "A real LIVE attempt is refused",
      "-", "-", "-", reason="Forbidden by policy: no LIVE attempt, not even to observe a refusal."),
    # 5. Order types
    C("SW-LIFE-01", 5, "SIM_WRITE", "MARKET BUY by $SIM amount executes on venue sim",
      "REST via SimOrders/ProviderSimPost", "POST /api/sdk/trade",
      "Receipt correlates to exactly one new 'buy' trade; SIM position increases", buys=1, depends_on="PR #99"),
    C("C05-NV-01", 5, "NOT_VERIFIABLE", "LIMIT orders on SIM",
      "REST", "POST /api/sdk/trade", "-",
      reason="The documented trade schema has order_type (GTC/GTD/FOK/FAK) and price (docs_acquired/Trade.md), "
             "but their SIM semantics are undocumented and the repository write path sends only amount/shares "
             "market orders. DOCS_UNVERIFIED; needs a separate write PR."),
    # 6. Cancellation
    C("C06-OFF-01", 6, "OFFLINE", "Fixture order cancel/replace with revision fencing",
      "LOCAL", "execution/orders.py", "Stale revision refused", refs=("tests/pr09_orders_test.py",)),
    C("C06-OFF-02", 6, "OFFLINE", "Concurrent duplicate submissions claim once",
      "LOCAL", "journal", "One claim", refs=("tests/test_sim_order_cross_process.py",)),
    C("C06-NV-01", 6, "NOT_VERIFIABLE", "Authentic cancellation of an open SIM order",
      "REST/MCP", "DELETE /api/sdk/orders/{order_id}", "-",
      reason="Needs an open SIM order owned by the agent; observed SIM trades fill immediately and the repository "
             "has no cancel write path. No cancellation of existing orders."),
    # 7. SL/TP/cashout
    C("C07-OFF-01", 7, "OFFLINE", "Local risk monitors observe only and never send orders",
      "LOCAL", "risk/monitors.py", "Tests green", refs=("tests/pr10_risk_test.py",)),
    C("SW-LIFE-02", 7, "SIM_WRITE", "Partial SELL (partial cashout) of the position opened by SW-LIFE-01",
      "REST via SimOrders/ProviderSimPost", "POST /api/sdk/trade",
      "One new 'sell' trade; position decreases by the sold shares", depends_on="PR #99"),
    C("SW-LIFE-03", 7, "SIM_WRITE", "SELL of the remaining shares (full close)",
      "REST via SimOrders/ProviderSimPost", "POST /api/sdk/trade",
      "One new 'sell' trade; residual shares recorded exactly (no dust selling)", depends_on="PR #99"),
    C("C07-NV-01", 7, "NOT_VERIFIABLE", "Setting SL/TP on a SIM position",
      "REST", "POST /api/sdk/positions/{market_id}/monitor", "-",
      reason="Support (15/12): the manual monitor endpoint cannot set monitors on SIM positions."),
    # 8. Accounting
    C("C08-OFF-01", 8, "OFFLINE", "Ledger reconciliation oracle and managed accounting isolation",
      "LOCAL", "settlement_sim, storage", "Tests green",
      refs=("tests/test_sim_ledger_reconciliation_oracle.py", "tests/r06_managed_accounting_test.py")),
    C("RO-RECON-01", 8, "READ_ONLY", "Every open SIM position has trades in the agent's SIM history",
      "REST via PortfolioReads", "GET /api/sdk/positions, GET /api/sdk/trades",
      "Each position market appears in the bounded history scan, else reported (not inferred)"),
    C("SW-RECON-01", 8, "SIM_WRITE", "Each write receipt correlates to exactly one provider trade",
      "LOCAL + REST", "receipt_ref = sha256('simmer-sim-trade:'+trade_id)", "Exactly one match per write, still there unchanged in the last history read",
      depends_on="PR #99", derived_from="SW-LIFE-01"),
    C("SW-RECON-02", 8, "SIM_WRITE", "SIM balance delta equals the cost/proceeds of the run's trades",
      "REST", "GET /api/sdk/portfolio, GET /api/sdk/trades",
      "Exact equality of balances with more than two decimals -> PASS; within 0.01 (two rounded balances) -> NOT_VERIFIABLE; balance not re-read -> BLOCKED; otherwise FAIL, numbers recorded",
      depends_on="PR #99", derived_from="SW-LIFE-03"),
    # 9. Parity
    C("C09-OFF-01", 9, "OFFLINE", "SDK read adapter preserves the scoped contract",
      "LOCAL", "adapters/sdk_read.py", "Tests green", refs=("tests/pr03_sdk_read_test.py",)),
    C("RO-PAR-01", 9, "READ_ONLY", "Repository portfolio projection equals the raw REST SIM bucket",
      "REST raw vs PortfolioReads", "GET /api/sdk/portfolio?venue=sim", "balance, pnl, positions_count equal"),
    C("RO-PAR-02", 9, "READ_ONLY", "Repository positions projection equals the raw REST rows",
      "REST raw vs PortfolioReads", "GET /api/sdk/positions?venue=sim&status=active", "same (market, side, shares) set"),
    C("RO-PAR-03", 9, "READ_ONLY", "Official Python SDK reads equal REST",
      "SDK vs REST", "simmer-sdk SimmerClient.readonly: get_portfolio, get_positions, get_trades, get_markets, get_settings",
      "SIM bucket, positions set, trade ids, market ids and quotes, common settings flags equal",
      reason="Needs the official simmer-sdk in an isolated interpreter (--sdk-python); otherwise NOT_RUN."),
    C("RO-PAR-04", 9, "READ_ONLY", "Official native simmer-mcp reads equal REST",
      "MCP vs REST", "simmer-mcp stdio: get_portfolio, get_positions, simmer_get_markets",
      "SIM bucket, positions set, market ids and quotes equal; write tools not marked read-only",
      reason="Needs the official simmer-mcp server (--mcp-server); otherwise NOT_RUN. "
             "Trade history and settings are not exposed by the MCP server."),
    # 10. Free plan
    C("RO-FREE-01", 10, "READ_ONLY", "Rate-limit headers observed on authenticated reads",
      "REST", "all READ_ONLY GETs", "Rate-limit headers observed and no 429 -> PASS; no header -> NOT_VERIFIABLE"),
    C("RO-FREE-02", 10, "READ_ONLY", "Account trading limits are recorded as published",
      "REST", "GET /api/sdk/settings", "sdk_max_trade_amount, sdk_daily_limit, sdk_daily_spent recorded raw",
      reason="Whether these limits apply to $SIM is undocumented: recorded, not interpreted."),
    C("SW-FREE-01", 10, "SIM_WRITE", "The suite respects the 120 s SIM cooldown and its BUY budget",
      "LOCAL", "Pacer, BuyBudget", "No 429 on orders or reads; attempts (probes included) within budget and >= 120 s apart; one attempt -> NOT_VERIFIABLE", depends_on="PR #99",
      derived_from="SW-LIFE-03"),
    C("C10-NV-01", 10, "NOT_VERIFIABLE", "Provider refusal at the 51st BUY or inside the cooldown",
      "REST", "POST /api/sdk/trade", "-",
      reason="Not provoked: it would consume the daily BUY allowance. Limits recorded from Support (#88)."),
    # 11. Crash recovery and H24
    C("C11-OFF-01", 11, "OFFLINE", "Restart without replay; worker continuity",
      "LOCAL", "journal, ops worker", "Tests green",
      refs=("tests/test_sim_provider_restart.py", "tests/hard/test_pr17_worker.py")),
    C("C11-NV-01", 11, "NOT_VERIFIABLE", "H24 continuity on Agent37",
      "Agent37", "-", "-", reason="Needs a long-running observation window, not a single certification run."),
    # 12. History and pagination
    C("RO-HIST-01", 12, "READ_ONLY", "History contains only the pinned agent's SIM trades",
      "REST via PortfolioReads", "GET /api/sdk/trades?venue=sim&agent_id=pin", "Raw REST rows and projection: venue sim, agent pin, unique ids, same count; empty history -> NOT_VERIFIABLE"),
    C("RO-HIST-02", 12, "READ_ONLY", "Pagination is consistent (no duplicates or gaps between pages)",
      "REST via PortfolioReads", "GET /api/sdk/trades limit/offset",
      "pages(2)+pages(2) == page(4) when the history is stable during the read"),
    C("RO-HIST-03", 12, "READ_ONLY", "A history timeout answers 504 (Support fix of 10/12)",
      "REST", "GET /api/sdk/trades", "Recorded only if observed",
      reason="Not provoked; PASS only if a 504 is actually observed.", optional=True),
    C("C12-OFF-01", 12, "OFFLINE", "Trade history cursor, window and scope validation",
      "LOCAL", "portfolio.py", "Tests green", refs=("tests/pr07_portfolio_runtime_test.py",)),
)

BY_ID = {case.id: case for case in CATALOG}
SIM_WRITE_IDS = tuple(case.id for case in CATALOG if case.mode == "SIM_WRITE")
READ_ONLY_IDS = tuple(case.id for case in CATALOG if case.mode == "READ_ONLY")
