"""Scoped SIM portfolio reads; no wallet, funds mutation or cross-venue fallback."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import re

from .operating_mode import require_current_sim_read
from .policy import PolicyViolation, sim_trade_window, validate_sim_trade_market
from .rest_reads import ProviderError, SimmerRestReads, _decimal, _json_object, _timestamp

PORTFOLIO_DISPATCH = {
    "sm_positions": "positions", "sm_positions_expiring": "expiring",
    "sm_portfolio": "portfolio", "sm_get_trades": "trades",
    "sm_get_user_sim_positions": "jwt_only",
    "sm_get_user_sim_trades": "jwt_only",
    "sm_get_user_sim_resolved": "jwt_only",
    "sm_get_agents_agent_id_sim_positions": "jwt_only",
    "sm_get_agents_agent_id_sim_trades": "jwt_only",
    "sm_get_agents_agent_id_sim_resolved": "jwt_only",
    "sm_get_outcomes": "mixed_outcomes",
}
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_CURSOR = re.compile(r"v1[.](0|[1-9][0-9]{0,4})[.]([a-f0-9]{64})")


def reject(code):
    raise ProviderError(code, "SIM portfolio scope or provider response could not be verified.")


def safe_position_ref(pin, market, side):
    return "simpos_" + hashlib.sha256(f"{pin}:{market}:{side}".encode()).hexdigest()


def ident(x):
    if type(x) is not str or not _ID.fullmatch(x):
        reject("BLOCKED_PROVIDER_CONTRACT")
    return x


def decimal(x, *, unsigned=False):
    try:
        text = _decimal(x)
        if text is not None and unsigned:
            if Decimal(text) < 0:
                reject("BLOCKED_PROVIDER_CONTRACT")
            if Decimal(text).is_zero():
                return "0"
        return text
    except (ValueError, ArithmeticError):
        reject("BLOCKED_PROVIDER_CONTRACT")


def timestamp(x):
    try:
        return _timestamp(x)
    except (ValueError, TypeError):
        reject("BLOCKED_PROVIDER_CONTRACT")


def _timestamp_utc_key(value: str) -> tuple[datetime, int]:
    # The validated provider timestamp can have nine fractional digits.
    # Parse the whole second and its offset separately so no precision is lost.
    tail = value[19:]
    fraction, offset = (tail[1:-1], "+00:00") if tail.endswith("Z") else (tail[1:-6], tail[-6:])
    if int(offset[1:3]) > 23 or int(offset[4:6]) > 59:
        raise ValueError("Invalid provider UTC offset.")
    instant = datetime.fromisoformat(value[:19] + offset).astimezone(timezone.utc)
    return instant, int(fraction.ljust(9, "0"))


def page(limit, *, mode="none", offset=None, total=None, more=False, cursor=None):
    return dict(mode=mode, limit=limit, offset=offset, total=total,
                next_cursor=cursor, truncated=more)


def typed(name, records, paging):
    return dict(schema_id=name, records=records, status="available" if records else "empty_documented",
                result=None, page=paging)


def fields(**values):
    return [dict(field_id=k, kind=kind, value=value, unit=unit)
            for k, (kind, value, unit) in values.items() if value is not None]


# A filtered response can still serialize neutral placeholders for other venues.
_OTHER_VENUES = ("polymarket", "kalshi", "hyperliquid")
_NEUTRAL_AMOUNTS = frozenset({"balance", "pnl", "positions_count", "total_exposure"})


def history_trade_id(row):
    """Identifier of a row of GET /api/sdk/trades (102-A).

    The acquired OpenAPI does not type this response (DOCS_UNVERIFIED); the
    authentic READ_ONLY rows carry the identifier in `id` and no `trade_id`
    (issue #102). `id` is therefore required. A `trade_id` key is tolerated
    only when it names the same trade: two different identifiers in one row
    are ambiguous and are refused, never resolved by preference.
    """
    tid = ident(row.get("id"))
    if "trade_id" in row and row["trade_id"] != tid:
        reject("BLOCKED_PROVIDER_CONTRACT")
    return tid


def _optional_trade_field(row, name, kind, value, unit=None):
    if name not in row:
        return []
    if value is None:
        return [{"field_id": name, "kind": "null", "value": None, "unit": None}]
    return [{"field_id": name, "kind": kind, "value": value, "unit": unit}]


_ZONELESS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?", re.ASCII)


def _provider_timestamp(value):
    stamp = timestamp(value)
    try:
        # Validate offsets independently of selecting a time-window filter.
        return stamp, _timestamp_utc_key(stamp)
    except (ValueError, OverflowError):
        reject("BLOCKED_PROVIDER_CONTRACT")


def verify_sim_projection_scope(raw):
    if (("venue" in raw and raw["venue"] != "sim") or
            ("currency" in raw and raw["currency"] not in ("SIM", "$SIM"))):
        reject("BLOCKED_PROVIDER_CONTRACT")


def verify_no_populated_other_venue(raw):
    for venue in _OTHER_VENUES:
        bucket = raw.get(venue)
        if bucket is None:
            continue
        if type(bucket) is not dict:
            reject("BLOCKED_PROVIDER_CONTRACT")
        for field, value in bucket.items():
            if field in _NEUTRAL_AMOUNTS:
                if value is not None and (type(value) not in (int, Decimal) or value != 0):
                    reject("BLOCKED_PROVIDER_CONTRACT")
            elif field in ("pnl_source", "pnl_as_of") and value is None:
                continue
            elif field == "pnl_stale" and (value is None or value is False):
                continue
            else:
                reject("BLOCKED_PROVIDER_CONTRACT")


class PortfolioReads:
    def __init__(self, client, *, clock=lambda: datetime.now(timezone.utc)):
        if not isinstance(client, SimmerRestReads) or not client.portfolio_enabled:
            raise ValueError("Scoped portfolio mode required")
        self.client, self.clock = client, clock

    def _read(self, path, query):
        pin = self.client._verify_sim_identity()
        raw = _json_object(self.client._get(path, {"venue":"sim", **query}))
        if "agent_id" in raw and raw["agent_id"] != pin:
            reject("SCOPE_DENIED")
        return pin, raw

    @staticmethod
    def _venue(venue):
        try:
            require_current_sim_read(venue)
        except ValueError:
            reject("SCOPE_DENIED")

    def portfolio(self, *, venue):
        self._venue(venue)
        _, raw = self.client._read_explicit_sim_projection("/api/sdk/portfolio", venue=venue)
        return self._decode_portfolio(raw)

    @staticmethod
    def _decode_portfolio(raw):
        verify_sim_projection_scope(raw)
        verify_no_populated_other_venue(raw)
        bucket = raw.get("sim")
        if type(bucket) is not dict:
            reject("BLOCKED_PROVIDER_CONTRACT")
        verify_sim_projection_scope(bucket)
        count = bucket.get("positions_count")
        if count is not None and (type(count) is not int or count < 0):
            reject("BLOCKED_PROVIDER_CONTRACT")
        # Never use mixed totals or USD legacy fields.
        asof = bucket.get("pnl_as_of")
        return {"currency":"SIM",
                "sim":{"balance":decimal(bucket.get("balance"),unsigned=True),
                       "pnl":decimal(bucket.get("pnl")),
                       "total_exposure":decimal(bucket.get("total_exposure"),unsigned=True),
                       "positions_count":count,"pnl_as_of":_provider_timestamp(asof)[0] if asof is not None else None},
                "warnings":["SIM bucket only; other venue totals and free text omitted."]}

    def _positions(self, *, require_owner=False):
        pin, raw = self._read("/api/sdk/positions", {"status":"active"})
        return self._decode_positions(pin, raw, require_owner=require_owner)

    @staticmethod
    def _decode_positions(pin, raw, *, require_owner=False, include_zero=False, include_resolves_at=True,
                          zoneless_is_unknown=False):
        verify_sim_projection_scope(raw)
        verify_no_populated_other_venue(raw)
        entries = raw.get("positions")
        if type(entries) is not list or len(entries)>1000:
            reject("BLOCKED_PROVIDER_CONTRACT")
        output, used = [], set()
        for row in entries:
            if type(row) is not dict or row.get("venue") != "sim" or row.get("agent_id",None if require_owner else pin) != pin:
                reject("BLOCKED_PROVIDER_CONTRACT")
            verify_sim_projection_scope(row)
            market = ident(row.get("market_id"))
            for side in ("yes","no"):
                shares = decimal(row.get("shares_"+side), unsigned=True)
                if shares is None:
                    reject("BLOCKED_PROVIDER_CONTRACT")
                if Decimal(shares) == 0 and not include_zero:
                    continue
                key = (market,side)
                if key in used:
                    reject("BLOCKED_PROVIDER_CONTRACT")
                used.add(key)
                asof = row.get("resolves_at") if include_resolves_at else None
                if zoneless_is_unknown and type(asof) is str and _ZONELESS.fullmatch(asof):
                    _provider_timestamp(asof + "Z")  # it must be a date that exists
                    asof = None  # of an unknown zone: no deadline is derived from it
                output.append((market,side,shares,_provider_timestamp(asof)[0] if asof is not None else None))
        return output

    def positions(self, *, venue, page_size=50, cursor=None):
        self._venue(venue)
        if type(page_size) is not int or not 1<=page_size<=200:
            reject("VALIDATION_ERROR")
        if cursor is not None:
            # No documented provider cursor or snapshot contract.
            reject("BLOCKED_PROVIDER_CONTRACT")
        pin, raw = self.client._read_explicit_sim_projection("/api/sdk/positions", venue=venue)
        # Expiry is neither published here nor interpreted: SIM rows carry it without an offset.
        found = self._decode_positions(pin, raw, include_resolves_at=False)
        rows = [dict(market_id=m,side=s,shares=q,pnl_sim=None,
                     position_ref=safe_position_ref(self.client._sim_pin,m,s))
                for m,s,q,_ in found[:page_size]]
        return dict(currency="SIM",positions=rows,page=page(page_size,total=len(found),more=len(found)>page_size),
                    observed_schema_id="sdk-sim-positions.safe-v1")

    def expiring(self, *, hours=24):
        if type(hours) is not int or not 1<=hours<=168:
            reject("VALIDATION_ERROR")
        # Derive from the explicitly SIM-filtered positions, not the unscoped
        # /positions/expiring endpoint.
        now = self.clock()
        if not isinstance(now, datetime) or now.utcoffset() is None:
            reject("BLOCKED_PROVIDER_CONTRACT")
        now = now.astimezone(timezone.utc)
        now_key = (now.replace(microsecond=0), now.microsecond * 1000)
        end_key = (now_key[0] + timedelta(hours=hours), now_key[1])
        rows = []
        unknown = False
        # The same read as positions(): SIM rows only, whatever the account-wide flag says.
        pin, raw = self.client._read_explicit_sim_projection("/api/sdk/positions", venue="sim")
        for market,side,shares,deadline in self._decode_positions(pin, raw, zoneless_is_unknown=True):
            if deadline is None:
                unknown = True
                continue
            if now_key <= _timestamp_utc_key(deadline) <= end_key:
                rows.append(dict(record_id=market+":"+side, fields=fields(
                    market_id=("string",market,None), side=("string",side,None),
                    shares=("decimal",shares,"shares"), resolves_at=("timestamp",deadline,None))))
        output = typed("sdk-sim-expiring.derived-v1", rows[:200],page(200,more=unknown or len(rows)>200))
        if unknown and not rows:
            output["status"] = "unverified"
        return output

    def _cursor_signature(self, offset, page_size, *, since=None, until=None, market_id=None):
        key = self.client._api_key
        pin = self.client._sim_pin
        if key is None or pin is None:
            reject("BLOCKED_AUTHORIZATION")
        message = f"sm-pr07:trades:sim:{pin}:{page_size}:{offset}".encode()
        if since is not None:
            message += f":window:{since}:{until}".encode("ascii")
        if market_id is not None:
            message += f":market:{market_id}".encode("ascii")
        return hmac.new(key.encode(),message,hashlib.sha256).hexdigest()

    def trades(self, *, venue, page_size=50, cursor=None, since=None, until=None, market_id=None):
        self._venue(venue)
        if type(page_size) is not int or not 1<=page_size<=200:
            reject("VALIDATION_ERROR")
        try:
            window = sim_trade_window(since, until)
            validate_sim_trade_market(market_id)
        except PolicyViolation:
            reject("VALIDATION_ERROR")
        offset = 0
        if cursor is not None:
            match = _CURSOR.fullmatch(cursor) if type(cursor) is str else None
            if (not match or not hmac.compare_digest(match[2],self._cursor_signature(int(match[1]), page_size, since=since, until=until, market_id=market_id))):
                reject("VALIDATION_ERROR")
            offset = int(match[1])
        pin, raw = self.client._read_explicit_sim_trades(
            venue=venue, limit=page_size, offset=offset, since=since, until=until, market_id=market_id)
        verify_sim_projection_scope(raw)
        verify_no_populated_other_venue(raw)
        trades, total = raw.get("trades"), raw.get("total_count")
        if (type(trades) is not list or len(trades)>page_size or type(total) is not int or
                total < 0 or (trades and total<offset+len(trades))):
            reject("BLOCKED_PROVIDER_CONTRACT")
        if market_id is not None and "market_id" in raw and raw["market_id"] != market_id:
            reject("BLOCKED_PROVIDER_CONTRACT")
        rows, used = [], set()
        for row in trades:
            if type(row) is not dict or row.get("venue")!="sim" or row.get("agent_id")!=pin:
                reject("BLOCKED_PROVIDER_CONTRACT")
            verify_sim_projection_scope(row)
            tid, market = history_trade_id(row), ident(row.get("market_id"))
            if market_id is not None and market != market_id:
                reject("BLOCKED_PROVIDER_CONTRACT")
            side, action = row.get("side"), row.get("action")
            if tid in used or side not in ("yes","no") or action not in ("buy","sell"):
                reject("BLOCKED_PROVIDER_CONTRACT")
            created, instant = ((None, None) if row.get("created_at") is None
                                else _provider_timestamp(row["created_at"]))
            if window is not None and (instant is None or not (window[0], 0) <= instant <= (window[1], 0)):
                reject("BLOCKED_PROVIDER_CONTRACT")
            used.add(tid)
            projected = fields(market_id=("string",market,None),side=("string",side,None),
                               action=("string",action,None))
            projected.extend(_optional_trade_field(
                row, "shares", "decimal", decimal(row.get("shares"), unsigned=True), "shares"))
            projected.extend(_optional_trade_field(
                row, "cost", "decimal", decimal(row.get("cost"), unsigned=True), "SIM"))
            projected.extend(_optional_trade_field(row, "created_at", "timestamp", created))
            rows.append(dict(record_id=tid, fields=projected))
        end = offset+len(rows)
        more = end < total
        next_cursor = f"v1.{end}.{self._cursor_signature(end, page_size, since=since, until=until, market_id=market_id)}" if more and rows and end<100000 else None
        result = typed("sdk-sim-agent-trades.safe-v1", rows,
                       page(page_size, mode="opaque_cursor", total=total, more=more, cursor=next_cursor))
        # No rows means no safe forward cursor, not proof of an empty history
        # when the provider's count says this page should have entries.
        if more and not rows:
            result["status"] = "unverified"
        return result

    def jwt_only(self, **args):
        pin = self.client._sim_pin
        if "agent_id" in args and args["agent_id"] != pin:
            reject("SCOPE_DENIED")
        reject("BLOCKED_AUTHORIZATION")

    @staticmethod
    def mixed_outcomes(**_args):
        reject("BLOCKED_PROVIDER_CONTRACT")
