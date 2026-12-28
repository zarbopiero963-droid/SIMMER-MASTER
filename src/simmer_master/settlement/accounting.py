"""Match explicit settlement observations. Pure arithmetic: no provider, no redemption."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import hashlib
import re

from ..provider_http import ProviderError
from ..quantities import MAX_QUANTITY_CHARS

_RECEIPT = re.compile(r"[A-Za-z0-9_-]{1,128}")
_QTY = re.compile(r"(?:0|[1-9][0-9]*)(?:[.][0-9]+)?")


def reject(code):
    raise ProviderError(code, "SIM portfolio scope or provider response could not be verified.")


@dataclass(frozen=True)
class SettlementObservation:
    scope: str
    receipt: str
    side: str
    resolved_outcome: str
    position_before: str
    position_after: str
    balance_before: str
    balance_after: str
    payout: str
    void_basis: str | None = None


def amount(value):
    if type(value) is not str or len(value) > MAX_QUANTITY_CHARS or not _QTY.fullmatch(value):
        reject("BLOCKED_PROVIDER_CONTRACT")
    return Decimal(value)


def reconcile_settlement(observation, *, expected_scope, observed_receipts):
    """Match explicit SIM closure+payout observations; never redeem or dispatch.

    Return a digest tied to the exact input. Caller must obtain paired provider
    snapshots and a distinct read-only receipt, and retain digests durably.
    """
    if (type(observation) is not SettlementObservation or observation.scope!=expected_scope
            or type(observation.receipt) is not str or not _RECEIPT.fullmatch(observation.receipt)
            or observation.receipt in observed_receipts or observation.side not in ("yes","no")
            or observation.resolved_outcome not in ("yes","no","void")):
        reject("BLOCKED_PROVIDER_CONTRACT")
    before, after = amount(observation.position_before), amount(observation.position_after)
    credit = amount(observation.payout)
    if observation.resolved_outcome=="void":
        basis = amount(observation.void_basis)
        expected = basis
    else:
        if observation.void_basis is not None:
            reject("BLOCKED_PROVIDER_CONTRACT")
        expected = before if observation.side==observation.resolved_outcome else Decimal(0)
    if (before<=0 or after!=0 or credit!=expected or
            Fraction(amount(observation.balance_after)) - Fraction(amount(observation.balance_before)) != credit):
        reject("BLOCKED_PROVIDER_CONTRACT")
    return hashlib.sha256(repr(observation).encode()).hexdigest()
