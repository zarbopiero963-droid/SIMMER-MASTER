"""PR04: scoped market-data reads. No imports, trading or provider fallback."""
from datetime import datetime, timezone
from decimal import Decimal
import re
from types import MappingProxyType
from urllib.parse import urlsplit

from .policy import PolicyViolation, require_read
from .rest_reads import ProviderError, SimmerRestReads, _decimal, _json_object, _timestamp

_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z", re.ASCII)
_BAD_ID = {"import", "importable", "check", "opportunities", "orders", "trade", "order"}
_TEXT = re.compile(r"[^\x00-\x1f\x7f]{1,500}\Z")
VENUES = {"sim", "polymarket", "kalshi"}
_DISCOVERY_FLAGS = ("has_fresh_venue_price", "sim_tradeable")
_MARKET_FLAGS = frozenset((*_DISCOVERY_FLAGS, "is_live_now", "is_orderbook_open"))
CATALOG_DISPATCH = MappingProxyType({
    "sm_market_catalog": "markets", "sm_get_markets_market_id": "detail",
    "sm_get_markets_market_id_history": "history",
    "sm_get_markets_market_id_executable_price": "price",
    "sm_get_markets_opportunities": "opportunities", "sm_get_markets_check": "check",
    "sm_get_markets_importable": "importable", "sm_get_fast_markets": "fast",
    "sm_get_context_market_id": "context", "sm_leaderboards": "leaderboards",
    "sm_market_holders": "holders",
})


def fail(code="SCHEMA_MISMATCH"):
    raise ProviderError(code, "Catalog read could not be verified.")


def ident(value):
    if type(value) is not str or not _ID.fullmatch(value) or value in _BAD_ID:
        fail("VALIDATION_ERROR")
    return value


def text(value):
    if type(value) is not str or not _TEXT.fullmatch(value):
        fail()
    return value


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        fail("VALIDATION_ERROR")
    return value


def probability(value):
    if type(value) not in {int, Decimal} or not 0 <= value <= 1:
        fail()
    return float(value)


def known(data, keys):
    if type(data) is not dict:
        fail()
    return {k: data[k] for k in keys if k in data}


def market(row):
    projected = known(row, ("id", "question", "status", "current_probability",
                            "resolves_at", "event_id", "outcome_name"))
    if not {"id", "question", "status", "current_probability"} <= projected.keys():
        fail()
    for k in ("id", "question", "status"):
        text(projected[k])
    for k in ("resolves_at", "event_id", "outcome_name"):
        if k in projected and projected[k] is not None:
            text(projected[k])
    projected["current_probability"] = probability(projected["current_probability"])
    return projected


def page(limit, *, mode="none", offset=None, total=None, truncated=False):
    return {"mode": mode, "limit": limit, "offset": offset, "next_cursor": None,
            "total": total, "truncated": truncated}


def rows(data, key, *, max_items=200):
    seq = data.get(key)
    if type(seq) is not list or len(seq) > max_items or any(type(r) is not dict for r in seq):
        fail()
    return seq


def fields(data, keys, units=None):
    if type(data) is not dict:
        fail()
    result = []
    units = units or {}
    for key in keys:
        if key not in data:
            continue
        value = data[key]
        kind = {type(None): "null", str: "string", bool: "boolean", int: "integer",
                Decimal: "decimal"}.get(type(value))
        if not kind:
            fail()
        if kind == "decimal":
            value = _decimal(value)
        elif kind == "string":
            value = text(value)
        result.append({"field_id": key, "kind": kind, "value": value, "unit": units.get(key)})
    return result


def block(schema, entries, *, limit=200):
    if len(entries) > limit or any(not item["fields"] for item in entries):
        fail()
    return {"schema_id": schema, "records": entries, "result": None, "page": page(limit),
            "status": "available" if entries else "empty_documented"}


