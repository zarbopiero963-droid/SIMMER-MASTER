"""The soccer game of a Kalshi event, from the two public routes that tell it. GET only, no credentials.

Contract: /milestones and /live_data/milestone/{milestone_id} of the official Predictions OpenAPI. The contract leaves
``details`` open: its fields are those observed on 28/12/2026 (evidence/kalshi-soccer-20261228), and nothing else is read.
"""
from datetime import datetime, timezone
import json
import re

from .kalshi_public import PRODUCTION_PUBLIC, ROOTS, ReadError, _array, _constant, _object, _text, _ticker, _unique
from .production_public import ReadError as TransportError, _bounded_get

SOCCER = "soccer_tournament_multi_leg"
_ROOT = ROOTS[PRODUCTION_PUBLIC]
_MILESTONES, _LIVE = _ROOT + "/milestones", _ROOT + "/live_data/milestone/"
_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_TIME = re.compile(r"([0-9]{1,2})(?:\+([0-9]{1,2}))?'")
_HALVES = {"1st": (1, 0, 45), "Halftime": (2, 45, 46), "2nd": (3, 45, 90)}  # order, first and last minute
_MAX, _MOST = 1024 * 1024, 5


def production_get(method, url, pairs):
    if (method != "GET" or url == _MILESTONES and {name for name, _ in pairs} != {"limit", "related_event_ticker"}
            or url != _MILESTONES and (pairs or not url.startswith(_LIVE) or _ID.fullmatch(url[len(_LIVE):]) is None)):
        raise ReadError("TRANSPORT_DENIED")
    try:
        return _bounded_get(url, pairs, _MAX)
    except TransportError as exc:
        raise ReadError(exc.code, exc.http_status, exc.retry_after, detail=exc.detail) from None


def _goals(value):
    return value if type(value) is int and 0 <= value <= 99 else None


def facts(details):
    """What the provider shows now. ``code``: why it cannot be used. A thing not stated plainly is None, never a zero."""
    row = _object(details)
    half = _HALVES.get(row["half"]) if type(row.get("half")) is str else None
    time = _TIME.fullmatch(row["time"]) if type(row.get("time")) is str else None
    code = None
    if row.get("status") != "live" or row.get("widget_status") != "live" or row.get("winner") != "":
        code = "GAME_NOT_LIVE"
    elif half is None or time is None or row.get("show_penalties") is not False:
        code = "GAME_PERIOD_UNSUPPORTED"
    elif row.get("live_data_delayed") not in (None, False):
        code = "GAME_TOO_OLD"
    elif row.get("runningball_sides_swapped") not in (None, False):
        code = "GAME_SIDES_UNCLEAR"
    if code:
        return {"code": code, "clock": None, "minute": None, "score": None}
    minute, extra = int(time[1]), int(time[2] or 0)
    order, first, last = half
    score = _goals(row.get("home_same_game_score")), _goals(row.get("away_same_game_score"))
    return {"code": None, "clock": (order, 0, 0) if order == 2 else (order, minute, extra),
            "minute": minute if order != 2 and time[2] is None and first <= minute <= last else None,
            "score": None if None in score else score}


def _moment(value):
    if value is None:
        return None
    at = datetime.fromisoformat(_text(value, 64))
    if at.tzinfo is None:
        raise ValueError
    return int(at.timestamp() * 1000)


class KalshiGameRead:
    """Trusted callback receives exactly (GET, pinned URL, query tuple), as for the other public reads."""

    def __init__(self, transport, clock=lambda: datetime.now(timezone.utc)):
        self.transport, self.clock = transport, clock

    def _get(self, url, pairs=()):
        try:
            status, body = self.transport("GET", url, pairs)
        except ReadError:
            raise
        except (OSError, ValueError, TypeError):
            raise ReadError("TRANSPORT_FAILED") from None
        if type(status) is not int:
            raise ReadError("INVALID_RESPONSE")
        if status != 200:
            raise ReadError({400: "PROVIDER_BAD_REQUEST", 401: "PROVIDER_UNAUTHENTICATED", 403: "PROVIDER_DENIED",
                             404: "PROVIDER_NOT_FOUND", 429: "PROVIDER_RATE_LIMIT", 503: "PROVIDER_UNAVAILABLE"}.get(
                                 status, "PROVIDER_HTTP_ERROR"), status)
        if type(body) is not bytes or len(body) > _MAX:
            raise ReadError("INVALID_RESPONSE")
        return _object(json.loads(body, parse_constant=_constant, object_pairs_hook=_unique))

    def _game(self, event):
        """The one milestone this event is primary for, or None: none, or which one?"""
        event = _ticker(event)
        raw = self._get(_MILESTONES, (("limit", str(_MOST)), ("related_event_ticker", event)))
        rows = [_object(row) for row in _array(raw["milestones"])]
        rows = [row for row in rows if event in [_ticker(x) for x in _array(row["primary_event_tickers"])]]
        if any(_ID.fullmatch(_text(row["id"], 64)) is None for row in rows):
            raise ValueError
        return rows[0] if len(rows) == 1 and not raw.get("cursor") else None

    def starts(self, event):
        """(published start of the event's one game, of any sport, or None; when that page was last updated, or None), in milliseconds."""
        try:
            row = self._game(event)
            return (None, None) if row is None else (_moment(row.get("start_date")), _moment(row.get("last_updated_ts")))
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
            if isinstance(exc, ReadError):
                raise
            raise ReadError("INVALID_RESPONSE") from None

    def find(self, event):
        """(id of the one soccer game this event is about, None) or (None, why not)."""
        try:
            row = self._game(event)
            if row is None:
                return None, "GAME_UNKNOWN"
            return (row["id"], None) if _text(row["type"], 256) == SOCCER else (None, "SPORT_UNSUPPORTED")
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            if isinstance(exc, ReadError):
                raise
            raise ReadError("INVALID_RESPONSE") from None

    def read(self, milestone):
        try:
            if _ID.fullmatch(milestone) is None:
                raise ValueError
            row = _object(self._get(_LIVE + milestone)["live_data"])
            if (row["milestone_id"], row["type"]) != (milestone, SOCCER):
                raise ValueError
            return facts(row["details"])
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            if isinstance(exc, ReadError):
                raise
            raise ReadError("INVALID_RESPONSE") from None
