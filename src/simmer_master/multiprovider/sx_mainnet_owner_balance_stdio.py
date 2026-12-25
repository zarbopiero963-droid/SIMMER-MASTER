"""Private, local SX Bet Mainnet balance consultation of one pinned proxy, GET-only."""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
import re
from time import monotonic

import httpx
from mcp import types
from mcp.server.stdio import stdio_server

from ..financial_policy import enforce_discovery, require_sim_process
from ..mcp import sdk_compat
from .production_public import ReadError, SX_ORIGIN, SXMainnetPublicRead, _now
from .public_read_limits import retry_delay
from .sx_toronto_runtime import _ADDRESS, _API_KEY, _private_fields
from .sx_v3_read import _finite, _unique

URL = SX_ORIGIN + "/user/balance-v3"
METADATA = SX_ORIGIN + "/metadata/obv3"
BALANCE = "sm_sx_mainnet_owner_balance_read"
NAMES = (BALANCE,)
# Names of their own: a Toronto file, key or variable is never read here.
FILE = "mainnet-read.env"
KEY = "SX_MAINNET_READ_API_KEY"
PROXY = "SX_MAINNET_EXPECTED_PROXY_ADDRESS"
MAX_BYTES = 256 * 1024
MAX_ROWS = 100
DEADLINE = 10.0
MIN_CALL_GAP = 2.0
_UNSIGNED = re.compile(r"[0-9]{1,78}")
_SIGNED = re.compile(r"-?[0-9]{1,78}")
_SYMBOL = re.compile(r"[A-Za-z0-9_-]{1,16}")
_AMOUNTS = {"availableAmount": _UNSIGNED, "pendingAvailableAmount": _SIGNED,
            "escrowedAmount": _UNSIGNED, "pendingEscrowAmount": _SIGNED}
_STATUS = {400: "PROVIDER_BAD_REQUEST", 401: "PROVIDER_UNAUTHENTICATED", 403: "PROVIDER_DENIED",
           404: "PROVIDER_NOT_FOUND", 429: "PROVIDER_RATE_LIMIT", 503: "PROVIDER_UNAVAILABLE"}
_CODES = frozenset({*_STATUS.values(), "PROVIDER_HTTP_ERROR", "INVALID_RESPONSE", "TRANSPORT_TIMEOUT",
                    "TRANSPORT_FAILED", "PRODUCTION_CHAIN_MISMATCH", "OWNER_PIN_MISMATCH"})


@dataclass(frozen=True, slots=True)
class Credentials:
    key: str = field(repr=False)
    proxy: str = field(repr=False)

    def __post_init__(self):
        if (type(self.key) is not str or not _API_KEY.fullmatch(self.key) or set(self.key) & set("\"'\\")
                or type(self.proxy) is not str or not _ADDRESS.fullmatch(self.proxy) or int(self.proxy, 16) == 0):
            raise ValueError("SX_MAINNET_READ_ENV_INVALID")


def load(path):
    fields = _private_fields(path, FILE, {KEY, PROXY})
    return Credentials(fields.get(KEY, ""), fields.get(PROXY, "").lower())


async def _https_get(url, key=None):
    """Two fixed URLs, no parameter, no redirect, no ambient proxy; only the balance takes the key."""
    if (url, key is None) not in {(METADATA, True), (URL, False)}:
        raise ReadError("OWNER_READ_SCOPE_DENIED")
    return await _fetch(url, key)


async def _fetch(url, key=None, pairs=(), max_bytes=MAX_BYTES):
    """Private primitive: every caller first enforces its own fixed URLs."""
    private = {} if key is None else {"x-sx-api-key": key}
    try:
        async with asyncio.timeout(DEADLINE):
            async with httpx.AsyncClient(verify=True, trust_env=False, follow_redirects=False,
                    timeout=httpx.Timeout(5.0, connect=3.0),
                    headers={**private, "Accept": "application/json",
                             "Accept-Encoding": "identity"}) as client:
                async with client.stream("GET", url, params=pairs or None) as response:
                    status = response.status_code
                    if status != 200:
                        after = response.headers.get("Retry-After")
                        wait = retry_delay(after) if status == 429 or after is not None else 0.0
                        raise ReadError(_STATUS.get(status, "PROVIDER_HTTP_ERROR"), status, wait)
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise ReadError("INVALID_RESPONSE")
                    body = bytearray()
                    async for chunk in response.aiter_raw(chunk_size=65536):
                        if len(body) + len(chunk) > max_bytes:
                            raise ReadError("INVALID_RESPONSE")
                        body.extend(chunk)
                    return bytes(body)
    except (TimeoutError, httpx.TimeoutException):
        raise ReadError("TRANSPORT_TIMEOUT") from None
    except httpx.HTTPError:
        raise ReadError("TRANSPORT_FAILED") from None


def _address(value):
    if type(value) is not str or not _ADDRESS.fullmatch(value):
        raise ReadError("INVALID_RESPONSE")
    return value.lower()


def _amount(row, name):
    # Base units exactly as published: no conversion, no total, no zero for a gap.
    if name not in row:
        return {"state": "MISSING", "value": None}
    if row[name] is None:
        return {"state": "NULL", "value": None}
    if type(row[name]) is not str or not _AMOUNTS[name].fullmatch(row[name]):
        raise ReadError("INVALID_RESPONSE")
    return {"state": "VALUE", "value": row[name]}


