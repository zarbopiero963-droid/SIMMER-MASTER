"""Offline-capable accounting check for a separately authenticated SIM evidence set.

A trusted caller must bind and authenticate HTTP evidence independently, including
the receipt, complete ledger window and paired portfolio/position observations.
This module is not a raw API decoder, does not certify provenance, and cannot
place, retry, promote, or otherwise mutate an order.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
import re

from .sim_lifecycle import FillBinding, FillObservation, ReconciledFill, reconcile_fill
from .sim_order import Order
from ..quantities import MAX_QUANTITY_CHARS
from ..portfolio import safe_position_ref
from ..settlement_sim import ObservedSimAccounting, SimAccountingSnapshot
from ..sim_monetary_units import Amount, Denomination, Unit
from ..provider_http import ProviderError


@dataclass(frozen=True)
class SimExecutionEvidence:
    """Normalized fields explicitly present in an authenticated source, never defaults."""

    scope: str
    trade_id: str
    venue: str
    market: str
    side: str
    action: str
    status: str
    shares: str
    gross_sim: str
    charged_fee_sim: str
    fill_price: str
    evidence_sha256: str


@dataclass(frozen=True)
class SimReceiptAccounting:
    status: str
    reason: str | None = None
    fill: ReconciledFill | None = None
    receipt_sha256: str | None = None
    ledger_sha256: str | None = None


def _utc(value):
    return type(value) is datetime and value.utcoffset() == timedelta(0)


def _decimal(value):
    if (type(value) is not str or len(value) > MAX_QUANTITY_CHARS
            or re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value) is None):
        raise ValueError("Invalid or missing exact decimal")
    return Fraction(Decimal(value))


def _snapshot_numbers(value, scope, position):
    snap = value.snapshot
    if type(snap) is not SimAccountingSnapshot or (snap.scope_sha256, snap.position_ref) != (scope, position):
        raise ValueError("Snapshot scope differs")
    output = []
    for amount, unit in ((snap.balance, Denomination(Unit.SIM)),
                         (snap.holding, Denomination(Unit.OUTCOME_SHARES, position))):
        if type(amount) is not Amount or amount.denomination != unit or amount.value < 0:
            raise ValueError("Snapshot is missing or denomination differs")
        # Never round a fractional observation to a decimal to force a match.
        with localcontext(Context(prec=2 * MAX_QUANTITY_CHARS + 2)):
            d = Decimal(amount.value.numerator) / Decimal(amount.value.denominator)
        if Fraction(d) != amount.value:
            raise ValueError("Snapshot has no supported exact decimal")
        output.append(format(d, "f"))
    return output


def compare_sim_receipt(order, *, expected, receipt, ledger, ledger_occurrences,
                        before, after, attempt_started_utc, attempt_finished_utc):
    """Check correlation, execution price and arithmetic; never certify a provider fill.

    Inputs are private normalized evidence from a trusted caller. Their types,
    digest syntax and agreement are not proof of authenticity. A missing field
    blocks, even when a value could be calculated from other unproven fields.
    """
    if (type(order) is not Order or type(expected) is not FillBinding
            or type(expected.scope) is not str
            or re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", expected.scope) is None
            or order.dry_run is not False):
        return SimReceiptAccounting("BLOCKED", "order_scope")
    if type(receipt) is not SimExecutionEvidence or type(ledger) is not SimExecutionEvidence:
        return SimReceiptAccounting("BLOCKED", "receipt_or_ledger_missing")
    if type(ledger_occurrences) is not int or ledger_occurrences != 1:
        return SimReceiptAccounting("BLOCKED", "ledger_not_unique")
    target = (expected.scope, expected.trade_id, "sim", order.market, order.side, order.action)
    for row in (receipt, ledger):
        fields = (row.scope, row.trade_id, row.venue, row.market, row.side, row.action)
        if any(type(x) is not str for x in fields) or fields != target:
            return SimReceiptAccounting("BLOCKED", "receipt_or_ledger_scope")
        if type(row.evidence_sha256) is not str or not re.fullmatch(r"[a-f0-9]{64}", row.evidence_sha256):
            return SimReceiptAccounting("BLOCKED", "evidence_digest_missing")
        if type(row.status) is not str or row.status not in ("filled", "partial"):
            return SimReceiptAccounting("BLOCKED", "execution_not_observed")
    if receipt.evidence_sha256 == ledger.evidence_sha256:
        return SimReceiptAccounting("BLOCKED", "separate_ledger_evidence_missing")
    try:
        values = [tuple(_decimal(x) for x in (r.shares, r.gross_sim, r.charged_fee_sim, r.fill_price))
                  for r in (receipt, ledger)]
    except ValueError:
        return SimReceiptAccounting("BLOCKED", "execution_amount_missing_or_invalid")
    if values[0] != values[1] or receipt.status != ledger.status:
        return SimReceiptAccounting("BLOCKED", "receipt_ledger_disagree")
    shares, gross, _, price = values[0]
    if shares <= 0 or not 0 < price <= 1:
        return SimReceiptAccounting("BLOCKED", "execution_amount_missing_or_invalid")
    if shares * price != gross:
        # A rounded provider display price may disagree with exact multiplication.
        # We have no authenticated precision contract permitting a tolerance.
        return SimReceiptAccounting("BLOCKED", "execution_price_convention_unqualified")
    if (any(type(x) is not ObservedSimAccounting or x.fixture is not False
            or x.intent_sha256 != expected.intent_sha256 for x in (before, after))):
        return SimReceiptAccounting("BLOCKED", "scoped_nonfixture_snapshots_missing")
    times = (before.started_utc, before.balance_read_utc, before.position_read_utc,
             attempt_started_utc, attempt_finished_utc, after.started_utc,
             after.balance_read_utc, after.position_read_utc)
    if not all(map(_utc, times)) or sorted(times) != list(times) or not times[2] < times[3] < times[4] < times[5]:
        return SimReceiptAccounting("BLOCKED", "snapshot_time_bounds")
    scope = sha256(("sim/local/v1:" + expected.scope).encode("ascii")).hexdigest()
    try:
        position = safe_position_ref(expected.scope, order.market, order.side)
        cash0, pos0 = _snapshot_numbers(before, scope, position)
        cash1, pos1 = _snapshot_numbers(after, scope, position)
        fill = reconcile_fill(order, expected, FillObservation(
            expected, "sim", order.market, order.side, order.action, ledger.shares,
            ledger.gross_sim, ledger.charged_fee_sim, pos0, pos1, cash0, cash1,
            ledger.evidence_sha256, ledger.status, ledger_occurrences))
    except (ValueError, ProviderError):
        return SimReceiptAccounting("BLOCKED", "snapshot_or_fill_mismatch")
    return SimReceiptAccounting("ACCOUNTING_MATCH", fill=fill,
                                receipt_sha256=receipt.evidence_sha256,
                                ledger_sha256=ledger.evidence_sha256)
