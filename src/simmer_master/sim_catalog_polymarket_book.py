"""Public Polymarket CLOB observation for an already privately mapped binary market.

The caller, not an MCP client, must supply the YES/NO token IDs from a fresh
Simmer admission/detail for an independently attested Polymarket import.
No account, signer, HTTP credentials, proxy, fallback, orders, or trading.
"""
from fractions import Fraction
import json
import re
from time import monotonic, time_ns

import httpx

_HOST = "https://clob.polymarket.com"
_TOKEN = re.compile(r"[1-9][0-9]{0,77}\Z")
_CONDITION = re.compile(r"0x[0-9a-f]{64}\Z")
_STAMP = re.compile(r"[0-9]{13}\Z")
_AMOUNT = re.compile(r"(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,18})?\Z")
_MAX_BYTES = 256 * 1024
_MAX_LEVELS = 500
_MAX_AGE_MS = 15_000
_MAX_READ_SECONDS = 8.0


class BookObservationError(ValueError):
    """Bounded reason only: never relay a URL, provider body or request arguments."""


def _fail(code="SCHEMA_MISMATCH"):
    raise BookObservationError(code)


def _token(value):
    if type(value) is not str or _TOKEN.fullmatch(value) is None or int(value) >= 2**256:
        _fail()
    return value


def _condition(value):
    if type(value) is not str or _CONDITION.fullmatch(value) is None:
        _fail()
    return value


def _number(value):
    if type(value) is not str or _AMOUNT.fullmatch(value) is None:
        _fail()
    return Fraction(value)


def _validate_parent(parent, *, yes, no):
    if yes == no or type(parent) is not dict:
        _fail()
    condition = _condition(parent.get("condition_id"))
    if {_token(parent.get("primary_token_id")), _token(parent.get("secondary_token_id"))} != {yes, no}:
        _fail("INSTRUMENT_MISMATCH")
    return condition


def validate_mapping(parent, market, *, yes_token, no_token):
    """Accept only exact official unordered parent pair and labeled binary crosswalk."""
    yes, no = _token(yes_token), _token(no_token)
    condition = _validate_parent(parent, yes=yes, no=no)
    if type(market) is not dict:
        _fail()
    entries = market.get("t")
    if type(entries) is not list or len(entries) != 2:
        _fail()
    outcomes = {}
    for entry in entries:
        if type(entry) is not dict or type(entry.get("o")) is not str:
            _fail()
        label = entry["o"].casefold()
        if label not in ("yes", "no") or label in outcomes:
            _fail("INSTRUMENT_MISMATCH")
        outcomes[label] = _token(entry.get("t"))
    if outcomes != {"yes": yes, "no": no}:
        _fail("INSTRUMENT_MISMATCH")
    # The compact endpoint is condition-keyed. If it echoes the ID, it must agree.
    for field in ("condition_id", "conditionId"):
        if field in market and market[field] != condition:
            _fail("INSTRUMENT_MISMATCH")
    return condition