def _asset(token, escrow, active):
    known = (type(active) is dict and type(active.get("symbol")) is str and _SYMBOL.fullmatch(active["symbol"])
             and type(active.get("decimals")) is int and 0 <= active["decimals"] <= 36
             and (token, escrow) == tuple(str(active.get(k)).lower() for k in ("baseToken", "escrowAddress")))
    return {"asset_identity": "MATCHED_MAINNET_METADATA" if known else "UNVERIFIED",
            "asset_symbol": active["symbol"] if known else None,
            "asset_decimals": active["decimals"] if known else None}


def _balances(body, proxy, active):
    try:
        raw = json.loads(body.decode("utf-8"), parse_constant=_finite, object_pairs_hook=_unique)
        if raw["status"] != "success" or type(raw["data"]["balances"]) is not list:
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        raise ReadError("INVALID_RESPONSE") from None
    rows, seen = raw["data"]["balances"], set()
    if len(rows) > MAX_ROWS or any(type(row) is not dict for row in rows):
        raise ReadError("INVALID_RESPONSE")
    if any(type(row.get("wallet")) is not str or row["wallet"].lower() != proxy for row in rows):
        raise ReadError("OWNER_PIN_MISMATCH")
    owners = {str(row.get("userAddress")).lower() for row in rows}
    out = []
    for row in rows:
        pair = _address(row.get("tokenAddress")), _address(row.get("escrowAddress"))
        if pair in seen or owners.intersection(pair):
            raise ReadError("INVALID_RESPONSE")
        seen.add(pair)
        out.append({"token_address": pair[0], "escrow_address": pair[1], **_asset(*pair, active),
                    "amount_unit": "BASE_UNITS", **{name: _amount(row, name) for name in _AMOUNTS}})
    return out


class BalanceReader:
    def __init__(self, credentials, *, request=None, clock=lambda: datetime.now(timezone.utc)):
        if type(credentials) is not Credentials:
            raise ReadError("OWNER_READ_SCOPE_DENIED")
        self._credentials = credentials
        self._source = "SX_MAINNET_PRIVATE_HTTPS_GET" if request is None else "ISOLATED_FIXTURE"
        self._request = _https_get if request is None else request
        self._clock = clock
        self._lock = asyncio.Lock()
        self._until = 0.0

    async def read(self):
        require_sim_process(os.environ)
        async with self._lock:
            if monotonic() < self._until:
                raise ReadError("PROVIDER_RATE_LIMIT")
            try:
                # The chain is checked before the key leaves the process.
                raw = await self._request(METADATA)
                meta = SXMainnetPublicRead(lambda *_: (200, raw), _now).read("getMetadataObv3").data
                rows = _balances(await self._request(URL, self._credentials.key), self._credentials.proxy,
                                 meta.get("activeAsset"))
                result = {"provider": "sx_bet", "environment": "MAINNET", "source": self._source,
                          "received_at": self._clock().astimezone(timezone.utc).isoformat(),
                          "identity_pin": "MATCHED" if rows else "NOT_CHECKED_NO_ROWS", "balances": rows,
                          "coverage": "PROVIDER_OBSERVATION; NOT_COMPLETE_PORTFOLIO",
                          "execution": "DISABLED", "certification": "NOT_RUN"}
                rendered = json.dumps(result).lower()
                if self._credentials.key.lower() in rendered or self._credentials.proxy[2:] in rendered:
                    raise ReadError("INVALID_RESPONSE")
                return result
            except ReadError as exc:
                if exc.http_status is not None and exc.http_status != 200:
                    self._until = monotonic() + exc.retry_after
                raise
            finally:
                self._until = max(self._until, monotonic() + MIN_CALL_GAP)


def _error(code):
    return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=code)])


def build_server(reader):
    require_sim_process(os.environ)
    enforce_discovery(NAMES)
    if type(reader) is not BalanceReader:
        raise ReadError("OWNER_READ_SCOPE_DENIED")
    server = sdk_compat.new_server("simmer-master-sx-mainnet-private-balance")

    @sdk_compat.register_list_tools(server)
    async def tools():
        return [types.Tool(
            name=BALANCE, inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
            description=("Balance rows of the locally pinned SX Bet Mainnet proxy, in base units as published. "
                         "Missing or null is unavailable, not zero. Never a complete portfolio."),
            annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                              idempotentHint=True, openWorldHint=True))]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name, args):
        if name != BALANCE or args:
            return _error("OWNER_READ_SCOPE_DENIED")
        try:
            return await reader.read()
        except ReadError as exc:
            return _error(exc.code if exc.code in _CODES else "OWNER_READ_UNAVAILABLE")
        except Exception:
            return _error("OWNER_READ_UNAVAILABLE")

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
    parser.add_argument("--credentials-file", required=True, help=f"absolute path of a private {FILE}")
    args = parser.parse_args(argv)
    try:
        require_sim_process(os.environ)
        asyncio.run(_serve(build_server(BalanceReader(load(args.credentials_file)))))
    except (Exception, KeyboardInterrupt):
        parser.exit(2, "OWNER_READ_CONFIGURATION_DENIED\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
