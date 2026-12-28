"""Send one SX Bet Toronto test order, once. Test network only: no mainnet host, chain or token exists here.

The permission is consumed durably before the request leaves. From then on the
answer, a timeout or a crash only change what is known: nothing in this module
sends the same intent again. The order id is computed locally before sending, so
an order whose answer was lost can still be looked up and reconciled.
"""
from dataclasses import dataclass, field
import json
import re
import secrets
import sqlite3
import time

from .ledger import _integer
from .sx_single_journal import JournalError, SendGrant, SingleIntent
from .sx_toronto_runtime import _API_KEY, _curl, _private_fields
from .sx_toronto_signing import BASE_TOKEN, SigningError, TorontoLimits, TorontoOrder, TorontoSigner
from .sx_v3_read import MAX_RESPONSE_BYTES, ORIGIN

KEY, SIGNING_KEY = "SX_TORONTO_ORDERS_API_KEY", "SX_TORONTO_SIGNING_KEY"
_ORDERS = ORIGIN + "/orders-v3"
_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,47}")
_MAX_DELAY_MS = 60_000


class SendRefused(ValueError):
    """RIFIUTATO: blocked before the send; nothing left this computer. The code carries no private data."""


@dataclass(frozen=True, slots=True)
class OrderCredentials:
    key: str = field(repr=False)
    signer: TorontoSigner


