"""PR02 runtime allowlist. It does not derive grants from documentation."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import re
from types import MappingProxyType
from urllib.parse import urlencode
from .financial_policy import deny_path

PROVIDER_ORIGIN = "https://api.simmer.markets"


class PolicyViolation(ValueError):
    """The operation falls outside the current read-only runtime policy."""


@dataclass(frozen=True)
class ReadRoute:
    authenticated: bool
    query: frozenset[str]
    requests_per_minute: int | None


_READ_ROUTES = MappingProxyType({
    "/api/sdk/health": ReadRoute(False, frozenset(), None),
    "/api/sdk/version-check": ReadRoute(False, frozenset({"sdk_version"}), 30),
    "/api/sdk/agents/me": ReadRoute(True, frozenset(), 30),
    "/api/sdk/briefing": ReadRoute(True, frozenset({"since"}), 10),
})
_PORTFOLIO_ROUTES = MappingProxyType({
    "/api/sdk/positions": ReadRoute(True, frozenset({"venue", "status"}), 12),
    "/api/sdk/portfolio": ReadRoute(True, frozenset({"venue"}), 6),
    "/api/sdk/trades": ReadRoute(True, frozenset({"venue", "agent_id", "limit", "offset", "since", "until", "market_id"}), 12),
})
_RISK_ROUTES = MappingProxyType({
    "/api/sdk/user/settings": ReadRoute(True, frozenset(), 10),
})
_EVENT_ROUTES = MappingProxyType({
    "/api/sdk/alerts": ReadRoute(True, frozenset({"include_triggered"}), 10),
    "/api/sdk/alerts/triggered": ReadRoute(True, frozenset({"hours"}), 10),
    "/api/sdk/webhooks": ReadRoute(True, frozenset(), 10),
})
PR02_TOOLS = frozenset({
    "sm_get_health", "sm_get_version_check", "sm_agent_status", "sm_briefing",
})


_SIM_TRADE_QUERY = frozenset({"venue", "agent_id", "limit", "offset"})
_SIM_TRADE_WINDOW = frozenset({"since", "until"})
_UTC_SECOND = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


_SIM_TRADE_MARKET = frozenset({"market_id"})
_MARKET_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def validate_sim_trade_market(market_id):
    if market_id is not None and (type(market_id) is not str or not _MARKET_UUID.fullmatch(market_id)):
        raise PolicyViolation("Trade history market must be a canonical UUID.")


def sim_trade_window(since, until):
    """No filter, or a full pair of canonical UTC timestamps at second precision."""
    if since is None and until is None:
        return None
    if any(type(value) is not str or not _UTC_SECOND.fullmatch(value) for value in (since, until)):
        raise PolicyViolation("Trade history time filters require a paired canonical UTC window.")
    try:
        start, end = (datetime.fromisoformat(value[:-1] + "+00:00") for value in (since, until))
    except ValueError:
        raise PolicyViolation("Invalid trade history timestamp.") from None
    if not timedelta(0) < end - start <= timedelta(hours=24):
        raise PolicyViolation("Trade history window must be increasing and no longer than 24 hours.")
    return start, end


def require_read(method: str, path: str, query: dict[str, str], *, catalog=False, portfolio=False, risk=False, events=False, skills=False) -> ReadRoute:
    """Authorize exact routes only, with no user-selectable host or verb."""
    if deny_path(path):
        raise PolicyViolation("Route outside the SIM financial boundary.")
    if method not in {"GET", "HEAD"}:
        raise PolicyViolation("Method outside the read-only allowlist.")
    if path in _READ_ROUTES:
        route = _READ_ROUTES[path]
    elif portfolio and method == "GET" and path in _PORTFOLIO_ROUTES:
        route = _PORTFOLIO_ROUTES[path]
        if query and query.get("venue") != "sim":
            raise PolicyViolation("Portfolio read must explicitly select SIM.")
        if path == "/api/sdk/trades":
            if ((set(query) - _SIM_TRADE_MARKET) not in (_SIM_TRADE_QUERY, _SIM_TRADE_QUERY | _SIM_TRADE_WINDOW)
                    or any(type(v) is not str for v in query.values())
                    or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", query["agent_id"])
                    or not re.fullmatch(r"(?:[1-9][0-9]?|1[0-9]{2}|200)", query["limit"])
                    or not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})", query["offset"])):
                raise PolicyViolation("Trade history requires a bounded, pinned SIM query.")
            sim_trade_window(query.get("since"), query.get("until"))
            validate_sim_trade_market(query.get("market_id"))
    elif risk and method == "GET" and path in _RISK_ROUTES:
        route = _RISK_ROUTES[path]
    elif events and method == "GET" and path in _EVENT_ROUTES:
        route = _EVENT_ROUTES[path]
        for k, v in query.items():
            if (type(v) is not str or
                    k=="include_triggered" and v not in {"true","false"} or
                    k=="hours" and (not v.isascii() or not v.isdecimal() or len(v)>3 or not 1<=int(v)<=168)):
                raise PolicyViolation("Invalid alert filter.")
    elif skills and method == "GET" and path=="/api/sdk/skills":
        route = ReadRoute(False,frozenset({"category"}),10)
        if query and query.get("category") not in {"weather","copytrading","news","analytics","trading","utility"}:
            raise PolicyViolation("Unsupported skill category.")
    elif catalog and method == "GET":
        route = _catalog_route(path)[0]
        if path == "/api/sdk/skills/featured" and query and query != {"category":"weather"}:
            raise PolicyViolation("Unsupported featured skill category.")
    else:
        raise PolicyViolation("Route outside the read-only allowlist.")
    if not set(query) <= route.query or any(type(v) is not str for v in query.values()):
        raise PolicyViolation("Query is outside the PR02 allowlist.")
    return route


# A GET can still trigger account actions upstream. Neither a SIM selector
# nor the identity response's trading flag is a provider isolation guarantee.
_EFFECTFUL_READS = frozenset({"/api/sdk/briefing", "/api/sdk/context"})


def require_effect_free_read(path: str) -> None:
    """Fail closed for documented provider-side effects; no runtime override."""
    if path in _EFFECTFUL_READS:
        raise PolicyViolation("Provider-side financial effects cannot be ruled out.")


def read_target(path: str, query: dict[str, str], *, catalog=False, portfolio=False, risk=False,
                events=False, skills=False) -> tuple[ReadRoute, str]:
    """Validate a fixed-origin GET once and return both route and URL."""
    route = require_read("GET", path, query, catalog=catalog, portfolio=portfolio,
                         risk=risk, events=events, skills=skills)
    return route, PROVIDER_ORIGIN + path + ("?" + urlencode(query) if query else "")


def provider_url(path: str, query: dict[str, str], *, catalog=False, portfolio=False, risk=False, events=False, skills=False) -> str:
    """Construct a single fixed-origin GET target from bounded parameters."""
    return read_target(path, query, catalog=catalog, portfolio=portfolio,
                       risk=risk, events=events, skills=skills)[1]


def _catalog_route(path):
    # The catalog policy is a runtime allowlist, not the documentary inventory.
    import re
    book = frozenset({"limit"})
    public = {
        "/api/sdk/skills/featured": ReadRoute(False, frozenset({"category"}), 10),
        "/api/leaderboard/all": ReadRoute(False, book, 10),
        "/api/leaderboard/sdk-agents": ReadRoute(False, book, 10),
        "/api/leaderboard/kalshi": ReadRoute(False, book | {"trader_type"}, 10),
        "/api/leaderboard/polymarket": ReadRoute(False, book | {"trader_type"}, 10),
    }
    listed = {
        "/api/sdk/markets": "status import_source venue q ids tags limit offset include_analytics_only sort max_hours_to_resolution include tradeable_only",
        "/api/sdk/fast-markets": "asset window venue limit sort market_status",
        "/api/sdk/markets/opportunities": "venue limit min_divergence",
        "/api/sdk/markets/check": "url condition_id ticker",
        "/api/sdk/markets/importable": "min_volume limit category venue q",
    }
    if path in public:
        return public[path], "pr04-public"
    if path in listed:
        return ReadRoute(True, frozenset(listed[path].split()), 20), "pr04-markets"
    m = re.fullmatch(r"/api/sdk/markets/([A-Za-z0-9_-]{1,128})(?:/(history|executable-price))?", path)
    if m and m[1] not in {"check", "opportunities", "importable", "import", "order", "orders", "trade"}:
        if m[2] == "history":
            return ReadRoute(True, frozenset({"hours", "interval"}), 15), "pr04-history"
        if m[2] == "executable-price":
            return ReadRoute(True, frozenset({"side", "action", "apply_buffer"}), 20), "pr04-markets"
        return ReadRoute(True, frozenset(), 20), "pr04-markets"
    raise PolicyViolation("Route outside the catalog allowlist.")


def budget_key(path: str, *, catalog=False, portfolio=False, risk=False, events=False, skills=False) -> str:
    return _catalog_route(path)[1] if catalog and path not in _READ_ROUTES and not (
        portfolio and path in _PORTFOLIO_ROUTES or risk and path in _RISK_ROUTES
        or events and path in _EVENT_ROUTES or skills and path=="/api/sdk/skills") else path
