"""Exact SIM batch mapping and local preview/recovery. No HTTP dispatcher."""
from decimal import Decimal
from hashlib import sha256

from .orders import _KEY, fail, fingerprint, ident, preview_result
from .sim_lifecycle import FillBinding, FillObservation, reconcile_fill
from .sim_order import Order
from .sim_preview import _positive_quantity
from ..storage.journal import OP, Journal, JournalDenied


def batch_plan(trades,*,venue,dry_run,idempotency_key):
    if venue!="sim" or type(dry_run) is not bool:
        fail("POLICY_DENIED")
    ident(idempotency_key,_KEY)
    if type(trades) is not list or not 1<=len(trades)<=20:
        fail("VALIDATION_ERROR")
    legs=[]
    markets=set()
    for i,raw in enumerate(trades):
        if type(raw) is not dict or set(raw)-{"market_id","action","side","amount","shares"}:
            fail("VALIDATION_ERROR")
        leg_key="batch-leg-"+fingerprint([idempotency_key,i])[:48]
        order=Order.parse(dict(raw,venue="sim",dry_run=dry_run,idempotency_key=leg_key))
        if order.market in markets:
            # No documented upstream opaque per-leg correlation identifier.
            fail("BLOCKED_PROVIDER_CONTRACT")
        markets.add(order.market)
        legs.append((leg_key,order))
    return legs


def _checked_legs(legs, *, dry_run):
    if type(dry_run) is not bool or type(legs) not in (list, tuple) or not 1 <= len(legs) <= 20:
        fail("VALIDATION_ERROR")
    keys, markets = set(), set()
    for leg in legs:
        if type(leg) is not tuple or len(leg) != 2:
            fail("VALIDATION_ERROR")
        key, order = leg
        ident(key, _KEY)
        if type(order) is not Order or order.key != key or order.dry_run is not dry_run:
            fail("VALIDATION_ERROR")
        size = {"amount" if order.action == "buy" else "shares": order.quantity}
        if order != Order.parse(dict(market_id=order.market, action=order.action, side=order.side,
                                     venue="sim", dry_run=dry_run, idempotency_key=key, **size)):
            fail("VALIDATION_ERROR")
        if key in keys or order.market in markets:
            fail("BLOCKED_PROVIDER_CONTRACT")
        keys.add(key)
        markets.add(order.market)


def batch_wire(legs, *, dry_run):
    _checked_legs(legs, dry_run=dry_run)
    rows = [order._render_wire(single=False) for _, order in legs]
    tag = b"true" if dry_run else b"false"
    return b'{"venue":"sim","dry_run":' + tag + b',"atomic":false,"trades":[' + b','.join(rows) + b']}'


def _exact_observed_quantity(value):
    # Reuse the decimal grammar of the already-authorized order. Parsing and
    # comparisons are exact and do not round in the caller's Decimal context.
    try:
        return Decimal(_positive_quantity(value))
    except ValueError:
        fail("BLOCKED_PROVIDER_CONTRACT")


def _reconcile_simulated(legs, rows):
    _checked_legs(legs, dry_run=False)
    if type(rows) is not list or len(rows) > len(legs):
        fail("BLOCKED_PROVIDER_CONTRACT")
    allowed = {o.market: (leg, o) for leg, o in legs}
    by_market, seen = {}, set()
    for r in rows:
        if type(r) is not dict or set(r) - {"venue", "market_id", "action", "side", "state",
                                             "receipt", "spent", "filled_shares"}:
            fail("BLOCKED_PROVIDER_CONTRACT")
        market = r.get("market_id")
        if r.get("venue") != "sim" or type(market) is not str or market not in allowed:
            fail("BLOCKED_PROVIDER_CONTRACT")
        _, order = allowed[market]
        if market in by_market or r.get("action") != order.action or r.get("side") != order.side:
            fail("BLOCKED_PROVIDER_CONTRACT")
        state = r.get("state")
        if state not in ("ack", "rejected", "observed_fill", "observed_partial"):
            fail("BLOCKED_PROVIDER_CONTRACT")
        if state in ("observed_fill", "observed_partial"):
            receipt = ident(r.get("receipt"))
            if receipt in seen:
                fail("BLOCKED_PROVIDER_CONTRACT")
            seen.add(receipt)
            shares = _exact_observed_quantity(r.get("filled_shares"))
            if order.action == "buy":
                observed = _exact_observed_quantity(r.get("spent"))
            else:
                if "spent" in r:
                    fail("BLOCKED_PROVIDER_CONTRACT")
                observed = shares
            expected = Decimal(order.quantity)
            if observed > expected or (observed == expected) != (state == "observed_fill"):
                fail("BLOCKED_PROVIDER_CONTRACT")
        elif any(r.get(k) is not None for k in ("receipt", "spent", "filled_shares")):
            fail("BLOCKED_PROVIDER_CONTRACT")
        by_market[market] = ("unknown" if state == "ack" else state, r.get("receipt"))
    return {leg: by_market.get(o.market, ("unknown", None)) for leg, o in legs}


