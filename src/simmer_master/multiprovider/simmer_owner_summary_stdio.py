"""Private, local Simmer production accounting consultation, GET-only."""
from __future__ import annotations

import argparse
import asyncio
from collections import deque
from datetime import datetime
from decimal import Decimal
from hmac import compare_digest
import json
import logging
from pathlib import Path
import re
from time import monotonic

import httpx
from mcp import types
from mcp.server.stdio import stdio_server

from ..credentials import load_credentials, SimmerCredentials
from ..financial_policy import enforce_discovery, require_sim_process
from ..mcp import sdk_compat
from .public_read_limits import retry_delay
import os

VENUES = frozenset({"polymarket", "kalshi"})
ORIGIN = "https://api.simmer.markets"
IDENTITY = "sm_simmer_owner_identity_read"
SUMMARY = "sm_simmer_owner_accounting_read"
NAMES = (IDENTITY, SUMMARY)
MAX_BYTES = 1024 * 1024
DEADLINE = 12.0
MIN_CALL_GAP = 2.0
RATE_WINDOW = 60.0
ROUTE_BUDGETS = {"identity": 30, "summary": 6}
# No identifiers or text fields from the response are returned.
_ID = re.compile(r"[A-Za-z0-9_-]{1,512}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})")


class ReadDenied(ValueError):
    def __init__(self, code="OWNER_READ_UNAVAILABLE", *, retry=None):
        super().__init__(code)
        self.code = code
        self.retry = retry


def _venue(venue):
    if type(venue) is not str or venue not in VENUES:
        raise ReadDenied("OWNER_READ_SCOPE_DENIED")
    return venue


def _number_literal(s):
    if len(s) > 80:
        raise ValueError
    return Decimal(s)


def _integer_literal(s):
    if len(s) > 80:
        raise ValueError
    return int(s)


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError
        out[key] = value
    return out


def _reject_constant(_):
    raise ValueError


def _object(raw):
    try:
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            raise ValueError
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                          parse_float=_number_literal, parse_int=_integer_literal,
                          parse_constant=_reject_constant)
        if type(data) is not dict:
            raise ValueError
        return data
    except (ValueError, RecursionError, ArithmeticError):
        raise ReadDenied("INVALID_RESPONSE") from None


def _amount(value):
    # Decimal is kept as a string to avoid float rounding/overflow; numeric
    # strings, bool, nonfinite and unbounded magnitudes are not accepted.
    if type(value) not in (int, Decimal):
        raise ReadDenied("INVALID_RESPONSE")
    value = Decimal(value)
    if (not value.is_finite() or not -24 <= value.adjusted() <= 24
            or not -24 <= value.as_tuple().exponent <= 24):
        raise ReadDenied("INVALID_RESPONSE")
    return format(value, "f")


def _count(value):
    if type(value) is not int or not 0 <= value <= (1 << 53) - 1:
        raise ReadDenied("INVALID_RESPONSE")
    return value


def _stale(value):
    if type(value) is not bool:
        raise ReadDenied("INVALID_RESPONSE")
    return value


def _timestamp(value):
    if type(value) is not str or not _DATE.fullmatch(value):
        raise ReadDenied("INVALID_RESPONSE")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ReadDenied("INVALID_RESPONSE") from None
    return value


def _source_presence(value):
    # Provider source text is not an allowed output. Only its presence is
    # retained; no provenance is inferred from arbitrary source strings.
    if type(value) is not str or not 1 <= len(value) <= 512:
        raise ReadDenied("INVALID_RESPONSE")
    return "NOT_EXPOSED"


def _field(bucket, name, project):
    if name not in bucket:
        return {"state": "MISSING", "value": None}
    if bucket[name] is None:
        return {"state": "NULL", "value": None}
    return {"state": "VALUE", "value": project(bucket[name])}


def _accounting(data, venue):
    _venue(venue)
    if venue not in data:
        return {"bucket_state": "MISSING", "accounting": None}
    bucket = data[venue]
    if bucket is None:
        return {"bucket_state": "NULL", "accounting": None}
    if type(bucket) is not dict:
        raise ReadDenied("INVALID_RESPONSE")
    return {"bucket_state": "VALUE", "accounting": {
        name: _field(bucket, name, project)
        for name, project in (("balance", _amount), ("pnl", _amount),
                              ("positions_count", _count), ("total_exposure", _amount),
                              ("pnl_stale", _stale), ("pnl_as_of", _timestamp),
                              ("pnl_source", _source_presence))
    }}


