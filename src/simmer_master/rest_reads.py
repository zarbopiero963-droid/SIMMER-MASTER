"""Narrow REST adapter for the four PR02 read capabilities."""
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
import hashlib
import hmac
import http.client
import json
import math
import re
import socket
import ssl
import threading
import time
from typing import Callable, Mapping
from urllib.parse import parse_qsl, urlsplit

import anyio
import httpx

from .policy import (PROVIDER_ORIGIN, PolicyViolation, budget_key, provider_url,
                     require_effect_free_read, require_read, sim_trade_window, validate_sim_trade_market)

_MAX_BODY = 1024 * 1024
_SIM_CURRENCIES = frozenset({"SIM", "$SIM"})
_DATE_TIME = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})\Z",
    re.ASCII,
)
_SDK_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}\Z", re.ASCII)


class ProviderError(RuntimeError):
    """A safe, bounded failure. The upstream body is never relayed."""

    def __init__(
        self, code: str, message: str, *, status: int | None = None,
        retry_after_ms: int | None = None, phase: str | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.status = status
        self.retry_after_ms = retry_after_ms
        self.retry_after = retry_after_ms
        self.phase = phase


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str]
    body: bytes


Transport = Callable[[str, str, Mapping[str, str], float], HttpResponse]


def _provider_https(
    method: str, url: str, headers: Mapping[str, str], timeout: float,
    *, public_health_proxy: str | None = None, catalog=False, portfolio=False, risk=False, events=False, skills=False,
) -> HttpResponse:
    """TLS to the fixed provider; optional explicit CONNECT for keyless health only."""
    target = urlsplit(url)
    require_effect_free_read(target.path)
    policy_query = {}
    if portfolio and target.path in {"/api/sdk/portfolio", "/api/sdk/positions", "/api/sdk/trades"}:
        try:
            pairs = parse_qsl(target.query, keep_blank_values=True, strict_parsing=True,
                              max_num_fields=7 if target.path == "/api/sdk/trades" else 4)
        except ValueError:
            raise PolicyViolation("Malformed SIM query.") from None
        policy_query = dict(pairs)
        if len(pairs) != len(policy_query) or policy_query.get("venue") != "sim":
            raise PolicyViolation("Explicit unique SIM selector required.")
    route = require_read(method, target.path, policy_query, catalog=catalog, portfolio=portfolio,
                         risk=risk, events=events, skills=skills)
    if catalog and target.path == "/api/sdk/skills/featured" and target.query != "category=weather":
        raise PolicyViolation("Expected fixed featured skill query.")
    if skills and target.path=="/api/sdk/skills":
        try:
            pairs = parse_qsl(target.query, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
        except ValueError:
            raise PolicyViolation("Malformed public skills query.") from None
        require_read(method,target.path,dict(pairs),skills=True)
    if events and target.path in {"/api/sdk/alerts", "/api/sdk/alerts/triggered", "/api/sdk/webhooks"}:
        try:
            pairs = parse_qsl(target.query, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
        except ValueError:
            raise PolicyViolation("Malformed events query.") from None
        query = dict(pairs)
        if len(pairs) != len(query):
            raise PolicyViolation("Duplicate event filter.")
        require_read(method, target.path, query, events=True)
    if risk and target.path == "/api/sdk/user/settings" and target.query:
        raise PolicyViolation("Risk settings query denied.")
    if f"{target.scheme}://{target.netloc}" != PROVIDER_ORIGIN or target.fragment:
        raise PolicyViolation("Provider origin denied.")
    # Query construction and validation take place before this transport is called.
    if not route.authenticated and any(k.lower() in {"authorization", "cookie"} for k in headers):
        raise PolicyViolation("Authorization on public route denied.")
    proxy = urlsplit(public_health_proxy) if public_health_proxy and target.path == "/api/sdk/health" else None
    if proxy and (target.query or any(k.lower() in {"authorization", "cookie"} for k in headers)):
        raise PolicyViolation("The health proxy is restricted to public unauthenticated reads.")
    return anyio.run(
        _read_with_deadline, method, url, headers, timeout,
        public_health_proxy if proxy else None, target.path == "/api/sdk/health",
        backend="asyncio",
    )


class _TransportUnavailable(OSError):
    def __init__(self, phase):
        super().__init__("Provider transport unavailable.")
        self.phase = phase


def _connection_phase(event, exc):
    """Report a fixed category only; never stringify an exception or trace data."""
    if event == "connection.start_tls":
        return "TLS"
    seen = set()
    while exc is not None and len(seen) < 8 and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, socket.gaierror):
            return "DNS"
        if isinstance(exc, ssl.SSLError):
            return "TLS"
        if isinstance(exc, ConnectionError):
            return "TCP"
        exc = exc.__cause__ or exc.__context__
    if event == "connection.connect_tcp":
        return "DNS_OR_TCP"
    if event in {"http11.receive_response_headers", "http2.receive_response_headers"}:
        return "HTTP_HEADERS"
    if event in {"http11.receive_response_body", "http2.receive_response_body"}:
        return "HTTP_BODY"
    return "TRANSPORT"


async def _read_with_deadline(method, url, headers, timeout, proxy, status_only):
    # The deadline covers connect, TLS, headers and the full bounded body.
    # An async transport can cancel the active stream, not just abandon a
    # synchronous reader. No ambient proxy, cookies, redirect, or retry.
    last_event = None

    async def trace(event, _):
        nonlocal last_event
        if event.endswith(".started"):
            last_event = event.removesuffix(".started")

    try:
        with anyio.fail_after(timeout):
            async with httpx.AsyncClient(
                proxy=proxy, trust_env=False, follow_redirects=False,
                timeout=httpx.Timeout(timeout, connect=min(3.0, timeout)),
            ) as client:
                request_headers = {**headers, "Accept-Encoding": "identity"}
                async with client.stream(method, url, headers=request_headers,
                                         extensions={"trace": trace}) as response:
                    body = bytearray()
                    if response.status_code == 200 and not status_only:
                        async for chunk in response.aiter_raw():
                            body.extend(chunk[:_MAX_BODY + 1 - len(body)])
                            if len(body) > _MAX_BODY:
                                break
                    return HttpResponse(response.status_code, dict(response.headers), bytes(body))
    except (TimeoutError, httpx.TimeoutException):
        raise TimeoutError("Provider read deadline exceeded.") from None
    except httpx.RequestError as exc:
        raise _TransportUnavailable(_connection_phase(last_event, exc)) from None


def _status_error(response: HttpResponse) -> ProviderError:
    status = response.status
    if status in {401, 403}:
        return ProviderError(
            "BLOCKED_AUTHORIZATION", "Provider denied the read; check scope and entitlement.",
            status=status,
        )
    if status == 402:
        return ProviderError(
            "BLOCKED_PROVIDER_CONTRACT", "Payment-required reads have no authorized fallback.",
            status=status,
        )
    if status == 429:
        retry_after = next((
            value for name, value in response.headers.items() if name.lower() == "retry-after"
        ), "")
        return ProviderError(
            "RATE_LIMITED", "Provider read quota reached; retry only after backoff.",
            status=status, retry_after_ms=_retry_after_ms(retry_after),
        )
    if 300 <= status <= 399:
        return ProviderError("POLICY_DENIED", "Provider redirect was not followed.", status=status)
    if status >= 500 or status == 408:
        return ProviderError(
            "UPSTREAM_UNAVAILABLE", "Provider is temporarily unavailable.", status=status,
        )
    return ProviderError(
        "BLOCKED_PROVIDER_CONTRACT", "Unexpected HTTP status for this read.", status=status,
    )


def _retry_after_ms(value: str) -> int | None:
    if re.fullmatch(r"[0-9]{1,10}", value):
        return int(value) * 1000
    if len(value) > 80:
        return None
    try:
        retry = parsedate_to_datetime(value)
        if retry.tzinfo is None:
            return None
        return max(0, math.ceil((retry - datetime.now(timezone.utc)).total_seconds() * 1000))
    except (ValueError, TypeError, OverflowError):
        return None


def _unique_pairs(pairs: list[tuple]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate object key.")
        obj[key] = value
    return obj


def _reject_json_constant(_: str) -> None:
    raise ValueError("Not a JSON number.")


def _json_object(response: HttpResponse) -> dict:
    content_type = next((
        value.split(";", 1)[0].strip().lower()
        for name, value in response.headers.items() if name.lower() == "content-type"
    ), "")
    if content_type != "application/json" or len(response.body) > _MAX_BODY:
        raise ProviderError("SCHEMA_MISMATCH", "Expected a bounded JSON provider response.")
    try:
        payload = json.loads(
            response.body.decode("utf-8"), parse_float=Decimal,
            object_pairs_hook=_unique_pairs, parse_constant=_reject_json_constant,
        )
    except (ValueError, RecursionError, ArithmeticError):
        raise ProviderError("SCHEMA_MISMATCH", "Provider returned invalid JSON.") from None
    if not isinstance(payload, dict):
        raise ProviderError("SCHEMA_MISMATCH", "Provider response must be an object.")
    return payload


def _timestamp(value: str) -> str:
    if type(value) is not str or not _DATE_TIME.fullmatch(value):
        raise ValueError("Expected RFC 3339 timestamp with offset.")
    datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value


def _decimal(value: int | Decimal | None) -> str | None:
    if value is None:
        return value
    if type(value) not in {int, Decimal}:
        raise ValueError("SIM amount expected to be a JSON number.")
    number = Decimal(value)
    if not number.is_finite() or abs(number.adjusted()) > 90 or abs(number.as_tuple().exponent) > 90:
        raise ValueError("SIM amount exceeds projection bounds.")
    result = format(number, "f")
    if len(result) > 100:
        raise ValueError("SIM amount exceeds projection bounds.")
    return result


def _typed_block(schema_id: str, records: list | None = None) -> dict:
    return {
        "schema_id": schema_id, "records": records or [], "result": None,
        "page": {
            "mode": "none", "limit": 0, "offset": None,
            "next_cursor": None, "total": None, "truncated": False,
        },
        "status": "available" if records else "unverified",
    }


class SimmerRestReads:
    """Public probes work without a key; scoped reads require an explicit SIM pin.

    Configuration is trusted operator input, not an MCP parameter. An injected
    transport is an offline test seam and must not be used by production config.
    """

    def __init__(
        self, api_key: str | None = None, *, authorised_sim_agent_id: str | None = None,
        timeout: float = 10.0, transport: Transport | None = None,
        pinned_sdk_sdist: Path | None = None,
        public_health_proxy: str | None = None, catalog_enabled: bool = False,
        portfolio_enabled: bool = False, risk_enabled: bool = False, events_enabled: bool = False, skills_enabled: bool = False,
    ):
        if (type(timeout) not in {int, float} or not math.isfinite(timeout)
                or not 0 < timeout <= 20):
            raise ValueError("Timeout must be finite and at most 20 seconds.")
        if api_key is not None and not (
            type(api_key) is str and re.fullmatch(r"[A-Za-z0-9._~+/-]{1,512}", api_key)
        ):
            raise ValueError("Configured API key format is invalid.")
        if authorised_sim_agent_id is not None and not (
            type(authorised_sim_agent_id) is str
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", authorised_sim_agent_id)
        ):
            raise ValueError("Configured SIM account pin is invalid.")
        if public_health_proxy:
            proxy = urlsplit(public_health_proxy)
            if (proxy.scheme != "http" or not proxy.hostname or not proxy.port
                    or proxy.username or proxy.password or proxy.path not in ("", "/")
                    or proxy.query or proxy.fragment or transport is not None):
                raise ValueError("Invalid explicit health CONNECT proxy.")
        self._public_health_proxy = public_health_proxy
        self._api_key = api_key
        self._sim_pin = authorised_sim_agent_id
        self._timeout = timeout
        self.catalog_enabled = catalog_enabled is True
        self.portfolio_enabled = portfolio_enabled is True
        self.risk_enabled = risk_enabled is True
        self.events_enabled = events_enabled is True
        self.skills_enabled = skills_enabled is True
        self._fixture_mode = transport is not None
        self._transport = _provider_https if transport is None else transport
        from .adapters.sdk_read import GuardedSdkRouteReads
        self._sdk_reads = GuardedSdkRouteReads(pinned_sdk_sdist) if pinned_sdk_sdist is not None else None
        self._requests = defaultdict(deque)
        self._lock = threading.Lock()

    @property
    def fixture_mode(self) -> bool:
        return self._fixture_mode

    def _budget(self, path: str, per_minute: int | None) -> None:
        if per_minute is None:
            return
        with self._lock:
            now = time.monotonic()
            recent = self._requests[path]
            while recent and now - recent[0] >= 60:
                recent.popleft()
            if len(recent) >= per_minute:
                raise ProviderError(
                    "RATE_LIMITED", "Local provider read budget reached.",
                    retry_after_ms=max(1, math.ceil((recent[0] + 60 - now) * 1000)),
                )
            recent.append(now)

    def _require_scoped_read_config(self) -> None:
        if self._api_key is None or self._sim_pin is None:
            raise ProviderError(
                "BLOCKED_AUTHORIZATION", "A scoped key and an account identity pin are required.",
            )

    def _require_effect_free_read(self, path: str) -> None:
        if not self.fixture_mode:
            try:
                require_effect_free_read(path)
            except PolicyViolation:
                raise ProviderError(
                    "BLOCKED_PROVIDER_CONTRACT",
                    "Provider-side financial effects cannot be ruled out.",
                ) from None

    def _get(self, path: str, query: dict[str, str] | None = None) -> HttpResponse:
        query = {} if query is None else query
        try:
            route = require_read("GET", path, query, catalog=self.catalog_enabled, portfolio=self.portfolio_enabled, risk=self.risk_enabled, events=self.events_enabled, skills=self.skills_enabled)
            url = provider_url(path, query, catalog=self.catalog_enabled, portfolio=self.portfolio_enabled, risk=self.risk_enabled, events=self.events_enabled, skills=self.skills_enabled)
        except PolicyViolation:
            raise ProviderError("POLICY_DENIED", "Read outside the PR02 allowlist.") from None
        headers = {"Accept": "application/json", "User-Agent": "SIMMER-MASTER/PR02"}
        if route.authenticated:
            self._require_scoped_read_config()
        self._require_effect_free_read(path)
        if route.authenticated:
            headers["Authorization"] = "Bearer " + self._api_key
        self._budget(budget_key(path, catalog=self.catalog_enabled, portfolio=self.portfolio_enabled, risk=self.risk_enabled, events=self.events_enabled, skills=self.skills_enabled), route.requests_per_minute)
        def send():
            if self._public_health_proxy is not None and path == "/api/sdk/health":
                return _provider_https("GET", url, headers, self._timeout,
                                       public_health_proxy=self._public_health_proxy)
            if (self.catalog_enabled or self.portfolio_enabled or self.risk_enabled or self.events_enabled or self.skills_enabled) and not self.fixture_mode:
                return _provider_https("GET", url, headers, self._timeout,
                                       catalog=self.catalog_enabled, portfolio=self.portfolio_enabled, risk=self.risk_enabled, events=self.events_enabled, skills=self.skills_enabled)
            return self._transport("GET", url, headers, self._timeout)
        from .adapters.sdk_read import SDKGuardError
        try:
            response = send() if self._sdk_reads is None else self._sdk_reads.read(path, query, send)
        except SDKGuardError:
            raise ProviderError("BLOCKED_PROVIDER_CONTRACT", "Pinned SDK read did not preserve the scoped contract.") from None
        except TimeoutError:
            raise ProviderError("TIMEOUT", "Provider read timed out.", phase="DEADLINE") from None
        except _TransportUnavailable as exc:
            raise ProviderError("UPSTREAM_UNAVAILABLE", "Provider read is unavailable.", phase=exc.phase) from None
        except PolicyViolation:
            raise ProviderError("POLICY_DENIED", "Transport denied the read.") from None
        except (OSError, http.client.HTTPException):
            raise ProviderError("UPSTREAM_UNAVAILABLE", "Provider read is unavailable.") from None
        if response.status != 200:
            raise _status_error(response)
        return response

    def health(self) -> dict:
        response = self._get("/api/sdk/health")
        return {"up": True, "http_status": response.status}

    def version_check(self, *, sdk_version: str = "") -> dict:
        if type(sdk_version) is not str or (sdk_version and not _SDK_VERSION.fullmatch(sdk_version)):
            raise ProviderError("VALIDATION_ERROR", "Invalid SDK version filter.")
        payload = _json_object(self._get(
            "/api/sdk/version-check", {"sdk_version": sdk_version} if sdk_version else {},
        ))
        status = payload.get("status")
        if type(status) is not str or status not in {"ok", "deprecated", "blocked"}:
            raise ProviderError("SCHEMA_MISMATCH", "Undocumented provider version status.")
        return _typed_block("version-check.documented-1", [{
            "record_id": "sdk-version-status",
            "fields": [{"field_id": "status", "kind": "string", "value": status, "unit": None}],
        }])

    def _pin_identity(self) -> tuple[str, dict]:
        # Pin a single identity read. This alone grants no venue, portfolio or order access.
        if self._api_key is None:
            raise ProviderError("BLOCKED_AUTHORIZATION", "A scoped key is required.")
        if self._sim_pin is None:
            raise ProviderError("BLOCKED_AUTHORIZATION", "An explicit account identity pin is required.")
        payload = _json_object(self._get("/api/sdk/agents/me"))
        actual = payload.get("agent_id")
        if type(actual) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", actual):
            raise ProviderError("SCOPE_DENIED", "The provider identity is missing or malformed.")
        if not hmac.compare_digest(actual.encode("ascii"), self._sim_pin.encode("ascii")):
            raise ProviderError("SCOPE_DENIED", "The provider identity does not match the configured pin.")
        return actual, payload

    def _verify_sim_identity(self) -> str:
        actual, payload = self._pin_identity()
        if "real_trading_enabled" not in payload:
            raise ProviderError("SCOPE_DENIED", "The provider identity lacks the documented trading flag.")
        enabled = payload["real_trading_enabled"]
        if type(enabled) is not bool:
            raise ProviderError("SCOPE_DENIED", "The provider trading flag does not match its documented type.")
        if enabled:
            raise ProviderError("SCOPE_DENIED", "The requested SIM-only operation requires a SIM-only account.")
        return actual

    def _read_explicit_sim_catalog(self, *, venue: str, query: dict[str, str]) -> dict:
        # The account-wide flag does not redefine this one metadata-only GET.
        # Do not extend this exception to any other path, mode or fallback.
        filters = {"limit", "offset", "status", "q", "tags", "sort",
                   "max_hours_to_resolution", "tradeable_only", "ids"}
        if (not self.catalog_enabled or type(venue) is not str or venue != "sim"
                or type(query) is not dict or not {"limit", "offset"} <= query.keys()
                or not query.keys() <= filters or any(type(value) is not str for value in query.values())):
            raise ProviderError("SCOPE_DENIED", "Explicit SIM catalogue read required.")
        agent, identity = self._pin_identity()
        if type(identity.get("real_trading_enabled")) is not bool:
            raise ProviderError("SCOPE_DENIED", "The provider trading flag does not match its documented type.")
        data = _json_object(self._get("/api/sdk/markets", {"venue": "sim", **query}))
        if "agent_id" in data and data["agent_id"] != agent:
            raise ProviderError("SCOPE_DENIED", "The provider catalogue identity does not match the configured pin.")
        if data.get("venue") not in (None, "sim"):
            raise ProviderError("SCOPE_DENIED", "The provider catalogue did not match the requested SIM scope.")
        return data

    def _read_explicit_sim_projection(self, path: str, *, venue: str) -> tuple[str, dict]:
        """Only authenticated, explicitly SIM-filtered portfolio and positions reads.

        The account flag is not an entitlement for these two projections. Other
        callers (including trading workflows) retain the stricter identity gate.
        """
        if not self.portfolio_enabled or type(venue) is not str or venue != "sim":
            raise ProviderError("SCOPE_DENIED", "Explicit SIM projection required.")
        if path == "/api/sdk/portfolio":
            query = {"venue": "sim"}
        elif path == "/api/sdk/positions":
            query = {"venue": "sim", "status": "active"}
        else:
            raise ProviderError("POLICY_DENIED", "Route outside the explicit SIM projection allowlist.")
        actual, payload = self._pin_identity()
        if type(payload.get("real_trading_enabled")) is not bool:
            raise ProviderError("SCOPE_DENIED", "The provider trading flag does not match its documented type.")
        return actual, _json_object(self._get(path, query))

    def _read_explicit_sim_trades(self, *, venue: str, limit: int, offset: int,
                                  since: str | None = None, until: str | None = None,
                                  market_id: str | None = None) -> tuple[str, dict]:
        """Read only the authenticated agent's explicitly-filtered virtual trade feed."""
        if not self.portfolio_enabled or type(venue) is not str or venue != "sim":
            raise ProviderError("SCOPE_DENIED", "Explicit SIM trade history required.")
        if (type(limit) is not int or not 1 <= limit <= 200
                or type(offset) is not int or not 0 <= offset < 100_000):
            raise ProviderError("VALIDATION_ERROR", "Invalid SIM trade history page.")
        try:
            window = sim_trade_window(since, until)
            validate_sim_trade_market(market_id)
        except PolicyViolation:
            raise ProviderError("VALIDATION_ERROR", "Invalid SIM trade history filters.") from None
        actual, identity = self._pin_identity()
        if type(identity.get("real_trading_enabled")) is not bool:
            raise ProviderError("SCOPE_DENIED", "The provider trading flag does not match its documented type.")
        # This GET is filtered by its literal venue and pinned identity; the
        # account flag does not change it into a write or an all-venues read.
        query = {"venue": "sim", "agent_id": actual, "limit": str(limit), "offset": str(offset)}
        if window is not None:
            query.update(since=since, until=until)
        if market_id is not None:
            query["market_id"] = market_id
        raw = _json_object(self._get("/api/sdk/trades", query))
        if "agent_id" in raw and raw["agent_id"] != actual:
            raise ProviderError("SCOPE_DENIED", "The SIM history identity does not match the configured pin.")
        return actual, raw

    def agent_identity(self, *, include: str | None = None) -> dict:
        if include is not None:
            raise ProviderError("POLICY_DENIED", "Expanded account fields are not enabled in PR02.")
        actual, _ = self._pin_identity()
        return {
            "account_ref": "agent-sha256:" + hashlib.sha256(actual.encode()).hexdigest(),
            "tier": "unknown", "quota_evidence_ref": None,
        }

    def _require_briefing_scope(self) -> None:
        # Fence before even fetching identity: a false trading flag does not
        # attest to the absence of real managed-wallet positions or side effects.
        self._require_scoped_read_config()
        self._require_effect_free_read("/api/sdk/briefing")
        self._verify_sim_identity()

    def briefing(self, *, since: str | None = None) -> dict:
        if since is not None:
            try:
                _timestamp(since)
            except ValueError:
                raise ProviderError("VALIDATION_ERROR", "Invalid briefing timestamp.") from None
        self._require_briefing_scope()
        payload = _json_object(self._get(
            "/api/sdk/briefing", {"since": since} if since is not None else {},
        ))
        return _briefing_projection(payload)


def _briefing_projection(payload: dict) -> dict:
    try:
        checked_at = _timestamp(payload["checked_at"])
        if not all(isinstance(payload.get(key), dict) for key in ("venues", "performance", "opportunities")):
            raise ValueError("Missing or invalid briefing object.")
        sim = payload["venues"].get("sim")
        if sim is not None:
            if not isinstance(sim, dict) or type(sim.get("currency")) is not str or sim["currency"] not in _SIM_CURRENCIES:
                raise ValueError("Invalid SIM venue currency.")
            count = sim.get("positions_count")
            if count is not None and (type(count) is not int or count < 0):
                raise ValueError("Invalid SIM positions count.")
            sim = {
                "balance": _decimal(sim.get("balance")),
                "pnl": _decimal(sim.get("pnl")),
                "positions_count": count,
                # VenueBlock does not guarantee this property.
                "total_exposure": None,
            }
    except (KeyError, ValueError, ArithmeticError):
        raise ProviderError("SCHEMA_MISMATCH", "Provider briefing has an unsupported shape.") from None
    return {
        "checked_at": checked_at, "sim": sim, "performance_seen": True,
        "opportunities": _typed_block("briefing.open-blocks.review-1"),
        "risk": _typed_block("briefing.open-blocks.review-1"),
    }