def encode_query(query):
    result = {}
    for k, v in query.items():
        if v is None:
            continue
        if type(v) is bool:
            result[k] = "true" if v else "false"
        elif type(v) is str and _TEXT.fullmatch(v):
            result[k] = v
        elif type(v) is int and abs(v) <= 10**8:
            result[k] = str(v)
        elif type(v) is float and 0 <= v <= 1:
            result[k] = str(v)
        else:
            fail("VALIDATION_ERROR")
    for option in ("venue", "import_source"):
        if option in result and result[option] not in VENUES:
            fail("VALIDATION_ERROR")
    return result


class CatalogReads:
    def __init__(self, client: SimmerRestReads, *, clock=lambda: datetime.now(timezone.utc)):
        if not isinstance(client, SimmerRestReads) or not client.catalog_enabled:
            fail("POLICY_DENIED")
        self.client, self._clock = client, clock

    def _read(self, path, **params):
        query = encode_query(params)
        try:
            route = require_read("GET", path, query, catalog=True)
        except PolicyViolation:
            fail("POLICY_DENIED")
        if route.authenticated:
            self.client._verify_sim_identity()
        return _json_object(self.client._get(path, query))

    def markets(self, *, limit=50, offset=0, **filters):
        integer(limit, 1, 200); integer(offset, 0, 999)
        if offset + limit > 1000:
            fail("VALIDATION_ERROR")
        if filters.get("include_analytics_only") is True:
            fail("SCOPE_DENIED")
        if filters.get("venue") and filters.get("import_source") and filters["venue"] != filters["import_source"]:
            fail("VALIDATION_ERROR")
        if filters.get("ids") is not None:
            ids = filters["ids"].split(",")
            if len(ids) > 50 or len(set(ids)) != len(ids):
                fail("VALIDATION_ERROR")
            for item in ids:
                ident(item)
        if filters.get("q") is not None and (type(filters["q"]) is not str or len(filters["q"]) < 2):
            fail("VALIDATION_ERROR")
        if filters.get("max_hours_to_resolution") is not None:
            integer(filters["max_hours_to_resolution"], 1, 24 * 365)
        data = self._read("/api/sdk/markets", limit=limit, offset=offset, **filters)
        markets = [market(row) for row in rows(data, "markets", max_items=limit)]
        if len({item["id"] for item in markets}) != len(markets):
            fail()
        total = data.get("total")
        # The provider total describes the capped window before offset, not
        # the count at this page. A genuinely empty page may be beyond its end.
        if total is not None and (type(total) is not int or not 0 <= total <= 1000
                                  or (markets and offset + len(markets) > total)):
            fail()
        reason = data.get("empty_reason")
        if reason not in (None, "filtered_untradeable", "filtered_expired", "no_matches"):
            fail()
        indicators = [data[k] for k in ("truncated", "capped_at_limit") if k in data]
        if any(type(x) is not bool for x in indicators):
            fail()
        return {"markets": markets, "page": page(limit, mode="offset", offset=offset, total=total,
                truncated=any(indicators) or total is None or total == 1000),
                "empty_reason": reason if not markets else None}

    def detail(self, *, market_id):
        safe_id = ident(market_id)
        value = market(self._read("/api/sdk/markets/" + safe_id).get("market"))
        if value["id"] != safe_id:
            fail()
        return {"market": value}

    def history(self, *, market_id, hours=24, interval=15):
        market_id = ident(market_id)
        integer(hours, 1, 168); integer(interval, 5, 1440)
        data = self._read(f"/api/sdk/markets/{market_id}/history", hours=hours, interval=interval)
        from .sim_catalog_history_projection import project_history
        projection = project_history(data, market_id=market_id)
        return {key: projection[key] for key in ("market_id", "interval_minutes", "points", "page")}

    def price(self, *, market_id, side, action, apply_buffer=True):
        market_id = ident(market_id)
        if side not in ("yes", "no") or action not in ("buy", "sell") or type(apply_buffer) is not bool:
            fail("VALIDATION_ERROR")
        data = self._read(f"/api/sdk/markets/{market_id}/executable-price",
                          side=side, action=action, apply_buffer=apply_buffer)
        if data.get("success") is not True:
            fail("BLOCKED_PROVIDER_CONTRACT")
        probability(data.get("price"))
        stamp = data.get("quote_ts")
        age = data.get("quote_age_seconds")
        if type(age) not in {int, Decimal} or not 0 <= age <= 30:
            fail("BLOCKED_PROVIDER_CONTRACT")
        try:
            checked = datetime.fromisoformat(_timestamp(stamp).replace("Z", "+00:00"))
            seconds = (self._clock() - checked).total_seconds()
        except (ValueError, TypeError, OverflowError):
            fail("BLOCKED_PROVIDER_CONTRACT")
        if not 0 <= seconds <= 30 or abs(Decimal(str(seconds)) - age) > 5:
            fail("BLOCKED_PROVIDER_CONTRACT")
        # OpenAPI binds this route to Polymarket but does not require the
        # response to echo a venue. If present, it must agree with the route.
        for field, expected in (("market_id", market_id), ("side", side), ("action", action),
                                ("venue", "polymarket")):
            if field in data and data[field] != expected:
                fail("SCOPE_DENIED")
        items = fields({"price": Decimal(data["price"])}, ("price",), {"price": "unit_fraction"})
        items.extend([
            {"field_id": "quote_ts", "kind": "timestamp", "value": stamp, "unit": None},
            {"field_id": "quote_age_seconds", "kind": "decimal", "value": _decimal(age), "unit": "seconds"},
        ])
        return block("polymarket-executable-quote", [{"record_id": market_id, "fields": items}])

    def check(self, *, url=None, condition_id=None, ticker=None):
        if sum(x is not None for x in (url, condition_id, ticker)) != 1:
            fail("VALIDATION_ERROR")
        if url is not None:
            try:
                parsed = urlsplit(url)
                valid = (parsed.scheme == "https" and parsed.netloc in {
                    "polymarket.com", "www.polymarket.com", "kalshi.com", "www.kalshi.com"}
                    and parsed.path.startswith(("/event/", "/markets/"))
                    and "%" not in parsed.path and len(parsed.path.split("/")) >= 3
                    and not parsed.query and not parsed.fragment)
            except ValueError:
                valid = False
            if not valid:
                fail("VALIDATION_ERROR")
        if condition_id is not None and not re.fullmatch(r"0x[0-9a-fA-F]{64}", condition_id):
            fail("VALIDATION_ERROR")
        if ticker is not None:
            ident(ticker)
        data = self._read("/api/sdk/markets/check", url=url, condition_id=condition_id, ticker=ticker)
        if type(data.get("exists")) is not bool:
            fail()
        return block("market-import-check", [{"record_id": "import-check", "fields":
                     fields(data, ("exists", "market_id", "question", "status"))}])

    def _market_rows(self, path, key, schema, keys, limit, **query):
        data = self._read(path, limit=limit, **query)
        entries = []
        for i, row in enumerate(rows(data, key, max_items=limit)):
            for flag in _MARKET_FLAGS.intersection(keys) & row.keys():
                if row[flag] is not None and type(row[flag]) is not bool:
                    fail()
            if "current_probability" in keys and row.get("current_probability") is not None:
                probability(row["current_probability"])
            items = fields(row, keys, {"current_probability": "unit_fraction",
                                      "is_live_now": None, "volume": None})
            if not items:
                fail()
            entries.append({"record_id": str(i + 1), "fields": items})
        return block(schema, entries, limit=limit)

    def fast(self, *, limit=50, **filters):
        if filters.get("window") not in (None, "5m", "15m", "1h", "4h", "daily"):
            fail("VALIDATION_ERROR")
        if filters.get("market_status") not in (None, "live", "upcoming"):
            fail("VALIDATION_ERROR")
        return self._market_rows("/api/sdk/fast-markets", "markets", "fast-markets",
                                 ("id", "question", "status", "current_probability",
                                  "is_live_now", "is_orderbook_open", *_DISCOVERY_FLAGS),
                                 integer(limit, 1, 100), **filters)

    def importable(self, *, limit=50, min_volume=10000, **filters):
        if type(min_volume) in {int, float} and 0 <= min_volume <= 10**8:
            min_volume = format(Decimal(str(min_volume)), "f")
        else:
            fail("VALIDATION_ERROR")
        return self._market_rows("/api/sdk/markets/importable", "markets", "importable-markets",
                                 ("question", "ticker", "market_id", "category", "volume"),
                                 integer(limit, 1, 100), min_volume=min_volume, **filters)

    def opportunities(self, *, limit=10, min_divergence=0.03, **filters):
        if type(min_divergence) not in {int, float} or not 0 <= min_divergence <= 1:
            fail("VALIDATION_ERROR")
        # No recommendation or signal is generated or passed through.
        return self._market_rows("/api/sdk/markets/opportunities", "opportunities", "market-observations",
                                 ("id", "market_id", "question", *_DISCOVERY_FLAGS),
                                 integer(limit, 1, 50), min_divergence=min_divergence, **filters)

    def leaderboards(self, *, limit=20):
        integer(limit, 1, 50)
        upstream = self._read("/api/leaderboard/all", limit=limit)
        combined = []
        for group in ("sdk_agents", "native_agents", "polymarket", "kalshi"):
            data = upstream.get(group)
            # Frozen OpenAPI declares an object per group; the public endpoint
            # also serves direct arrays. Accept only the two explicit shapes.
            if type(data) is list:
                data = {"entries": data}
            if type(data) is not dict:
                fail()
            for i, record in enumerate(rows(data, "entries", max_items=limit)):
                # Project only public aggregate metrics, never personal handles.
                entry = fields(record, ("rank", "total_trades", "trades_count", "total_pnl", "win_rate"))
                if not entry:
                    fail()
                combined.append({"record_id": f"{group}:{i+1}", "fields": entry})
        return block("public-leaderboards", combined, limit=limit*4)

    def leaderboard(self, group, *, limit=20, trader_type="all"):
        """Typed access to documented individual public leaderboards."""
        integer(limit, 1, 50)
        if group not in ("sdk-agents", "polymarket", "kalshi") or trader_type not in ("all", "human", "agent"):
            fail("VALIDATION_ERROR")
        if group == "sdk-agents" and trader_type != "all":
            fail("VALIDATION_ERROR")
        options = {} if group == "sdk-agents" else {"trader_type": trader_type}
        data = self._read("/api/leaderboard/" + group, limit=limit, **options)
        entries = [{"record_id": f"{group}:{i+1}",
                    "fields": fields(row, ("rank", "total_trades", "total_pnl", "win_rate"))}
                   for i, row in enumerate(rows(data, "entries", max_items=limit))]
        return block("public-leaderboard", entries, limit=limit)

    def featured_skill_weather(self):
        """Observe only a keyless JSON object, not official response conformance."""
        data = self._read("/api/sdk/skills/featured", category="weather")
        if type(data) is not dict or not data:
            fail()
        return block("public-featured-skill-untyped-observation-v1",
                     [{"record_id":"weather", "fields":fields(
                         {"json_object_received":True}, ("json_object_received",))}],
                     limit=1)

    def sdk_agent_leaderboard(self, *, limit=1):
        """Public simulated leaderboard; project aggregate metrics only."""
        integer(limit, 1, 50)
        response = self._read("/api/leaderboard/sdk-agents", limit=limit)
        seq = rows(response, "entries", max_items=limit)
        count = response.get("total_agents")
        if type(count) is not int or count < len(seq):
            fail()
        entries = []
        counts = ("trades_count", "win_count", "loss_count")
        numbers = ("total_pnl", "pnl_percent", "win_rate")
        for i, row in enumerate(seq):
            # Contract requires these text fields; none are returned to clients.
            if any(type(row.get(key)) is not str for key in ("id", "name", "status")):
                fail()
            for key in counts:
                value = row.get(key)
                if value is not None and (type(value) is not int or value < 0):
                    fail()
            for key in numbers:
                value = row.get(key)
                if value is not None and type(value) not in (int, Decimal):
                    fail()
            metrics = fields(row, (*counts, *numbers))
            if not metrics:
                fail()
            entries.append({"record_id": f"sdk-agents:{i+1}", "fields": metrics})
        return block("public-sdk-agent-leaderboard-v1", entries, limit=limit)

    def venue_leaderboard(self, *, venue, limit=1):
        """Supplemental public projection. Never return names or wallet IDs."""
        integer(limit, 1, 50)
        if venue not in ("polymarket", "kalshi"):
            fail("VALIDATION_ERROR")
        data = self._read("/api/leaderboard/" + venue, limit=limit, trader_type="agent")
        seq = rows(data, "entries", max_items=limit)
        count = data.get("total_count")
        if (data.get("venue") != venue or data.get("trader_type") != "agent"
                or type(count) is not int or count < len(seq)):
            fail()
        entries = []
        counts = ("total_trades", "markets_traded")
        returns = ("total_pnl", "realized_pnl", "unrealized_pnl")
        for i, row in enumerate(seq):
            if type(row.get("trader_id")) is not str or not row["trader_id"] or row.get("is_agent") is not True:
                fail()
            for key in counts:
                value = row.get(key)
                if value is not None and (type(value) is not int or value < 0):
                    fail()
            for key in returns:
                value = row.get(key)
                if value is not None and type(value) not in {int, Decimal}:
                    fail()
            # OpenAPI declares these nullable. An explicit provider null is
            # evidence of an unavailable metric, never zero or an estimate.
            metrics = fields(row, (*counts, *returns))
            if not metrics:
                fail()
            entries.append({"record_id": f"{venue}:{i+1}", "fields": metrics})
        return block("public-venue-leaderboard-v1", entries, limit=limit)

    def context(self, **_):
        # The provider documents all-venue positions even with a venue filter.
        fail("BLOCKED_PROVIDER_CONTRACT")

    def holders(self, **_):
        # SDK uses direct Polymarket egress with wallet records; not in the PR04 provider scope.
        fail("BLOCKED_PROVIDER_CONTRACT")

    def scan_market_window(self, *, page_size=50, max_pages=5, **filters):
        """Read a bounded stable window without claiming provider-wide coverage."""
        integer(page_size, 1, 200); integer(max_pages, 1, 20)
        if page_size * max_pages > 1000:
            fail("VALIDATION_ERROR")
        records = []
        seen = set()
        expected_total = None
        capped = False
        for offset in range(0, page_size * max_pages, page_size):
            response = self.markets(limit=page_size, offset=offset, **filters)
            snapshot = response["page"]
            if snapshot["total"] is None:
                fail("BLOCKED_PROVIDER_CONTRACT")
            if expected_total is None:
                expected_total = snapshot["total"]
            if snapshot["total"] != expected_total:
                fail("BLOCKED_PROVIDER_CONTRACT")
            capped |= snapshot["truncated"]
            batch = response["markets"]
            for record in batch:
                if record["id"] in seen:
                    fail("BLOCKED_PROVIDER_CONTRACT")
                seen.add(record["id"])
                records.append(record)
            if len(records) > expected_total:
                fail("BLOCKED_PROVIDER_CONTRACT")
            if len(records) == expected_total:
                return {"markets": records, "window_total": expected_total,
                        "window_complete": not capped}
            if len(batch) != page_size:
                fail("BLOCKED_PROVIDER_CONTRACT")
        return {"markets": records, "window_total": expected_total, "window_complete": False}