async def _https_get(credentials, venue, operation):
    _venue(venue)
    if operation == "identity":
        url, params = ORIGIN + "/api/sdk/agents/me", ()
    elif operation == "summary":
        url, params = ORIGIN + "/api/sdk/portfolio", (("venue", venue),)
    else:
        raise ReadDenied("OWNER_READ_SCOPE_DENIED")
    try:
        async with asyncio.timeout(DEADLINE):
            # One request per client; no shared cookie jar or proxy environment.
            async with httpx.AsyncClient(verify=True, trust_env=False, follow_redirects=False,
                    timeout=httpx.Timeout(5.0, connect=3.0),
                    headers={"Authorization": "Bearer " + credentials.api_key,
                             "Accept": "application/json", "Accept-Encoding": "identity"}) as client:
                async with client.stream("GET", url, params=params) as response:
                    if response.status_code == 429:
                        raise ReadDenied("PROVIDER_RATE_LIMIT",
                                         retry=retry_delay(response.headers.get("Retry-After")))
                    if response.status_code != 200:
                        code = {401: "PROVIDER_UNAUTHENTICATED", 403: "PROVIDER_DENIED"}.get(
                            response.status_code, "OWNER_READ_UNAVAILABLE")
                        raise ReadDenied(code)
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise ReadDenied("INVALID_RESPONSE")
                    raw = bytearray()
                    async for chunk in response.aiter_raw(chunk_size=65536):
                        if len(raw) + len(chunk) > MAX_BYTES:
                            raise ReadDenied("INVALID_RESPONSE")
                        raw.extend(chunk)
                    return bytes(raw)
    except (TimeoutError, httpx.TimeoutException):
        raise ReadDenied("TRANSPORT_TIMEOUT") from None
    except httpx.HTTPError:
        raise ReadDenied("TRANSPORT_FAILED") from None


class OwnerReader:
    def __init__(self, credentials, venue, *, request=_https_get):
        self._venue = _venue(venue)
        if type(credentials) is not SimmerCredentials or not callable(request):
            raise ReadDenied("OWNER_READ_SCOPE_DENIED")
        if not _ID.fullmatch(credentials.agent_id) or not _ID.fullmatch(credentials.api_key):
            raise ReadDenied("OWNER_READ_SCOPE_DENIED")
        self._credentials = credentials
        self._request = request
        self._lock = asyncio.Lock()
        self._until = 0.0
        self._attempts = {route: deque() for route in ROUTE_BUDGETS}
        self._source = "SIMMER_PRIVATE_HTTPS_GET" if request is _https_get else "ISOLATED_FIXTURE"

    def _check_budget(self, route, now):
        attempts = self._attempts[route]
        while attempts and now - attempts[0] >= RATE_WINDOW:
            attempts.popleft()
        if len(attempts) >= ROUTE_BUDGETS[route]:
            raise ReadDenied("PROVIDER_RATE_LIMIT")

    async def _get(self, route):
        # Debit each attempt before invoking the transport, including failures.
        now = monotonic()
        self._check_budget(route, now)
        self._attempts[route].append(now)
        return _object(await self._request(self._credentials, self._venue, route))

    async def read(self, name):
        require_sim_process(os.environ)
        if name not in NAMES:
            raise ReadDenied("OWNER_READ_SCOPE_DENIED")
        async with self._lock:
            now = monotonic()
            if now < self._until:
                raise ReadDenied("PROVIDER_RATE_LIMIT")
            # A summary that cannot be dispatched must not consume an identity
            # attempt either. All checks/debits are serialized under this lock.
            if name == SUMMARY:
                self._check_budget("summary", now)
            self._check_budget("identity", now)
            self._until = now + MIN_CALL_GAP
            try:
                # The pin is checked afresh before every summary, no cached
                # identity. Both requests use the same local credential object.
                identity = await self._get("identity")
                actual = identity.get("agent_id")
                if type(actual) is not str or not _ID.fullmatch(actual) or not compare_digest(
                        actual, self._credentials.agent_id):
                    raise ReadDenied("OWNER_PIN_MISMATCH")
                result = {"provider": "simmer", "environment": "PRODUCTION",
                          "venue": self._venue, "identity_pin": "MATCHED",
                          "source": self._source, "execution": "DISABLED",
                          "certification": "NOT_RUN", "atomic_snapshot": False}
                if name == SUMMARY:
                    portfolio = await self._get("summary")
                    if "agent_id" in portfolio:
                        actual = portfolio["agent_id"]
                        if (type(actual) is not str or not _ID.fullmatch(actual)
                                or not compare_digest(actual, self._credentials.agent_id)):
                            raise ReadDenied("OWNER_PIN_MISMATCH")
                    result.update(_accounting(portfolio, self._venue))
                accounting = result.get("accounting")
                if accounting is not None:
                    # Check the final JSON representation of each projected
                    # provider value, including decimal strings, counts,
                    # timestamps and booleans. A coincidental full secret
                    # substring is also withheld. Static state labels, null
                    # placeholders and the source-presence label are not raw
                    # provider values and therefore are not checked.
                    secrets = self._credentials.secrets()
                    for name, field in accounting.items():
                        if name == "pnl_source" or field["state"] != "VALUE":
                            continue
                        rendered = json.dumps(field["value"], ensure_ascii=True)
                        if any(secret and secret in rendered for secret in secrets):
                            raise ReadDenied("INVALID_RESPONSE")
                return result
            except ReadDenied as exc:
                if exc.retry is not None:
                    self._until = max(self._until, monotonic() + exc.retry)
                raise
            finally:
                # Limit calls also after slow transport/failed reads.
                self._until = max(self._until, monotonic() + MIN_CALL_GAP)


