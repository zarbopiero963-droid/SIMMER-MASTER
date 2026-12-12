"""Exact dimensional amounts for hypothetical observations; no venue or account access."""
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
import re

_TEXT = re.compile(r"-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,18})?\Z")
_SCOPE = re.compile(r"[A-Za-z0-9_.:-]{1,192}\Z")
_EVIDENCE = re.compile(r"[0-9a-f]{64}\Z")


class Unit(str, Enum):
    PUSD = "pUSD"
    USD = "USD"
    SIM = "SIM"
    OUTCOME_SHARES = "outcome_shares"
    NORMALIZED_CLAIM_NOTIONAL = "claim_notional_unit"


@dataclass(frozen=True)
class Denomination:
    unit: Unit
    scope: str | None = None

    def __post_init__(self):
        if type(self.unit) is not Unit:
            raise ValueError("An explicit unit is required")
        scoped = self.unit in {Unit.OUTCOME_SHARES, Unit.NORMALIZED_CLAIM_NOTIONAL}
        if scoped:
            if type(self.scope) is not str or not _SCOPE.fullmatch(self.scope):
                raise ValueError("Attested instrument or quote basis required")
        elif self.scope is not None:
            raise ValueError("Unexpected denomination scope")


@dataclass(frozen=True)
class Amount:
    value: Fraction
    denomination: Denomination

    def __post_init__(self):
        if type(self.value) is not Fraction or type(self.denomination) is not Denomination:
            raise ValueError("Expected an exact amount and explicit denomination")

    @classmethod
    def from_decimal(cls, value, denomination):
        if type(value) is not str or not _TEXT.fullmatch(value):
            raise ValueError("Expected bounded decimal text (no float or exponent)")
        return cls(Fraction(value), denomination)

    def wire(self):
        return {"numerator": str(self.value.numerator), "denominator": str(self.value.denominator),
                "unit": self.denomination.unit.value, "scope": self.denomination.scope}

    def _same(self, other):
        if type(other) is not Amount or self.denomination != other.denomination:
            raise ValueError("Cross-denomination arithmetic is prohibited")

    def __add__(self, other):
        self._same(other)
        return Amount(self.value + other.value, self.denomination)

    def __sub__(self, other):
        self._same(other)
        return Amount(self.value - other.value, self.denomination)


def _digest(value):
    return type(value) is str and _EVIDENCE.fullmatch(value) is not None


@dataclass(frozen=True)
class QualifiedConversion:
    """Trusted registry record; authority verifies document/source before admission.

    No built-in pUSD/USD parity, share/price conversion, SIM FX, or reverse rate.
    Record validity is checked against an explicit analysis clock.
    """
    source: Denomination
    target: Denomination
    rate: Fraction
    context: str
    valid_from_ms: int
    valid_until_ms: int
    proof_sha256: str

    def __post_init__(self):
        if (type(self.source) is not Denomination or type(self.target) is not Denomination
                or self.source == self.target or type(self.rate) is not Fraction or self.rate <= 0
                or type(self.context) is not str or not _SCOPE.fullmatch(self.context)
                or type(self.valid_from_ms) is not int or type(self.valid_until_ms) is not int
                or not 0 <= self.valid_from_ms < self.valid_until_ms <= 2**53-1
                or not _digest(self.proof_sha256)):
            raise ValueError("Invalid qualified conversion record")


def convert(amount, target, *, rule=None, context=None, as_of_ms=None):
    if type(amount) is not Amount or type(target) is not Denomination:
        raise ValueError("Expected explicit denomination")
    if amount.denomination == target:
        return amount
    if (type(rule) is not QualifiedConversion or rule.source != amount.denomination or rule.target != target
            or context != rule.context or type(as_of_ms) is not int
            or not rule.valid_from_ms <= as_of_ms < rule.valid_until_ms):
        raise ValueError("Conversion not qualified for direction, context and time")
    return Amount(amount.value * rule.rate, target)


@dataclass(frozen=True)
class QualifiedFee:
    """Supplied amount, not a calculator; evidence is validated upstream.

    Context pins the snapshot/analysis, independently documented fee policy,
    and its already verified applicability. Missing or unknown stays None.
    """
    amount: Amount
    context: str
    policy_sha256: str
    application_sha256: str

    def __post_init__(self):
        if (type(self.amount) is not Amount or self.amount.value < 0
                or self.amount.denomination.unit is Unit.OUTCOME_SHARES
                or type(self.context) is not str or not _SCOPE.fullmatch(self.context)
                or not _digest(self.policy_sha256) or not _digest(self.application_sha256)):
            raise ValueError("Fee requires a nonnegative documented amount and exact context")


@dataclass(frozen=True)
class CostBreakdown:
    gross: Amount
    adverse_slippage: Amount | None
    fee: Amount | None
    net: Amount | None


def cost_breakdown(*, side, gross, context, adverse_slippage=None, fee=None):
    """Gross already includes the modeled price impact; do not subtract it twice.

    Net means modeled outgoing cost for asks and incoming proceeds for bids.
    """
    if (side not in ("asks", "bids") or type(gross) is not Amount or gross.value < 0
            or gross.denomination.unit is Unit.OUTCOME_SHARES
            or type(context) is not str or not _SCOPE.fullmatch(context)):
        raise ValueError("Expected explicit context, side, and nonnegative monetary/notional gross")
    if adverse_slippage is not None:
        gross._same(adverse_slippage)
        if adverse_slippage.value < 0:
            raise ValueError("Adverse slippage cannot be negative")
    if fee is None:
        return CostBreakdown(gross, adverse_slippage, None, None)
    if type(fee) is not QualifiedFee or fee.context != context:
        raise ValueError("Fee proof is not qualified for this result")
    net = gross + fee.amount if side == "asks" else gross - fee.amount
    return CostBreakdown(gross, adverse_slippage, fee.amount, net)