def validate_book(data, *, condition, token, outcome, as_of_ms, max_age_ms=_MAX_AGE_MS):
    """Project one real side pair, sorting exact levels and deriving same-book spread."""
    if type(data) is not dict or type(outcome) is not str or outcome not in ("YES", "NO"):
        _fail()
    if data.get("asset_id") != _token(token) or data.get("market") != _condition(condition):
        _fail("INSTRUMENT_MISMATCH")
    if (type(as_of_ms) is not int or as_of_ms <= 0 or type(max_age_ms) is not int
            or not 1 <= max_age_ms <= _MAX_AGE_MS):
        _fail("INVALID_CLOCK")
    stamp = data.get("timestamp")
    if type(stamp) is not str or _STAMP.fullmatch(stamp) is None:
        _fail("INVALID_CLOCK")
    age = as_of_ms - int(stamp)
    if age < 0:
        _fail("INVALID_CLOCK")
    if age > max_age_ms:
        _fail("STALE_BOOK")
    result, tops = {}, {}
    for side in ("bids", "asks"):
        levels = data.get(side)
        if type(levels) is not list or len(levels) > _MAX_LEVELS:
            _fail()
        output = {}
        for level in levels:
            if type(level) is not dict:
                _fail()
            p, q = _number(level.get("price")), _number(level.get("size"))
            if not 0 < p <= 1 or q <= 0 or p in output:
                _fail()
            output[p] = {"price": level["price"], "shares": level["size"]}
        prices = sorted(output, reverse=side == "bids")
        result[side] = [output[p] for p in prices]
        tops[side] = prices[0] if prices else None
    bid, ask = tops.values()
    spread = None
    if bid is not None and ask is not None:
        if bid > ask:
            _fail("CROSSED_BOOK")
        span = ask - bid
        spread = {"numerator": str(span.numerator), "denominator": str(span.denominator)}
    return {**result, "outcome": outcome, "timestamp_unix_ms": int(stamp),
            "observed_age_ms": age, "source": "polymarket_clob_public_book",
            "price_unit": "unit_claim_fraction", "size_unit": "shares",
            "spread_exact": spread, "spread_kind": "derived_same_token_same_response" if spread is not None else "unavailable",
            "complete": False}


def _pairs(values):
    out = {}
    for key, value in values:
        if key in out:
            _fail()
        out[key] = value
    return out


def _get(client, path, *, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        _fail("READ_TIMEOUT")
    try:
        # No retry or redirect; https origin, GET path and parameters from fixed caller.
        client.cookies.clear()  # Never persist origin-provided cookies between reads.
        with client.stream("GET", _HOST + path, timeout=min(2.0, remaining)) as resp:
            if resp.status_code == 429:
                _fail("RATE_LIMITED")
            if resp.status_code != 200:
                _fail("READ_UNAVAILABLE")
            if resp.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
                _fail()
            if resp.headers.get("content-encoding", "identity").lower() != "identity":
                _fail()
            body = bytearray()
            for chunk in resp.iter_raw(chunk_size=16_384):
                if len(body) + len(chunk) > _MAX_BYTES:
                    _fail("RESPONSE_LIMIT")
                if monotonic() > deadline:
                    _fail("READ_TIMEOUT")
                body.extend(chunk)
        return json.loads(body, object_pairs_hook=_pairs, parse_constant=lambda _: _fail())
    except httpx.TimeoutException:
        _fail("READ_TIMEOUT")
    except BookObservationError:
        raise
    except (httpx.HTTPError, ValueError, RecursionError):
        _fail("READ_UNAVAILABLE")


def read_binary_books(*, yes_token, no_token):
    """Fetch exact mapped books without credentials, redirects or caller-supplied URLs.

    Fixed four GETs maximum, short request timeouts and bounded decoded size.
    Separate token timestamps; the result is not a simultaneous book snapshot.
    """
    yes, no = _token(yes_token), _token(no_token)
    if yes == no:
        _fail("INSTRUMENT_MISMATCH")
    deadline = monotonic() + _MAX_READ_SECONDS
    with httpx.Client(trust_env=False, follow_redirects=False, verify=True,
                      headers={"Accept": "application/json", "Accept-Encoding": "identity"}) as client:
        parent = _get(client, "/markets-by-token/" + yes, deadline=deadline)
        condition = _validate_parent(parent, yes=yes, no=no)
        market = _get(client, "/clob-markets/" + condition, deadline=deadline)
        validate_mapping(parent, market, yes_token=yes, no_token=no)
        a = _get(client, "/book?token_id=" + yes, deadline=deadline)
        b = _get(client, "/book?token_id=" + no, deadline=deadline)
    now = time_ns() // 1_000_000
    return {"source": "polymarket_clob_public_book", "acquisition_utc_unix_ms": now,
            "snapshot_simultaneous_attested": False, "market_condition_id": condition,
            "books": [validate_book(a, condition=condition, token=yes, outcome="YES", as_of_ms=now),
                      validate_book(b, condition=condition, token=no, outcome="NO", as_of_ms=now)]}
