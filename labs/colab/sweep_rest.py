"""One bounded REST sweep. No live/financial transport or user-provided routes."""
from collections import Counter
from datetime import datetime, timezone
from hmac import compare_digest
from http.client import HTTPException
import json
import re
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


ORIGIN = "https://api.simmer.markets"
MAX_BODY = 262_144
MARKET_ID = r"[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}"
IDENTITY = "/api/sdk/agents/me"
CATALOG = "/api/sdk/markets"
DETAIL = CATALOG + "/{market_id}"
HISTORY = DETAIL + "/history"
HEALTH = "/api/sdk/health"
VERSION = "/api/sdk/version-check"
FAST = "/api/sdk/fast-markets"
OPPORTUNITIES = CATALOG + "/opportunities"
SKILLS = "/api/sdk/skills"
LEADERS = "/api/leaderboard/sdk-agents"
ALL_LEADERS = "/api/leaderboard/all"
# Fixed execution order and exact query. No inherited MCP or SDK client state.
RUN_ORDER = (IDENTITY, HEALTH, VERSION, CATALOG, DETAIL, HISTORY, FAST,
             OPPORTUNITIES, SKILLS, LEADERS, ALL_LEADERS)
PUBLIC = frozenset((HEALTH, VERSION, SKILLS, LEADERS, ALL_LEADERS))
QUERIES = {CATALOG: {"venue": "sim", "status": "active", "limit": "1"},
           HISTORY: {"hours": "1", "interval": "15"},
           FAST: {"venue": "sim", "limit": "1"},
           OPPORTUNITIES: {"venue": "sim", "limit": "1"},
           LEADERS: {"limit": "1"}, ALL_LEADERS: {"limit": "1"}}
