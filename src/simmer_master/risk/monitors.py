"""Local SIM-only observation. A threshold crossing is never a fill or a send."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re

from .policy import identifier, RiskRefusal

_RATIO = re.compile(r"-?(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,8})?")


def ratio(value):
    if type(value) is not str or not _RATIO.fullmatch(value):
        raise RiskRefusal("Expected decimal ratio, not a percent or floating-point value")
    return Decimal(value)


def observe(*, venue, agent, market, side, expected_agent, expected_market,
            expected_side, observed_at, now, pnl_ratio, stop_loss, take_profit,
            halted=True, max_age=timedelta(seconds=30)):
    for key in (agent, market, expected_agent, expected_market):
        identifier(key)
    if (venue != "sim" or (agent, market, side) != (expected_agent, expected_market, expected_side)
            or side not in ("yes", "no") or type(halted) is not bool):
        raise RiskRefusal("Observation outside SIM position scope")
    if any(type(t) is not datetime or t.utcoffset() != timedelta(0) for t in (now, observed_at)):
        raise RiskRefusal("Expected UTC observation time")
    if type(max_age) is not timedelta or not timedelta(0) < max_age <= timedelta(minutes=5):
        raise RiskRefusal("Invalid freshness threshold")
    if not timedelta(0) <= now - observed_at <= max_age:
        raise RiskRefusal("Stale or future-dated observation")
    pnl, loss, gain = map(ratio, (pnl_ratio, stop_loss, take_profit))
    if not 0 < loss <= 1 or not 0 < gain <= 1 or pnl < -1:
        raise RiskRefusal("Invalid explicit threshold or P&L ratio")
    return {"trigger": "none" if halted else "stop_loss" if pnl <= -loss else "take_profit" if pnl >= gain else "none",
            "filled": False, "dispatched": False}
