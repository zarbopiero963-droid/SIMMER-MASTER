"""Pure SIM reconciliation arithmetic; no network or execution permissions.

Inputs must be normalized by a separately authenticated provider observer.
A matching snapshot is necessary, not sufficient, for authentic certification.
"""
from decimal import Decimal
from dataclasses import dataclass


@dataclass(frozen=True)
class SimMovement:
    trade_id: str
    agent_id: str
    market_id: str
    side: str
    action: str
    venue: str
    shares: Decimal
    cash_delta: Decimal
    fee: Decimal


def verify_movement(movement: SimMovement, *, expected_trade_id: str,
                    expected_agent_id: str, expected_market_id: str,
                    expected_side: str, expected_action: str,
                    balance_before: Decimal, balance_after: Decimal,
                    shares_before: Decimal, shares_after: Decimal,
                    ledger_occurrences: int) -> bool:
    """Check exact identity and net cash/share changes for an isolated fill.

    cash_delta is the signed net ledger cash movement, inclusive of fees.
    Concurrent unrelated movements require separate attribution before use.
    """
    if type(movement) is not SimMovement:
        return False
    if (movement.venue != "sim" or movement.trade_id != expected_trade_id
            or movement.agent_id != expected_agent_id
            or movement.market_id != expected_market_id
            or movement.side != expected_side or movement.side not in ("yes", "no")
            or movement.action != expected_action or movement.action not in ("buy", "sell")
            or not all(type(v) is str and v for v in
                       (expected_trade_id, expected_agent_id, expected_market_id))
            or type(ledger_occurrences) is not int or ledger_occurrences != 1):
        return False
    values = (movement.shares, movement.cash_delta, movement.fee,
              balance_before, balance_after, shares_before, shares_after)
    if any(type(v) is not Decimal or not v.is_finite() for v in values):
        return False
    if movement.shares <= 0 or movement.fee < 0 or min(
            balance_before, balance_after, shares_before, shares_after) < 0:
        return False
    # Integer ratios avoid rounding under the ambient Decimal context.
    from fractions import Fraction
    q, cash, fee, b0, b1, s0, s1 = map(Fraction, values)
    if movement.action == "buy":
        return cash < 0 and -cash >= fee and b1 - b0 == cash and s1 - s0 == q
    return cash + fee >= 0 and b1 - b0 == cash and s1 - s0 == -q
