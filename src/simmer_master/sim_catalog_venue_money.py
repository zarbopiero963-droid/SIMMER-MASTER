"""Internal monetary projection for a qualified read-only book; no provider access."""
from dataclasses import dataclass
from fractions import Fraction
import re

from .sim_monetary_units import Amount, Denomination, Unit, cost_breakdown

_HEX = re.compile(r"[0-9a-f]{64}\Z")
_LABEL = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_NUM = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,18})?\Z")
_UINT = re.compile(r"(?:0|[1-9][0-9]{0,127})\Z")
_FORMULA = "polymarket_v2_rate_power_pretrade"


def _digest(value):
    return type(value) is str and _HEX.fullmatch(value) is not None


@dataclass(frozen=True)
class BookEvidenceKey:
    """Constructed by trusted internal adapters after market/token attestation."""
    market_id: str
    outcome: str
    snapshot_sha256: str

    def __post_init__(self):
        if (type(self.market_id) is not str or not _LABEL.fullmatch(self.market_id)
                or self.outcome not in ("YES", "NO") or not _digest(self.snapshot_sha256)):
            raise ValueError("Invalid book evidence key")


@dataclass(frozen=True)
class ObservedFeeCurve:
    """Internal, already corroborated source record bound to this exact book.

    Syntax, equality and digest checks are not a substitute for checking source
    authenticity, matching native instrument and observing applicable metadata.
    No rounding or settlement rules are inferred.
    """
    book: BookEvidenceKey
    unit: Unit
    rate: Fraction
    exponent: int
    source_sha256: str
    formula_source_sha256: str
    formula: str

    def __post_init__(self):
        if (type(self.book) is not BookEvidenceKey or self.unit is not Unit.PUSD
                or type(self.rate) is not Fraction or not 0 <= self.rate <= 1
                or type(self.exponent) is not int or not 1 <= self.exponent <= 16
                or not _digest(self.source_sha256) or not _digest(self.formula_source_sha256)
                or self.formula != _FORMULA):
            raise ValueError("Unsupported or unqualified fee curve")


def _number(text):
    if type(text) is not str or not _NUM.fullmatch(text):
        raise ValueError("Invalid exact decimal level")
    return Fraction(text)


def _rational(data):
    if (type(data) is not dict or set(data) != {"numerator", "denominator"}
            or any(type(x) is not str or not _UINT.fullmatch(x) for x in data.values())
            or data["denominator"] == "0"):
        raise ValueError("Invalid exact model amount")
    return Fraction(int(data["numerator"]), int(data["denominator"]))


def _allocation(levels, side, quantity):
    if type(levels) is not list or len(levels) > 500:
        raise ValueError("Invalid book levels")
    previous, left, total, used = None, quantity, Fraction(), []
    for row in levels:
        if type(row) is not dict or set(row) != {"price", "shares"}:
            raise ValueError("Invalid book level")
        p, q = _number(row["price"]), _number(row["shares"])
        if (not 0 < p <= 1 or q <= 0 or previous is not None and
                (p <= previous if side == "asks" else p >= previous)):
            raise ValueError("Invalid book ordering or bounds")
        previous = p
        take = min(q, left)
        if take:
            used.append((p, take))
            total += p * take
            left -= take
    return used, total, left


def project_money(*, book_key, model, levels, observed_fee_curve=None):
    """Project amounts from the internal model without promoting venue fee/settlement.

    Recheck modeled allocation before producing any per-market unrounded estimate.
    This adapter must not directly accept MCP tool arguments or deserialize source proofs.
    """
    if (type(book_key) is not BookEvidenceKey or type(model) is not dict
            or model.get("hypothetical_only") is not True
            or model.get("venue") != "polymarket" or model.get("market_id") != book_key.market_id
            or model.get("outcome_id") != book_key.outcome
            or model.get("notional_unit") != Unit.NORMALIZED_CLAIM_NOTIONAL.value
            or model.get("book_side") not in ("asks", "bids")):
        raise ValueError("Model not bound to this book")
    side, status = model["book_side"], model.get("status")
    if status not in ("MODELLED_FULL", "MODELLED_PARTIAL", "EMPTY_BOOK", "STALE", "UNATTESTED"):
        raise ValueError("Unsupported model status")
    result = {"gross": None, "adverse_slippage": None, "fee": None, "net": None,
              "unrounded_fee_estimate": None, "fee_status": "MODEL_NOT_AVAILABLE"}
    if status in ("STALE", "UNATTESTED"):
        return result

    quant, gross = (_rational(model[n]) for n in ("modelled_shares", "modelled_notional"))
    used, rechecked_gross, left = _allocation(levels, side, quant)
    if (left or gross != rechecked_gross or len(used) != model.get("levels_used")
            or (not quant and (status != "EMPTY_BOOK" or levels))
            or (quant and status == "EMPTY_BOOK")):
        raise ValueError("Gross or allocation does not match the book")
    if quant:
        best = used[0][0]
        impact = gross - best * quant if side == "asks" else best * quant - gross
        if (_rational(model["reference_price"]) != best
                or _rational(model["adverse_price_difference"]) != impact / quant):
            raise ValueError("Reference price or impact mismatch")
    else:
        impact = None

    basis = Denomination(Unit.NORMALIZED_CLAIM_NOTIONAL, f"{book_key.market_id}:{book_key.outcome}")
    breakdown = cost_breakdown(side=side, gross=Amount(gross, basis), context=book_key.snapshot_sha256,
                               adverse_slippage=None if impact is None else Amount(impact, basis))
    result.update(gross=breakdown.gross.wire(), fee_status="FEE_UNRESOLVED",
                  adverse_slippage=None if breakdown.adverse_slippage is None
                  else breakdown.adverse_slippage.wire())
    if (used and type(observed_fee_curve) is ObservedFeeCurve
            and observed_fee_curve.book == book_key):
        estimate = sum((pqty * observed_fee_curve.rate * (price * (1-price))**observed_fee_curve.exponent
                        for price, pqty in used), Fraction())
        result["unrounded_fee_estimate"] = Amount(estimate, Denomination(Unit.PUSD)).wire()
        result["fee_status"] = "THEORETICAL_UNROUNDED_ONLY"
    return result
