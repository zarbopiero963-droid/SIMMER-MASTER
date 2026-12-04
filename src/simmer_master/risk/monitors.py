"""Local SIM-only observation. A threshold crossing is never a fill or a send."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from fractions import Fraction
import re

from .policy import identifier, RiskRefusal

_RATIO = re.compile(r"-?(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,8})?")


def ratio(value):
    if type(value) is not str or not _RATIO.fullmatch(value):
        raise RiskRefusal("Expected decimal ratio, not a percent or floating-point value")
    return Decimal(value)


def _scope(*, venue, agent, market, side, expected_agent, expected_market,
           expected_side, observed_at, now, halted, max_age):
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


def _decision(pnl, stop_loss, take_profit, halted):
    loss, gain = (Fraction(ratio(t)) for t in (stop_loss, take_profit))
    if not 0 < loss <= 1 or not 0 < gain <= 1 or pnl < -1:
        raise RiskRefusal("Invalid explicit threshold or P&L ratio")
    return {"trigger": "none" if halted else "stop_loss" if pnl <= -loss else "take_profit" if pnl >= gain else "none",
            "filled": False, "dispatched": False}


def observe(*, venue, agent, market, side, expected_agent, expected_market,
            expected_side, observed_at, now, pnl_ratio, stop_loss, take_profit,
            halted=True, max_age=timedelta(seconds=30)):
    _scope(venue=venue, agent=agent, market=market, side=side, expected_agent=expected_agent,
           expected_market=expected_market, expected_side=expected_side, observed_at=observed_at,
           now=now, halted=halted, max_age=max_age)
    return _decision(Fraction(ratio(pnl_ratio)), stop_loss, take_profit, halted)


def observe_fixture_position(*, currency, filled_shares_micros, quote_depth_micros, bid_micros,
                             basis_cents, fee_ceiling_cents, exposure_cap_cents,
                             stop_loss, take_profit, halted=True, max_age=timedelta(seconds=30),
                             venue, agent, market, side, expected_agent, expected_market,
                             expected_side, observed_at, now):
    """Use a scoped, fresh fixture close quote. This does not read or arm provider monitors."""
    _scope(venue=venue, agent=agent, market=market, side=side, expected_agent=expected_agent,
           expected_market=expected_market, expected_side=expected_side, observed_at=observed_at,
           now=now, halted=halted, max_age=max_age)
    if currency != "SIM":
        raise RiskRefusal("Expected SIM units")
    for value, lower, upper in (
        (filled_shares_micros, 1, 500_000_000), (quote_depth_micros, 0, 500_000_000),
        (bid_micros, 0, 1_000_000), (basis_cents, 1, 50_000),
        (fee_ceiling_cents, 0, 50_000), (exposure_cap_cents, 1, 50_000),
    ):
        if type(value) is not int or not lower <= value <= upper:
            raise RiskRefusal("Missing or invalid explicit fixture size, fee or limit")
    if quote_depth_micros < filled_shares_micros or basis_cents > exposure_cap_cents:
        raise RiskRefusal("Insufficient depth or position exceeds the modeled exposure limit")
    # Quote and shares are both in millionths. Round sale proceeds DOWN to cents
    # before subtracting the explicit ceiling. Do not silently clamp a net debit.
    gross = filled_shares_micros * bid_micros // 10_000_000_000
    if fee_ceiling_cents > gross:
        raise RiskRefusal("The modeled fee exceeds proceeds")
    net = gross - fee_ceiling_cents
    result = _decision(Fraction(net - basis_cents, basis_cents), stop_loss, take_profit, halted)
    return {**result, "basis_cents": basis_cents, "net_proceeds_floor_cents": net,
            "fee_ceiling_cents": fee_ceiling_cents, "provenance": "offline_fixture",
            "provider_monitor_verified": False}
