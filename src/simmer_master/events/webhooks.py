"""Offline authenticated fixture ingest. No provider signing format is assumed."""
import hashlib
import hmac
import json
import re

from .feed import EventRejected, KINDS, token


def _pairs(items):
    result = dict(items)
    if len(result) != len(items):
        raise EventRejected("Duplicate JSON member")
    return result


def accept_fixture(feed, *, key, body, signature, now_epoch):
    """Internal fixture-only HMAC-SHA256 raw-body dialect; no network or routing."""
    if (type(body) is not bytes or not 1 <= len(body) <= 4096 or
            type(key) is not bytes or not 32 <= len(key) <= 128 or
            type(signature) is not str or not re.fullmatch(r"[0-9a-f]{64}",signature)):
        raise EventRejected("Invalid fixture envelope")
    expected = hmac.new(key,body,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature,expected):
        raise EventRejected("Invalid fixture signature")
    try:
        row=json.loads(body.decode("utf-8"), object_pairs_hook=_pairs)
    except (ValueError, RecursionError):
        raise EventRejected("Invalid fixture JSON") from None
    if type(row) is not dict or set(row)!={"delivery_id","kind","sent_at"}:
        raise EventRejected("Invalid fixture shape")
    ident=token(row["delivery_id"])
    if (type(row["kind"]) is not str or row["kind"] not in KINDS or
            type(row["sent_at"]) is not int or type(now_epoch) is not int or
            not -5 <= now_epoch-row["sent_at"] <= 300):
        raise EventRejected("Invalid fixture type or delivery time")
    return feed.append(source="local_fixture",event_ref=ident,kind=row["kind"],
                       digest=hashlib.sha256(body).hexdigest())
