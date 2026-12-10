"""SIM cashout composition and read-only settlement reconciliation."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import hmac
import json
import re

from .execution.sim_order import Order, ProviderSimPost, SimOrders, _require_lane
from .portfolio import PortfolioReads, reject, safe_position_ref, verify_sim_projection_scope

_POS = re.compile(r"simpos_[a-f0-9]{64}")
_RECEIPT = re.compile(r"[A-Za-z0-9_-]{1,128}")
_QTY = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:[.][0-9]{1,8})?")


class SimClose:
    def __init__(self, portfolio, orders, *, observe_close=None):
        if type(portfolio) is not PortfolioReads or type(orders) is not SimOrders:
            raise ValueError("Scoped portfolio and order adapters required")
        _require_lane(orders.post, orders.pin, orders.api_key)
        provider_lane = type(orders.post) is ProviderSimPost
        if not (portfolio.client.fixture_mode is not provider_lane
                and portfolio.client._sim_pin and portfolio.client._api_key
                and portfolio.client._sim_pin == orders.pin
                and type(orders.api_key) is str
                and hmac.compare_digest(portfolio.client._api_key, orders.api_key)):
            raise ValueError("Portfolio and order identity/lane must match")
        if observe_close is not None and not callable(observe_close):
            raise ValueError("Cashout snapshot observer must be callable")
        self.portfolio, self.orders, self.observe_close = portfolio, orders, observe_close

    def call(self, *, position_ref: str, venue, dry_run, close_all, idempotency_key, shares=None):
        if venue != "sim" or type(dry_run) is not bool:
            reject("POLICY_DENIED")
        if (type(close_all) is not bool or close_all != (shares is None)
                or type(position_ref) is not str or not _POS.fullmatch(position_ref)
                or type(idempotency_key) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}",idempotency_key)):
            reject("VALIDATION_ERROR")
        if shares is not None and (type(shares) is not str or not _QTY.fullmatch(shares) or Decimal(shares)<=0):
            reject("VALIDATION_ERROR")
        pin = self.orders.pin
        _require_lane(self.orders.post, pin, self.orders.api_key)
        if type(self.orders.post) is ProviderSimPost:
            owner, raw = self.portfolio.client._read_explicit_sim_projection(
                "/api/sdk/positions", venue="sim")
            if owner != pin:
                reject("SCOPE_DENIED")
            verify_sim_projection_scope(raw)
            positions = self.portfolio._decode_positions(owner, raw, require_owner=True)
        else:
            positions = self.portfolio._positions(require_owner=True)
        for market,side,on_hand,_ in positions:
            if hmac.compare_digest(position_ref, safe_position_ref(pin,market,side)):
                holding = Decimal(on_hand)
                qty = on_hand if close_all else shares
                if Decimal(qty)>holding:
                    reject("SCOPE_DENIED")
                wire = dict(market_id=market,side=side,action="sell",shares=qty,venue="sim",
                            dry_run=dry_run,idempotency_key=idempotency_key)
                Order.parse(wire)
                def attest(request, receipt):
                    if self.observe_close is None:
                        return None
                    return reconcile_cashout(
                        self.observe_close(request, receipt),
                        expected_scope=pin, expected_position=position_ref, expected_receipt=receipt,
                        expected_before=on_hand, expected_shares=request.quantity,
                    )
                # A generic order digest is not evidence that a specific position and
                # SIM balance were reconciled. Use a separate paired-snapshot observer.
                return SimOrders(
                    journal=self.orders.journal, pin=pin, api_key=self.orders.api_key,
                    identity=self.orders.identity, permit=self.orders.permit,
                    post=self.orders.post, attest=attest, limits=self.orders.limits,
                ).call(**wire)
        reject("SCOPE_DENIED")


@dataclass(frozen=True)
class CashoutObservation:
    scope: str
    position_ref: str
    receipt: str
    position_before: str
    position_after: str
    balance_before: str
    balance_after: str
    gross_sim: str
    fee_sim: str


def reconcile_cashout(observation, *, expected_scope, expected_position, expected_receipt,
                      expected_before, expected_shares):
    """Prove exact position and net SIM balance deltas in paired fixture snapshots."""
    if (type(observation) is not CashoutObservation
            or type(expected_scope) is not str or not expected_scope
            or observation.scope != expected_scope
            or type(expected_position) is not str or not _POS.fullmatch(expected_position)
            or observation.position_ref != expected_position
            or type(expected_receipt) is not str or not _RECEIPT.fullmatch(expected_receipt)
            or observation.receipt != expected_receipt):
        reject("BLOCKED_PROVIDER_CONTRACT")
    before, after = amount(observation.position_before), amount(observation.position_after)
    shares = amount(expected_shares)
    gross, fee = amount(observation.gross_sim), amount(observation.fee_sim)
    opening, closing = amount(observation.balance_before), amount(observation.balance_after)
    if (before != amount(expected_before) or shares <= 0 or before - after != shares
            or gross <= 0 or gross > shares or fee > gross or closing - opening != gross - fee):
        reject("BLOCKED_PROVIDER_CONTRACT")
    exact = [format(x.normalize(), "f") for x in (before, after, shares, opening, closing, gross, fee)]
    record = ["fixture-cashout-v1", expected_scope, expected_position, expected_receipt, *exact]
    return hashlib.sha256(json.dumps(record, separators=(",", ":")).encode()).hexdigest()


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
    if type(value) is not str or not _QTY.fullmatch(value):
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
            amount(observation.balance_after)-amount(observation.balance_before)!=credit):
        reject("BLOCKED_PROVIDER_CONTRACT")
    return hashlib.sha256(repr(observation).encode()).hexdigest()
