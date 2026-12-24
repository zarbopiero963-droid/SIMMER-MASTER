"""Private, local Kalshi Production balance consultation, GET-only."""
from __future__ import annotations

import argparse
import asyncio
import base64
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
from time import monotonic, time_ns

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
import httpx
from mcp import types
from mcp.server.stdio import stdio_server

from ..financial_policy import enforce_discovery, require_sim_process
from ..mcp import sdk_compat
from .kalshi_public import ReadError
from .public_read_limits import retry_delay
from .sx_toronto_runtime import _private_bytes, _private_fields
from .sx_v3_read import _finite, _unique

# Kalshi documents a dedicated read origin; never fall back to the trading host.
ORIGIN = "https://external-api-read.kalshi.com"
PATH = "/trade-api/v2/portfolio/balance"
BALANCE = "sm_kalshi_owner_balance_read"
NAMES = (BALANCE,)
# Names of their own: a Demo file, key or variable is never read here.
FILE = "kalshi-production-read.env"
KEY_FILE = "kalshi-production-read.key"
KEY_ID = "KALSHI_PRODUCTION_READ_KEY_ID"
MAX_BYTES = 256 * 1024
MAX_INDEXES = 100
DEADLINE = 10.0
MIN_CALL_GAP = 2.0
_KEY_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_DOLLARS = re.compile(r"-?[0-9]{1,18}(?:\.[0-9]{1,6})?")
_STATUS = {400: "PROVIDER_BAD_REQUEST", 401: "PROVIDER_UNAUTHENTICATED", 403: "PROVIDER_DENIED",
           404: "PROVIDER_NOT_FOUND", 429: "PROVIDER_RATE_LIMIT", 503: "PROVIDER_UNAVAILABLE"}
_CODES = frozenset({*_STATUS.values(), "PROVIDER_HTTP_ERROR", "INVALID_RESPONSE", "TRANSPORT_TIMEOUT",
                    "TRANSPORT_FAILED"})


@dataclass(frozen=True, slots=True)
class Credentials:
    key_id: str = field(repr=False)
    key: Ed25519PrivateKey | RSAPrivateKey = field(repr=False)

    def __post_init__(self):
        if (type(self.key_id) is not str or not _KEY_ID.fullmatch(self.key_id)
                or not isinstance(self.key, (Ed25519PrivateKey, RSAPrivateKey))
                or isinstance(self.key, RSAPrivateKey) and self.key.key_size < 2048):
            raise ValueError("KALSHI_PRODUCTION_READ_ENV_INVALID")


def load(path):
    fields = _private_fields(path, FILE, {KEY_ID})
    raw = _private_bytes(Path(path).with_name(KEY_FILE), KEY_FILE)
    try:
        key = serialization.load_pem_private_key(raw, password=None)
    except Exception:
        raise ValueError("KALSHI_PRODUCTION_READ_ENV_INVALID") from None
    return Credentials(fields.get(KEY_ID, ""), key)


def _auth_headers(credentials, now_ms):
    """Authenticate this one read. Method and path are constants: nothing else can be signed."""
    message = f"{now_ms:d}GET{PATH}".encode("ascii")
    if isinstance(credentials.key, Ed25519PrivateKey):
        signature = credentials.key.sign(message)
    else:
        signature = credentials.key.sign(
            message, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256())
    return {"KALSHI-ACCESS-KEY": credentials.key_id, "KALSHI-ACCESS-TIMESTAMP": f"{now_ms:d}",
            "KALSHI-ACCESS-SIGNATURE": base64.b64encode(signature).decode("ascii")}