def reconcile_simulated(legs, rows):
    """Reconcile isolated fixture execution only; never infer fills from acknowledgements."""
    return {key: state for key, (state, _) in _reconcile_simulated(legs, rows).items()}


def reconcile_simulated_checkpoints(legs, rows, *, journal, operations):
    """Compare fixture observations with exact persisted leg bindings, without advancing state."""
    observations = _reconcile_simulated(legs, rows)
    if type(journal) is not Journal or type(operations) is not dict:
        fail("VALIDATION_ERROR")
    if set(operations) - set(observations):
        fail("BLOCKED_PROVIDER_CONTRACT")
    bindings, seen = [], set()
    for key, order in legs:
        state, receipt = observations[key]
        if key not in operations:
            if state != "unknown":
                fail("BLOCKED_PROVIDER_CONTRACT")
            continue
        op = operations[key]
        if type(op) is not str or not OP.fullmatch(op) or op in seen:
            fail("BLOCKED_PROVIDER_CONTRACT")
        seen.add(op)
        intent_digest = sha256(order.wire()).hexdigest()
        receipt_digest = (sha256(("simmer-sim-trade:" + receipt).encode("ascii")).hexdigest()
                          if receipt is not None else None)
        bindings.append((key, op, intent_digest, receipt_digest))
    try:
        checkpoints = journal.inspect_sim_fixture_legs(bindings)
    except JournalDenied:
        fail("BLOCKED_PROVIDER_CONTRACT")
    result = {}
    for key, (state, _) in observations.items():
        checkpoint = checkpoints.get(key)
        if ((state.startswith("observed_") and checkpoint not in ("AMBIGUOUS", "CONFIRMED"))
                or (state == "rejected" and checkpoint != "REJECTED")):
            fail("BLOCKED_PROVIDER_CONTRACT")
        result[key] = {"fixture_observation": state, "journal_state": checkpoint}
    return result


def reconcile_simulated_accounting(legs, rows, *, journal, operations, ledger):
    """Match isolated per-leg fixture ledger observations; never attest a batch total."""
    result = reconcile_simulated_checkpoints(legs, rows, journal=journal, operations=operations)
    if type(ledger) is not dict or set(ledger) - set(result):
        fail("BLOCKED_PROVIDER_CONTRACT")
    by_market = {row["market_id"]: row for row in rows}
    for key, order in legs:
        result[key]["fixture_accounting"] = None
        if key not in ledger:
            continue
        row = by_market.get(order.market)
        observation = ledger[key]
        state = result[key]["fixture_observation"]
        if state not in ("observed_fill", "observed_partial") or type(observation) is not FillObservation:
            fail("BLOCKED_PROVIDER_CONTRACT")
        expected = FillBinding(journal.scope, operations[key], sha256(order.wire()).hexdigest(),
                               row["receipt"])
        fill = reconcile_fill(order, expected, observation)
        full = state == "observed_fill"
        if (observation.execution_status != ("filled" if full else "partial")
                or fill.complete_request is not full
                or Decimal(observation.shares) != Decimal(row["filled_shares"])
                or (order.action == "buy"
                    and Decimal(fill.cash_delta_sim).copy_negate() != Decimal(row["spent"]))):
            fail("BLOCKED_PROVIDER_CONTRACT")
        result[key]["fixture_accounting"] = fill
    return result


def batch_preview(journal,*,trades,venue,dry_run,idempotency_key):
    if dry_run is not True:
        fail("BLOCKED_AUTHORIZATION")
    legs=batch_plan(trades,venue=venue,dry_run=True,idempotency_key=idempotency_key)
    wire=batch_wire(legs,dry_run=True)
    try:
        journal.prepare("batch-preview-"+fingerprint(idempotency_key),fingerprint(wire.decode()),venue="sim")
    except JournalDenied:
        fail("IDEMPOTENCY_CONFLICT")
    return preview_result(idempotency_key,[leg for leg,_ in legs])
