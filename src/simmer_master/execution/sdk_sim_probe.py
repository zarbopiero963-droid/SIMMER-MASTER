"""One explicitly authorized native SDK SIM leg, with custom protected transport.

Not exposed by MCP or the public CLI; a qualification runner must pin the agent,
version and operator-approved intent, and reconcile raw receipts independently.
"""
from decimal import Decimal
import hmac
import re
from functools import partial

import anyio

from ..policy import PROVIDER_ORIGIN
from ..portfolio import PortfolioReads, verify_sim_projection_scope
from ..rest_reads import SimmerRestReads
from ..sim_catalog_scope import SimCatalogScope
from .sdk_sim_guard import sdk_sim_dispatch
from .sim_order import Order, _fixed_sim_post, _read_sim_write_settings, deny


def invoke_pinned_sim_sdk(*, order, approved, journal, agent, api_key):
    """Fail closed before dispatch, and return a provisional SDK result only."""
    if (type(order) is not Order or order != approved or order.dry_run
            or type(agent) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", agent)
            or type(api_key) is not str or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,512}", api_key)):
        deny("BLOCKED_AUTHORIZATION")
    from simmer_sdk import SimmerClient, __version__
    if __version__ != "0.27.3":
        deny("BLOCKED_PROVIDER_CONTRACT")

    settings, identity = _read_sim_write_settings(agent, api_key)
    actual = identity.get("agent_id")
    if (type(actual) is not str or not hmac.compare_digest(agent, actual)
            or type(identity.get("real_trading_enabled")) is not bool
            or settings.get("sdk_real_trading_enabled") is not False):
        deny("SCOPE_DENIED")

    reads = SimmerRestReads(api_key=api_key, authorised_sim_agent_id=agent,
                            catalog_enabled=True, portfolio_enabled=True)
    found = SimCatalogScope(reads).page(venue="sim", ids=[order.market], limit=1)
    if len(found["markets"]) != 1:
        deny("BLOCKED_PROVIDER_CONTRACT")
    market = found["markets"][0]
    if market["status"] != "active" or market.get("sim_tradeable") is not True:
        deny("BLOCKED_PROVIDER_CONTRACT")
    qty = Decimal(order.quantity)
    balance = PortfolioReads(reads).portfolio(venue="sim")["sim"]["balance"]
    if balance is None or order.action == "buy" and qty > Decimal(balance):
        deny("BLOCKED_AUTHORIZATION")

    pin, data = reads._read_explicit_sim_projection("/api/sdk/positions", venue="sim")
    verify_sim_projection_scope(data)
    if (pin != agent or ("agent_id" in data and data["agent_id"] != agent)
            or any(data.get(k) for k in ("next_cursor", "has_more", "truncated"))):
        deny("SCOPE_DENIED")
    # Simmer may attest the owner in the authenticated response envelope,
    # rather than repeat it on each row. Explicit row conflicts still fail.
    # Only authorize from quantity and owner, not expiry analytics. In
    # particular, do not reinterpret a provider timestamp without an offset.
    positions = PortfolioReads._decode_positions(agent, data, require_owner=data.get("agent_id") != agent,
                                                  include_resolves_at=False)
    held = {s: Decimal(q) for m, s, q, _ in positions if m == order.market}
    qty_held = held.get(order.side, Decimal(0))
    if (order.action == "buy" and held or order.action == "sell" and qty > qty_held):
        deny("BLOCKED_AUTHORIZATION")

    def send(wire):
        return anyio.run(partial(_fixed_sim_post, wire, api_key, 10, capture_non_success=True))

    hook = sdk_sim_dispatch(order=order, journal=journal, agent=agent, holdings=qty_held, send=send)
    # No account setting is changed: here live=True selects remote execution
    # rather than local PAPER. The SDK and its hook still require venue="sim".
    client = SimmerClient(api_key=api_key, base_url=PROVIDER_ORIGIN, venue="sim", live=True,
                          process_risk_alerts=False, _ignore_env_wallets=True)
    client._session.request = hook
    try:
        # The independently fetched market positions above serve as the
        # anti-rebuy check. No implicit unscoped SDK position GET.
        return client.trade(order.market, order.side, venue="sim", action=order.action,
                            allow_rebuy=True, dry_run=False,
                            **{"amount" if order.action == "buy" else "shares": float(qty)})
    finally:
        client._session.close()