def load_order_env(path):
    """Read ``orders.env``: private, separate from the read-only key, and named for Toronto only."""
    try:
        fields = _private_fields(path, "orders.env", {KEY, SIGNING_KEY})
    except ValueError as error:
        raise ValueError(str(error).replace("_READ_ENV", "_ORDERS_ENV")) from None
    key, secret = fields.get(KEY, ""), fields.get(SIGNING_KEY, "")
    if (not _API_KEY.fullmatch(key) or set(key) & {'"', "'", "\\"}
            or re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", secret) is None):
        raise ValueError("SX_TORONTO_ORDERS_ENV_INVALID")
    return OrderCredentials(key, TorontoSigner(bytes.fromhex(secret.removeprefix("0x"))))


def _delay_ms(metadata):
    """The longest betting delay published: an order that expires inside it is refused by the provider."""
    delay = metadata.get("bettingDelay")
    if type(delay) is not dict or not {"liveMsDefault", "pregameMsDefault"} <= delay.keys():
        raise SendRefused("METADATA_INVALID")  # a delay that is not published is not a delay of zero
    values, pending = [], [delay]
    while pending:
        value = pending.pop()
        if type(value) is dict:
            pending.extend(value.values())
        elif type(value) in (int, float) and 0 <= value <= _MAX_DELAY_MS:
            values.append(value)
        else:
            raise SendRefused("METADATA_INVALID")
    return max(values)


def _document(body):
    if type(body) is not bytes or len(body) > MAX_RESPONSE_BYTES:
        return None
    try:
        value = json.loads(body)
    except (ValueError, RecursionError):
        return None
    return value if type(value) is dict else None


class TorontoSender:
    """``metadata`` returns the ``data`` of the public Toronto route; ``request`` is replaced only in tests."""

    def __init__(self, journal, credentials, kill_switch, metadata, *, request=_curl, clock=time.time):
        if type(credentials) is not OrderCredentials:
            raise ValueError("Explicit Toronto order credentials required")
        self._journal, self._credentials, self._switch = journal, credentials, kill_switch
        self._metadata, self._request, self._clock = metadata, request, clock

    def _running(self):
        return self._switch.halted() is False

    def send(self, intent, grant, *, ttl_s):
        """Return the journal status. ``SendRefused`` means that nothing was sent; nothing else does.

        ``ESITO_NON_REGISTRATO``: the request left, but the ledger could not keep
        the answer. The permission stays consumed and the outcome uncertain.
        """
        if type(intent) is not SingleIntent or type(grant) is not SendGrant:
            raise SendRefused("EXPLICIT_INTENT_AND_GRANT_REQUIRED")
        try:
            _integer(ttl_s, 1, 86_400)
            if not self._running():
                raise SendRefused("KILL_SWITCH")
            if intent.user_address.lower() != self._credentials.signer.address:
                raise SendRefused("SIGNER_MISMATCH")
            metadata = self._metadata()
            limits = TorontoLimits.from_metadata(metadata)
            limits.check(intent.stake, intent.percentage_odds, intent.min_resting)
            margin_ms = _delay_ms(metadata) + 2000
            order = TorontoOrder(intent.market_hash, intent.stake, intent.percentage_odds,
                                 secrets.randbelow(2**256 - 1) + 1, int(self._clock()) + ttl_s,
                                 self._credentials.signer.address, intent.outcome_one)
            body = json.dumps({"orders": [{
                "marketHash": order.market_hash, "maker": order.maker, "totalBetSize": str(order.stake),
                "percentageOdds": str(order.percentage_odds), "salt": str(order.salt), "expiry": order.expiry_s,
                "baseToken": BASE_TOKEN, "isMakerBettingOutcomeOne": order.outcome_one, "timeInForce": intent.tif,
                "orderSignature": self._credentials.signer.sign(order), "clientOrderId": intent.client_order_id,
                "postOnly": intent.post_only}]}, separators=(",", ":"))

            def clock_ms():  # read while the ledger is held: the wait for it may have been long
                now_ms = int(self._clock() * 1000)
                if order.expiry_s * 1000 - now_ms <= margin_ms:
                    raise SendRefused("EXPIRY_WITHIN_BETTING_DELAY")
                return now_ms
            self._journal.claim(intent, grant, order_id=order.order_id, allowed=self._running, clock_ms=clock_ms)
        except SendRefused:
            raise
        except (SigningError, JournalError) as error:
            raise SendRefused(str(error)) from None
        except Exception:
            raise SendRefused("PREPARATION_FAILED") from None
        # The permission is consumed: whatever happens from here on, this intent is not sent again.
        try:
            status, answer = self._request(_ORDERS, self._credentials.key, "POST", body)[:2]
        except Exception:
            return self._answered(intent, "NO_ANSWER", None)
        document = _document(answer)
        if status == 200:
            return self._answered(intent, "HTTP_200", document)
        message = (document or {}).get("message")
        code = message if type(message) is str and _CODE.fullmatch(message) else "OTHER"
        return self._answered(intent, f"HTTP_{status:03d}_{code}", None)

    def _answered(self, intent, code, document):
        try:
            return self._record(intent, code, document)
        except (OSError, sqlite3.Error, ValueError):
            return "ESITO_NON_REGISTRATO"

    def _record(self, intent, code, document):
        self._journal.record_answer(intent.account, intent.intent_id, code)
        data = (document or {}).get("data")
        rows = data.get("orders") if type(data) is dict else None
        try:
            return self._journal.record_create_ack(intent.account, intent.intent_id, rows or [])
        except ValueError:  # an answer about something else proves nothing about this order
            return self._journal.intent(intent.account, intent.intent_id)["status"]

    def cancel(self, account, intent_id):
        """Ask to cancel one recorded order. Allowed with the kill switch engaged: it only lowers exposure."""
        order_id, signer = self._journal.sent_order(account, intent_id)
        if signer != self._credentials.signer.address:
            raise SendRefused("SIGNER_MISMATCH")
        if order_id is None:
            raise SendRefused("ORDER_ID_UNKNOWN")
        body = json.dumps({"orders": [{"orderId": order_id}]}, separators=(",", ":"))
        try:
            status, answer = self._request(_ORDERS, self._credentials.key, "DELETE", body)[:2]
        except Exception:
            return "UNKNOWN"
        data = (_document(answer) or {}).get("data") if status == 200 else None
        if type(data) is not dict:
            return "UNKNOWN"
        try:
            return self._journal.record_cancel_ack(account, intent_id, data)
        except (OSError, sqlite3.Error, ValueError):  # the request left: asking again is safe
            return "UNKNOWN"
