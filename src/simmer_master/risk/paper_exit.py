"""Pure local PAPER threshold decisions; no order, storage, network, or authorization."""
from dataclasses import dataclass
from fractions import Fraction

from ..execution.paper import Snapshot, _decimal, _ts


@dataclass(frozen=True)
class PaperExitDecision:
    """An informational signal, never an order or proof of attainable fill."""

    reason: str
    gross: Fraction | None = None
    modeled_fee: Fraction | None = None
    net_return: Fraction | None = None


def _threshold(value, *, stop):
    if value is None:
        return None
    parsed = _decimal(value)
    if parsed <= 0 or (stop and parsed > 1):
        raise ValueError("Invalid PAPER risk threshold")
    return parsed


def decide_paper_exit(*, mode, token, quantity, basis, snapshot, now_ms, freshness_ms,
                      fee_rate, stop_loss=None, take_profit=None):
    """Compare full-depth modeled liquidation return with PAPER basis.

    Thresholds are exact decimal ratios: '0.1' is 10%. Basis includes modeled
    entry fees; modeled exit fees use the same unrounded curve as the ledger.
    Existing ledger quantity and basis must be independently read by a trusted
    caller for the token. A stale, non-open, unbound, or unreconciled snapshot
    produces no actionable valuation. Public depth is hypothetical and even
    valid book data cannot certify a fill or a trade entitlement.
    """
    if type(mode) is not str or mode != "PAPER":
        raise ValueError("Explicit PAPER mode is required")
    if type(quantity) is not Fraction or quantity <= 0 or type(basis) is not Fraction or basis <= 0:
        raise ValueError("PAPER holding requires positive exact quantity and basis")
    stop = _threshold(stop_loss, stop=True)
    profit = _threshold(take_profit, stop=False)
    if stop is None and profit is None:
        raise ValueError("A PAPER risk threshold is required")
    rate = _decimal(fee_rate)
    if rate >= 1:
        raise ValueError("Invalid PAPER modeled fee rate")
    now, age = _ts(now_ms), _ts(freshness_ms)
    if type(snapshot) is not Snapshot:
        return PaperExitDecision("NO_QUALIFIED_BOOK")
    try:
        bids, _ = snapshot.normalized(token, now_ms=now, freshness_ms=age)
    except ValueError:
        return PaperExitDecision("NO_QUALIFIED_BOOK")
    remaining, gross, fee = quantity, Fraction(0), Fraction(0)
    for price, size in bids:
        filled = min(remaining, size)
        gross += filled * price
        fee += filled * rate * price * (1 - price)
        remaining -= filled
        if not remaining:
            break
    if remaining:
        return PaperExitDecision("INSUFFICIENT_OBSERVED_DEPTH")
    net_return = (gross - fee - basis) / basis
    reason = "NO_THRESHOLD_MET"
    if stop is not None and net_return <= -stop:
        reason = "STOP_LOSS"
    elif profit is not None and net_return >= profit:
        reason = "TAKE_PROFIT"
    return PaperExitDecision(reason, gross, fee, net_return)
