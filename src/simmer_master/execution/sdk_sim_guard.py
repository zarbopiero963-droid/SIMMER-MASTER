"""Offline-verifiable guard for a pinned SDK SIM certification transport.

No credentials, network implementation, CLI, or default execution lane.
A separately qualified caller supplies transport and provider evidence.
"""
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json as codec
import os

from ..policy import PROVIDER_ORIGIN
from ..provider_http import HttpResponse, _MAX_BODY, _json_object
from ..storage.journal import Journal, JournalDenied, journal_scope
from .sim_order import AmbiguousOrder, Order, deny


def sdk_sim_dispatch(*, order, journal, agent, holdings, send):
    """Return a requests-compatible hook called by the official SDK.

    The caller must qualify agent identity, account flags, market and portfolio
    via a separate read-only channel; holdings is the latest exact SIM quantity.
    """
    if type(journal) is not Journal or journal.scope != journal_scope(agent) or type(order) is not Order:
        deny("BLOCKED_AUTHORIZATION")
    primary, spare = ("amount", "shares") if order.action == "buy" else ("shares", "amount")
    args = dict(market_id=order.market, side=order.side, action=order.action, venue="sim",
                dry_run=False, idempotency_key=order.key, **{primary: order.quantity})
    if order != Order.parse(args):
        deny("BLOCKED_AUTHORIZATION")
    planned = Decimal(order.quantity)
    if order.action == "sell":
        if type(holdings) is not Decimal or not holdings.is_finite() or not 0 < planned <= holdings:
            deny("BLOCKED_AUTHORIZATION")
    expected = {"market_id": order.market, "side": order.side, "action": order.action, "venue": "sim"}
    route = PROVIDER_ORIGIN + "/api/sdk/trade"

    def request(*, method, url, params, json, timeout):
        if (method != "POST" or url != route or params is not None
                or type(json) is not dict or set(json) - (set(expected) | {primary, spare, "order_type", "dry_run"})
                or any(json.get(k) != v for k, v in expected.items())
                or json.get("order_type") is not None or json.get("dry_run", False) is not False):
            deny("POLICY_DENIED")
        if (type(json.get(primary)) not in (int, float)
                or Decimal(str(json[primary])) != planned
                or spare in json and (type(json[spare]) not in (int, float) or json[spare] != 0)):
            deny("VALIDATION_ERROR")
        wire = codec.dumps(dict(json, idempotency_key=order.wire_key()), allow_nan=False,
                           sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        digest = hashlib.sha256(wire).hexdigest()
        try:
            op = journal.prepare(order.key, digest, venue="sim")
            claimed = journal.claim_sim_attempt(op, digest)
        except JournalDenied:
            deny("IDEMPOTENCY_CONFLICT")
        if not claimed:
            raise AmbiguousOrder(op)
        response = None
        try:
            # Commit the precise body before the single outbound attempt.
            _record(journal, op + ".request.json", wire)
            response = send(wire)
            if type(response) is not HttpResponse or len(response.body) > _MAX_BODY:
                deny("BLOCKED_PROVIDER_CONTRACT")
            _record(journal, op + ".response", response.body)
            _record(journal, op + ".observed.json", codec.dumps({
                "status": response.status,
                "time_utc": datetime.now(timezone.utc).isoformat(),
                "body_sha256": hashlib.sha256(response.body).hexdigest(),
                "content_type": next((v for k, v in response.headers.items()
                                      if k.lower() == "content-type"), None),
            }, sort_keys=True).encode("ascii"))
            # Never return a retryable provider response to the SDK.
            if response.status != 200:
                deny("BLOCKED_PROVIDER_CONTRACT")
            _json_object(response)  # Reject invalid or ambiguous response JSON before projection.
            return _SDKResponse(response.body)
        except Exception:
            status = response.status if type(response) is HttpResponse else None
            if type(status) is not int or not 100 <= status <= 599:
                status = None
            raise AmbiguousOrder(op, http_status=status) from None

    return request


def _record(journal, name, data):
    path = journal.root / name
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    root = os.open(journal.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(root)
    finally:
        os.close(root)

class _SDKResponse:
    """The successful response interface used by pinned SDK 0.27.3."""

    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        # The guard exposes only a validated HTTP 200 here.
        return None

    def json(self):
        return codec.loads(self.body)
