"""SIM cashout composition and read-only settlement reconciliation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
import hashlib
import hmac
import json
import re

from .execution.sim_order import Order, ProviderSimPost, SimOrders, SimPost, _require_lane
from .execution.sim_preview import MAX_QUANTITY_CHARS, _positive_quantity
from .policy import validate_sim_trade_market
from .portfolio import (PortfolioReads, reject, safe_position_ref, verify_no_populated_other_venue,
                        verify_sim_projection_scope)
from .rest_reads import ProviderError, SimmerRestReads
from .sim_monetary_units import Amount, Denomination, Unit
from .storage.journal import Journal

_POS = re.compile(r"simpos_[a-f0-9]{64}")
_RECEIPT = re.compile(r"[A-Za-z0-9_-]{1,128}")
_QTY = re.compile(r"(?:0|[1-9][0-9]*)(?:[.][0-9]+)?")


class SimClose:
    def __init__(self, portfolio, orders, *, observe_close=None):
        if type(portfolio) is not PortfolioReads or type(orders) is not SimOrders:
            raise ValueError("Scoped portfolio and order adapters required")
        provider_lane = type(orders.post) is ProviderSimPost
        if not provider_lane:
            if type(orders.post) is not SimPost:
                reject("BLOCKED_AUTHORIZATION")
            orders.post.require_offline()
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
        return self._close(None, position_ref=position_ref, venue=venue, dry_run=dry_run,
                           close_all=close_all, idempotency_key=idempotency_key, shares=shares)

    def _call(self, args, *, before_claim=None, admit=None):
        return self._close(before_claim, admit=admit, **args)

    def _close(self, before_claim, *, admit=None, position_ref: str, venue, dry_run, close_all, idempotency_key, shares=None):
        if venue != "sim" or type(dry_run) is not bool:
            reject("POLICY_DENIED")
        if (type(close_all) is not bool or close_all != (shares is None)
                or type(position_ref) is not str or not _POS.fullmatch(position_ref)
                or type(idempotency_key) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{16,128}",idempotency_key)):
            reject("VALIDATION_ERROR")
        if shares is not None:
            try:
                shares = _positive_quantity(shares)
            except ValueError:
                reject("VALIDATION_ERROR")
        if (self.orders.strategy_grant is not None and self.orders.kill_switch is not None
                and self.orders.kill_switch.halted()):
            # Strategy cashouts stop before any provider read, journal or POST.
            raise ProviderError("POLICY_DENIED", "SIM automation kill switch is engaged.",
                                phase="local_kill_switch")
        pin = self.orders.pin
        _require_lane(self.orders.post, pin, self.orders.api_key)
        if type(self.orders.post) is ProviderSimPost:
            owner, raw = self.portfolio.client._read_explicit_sim_projection(
                "/api/sdk/positions", venue="sim")
            if owner != pin:
                reject("SCOPE_DENIED")
            verify_sim_projection_scope(raw)
            # Quantity and owner decide a close; an expiry without offset is not interpreted.
            positions = self.portfolio._decode_positions(owner, raw, require_owner=True,
                                                         include_resolves_at=False)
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
                if type(self.orders.post) is ProviderSimPost:
                    return self.orders._call(wire, before_claim=before_claim, admit=admit)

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
                dependencies = dict(
                    journal=self.orders.journal, pin=pin, api_key=self.orders.api_key,
                    identity=self.orders.identity, post=self.orders.post,
                    attest=attest, limits=self.orders.limits,
                    kill_switch=self.orders.kill_switch,
                )
                if self.orders.strategy_grant is None:
                    close_orders = SimOrders(**dependencies, permit=self.orders.permit)
                else:
                    strategy, grant_id = self.orders.strategy_grant
                    close_orders = SimOrders.for_strategy(**dependencies, strategy=strategy,
                                                          grant_id=grant_id)
                return close_orders._call(wire, before_claim=before_claim, admit=admit)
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
    if (before != amount(expected_before) or shares <= 0 or Fraction(before) - Fraction(after) != shares
            or gross <= 0 or gross > shares or fee > gross or Fraction(closing) - Fraction(opening) != Fraction(gross) - Fraction(fee)):
        reject("BLOCKED_PROVIDER_CONTRACT")
    exact = []
    for value in (before, after, shares, opening, closing, gross, fee):
        encoded = format(value, "f")
        exact.append(encoded.rstrip("0").rstrip(".") if "." in encoded else encoded)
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


@dataclass(frozen=True)
class SimAccountingSnapshot:
    """Private normalized input from an observer; not an attestation itself."""

    scope_sha256: str
    position_ref: str
    balance: Amount | None
    holding: Amount | None


@dataclass(frozen=True)
class SimExecutionAmounts:
    """Amounts from the separately correlated trade, not estimates or inferred fees."""

    scope_sha256: str
    position_ref: str
    action: str
    quantity: Amount | None
    gross: Amount | None
    fee_charged: Amount | None


@dataclass(frozen=True)
class SimAccountingCheck:
    position_matches: bool | None
    balance_matches: bool | None


def compare_sim_accounting(before, after, fill):
    """Check arithmetic only, not source authenticity, chronology, or causality.

    A missing balance, holding, gross, or charged fee stays unknown, including
    missing position rows filtered as dust. No entry cost basis means no P&L
    claim. This check issues no receipt and has no access to the order journal.
    """
    if (type(before) is not SimAccountingSnapshot or type(after) is not SimAccountingSnapshot
            or type(fill) is not SimExecutionAmounts or fill.action not in ("buy", "sell")):
        raise ValueError("Invalid SIM accounting inputs")
    if (type(fill.scope_sha256) is not str or not re.fullmatch(r"[a-f0-9]{64}", fill.scope_sha256)
            or type(fill.position_ref) is not str or not _POS.fullmatch(fill.position_ref)
            or any((x.scope_sha256, x.position_ref) != (fill.scope_sha256, fill.position_ref)
                   for x in (before, after))):
        raise ValueError("SIM accounting observations have different scopes")

    capital = Denomination(Unit.SIM)
    instrument = Denomination(Unit.OUTCOME_SHARES, fill.position_ref)

    def verify(expected, *amounts):
        if any(x is not None and (type(x) is not Amount or x.denomination != expected or x.value < 0)
               for x in amounts):
            raise ValueError("Invalid SIM account amount or denomination")

    verify(capital, before.balance, after.balance, fill.gross, fill.fee_charged)
    verify(instrument, before.holding, after.holding, fill.quantity)
    if fill.quantity is not None and fill.quantity.value <= 0:
        raise ValueError("A correlated trade must have a positive quantity")

    position = balance = None
    buy = fill.action == "buy"
    if all(x is not None for x in (before.holding, after.holding, fill.quantity)):
        observed = after.holding - before.holding if buy else before.holding - after.holding
        position = observed == fill.quantity
    if all(x is not None for x in (before.balance, after.balance, fill.gross, fill.fee_charged)):
        observed = before.balance - after.balance if buy else after.balance - before.balance
        expected = fill.gross + fill.fee_charged if buy else fill.gross - fill.fee_charged
        balance = observed == expected
    return SimAccountingCheck(position, balance)

@dataclass(frozen=True)
class SimCloseQuantityCheck:
    reported_buy_minus_visible_before: Amount | None
    visible_before_minus_requested: Amount | None
    requested_minus_reported_sold: Amount | None
    reported_buy_minus_reported_sold: Amount | None
    reported_close_quantity_matches: bool | None


def compare_sim_close_quantities(before, after, *, buy_fill, requested, sell_fill):
    """Compare separately sourced quantities without assigning a cause or an ACK.

    Buy and sell fills are supplied already correlated to this position by the
    caller. A missing active row is not a zero holding. Signed discrepancies
    are retained even if the order or the provider's report exceeded the
    visible holding. This pure comparison makes no claim about realized P&L,
    prior acquisitions, provider rounding, fees, or settlement.
    """
    if (type(before) is not SimAccountingSnapshot or type(after) is not SimAccountingSnapshot
            or type(before.scope_sha256) is not str
            or re.fullmatch(r"[a-f0-9]{64}", before.scope_sha256) is None
            or type(before.position_ref) is not str or _POS.fullmatch(before.position_ref) is None
            or (after.scope_sha256, after.position_ref) != (before.scope_sha256, before.position_ref)):
        raise ValueError("SIM close observations have different or invalid scopes")
    unit = Denomination(Unit.OUTCOME_SHARES, before.position_ref)
    for name, value in (("visible_before", before.holding), ("visible_after", after.holding),
                        ("buy_fill", buy_fill), ("requested", requested), ("sell_fill", sell_fill)):
        if value is not None and (type(value) is not Amount or value.denomination != unit
                                  or value.value < 0
                                  or (name in {"buy_fill", "requested", "sell_fill"} and value.value == 0)):
            raise ValueError("Invalid SIM close quantity or denomination")

    def delta(left, right):
        return None if left is None or right is None else left - right

    # Compare against the visible pre-SELL holding, never the older BUY
    # quantity. Explicit zero at the end and all exact quantities are required.
    exact = None
    if all(x is not None for x in (before.holding, after.holding, requested, sell_fill)):
        exact = before.holding == requested == sell_fill and after.holding.value == 0
    return SimCloseQuantityCheck(
        delta(buy_fill, before.holding), delta(before.holding, requested),
        delta(requested, sell_fill), delta(buy_fill, sell_fill), exact,
    )


@dataclass(frozen=True)
class ObservedSimAccounting:
    intent_sha256: str
    started_utc: datetime
    balance_read_utc: datetime
    position_read_utc: datetime
    snapshot: SimAccountingSnapshot
    fixture: bool


def observe_sim_accounting(portfolio, *, intent, journal):
    """Produce one private, non-atomic observation, without ordering or persistence.

    The timestamps are local read boundaries, not provider cutoffs. The caller
    still needs to bind observations on opposite sides of the actual attempt.
    A provider omission is never interpreted as an explicit zero holding.
    """
    if (type(portfolio) is not PortfolioReads or type(portfolio.client) is not SimmerRestReads
            or type(intent) is not Order or intent.dry_run is not False
            or intent.side not in ("yes", "no") or intent.action not in ("buy", "sell")
            or type(journal) is not Journal or intent.market is None):
        raise ValueError("An explicit SIM accounting scope and intent are required")
    validate_sim_trade_market(intent.market)
    client = portfolio.client
    pin = client._sim_pin
    if type(pin) is not str or hashlib.sha256(
            ("sim/local/v1:" + pin).encode("ascii")).hexdigest() != journal.scope:
        raise ValueError("SIM accounting and journal scopes differ")
    intent_sha = hashlib.sha256(intent.wire()).hexdigest()
    position = safe_position_ref(pin, intent.market, intent.side)

    def now(previous=None):
        value = portfolio.clock()
        if (type(value) is not datetime or value.utcoffset() != timedelta(0)
                or (previous is not None and value < previous)):
            raise ValueError("Invalid or decreasing UTC observation clock")
        return value

    began = now()
    owner, raw = client._read_explicit_sim_projection("/api/sdk/portfolio", venue="sim")
    if owner != pin or raw.get("agent_id", pin) != pin:
        reject("SCOPE_DENIED")
    summary = portfolio._decode_portfolio(raw)
    if raw["sim"].get("agent_id", pin) != pin:
        reject("SCOPE_DENIED")
    balance = summary["sim"]["balance"]
    balance_at = now(began)
    owner, raw = client._read_explicit_sim_projection("/api/sdk/positions", venue="sim")
    if owner != pin or raw.get("agent_id", pin) != pin:
        reject("SCOPE_DENIED")
    verify_sim_projection_scope(raw)
    verify_no_populated_other_venue(raw)
    rows = portfolio._decode_positions(pin, raw, require_owner=True, include_zero=True,
                                       include_resolves_at=False)
    holding = next((shares for market, side, shares, _ in rows
                    if (market, side) == (intent.market, intent.side)), None)
    holding_at = now(balance_at)
    snapshot = SimAccountingSnapshot(journal.scope, position,
        None if balance is None else Amount.from_decimal(balance, Denomination(Unit.SIM)),
        None if holding is None else Amount.from_decimal(holding, Denomination(Unit.OUTCOME_SHARES, position)))
    return ObservedSimAccounting(intent_sha, began, balance_at, holding_at, snapshot, client.fixture_mode)


def decode_sim_accounting_receipt(entry, *, expected_position):
    """Decode a hash-verified private record, without asserting source or fill."""
    if (type(entry) is not dict or set(entry) != {
            "schema", "phase", "journal_checkpoint", "ack", "operation", "intent_sha256",
            "scope_sha256", "position_ref", "fixture", "bounds_utc", "balance", "holding",
            "build_sha", "evidence_class"} or not _POS.fullmatch(expected_position)
            or entry["position_ref"] != expected_position
            or any(type(entry[key]) is not str or re.fullmatch(r"[a-f0-9]{64}", entry[key]) is None
                   for key in ("scope_sha256", "intent_sha256"))
            or type(entry["fixture"]) is not bool
            or type(entry["build_sha"]) is not str
            or re.fullmatch(r"[a-f0-9]{40}", entry["build_sha"]) is None):
        raise ValueError("Invalid private SIM accounting fields")

    wire_times = entry["bounds_utc"]
    if type(wire_times) is not list or len(wire_times) != 3:
        raise ValueError("Invalid SIM accounting time bounds")
    times = []
    for value in wire_times:
        if type(value) is not str or not 1 <= len(value) <= 32:
            raise ValueError("Invalid SIM accounting timestamp")
        stamp = datetime.fromisoformat(value)
        if stamp.isoformat() != value or stamp.utcoffset() != timedelta(0):
            raise ValueError("SIM accounting timestamp must be canonical UTC")
        times.append(stamp)
    if not times[0] <= times[1] <= times[2]:
        raise ValueError("Reversed SIM accounting time bounds")

    def decode(value, denomination):
        if value is None:
            return None
        if type(value) is not dict or set(value) != {"unit", "scope", "numerator", "denominator"}:
            raise ValueError("Invalid SIM accounting amount")
        n, d = value["numerator"], value["denominator"]
        if (type(n) is not str or re.fullmatch(r"0|[1-9][0-9]{0,35}", n) is None
                or type(d) is not str or re.fullmatch(r"[1-9][0-9]{0,18}", d) is None):
            raise ValueError("Invalid SIM accounting rational")
        fraction = Fraction(int(n), int(d))
        result = Amount(fraction, denomination)
        if fraction >= 10**18 or 10**18 % fraction.denominator or result.wire() != value:
            raise ValueError("Noncanonical or cross-unit SIM accounting amount")
        return result

    snapshot = SimAccountingSnapshot(entry["scope_sha256"], expected_position,
        decode(entry["balance"], Denomination(Unit.SIM)),
        decode(entry["holding"], Denomination(Unit.OUTCOME_SHARES, expected_position)))
    return ObservedSimAccounting(entry["intent_sha256"], *times, snapshot, entry["fixture"])