def _error(code):
    return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=code)])


_CODES = frozenset({"OWNER_READ_SCOPE_DENIED", "OWNER_READ_UNAVAILABLE", "PROVIDER_RATE_LIMIT",
                    "PROVIDER_UNAUTHENTICATED", "PROVIDER_DENIED", "INVALID_RESPONSE",
                    "TRANSPORT_TIMEOUT", "TRANSPORT_FAILED", "OWNER_PIN_MISMATCH"})


def build_server(reader):
    require_sim_process(os.environ)
    enforce_discovery(NAMES)
    if type(reader) is not OwnerReader:
        raise ReadDenied("OWNER_READ_SCOPE_DENIED")
    server = sdk_compat.new_server("simmer-master-private-accounting")

    @sdk_compat.register_list_tools(server)
    async def tools():
        return [types.Tool(name=n, description=(
                "Match the locally pinned owner identity." if n == IDENTITY
                else "Consult aggregate accounting for the locally selected venue."),
                inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
                annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                                  idempotentHint=True, openWorldHint=True)) for n in NAMES]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name, args):
        if name not in NAMES or type(args) is not dict or args:
            return _error("OWNER_READ_SCOPE_DENIED")
        try:
            return await reader.read(name)
        except ReadDenied as exc:
            return _error(exc.code if exc.code in _CODES else "OWNER_READ_UNAVAILABLE")
        except Exception:
            return _error("OWNER_READ_UNAVAILABLE")

    delegate = sdk_compat.call_tool_delegate(server)

    async def dispatch(ctx, params):
        if params.name not in NAMES or (params.arguments is not None and
                (type(params.arguments) is not dict or params.arguments)):
            return _error("OWNER_READ_SCOPE_DENIED")
        return await delegate(ctx, params)

    sdk_compat.set_call_tool_delegate(server, dispatch)
    return server


async def _serve(server):
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "OWNER_READ_CONFIGURATION_DENIED\n")


def main(argv=None):
    logging.disable(logging.CRITICAL)
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--venue", required=True, choices=sorted(VENUES))
    parser.add_argument("--credentials-file", required=True)
    args = parser.parse_args(argv)
    try:
        require_sim_process(os.environ)
        path = Path(args.credentials_file)
        if not path.is_absolute() or ".." in path.parts or not path.name:
            raise ReadDenied("OWNER_READ_SCOPE_DENIED")
        # No default/environment credential fallback and never pass the secret
        # or agent ID as a child argument.
        if not getattr(os, "O_NOFOLLOW", 0):
            raise ReadDenied("OWNER_READ_SCOPE_DENIED")
        credentials = load_credentials(path)
        asyncio.run(_serve(build_server(OwnerReader(credentials, args.venue))))
    except (Exception, KeyboardInterrupt):
        parser.exit(2, "OWNER_READ_CONFIGURATION_DENIED\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