END_SWEEP = frozenset((401, 402, 429))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def unique_fields(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("Duplicate JSON field")
        out[key] = value
    return out


def invalid_constant(_):
    raise ValueError("Non-standard JSON value")


def _get(path, key, market, opener):
    if path not in RUN_ORDER:
        raise ValueError("Outside fixed GET list")
    if path in (DETAIL, HISTORY):
        if type(market) is not str or not re.fullmatch(MARKET_ID, market):
            raise ValueError("No trusted market input")
        target = path.replace("{market_id}", market)
    else:
        target = path
    query = QUERIES.get(path, {})
    request = Request(ORIGIN + target + ("?" + urlencode(query) if query else ""),
                      method="GET", headers={"Accept": "application/json",
                                             "Cache-Control": "no-store"})
    if path not in PUBLIC:
        request.add_unredirected_header("Authorization", "Bearer " + key)
    try:
        with opener.open(request, timeout=8) as response:
            status = response.status
            if type(status) is not int or not 100 <= status <= 599:
                return None, None, "RESPONSE_INVALID"
            if status != 200:
                return status, None, None
            raw = response.read(MAX_BODY + 1)
    except HTTPError as exc:
        status = exc.code
        exc.close()
        return status, None, None
    except (OSError, ValueError, HTTPException):
        return None, None, "NETWORK_OR_TLS_ERROR"
    if len(raw) > MAX_BODY:
        return status, None, "RESPONSE_TOO_LARGE"
    try:
        return status, json.loads(raw, object_pairs_hook=unique_fields,
                                  parse_constant=invalid_constant), None
    except (ValueError, RecursionError):
        return status, None, "INVALID_JSON"


def _identity(data, pin):
    actual = data.get("agent_id") if type(data) is dict else None
    return (type(actual) is str and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", actual)
            and compare_digest(actual, pin))


def _projection(path, body, pin, market):
    if type(body) is not dict:
        return False
    if path == IDENTITY:
        return bool(_identity(body, pin))
    if path == VERSION:
        return body.get("status") in ("ok", "deprecated", "blocked")
    if path in (CATALOG, FAST, OPPORTUNITIES, SKILLS):
        key = {CATALOG:"markets", FAST:"markets", OPPORTUNITIES:"opportunities", SKILLS:"skills"}[path]
        items = body.get(key)
        return type(items) is list and all(type(x) is dict for x in items)
    if path == DETAIL:
        row = body.get("market")
        return type(row) is dict and row.get("id") == market and _identity(body, pin)
    if path == HISTORY:
        return (body.get("market_id") == market and type(body.get("points")) is list
                and all(type(x) is dict for x in body["points"])
                and type(body.get("interval_minutes")) is int and body["interval_minutes"] > 0)
    # Archived OpenAPI has no typed 200 for these. An object alone is not schema conformance.
    return None


def _blocked(method, path):
    if method != "GET":
        return "BLOCKED_WRITE_OR_UNREVIEWED_METHOD"
    if path == "/api/sdk/briefing" or path.startswith("/api/sdk/context"):
        return "BLOCKED_POSSIBLE_PROVIDER_SIDE_EFFECTS"
    if any(x in path for x in ("/wallet", "/agent-wallet", "/positions", "/portfolio",
                               "/orders", "/settings", "/sim-", "/trades", "/fleet")):
        return "BLOCKED_ACCOUNT_SCOPE_OR_VENUE_NOT_QUALIFIED"
    return "NOT_RUN_REQUIRES_ENDPOINT_REVIEW_OR_INPUT"


def sweep(inventory, key, pin, *, opener=None):
    rows = {(method, path): {"method": method, "path_template": path,
                            "status": _blocked(method, path), "attempted": False}
            for method, path in inventory}
    if len(rows) != len(inventory) or any(("GET", path) not in rows for path in RUN_ORDER):
        raise ValueError("Inventory mismatch")
    for path in RUN_ORDER:
        rows["GET", path]["status"] = "NOT_RUN"
    if (type(key) is not str or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,512}", key)
            or type(pin) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", pin)
            or key == pin):
        raise ValueError("Missing or invalid read secrets")
    transport = opener if opener is not None else build_opener(ProxyHandler({}), NoRedirect())
    stop, market = None, None
    started = monotonic()
    for path in RUN_ORDER:
        case = rows["GET", path]
        if stop or monotonic() - started > 60:
            case["status"] = "NOT_RUN_" + (stop or "TIME_BUDGET")
            continue
        if path in (DETAIL, HISTORY) and market is None:
            case["status"] = "BLOCKED_NO_SAFE_MARKET_ID"
            continue
        before = monotonic()
        status, body, error = _get(path, key, market, transport)
        result = {401:"AUTHENTICATION_DENIED", 402:"PAYMENT_REQUIRED_NO_RETRY",
                  403:"ACCESS_DENIED", 404:"NOT_FOUND_THIS_SAMPLE", 429:"RATE_LIMITED_NO_RETRY"}.get(status)
        if error:
            result = error
        elif status == 200:
            check = _projection(path, body, pin, market)
            result = ("READ_OBSERVED_CHECKED_PROJECTION" if check
                      else "HTTP_200_JSON_OBJECT_UNTYPED" if check is None
                      else "IDENTITY_NOT_CONFIRMED" if path == IDENTITY
                      else "RESPONSE_CONTRACT_MISMATCH")
            if path == CATALOG and check:
                ids = (row.get("id") for row in body["markets"])
                market = next((x for x in ids if type(x) is str and re.fullmatch(MARKET_ID, x)), None)
                if not body["markets"]:
                    result = "READ_OBSERVED_EMPTY_SAMPLE"
        elif not result:
            result = "REDIRECT_DENIED" if status in range(300, 400) else "HTTP_UNEXPECTED"
        case.update(status=result, attempted=True, http_status=status,
                    latency_ms=round((monotonic() - before)*1000))
        if path == IDENTITY and result != "READ_OBSERVED_CHECKED_PROJECTION":
            stop = "IDENTITY_NOT_CONFIRMED"
        elif status in END_SWEEP:
            stop = "SWEEP_STOPPED"
    return {"at_utc": datetime.now(timezone.utc).isoformat(), "mode": "bounded_rest_read",
            "live_enabled": False, "sim_mutations_enabled": False,
            "inventory_operations": len(rows), "attempted": sum(x["attempted"] for x in rows.values()),
            "status_counts": dict(Counter(x["status"] for x in rows.values())),
            "operations": list(rows.values())}
