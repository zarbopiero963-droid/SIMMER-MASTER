"""Read-only SIM execution accounting, independent from permission and dispatch.

Inputs are normalized observations from a trusted reader, not provider payloads.
Matching values or a digest alone do not authenticate a fill. A caller must
verify source provenance and supply the independently obtained expected binding.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from hashlib import sha256
import json
import re

from .sim_movement import SimMovement, verify_isolated_fill, verify_authorized_fill
from .sim_order import Order, deny
from .sim_preview import MAX_QUANTITY_CHARS
from ..storage.journal import Journal, JournalDenied


_SCOPE = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_TRADE = re.compile(r"[A-Za-z0-9_-]{1,128}")
_OP = re.compile(r"op_[a-f0-9]{32}")
_SHA = re.compile(r"[a-f0-9]{64}")
_AMOUNT = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")


def _require(condition):
    if not condition:
        deny("BLOCKED_PROVIDER_CONTRACT")


def _match(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _amount(value):
    _require(type(value) is str and len(value) <= MAX_QUANTITY_CHARS and _AMOUNT.fullmatch(value))
    return Decimal(value)


def _decimal(value):
    encoded = format(value, "f")
    if "." in encoded:
        encoded = encoded.rstrip("0").rstrip(".")
    return "0" if value.is_zero() else encoded


@dataclass(frozen=True)
class FillBinding:
    """Identity plus immutable journal intent and exact provider trade ID."""

    scope: str
    operation_id: str
    intent_sha256: str
    trade_id: str


def _valid_binding(binding):
    return (type(binding) is FillBinding and _match(_SCOPE, binding.scope)
            and _match(_OP, binding.operation_id) and _match(_TRADE, binding.trade_id)
            and _match(_SHA, binding.intent_sha256))


@dataclass(frozen=True)
class FillObservation:
    binding: FillBinding
    venue: str
    market: str
    side: str
    action: str
    shares: str
    gross_sim: str
    fee_sim: str | None
    position_before: str
    position_after: str
    balance_before: str
    balance_after: str
    ledger_sha256: str
    execution_status: str  # Normalized from authoritative evidence, never assumed.
    ledger_occurrences: int | None = None  # Verified by the observer over complete history.


@dataclass(frozen=True)
class ReconciledFill:
    digest: str
    gross_sim: str
    fee_sim: str
    cash_delta_sim: str
    position_after: str
    complete_request: bool


def reconcile_fill(order: Order, expected: FillBinding, observation: FillObservation) -> ReconciledFill:
    """Check one exact SIM fill. May raise on missing or conflicting evidence.

    A smaller fill stays partial even if marked terminal; a matching observation is not
    authorization to retry, place a compensating order, or confirm a journal.
    """
    _require(type(order) is Order and order.dry_run is False
             and type(order.action) is str and order.action in ("buy", "sell")
             and type(order.side) is str and order.side in ("yes", "no"))
    qty = {"amount" if order.action == "buy" else "shares": order.quantity}
    _require(order == Order.parse(dict(market_id=order.market, side=order.side, action=order.action,
                                     venue="sim", dry_run=False, idempotency_key=order.key, **qty)))
    _require(_valid_binding(expected) and expected.intent_sha256 == sha256(order.wire()).hexdigest())
    _require(type(observation) is FillObservation and _valid_binding(observation.binding)
             and observation.binding == expected
             and type(observation.venue) is str and observation.venue == "sim"
             and all(type(x) is str for x in (observation.market, observation.side, observation.action))
             and (observation.market, observation.side, observation.action)
             == (order.market, order.side, order.action)
             and _match(_SHA, observation.ledger_sha256)
             and type(observation.execution_status) is str
             and observation.execution_status in ("filled", "partial"))
    shares, gross, fee, pos0, pos1, cash0, cash1 = map(_amount, (
        observation.shares, observation.gross_sim, observation.fee_sim,
        observation.position_before, observation.position_after,
        observation.balance_before, observation.balance_after,
    ))
    # Integer and fractional extremes can be combined in intermediate results.
    with localcontext(Context(prec=2 * MAX_QUANTITY_CHARS + 2)):
        requested = Decimal(order.quantity)
        delta = (gross + fee).copy_negate() if order.action == "buy" else gross - fee
        movement = SimMovement(
            observation.binding.trade_id, observation.binding.scope, observation.market,
            observation.side, observation.action, observation.venue, shares, delta, fee,
        )
        _require(verify_isolated_fill(
            movement, authorized_quantity=requested, require_full=False,
            expected_trade_id=expected.trade_id, expected_agent_id=expected.scope,
            expected_market_id=order.market, expected_side=order.side, expected_action=order.action,
            balance_before=cash0, balance_after=cash1, shares_before=pos0, shares_after=pos1,
            ledger_occurrences=observation.ledger_occurrences,
        ))
        complete = verify_authorized_fill(movement, authorized_quantity=requested, require_full=True)
        record = _digest_input(expected, order, observation, (shares, gross, fee, pos0, pos1, cash0, cash1))
        digest = sha256(json.dumps(record, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
        return ReconciledFill(digest, _decimal(gross), _decimal(fee), _decimal(delta),
                              _decimal(pos1), complete and observation.execution_status == "filled")


def _digest_input(expected, order, observation, values):
    return ["sim-fill-accounting-v2", expected.scope, expected.operation_id, expected.intent_sha256,
            expected.trade_id, order.market, order.side, order.action, "sim",
            observation.ledger_sha256, observation.ledger_occurrences, observation.execution_status, *map(_decimal, values)]


@dataclass(frozen=True)
class ReconciledRoundTrip:
    digest: str
    trade_count: int
    fees_sim: str
    gross_pnl_sim: str
    net_pnl_sim: str


def reconcile_round_trip(steps: tuple) -> ReconciledRoundTrip:
    """Check a new position's BUY and successive SELLs down to zero.

    Every element is an (Order, independently expected FillBinding,
    FillObservation) triple in execution order. Shared wallet activity or an
    uncorroborated/partial fill leaves this round trip unqualified.
    """
    return _reconcile_round_trip(steps)[0]


def _reconcile_round_trip(steps):
    _require(type(steps) is tuple and 2 <= len(steps) <= 16
             and all(type(step) is tuple and len(step) == 3 for step in steps))
    digests, ops, orders, ids = [], set(), set(), set()
    prior = scope_market_side = None
    with localcontext(Context(prec=2 * MAX_QUANTITY_CHARS + 2)):
        gross_pnl = fee_total = Decimal(0)
        for i, (order, expected, observation) in enumerate(steps):
            fill = reconcile_fill(order, expected, observation)
            _require(fill.complete_request and order.action == ("buy" if i == 0 else "sell"))
            _require(expected.operation_id not in ops and order.key not in orders and expected.trade_id not in ids)
            ops.add(expected.operation_id)
            orders.add(order.key)
            ids.add(expected.trade_id)
            here = expected.scope, order.market, order.side
            before = _amount(observation.position_before), _amount(observation.balance_before)
            after = _amount(observation.position_after), _amount(observation.balance_after)
            if i == 0:
                _require(before[0] == 0)
                scope_market_side, starting_cash = here, before[1]
            else:
                _require(here == scope_market_side and before == prior and before[0] > 0)
            prior = after
            gross_pnl += _amount(fill.gross_sim) * (-1 if i == 0 else 1)
            fee_total += _amount(fill.fee_sim)
            digests.append(fill.digest)
        net_pnl = gross_pnl - fee_total
        _require(prior[0] == 0 and prior[1] - starting_cash == net_pnl)
        digest = sha256(("sim-round-trip-v1:" + ":".join(digests)).encode("ascii")).hexdigest()
        result = ReconciledRoundTrip(digest, len(digests), _decimal(fee_total), _decimal(gross_pnl),
                                     _decimal(net_pnl))
        return result, digests


def reconcile_simulated_round_trip(steps, *, journal):
    """Report a closed fixture position only when its proof is already in the journal.

    No persistence, authenticity claim or permission to dispatch follows from
    this check. It uses a single read snapshot to detect intervening conflicts.
    """
    _require(type(journal) is Journal)
    result, digests = _reconcile_round_trip(steps)
    bindings, observations = [], {}
    for (order, expected, _), digest in zip(steps, digests):
        _require(expected.scope == journal.scope)
        receipt_digest = sha256(("simmer-sim-trade:" + expected.trade_id).encode("ascii")).hexdigest()
        bindings.append((order.key, expected.operation_id, expected.intent_sha256, receipt_digest))
        observations[order.key] = digest
    try:
        journal.inspect_sim_fixture_legs(bindings, confirmed_observations=observations)
    except JournalDenied:
        deny("BLOCKED_PROVIDER_CONTRACT")
    return result
