"""Reprice an isolated Dutching model after independently supplied fixture fills."""
from dataclasses import dataclass
import re

from .dutching_optimal import Leg, SCALE, _bounded_int, maximize_worst_payout

_BPS = 10_000
_MAX_CENTS = 50_000
_REF = re.compile(r"[A-Za-z0-9_-]{1,64}\Z", re.ASCII)


@dataclass(frozen=True)
class QuoteBound:
    outcome: str
    price_micros: int
    adverse_slippage_bps: int
    fee_ceiling_micros: int
    min_cents: int
    cap_cents: int


@dataclass(frozen=True)
class FixtureFill:
    receipt: str
    outcome: str
    debit_cents: int
    payout_floor_cents: int


def reprice_fixture(quotes, fills, *, budget_cents):
    """Fixed budget preview with conservative cost bounds; no provider assumptions.

    Slippage is relative to the fixture price. The explicit fee ceiling is additive
    in millionths of SIM per share; no default fee or percentage inference.
    Prior debits include all modeled costs. Prior payout floors apply only to the
    named outcome; no credit is assumed in the uncovered scenario.
    """
    budget = _bounded_int(budget_cents, 1, _MAX_CENTS)
    if type(quotes) not in (tuple, list) or not 2 <= len(quotes) <= 20:
        raise ValueError("Invalid fixture quote count.")
    costs = {}
    for q in quotes:
        if (type(q) is not QuoteBound or type(q.outcome) is not str
                or not _REF.fullmatch(q.outcome) or q.outcome in costs):
            raise ValueError("Invalid or repeated fixture outcome.")
        price = _bounded_int(q.price_micros, 1, SCALE)
        slippage = _bounded_int(q.adverse_slippage_bps, 0, _BPS)
        fee = _bounded_int(q.fee_ceiling_micros, 0, SCALE)
        worst_price = (price * (_BPS + slippage) + _BPS - 1) // _BPS
        costs[q.outcome] = (_bounded_int(worst_price + fee, 1, 2 * SCALE), q.min_cents, q.cap_cents)
    if type(fills) not in (tuple, list) or len(fills) > 200:
        raise ValueError("Invalid fixture receipt collection.")
    credits = dict.fromkeys(costs, 0)
    seen, spent = set(), 0
    for fill in fills:
        if (type(fill) is not FixtureFill or type(fill.receipt) is not str
                or not _REF.fullmatch(fill.receipt) or fill.receipt in seen
                or type(fill.outcome) is not str or fill.outcome not in costs):
            raise ValueError("Unattributable or repeated fixture receipt.")
        seen.add(fill.receipt)
        spent += _bounded_int(fill.debit_cents, 1, budget - spent)
        credits[fill.outcome] += _bounded_int(fill.payout_floor_cents, 0, _MAX_CENTS * SCALE)
    legs = [Leg(outcome, *bounds, credits[outcome]) for outcome, bounds in costs.items()]
    return maximize_worst_payout(legs, remaining_cents=budget - spent, spent_cents=spent,
                                 coverage="uncovered_possible")