async def _https_get(credentials):
    """Fixed URL, no parameter, no redirect, no ambient proxy."""
    try:
        async with asyncio.timeout(DEADLINE):
            async with httpx.AsyncClient(verify=True, trust_env=False, follow_redirects=False,
                    timeout=httpx.Timeout(5.0, connect=3.0),
                    headers={"Accept": "application/json", "Accept-Encoding": "identity"}) as client:
                headers = _auth_headers(credentials, time_ns() // 1_000_000)
                async with client.stream("GET", ORIGIN + PATH, headers=headers) as response:
                    status = response.status_code
                    if status != 200:
                        after = response.headers.get("Retry-After")
                        wait = retry_delay(after) if status == 429 or after is not None else 0.0
                        raise ReadError(_STATUS.get(status, "PROVIDER_HTTP_ERROR"), status, wait)
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise ReadError("INVALID_RESPONSE")
                    body = bytearray()
                    async for chunk in response.aiter_raw(chunk_size=65536):
                        if len(body) + len(chunk) > MAX_BYTES:
                            raise ReadError("INVALID_RESPONSE")
                        body.extend(chunk)
                    return bytes(body)
    except (TimeoutError, httpx.TimeoutException):
        raise ReadError("TRANSPORT_TIMEOUT") from None
    except httpx.HTTPError:
        raise ReadError("TRANSPORT_FAILED") from None


def _dollars(row, name):
    # The published string: no conversion, no total, no zero for a gap.
    if name not in row:
        return {"state": "MISSING", "value": None}
    if row[name] is None:
        return {"state": "NULL", "value": None}
    if type(row[name]) is not str or not _DOLLARS.fullmatch(row[name]):
        raise ReadError("INVALID_RESPONSE")
    return {"state": "VALUE", "value": row[name]}


def _project(body):
    try:
        raw = json.loads(body.decode("utf-8"), parse_constant=_finite, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ReadError("INVALID_RESPONSE") from None
    if type(raw) is not dict or not {"balance_dollars", "updated_ts"} <= raw.keys():
        raise ReadError("INVALID_RESPONSE")
    stamp, rows = raw["updated_ts"], raw.get("balance_breakdown")
    if type(stamp) is not int or not 0 <= stamp < 2**63:
        raise ReadError("INVALID_RESPONSE")
    breakdown = {"state": "NULL" if "balance_breakdown" in raw else "MISSING", "rows": None}
    if rows is not None:
        if type(rows) is not list or len(rows) > MAX_INDEXES or any(
                type(row) is not dict or type(row.get("exchange_index")) is not int
                or not 0 <= row["exchange_index"] < 2**31 for row in rows):
            raise ReadError("INVALID_RESPONSE")
        if len({row["exchange_index"] for row in rows}) != len(rows):
            raise ReadError("INVALID_RESPONSE")
        breakdown = {"state": "VALUE", "rows": [
            {"exchange_index": row["exchange_index"], "balance": _dollars(row, "balance")} for row in rows]}
    return {"balance_dollars": _dollars(raw, "balance_dollars"),
            "portfolio_value_dollars": _dollars(raw, "portfolio_value_dollars"),
            "updated_ts": stamp, "balance_breakdown": breakdown}


class BalanceReader:
    def __init__(self, credentials, *, request=None, clock=lambda: datetime.now(timezone.utc)):
        if type(credentials) is not Credentials:
            raise ReadError("OWNER_READ_SCOPE_DENIED")
        self._credentials = credentials
        self._source = "KALSHI_PRODUCTION_PRIVATE_HTTPS_GET" if request is None else "ISOLATED_FIXTURE"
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
                return {"provider": "kalshi", "environment": "PRODUCTION", "source": self._source,
                        **_project(await self._request(self._credentials)),
                        "received_at": self._clock().astimezone(timezone.utc).isoformat(),
                        # The answer names no account and no scope: neither can be claimed.
                        "account_identity": "NOT_PUBLISHED_BY_PROVIDER", "key_scope": "NOT_CHECKED",
                        "coverage": "BALANCE_AND_PORTFOLIO_VALUE_PRIMARY_ACCOUNT_OR_THE_ONE_SUBACCOUNT_OF_A_RESTRICTED_KEY; BREAKDOWN_SUMS_ALL_SUBACCOUNTS",
                        "execution": "DISABLED", "certification": "NOT_RUN"}
            except ReadError as exc:
                if exc.http_status is not None:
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
    server = sdk_compat.new_server("simmer-master-kalshi-private-balance")

    @sdk_compat.register_list_tools(server)
    async def tools():
        return [types.Tool(
            name=BALANCE, inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
            description=("Kalshi Production balance reached by the local key, in US dollar strings as published. "
                         "Missing or null is unavailable, not zero. The provider names no account. "
                         "Balance and portfolio value cover the primary account, or the one subaccount of a "
                         "restricted key; the breakdown sums all subaccounts. Totals can differ."),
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
    parser.add_argument("--credentials-file", required=True,
                        help=f"absolute path of a private {FILE}, next to a private {KEY_FILE}")
    args = parser.parse_args(argv)
    try:
        require_sim_process(os.environ)
        asyncio.run(_serve(build_server(BalanceReader(load(args.credentials_file)))))
    except (Exception, KeyboardInterrupt):
        parser.exit(2, "OWNER_READ_CONFIGURATION_DENIED\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
