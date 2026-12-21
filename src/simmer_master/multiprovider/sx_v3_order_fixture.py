"""Pure SX V3 single-order reconciliation over caller-supplied offline fixtures.

No transport, execution, signing, or ledger mutation. Money is in integer
base units (not AttributionLedger's position quantities).
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import re

from .ledger import Account, MAX_UNITS, _identifier, _integer
from .sx_v3_read import TORONTO
from .sx_safe import TORONTO_CHAIN_ID


_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_MARKET = re.compile(r"0x[0-9a-fA-F]{64}")
_UNITS = re.compile(r"[0-9]{1,19}")
_FINAL = frozenset({"FILLED", "USER_REQUESTED", "EXPIRED", "NO_LIQUIDITY",
                    "INSUFFICIENT_BALANCE", "EVENT_LIFECYCLE", "MARKET_HALTED",
                    "HEARTBEAT_TIMEOUT", "POST_ONLY_WOULD_CROSS", "SYSTEM"})

_VERSION = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _revision(row):
    """Normalize aware ISO instants; never coarsen sub-microsecond versions."""
    version = row.get("updatedAt")
    if _fmt(version, _VERSION):
        try:
            return datetime.fromisoformat(version.replace("Z", "+00:00")).astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


def _fmt(value, pattern):
    return type(value) is str and pattern.fullmatch(value) is not None


def _units(value):
    if not _fmt(value, _UNITS):
        raise ValueError("Non-integer provider amount")
    result = int(value)
    _integer(result, 0, MAX_UNITS)
    return result


def _optional_units(row, key):
    value = row.get(key)
    return None if value is None else _units(value)


def _same_hex(value, expected, pattern):
    return _fmt(value, pattern) and value.lower() == expected.lower()


@dataclass(frozen=True, slots=True)
class SingleBinding:
    account: Account
    chain_id: int
    intent_id: str
    client_order_id: str | None
    order_id: str
    market_hash: str
    user_address: str
    wallet: str
    outcome_one: bool
    stake: int
    tif: str
    post_only: bool
    min_resting: int
    not_before: int

    def __post_init__(self):
        if (type(self.account) is not Account or self.account.profile != TORONTO
                or type(self.chain_id) is not int or self.chain_id != TORONTO_CHAIN_ID
                or (self.client_order_id is not None and not _fmt(self.client_order_id, _ID))
                or not _fmt(self.market_hash, _MARKET)
                or not _fmt(self.user_address, _ADDRESS)
                or not _fmt(self.wallet, _ADDRESS)
                or type(self.outcome_one) is not bool or type(self.post_only) is not bool
                or self.tif not in ("GTC", "IOC", "FOK")
                or (self.post_only and self.tif != "GTC")):
            raise ValueError("Invalid fixture binding")
        _identifier(self.intent_id)
        _identifier(self.order_id)
        _integer(self.stake, 1, MAX_UNITS)
        _integer(self.min_resting, 1, MAX_UNITS)
        _integer(self.not_before, 0, MAX_UNITS)


@dataclass(frozen=True, slots=True)
class FillObservation:
    id: str
    trade_id: str
    match_id: str
    stake: int
    maker: bool
    status: str
    revision: datetime
    received_refund: int | None
    refund_fee: int | None
    settle_return: int | None
    settle_fee: int | None
    settle_reclaim: int | None

    @property
    def settled_pnl(self):
        if self.status != "SETTLED" or self.settle_return is None or self.received_refund is None:
            return None
        # The provider return is already net of the reclaim. Received refund is
        # net of refund fee. Neither fee nor reclaim is subtracted twice.
        return self.settle_return + self.received_refund - self.stake


@dataclass(frozen=True, slots=True)
class AcceptedObservation:
    binding: SingleBinding
    observed: int
    order_revision: datetime
    status: str
    reason: str | None
    remaining: int
    fills: tuple[FillObservation, ...]


@dataclass(frozen=True, slots=True)
class FixtureResult:
    state: str
    checkpoint: AcceptedObservation | None
    # Differences are local projections, not ledger effects to dispatch.
    locked_or_settled_delta: int = 0
    historical_settled_pnl_delta: int = 0
    pnl_complete: bool = False
    discarded_dust: int | None = None


def _identities(binding, row):
    return (type(row) is dict
            and _same_hex(row.get("marketHash"), binding.market_hash, _MARKET)
            and _same_hex(row.get("userAddress"), binding.user_address, _ADDRESS)
            and _same_hex(row.get("wallet"), binding.wallet, _ADDRESS)
            and row.get("isBettingOutcomeOne") is binding.outcome_one
            and ("clientOrderId" not in row or row["clientOrderId"] == binding.client_order_id))


def _fill(binding, row, revision):
    if (not _identities(binding, row) or row.get("orderId") != binding.order_id
            or row.get("isParlay") is not False or row.get("quarterlineMarketHash") is not None
            or row.get("usedBetCredits") is not False or type(row.get("isMaker")) is not bool
            or binding.post_only and not row["isMaker"]
            or binding.tif != "GTC" and row["isMaker"]
            or row.get("status") not in ("MATCHED", "LOCKED", "SETTLED", "FAILED")):
        raise ValueError("Out-of-scope fixture fill")
    for field in ("id", "tradeId", "matchId"):
        _identifier(row.get(field))
    stake = _units(row.get("fillAmount"))
    if stake == 0:
        raise ValueError("Zero fill")
    settlement = row.get("settlement")
    if settlement is not None and (type(settlement) is not dict or row["status"] != "SETTLED"):
        raise ValueError("Settlement before terminal fill")
    settlement = settlement or {}
    return FillObservation(
        row["id"], row["tradeId"], row["matchId"], stake, row["isMaker"], row["status"], revision,
        _optional_units(row, "ceRefundAmount"), _optional_units(row, "ceRefundFeeAmount"),
        _optional_units(settlement, "settleReturnAmount"), _optional_units(settlement, "settleFeeAmount"),
        _optional_units(settlement, "settleCeRefundAmount"),
    )


def _projection(fills):
    return (
        sum(x.stake for x in fills if x.status in ("LOCKED", "SETTLED")),
        sum(x.settled_pnl or 0 for x in fills),
    )


def _evolution(old, new):
    # A complete read cannot erase an accepted fill or revise its identity.
    by_id = {x.id: x for x in new}
    transitions = {"MATCHED": {"MATCHED", "LOCKED", "SETTLED", "FAILED"},
                   "LOCKED": {"LOCKED", "SETTLED"}, "SETTLED": {"SETTLED"}, "FAILED": {"FAILED"}}
    stale = False
    for previous in old:
        item = by_id.get(previous.id)
        if item is None or (
            item.trade_id, item.match_id, item.stake, item.maker
        ) != (previous.trade_id, previous.match_id, previous.stake, previous.maker):
            return "CONFLICT"
        if item.revision < previous.revision:
            stale = True
            continue
        if item.revision == previous.revision and item != previous:
            return "CONFLICT"
        if item.status not in transitions[previous.status]:
            return "CONFLICT"
        if previous.settled_pnl is not None and item.settled_pnl is None:
            return "CONFLICT"
    return "UNKNOWN" if stale else None


def reconcile_fixture(binding, *, account, intent_id, chain_id, observed, fresh_since,
                      complete, order, fills, previous=None):
    """Compare one complete synthetic order/fills view with its last accepted view.

    Called by fixture harnesses only; provenance and pagination are inputs,
    never inferred from successful HTTP, order disappearance or an ack.
    UNKNOWN/CONFLICT preserve the last accepted snapshot and emit no differences.
    """
    if (type(binding) is not SingleBinding or type(account) is not Account
            or (account, intent_id, chain_id) != (binding.account, binding.intent_id, binding.chain_id)
            or type(chain_id) is not int
            or previous is not None and (type(previous) is not AcceptedObservation or previous.binding != binding)):
        raise ValueError("Fixture scope mismatch")
    _integer(observed, 0, MAX_UNITS)
    _integer(fresh_since, 0, MAX_UNITS)
    if (complete is not True or observed < max(fresh_since, binding.not_before)
            or order is None or fills is None or previous is not None and observed < previous.observed):
        return FixtureResult("UNKNOWN", previous)
    if (not _identities(binding, order) or order.get("id") != binding.order_id
            or _units(order.get("totalBetSize")) != binding.stake
            or type(fills) not in (tuple, list)):
        raise ValueError("Malformed order fixture")
    status, reason = order.get("status"), order.get("inactiveReason")
    remaining = _units(order.get("remainingSize"))
    if (status not in ("PENDING", "ACTIVE", "INACTIVE") or remaining > binding.stake
            or status != "INACTIVE" and reason is not None
            or status == "ACTIVE" and binding.tif != "GTC"):
        raise ValueError("Invalid order lifecycle")
    if any(type(row) is not dict for row in fills):
        raise ValueError("Malformed fill fixture")
    order_revision = _revision(order)
    fill_revisions = tuple(_revision(row) for row in fills)
    if order_revision is None or any(version is None for version in fill_revisions):
        return FixtureResult("UNKNOWN", previous)
    if previous is not None and order_revision < previous.order_revision:
        return FixtureResult("UNKNOWN", previous)
    items = tuple(sorted((_fill(binding, row, version) for row, version in
                          zip(fills, fill_revisions, strict=True)), key=lambda x: x.id))
    if len({x.id for x in items}) != len(items) or len({x.match_id for x in items}) != len(items):
        raise ValueError("Duplicate fixture fills")
    consumed = sum(x.stake for x in items if x.status != "FAILED")
    if consumed > binding.stake or status != "INACTIVE" and consumed + remaining > binding.stake:
        return FixtureResult("CONFLICT", previous)
    candidate = AcceptedObservation(binding, observed, order_revision, status, reason, remaining, items)
    if previous is not None and (
        observed == previous.observed and candidate != previous
        or order_revision == previous.order_revision and (status, reason, remaining) != (
            previous.status, previous.reason, previous.remaining)
        or previous.status == "ACTIVE" and status == "PENDING"
        or previous.status == "INACTIVE" and (status, reason, remaining) != (
            previous.status, previous.reason, previous.remaining)
    ):
        return FixtureResult("CONFLICT", previous)
    if previous is not None:
        evolution = _evolution(previous.fills, items)
        if evolution is not None:
            return FixtureResult(evolution, previous)
    if status == "INACTIVE" and (type(reason) is not str or reason not in _FINAL):
        return FixtureResult("UNKNOWN", previous)
    if binding.tif == "FOK" and consumed not in (0, binding.stake):
        return FixtureResult("CONFLICT", previous)
    dust = None
    if status == "INACTIVE" and reason == "FILLED":
        dust = binding.stake - consumed
        if dust and (binding.tif != "GTC" or consumed == 0 or dust >= binding.min_resting):
            return FixtureResult("UNKNOWN", previous)
    # A smaller remaining amount is not proof of fill when the views disagree.
    if status != "INACTIVE" and consumed + remaining != binding.stake:
        return FixtureResult("UNKNOWN", previous)
    financial_pending = any(x.status == "MATCHED" for x in items)
    if status == "INACTIVE" and not financial_pending:
        state = ("TERMINAL_FULL" if consumed == binding.stake else
                 "TERMINAL_PARTIAL" if consumed else "TERMINAL_ZERO")
    else:
        state = "OPEN" if status != "INACTIVE" else "AWAITING_LOCK"
    old_locked, old_pnl = _projection(previous.fills if previous is not None else ())
    locked, pnl = _projection(items)
    pnl_complete = bool(items) and all(x.status == "FAILED" or x.settled_pnl is not None for x in items)
    return FixtureResult(state, candidate, locked - old_locked, pnl - old_pnl, pnl_complete, dust)


def observe_cancel_ack(order_id, response):
    """Classify a synthetic cancel acknowledgement without closing any order."""
    _identifier(order_id)
    if type(response) is not dict:
        raise ValueError("Invalid cancel evidence")
    seen = set()
    result = "UNKNOWN"
    for group in ("cancelled", "notCancelled", "unconfirmed"):
        rows = response.get(group, ())
        if type(rows) not in (list, tuple):
            raise ValueError("Invalid cancel evidence")
        for row in rows:
            if type(row) is not dict:
                raise ValueError("Invalid cancel item")
            item_id = row.get("orderId")
            _identifier(item_id)
            if item_id in seen:
                raise ValueError("Conflicting cancel evidence")
            seen.add(item_id)
            if item_id == order_id:
                result = ("PENDING" if group == "unconfirmed" or row.get("reason") in
                          ("CANCEL_PENDING", "CANCEL_AFTER_MATCH") else
                          "ACK_CANCELLED" if group == "cancelled" else "NOT_CANCELLED")
    return result


def observe_create_ack(binding, rows):
    """Classify just the bound row of a synthetic batch response.

    The correlation label is not an idempotency key and no ack moves money.
    A failed or timed-out result is never a permission to resend.
    """
    if type(binding) is not SingleBinding or type(rows) not in (tuple, list):
        raise ValueError("Invalid create evidence")
    matches = []
    for row in rows:
        if type(row) is not dict:
            raise ValueError("Invalid create evidence")
        if row.get("orderId") == binding.order_id or (
            binding.client_order_id is not None and row.get("clientOrderId") == binding.client_order_id
        ):
            matches.append(row)
    if not matches:
        return "UNKNOWN"
    if len(matches) != 1:
        raise ValueError("Duplicate create acknowledgement")
    row = matches[0]
    if row.get("orderId") != binding.order_id or (
        "clientOrderId" in row and row["clientOrderId"] != binding.client_order_id
    ):
        raise ValueError("Incompatible acknowledgement identity")
    _identifier(row.get("commandId"))
    status = row.get("status")
    if status == "FAILED":
        return "REPORTED_FAILED"
    if status != "SUBMITTED":
        raise ValueError("Unknown create status")
    outcome = row.get("outcome")
    if outcome is None:
        return "SUBMITTED"
    if type(outcome) is not dict or outcome.get("state") not in (
        "RESTED", "FULLY_FILLED", "PARTIAL_FILL_DONE", "PARTIAL_FILL_RESTED", "CANCELLED", "TIMEOUT"
    ):
        raise ValueError("Unknown acknowledgment outcome")
    return "UNKNOWN" if outcome["state"] == "TIMEOUT" else "ACK_" + outcome["state"]
