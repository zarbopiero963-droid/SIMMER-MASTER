"""Private, local SX Bet Mainnet consultation of one account pinned by its Safe, GET-only.

The proxy is never typed by hand: the provider names it for the key, and only
the Safe confirmed by the owner makes that answer acceptable.
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
import os
from pathlib import Path
import re
import secrets
from time import monotonic
from types import MappingProxyType, SimpleNamespace

from mcp import types

from ..financial_policy import enforce_discovery, require_sim_process
from ..mcp import sdk_compat
from .production_public import ReadError, SX_ORIGIN, SXMainnetPublicRead, _now
from .sx_mainnet_owner_balance_stdio import (METADATA, MIN_CALL_GAP, _address, _asset, _balances, _CODES as _BALANCE_CODES,
                                             _error, _fetch, _Parser, _serve)
from .sx_toronto_account_read import _FIELDS, _MARKET, _SETTLEMENT, _project_fields
from .sx_toronto_orders_read import _project as _project_order
from .sx_toronto_runtime import _ADDRESS, _API_KEY, _private_bytes, _private_fields
from .sx_v3_read import _finite, _unique

PROXY_URL = SX_ORIGIN + "/user/proxy"
# Not the balance reader's file: a Safe can never be loaded there as a proxy.
FILE = "mainnet-account-read.env"
KEY = "SX_MAINNET_READ_API_KEY"
SAFE = "SX_MAINNET_EXPECTED_SAFE_ADDRESS"
# The owner's two original files, one bare value each: the key is never copied.
KEY_FILE = "sxbet real key.txt"
SAFE_FILE = "sxbet safe wallet.txt"
PER_PAGE = 50
MAX_BYTES = 1024 * 1024
MAX_CURSORS = 32
CURSOR_TTL = 600.0
_CURSOR = re.compile(r"[A-Za-z0-9_-]{24}")
_CODES = _BALANCE_CODES | {"CURSOR_UNAVAILABLE", "PAGINATION_DRIFT"}


@dataclass(frozen=True, slots=True)
class _Read:
    path: str
    rows: str
    label: str
    row_id: str | None = None
    fixed: tuple = ()
    argument: str | None = None
    query: str | None = None
    # A factory: Python 3.11 refuses an unhashable default, 3.12 does not.
    choices: MappingProxyType = field(default_factory=lambda: MappingProxyType({}))
    required: bool = False


def _same(*values):
    return MappingProxyType({value: value for value in values})


READS = MappingProxyType({
    "sm_sx_mainnet_account_balance_read": _Read("/user/balance-v3", "balances", "Balance rows"),
    "sm_sx_mainnet_account_positions_read": _Read(
        "/positions-v3", "positions", "Positions, one row per market,", "marketHash", argument="view", query="status",
        choices=MappingProxyType({"OPEN": "MATCHED,LOCKED", "SETTLED": "SETTLED", "FAILED": "FAILED"}), required=True),
    "sm_sx_mainnet_account_orders_read": _Read(
        "/orders-v3", "orders", "Orders resting now, not order history,", "id"),
    "sm_sx_mainnet_account_trades_read": _Read(
        "/trades-v3", "trades", "Bets, newest first,", "tradeId", fixed=(("sortAsc", "false"),), argument="status",
        query="status", choices=_same("MATCHED", "LOCKED", "SETTLED", "FAILED")),
    "sm_sx_mainnet_account_ledger_read": _Read(
        "/ledger-v3", "entries", "Ledger movements, newest first,", argument="event_type", query="eventType",
        choices=_same("DEPOSIT", "WITHDRAWAL", "SETTLEMENT", "PAYOUT", "FEE", "REFUND", "ADJUSTMENT")),
})
NAMES = tuple(READS)
_NESTED = MappingProxyType({"market": _MARKET, "odds": ("outcomeOne", "outcomeTwo"), "settlement": _SETTLEMENT})
_URLS = frozenset(SX_ORIGIN + spec.path for spec in READS.values())
# Without a label, a wallet private key or an address must never be sent as the API key,
# whatever surrounds or separates its digits.
_WALLET_VALUE = re.compile(r"(?:[0-9a-f][^0-9a-z]*){40}", re.ASCII | re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Credentials:
    key: str = field(repr=False)
    safe: str = field(repr=False)

    def __post_init__(self):
        if (type(self.key) is not str or not _API_KEY.fullmatch(self.key) or set(self.key) & set("\"'\\")
                or type(self.safe) is not str or not _ADDRESS.fullmatch(self.safe) or int(self.safe, 16) == 0):
            raise ValueError("SX_MAINNET_READ_ENV_INVALID")


def _bare(path, filename):
    try:
        text = _private_bytes(path, filename).decode("ascii")
    except UnicodeError:
        raise ValueError("SX_MAINNET_READ_ENV_INVALID") from None
    if "=" in text:  # a NAME=value line would otherwise pass as a key
        raise ValueError("SX_MAINNET_READ_ENV_INVALID")
    return text.removesuffix("\n").removesuffix("\r")


def load(path):
    if Path(path).name == KEY_FILE:
        key = _bare(path, KEY_FILE)
        if _WALLET_VALUE.search(key):
            raise ValueError("SX_MAINNET_READ_ENV_INVALID")
        return Credentials(key, _bare(Path(path).with_name(SAFE_FILE), SAFE_FILE).lower())
    fields = _private_fields(path, FILE, {KEY, SAFE})
    return Credentials(fields.get(KEY, ""), fields.get(SAFE, "").lower())


async def _https_get(url, key=None, pairs=()):
    """Seven fixed URLs; the metadata never takes the key, everything else always does."""
    if not (url == METADATA and key is None and not pairs or url == PROXY_URL and key and not pairs
            or url in _URLS and key):
        raise ReadError("OWNER_READ_SCOPE_DENIED")
    return await _fetch(url, key, pairs, MAX_BYTES)


def _data(body):
    try:
        raw = json.loads(body.decode("utf-8"), parse_float=Decimal, parse_constant=_finite, object_pairs_hook=_unique)
        if raw["status"] != "success" or type(raw["data"]) is not dict:
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError, ArithmeticError):
        raise ReadError("INVALID_RESPONSE") from None
    return raw["data"]


def _proxy(body, safe):
    """The proxy of this key, only when deployed and governed by the owner's Safe."""
    data = _data(body)
    proxy, found = data.get("obv3ProxyWalletAddress"), data.get("multisigSafeAddress")
    if (type(found) is not str or found.lower() != safe or data.get("deployed") is not True
            or type(proxy) is not str or not _ADDRESS.fullmatch(proxy) or int(proxy, 16) == 0
            or proxy.lower() == safe):
        raise ReadError("OWNER_PIN_MISMATCH")
    return proxy.lower()


def _row(name, row, proxy, active):
    if name in ("sm_sx_mainnet_account_orders_read", "sm_sx_mainnet_account_trades_read"):
        if type(row.get("wallet")) is not str or row["wallet"].lower() != proxy:
            raise ReadError("OWNER_PIN_MISMATCH")
    if name == "sm_sx_mainnet_account_orders_read":
        order = _project_order(SimpleNamespace(account=SimpleNamespace(account=proxy)), row)
        if order["status"] != "ACTIVE":
            raise ReadError("INVALID_RESPONSE")
        # The shared projection turns these two into null when they are absent.
        absent = [key for key in ("clientOrderId", "inactiveReason") if key not in row]
        return {key: value for key, value in order.items() if key not in absent} | {"not_returned": absent}
    fields = _FIELDS[{"positions": "getPositionsV3", "trades": "getTradesV3", "entries": "getLedgerV3"}[READS[name].rows]]
    no_market = "market" in row and row["market"] is None
    out = _project_fields({k: v for k, v in row.items() if not (no_market and k == "market")}, fields)
    # An absent field and a published null stay different, and neither is zero.
    out["not_returned"] = [key for key in fields if key not in row] + [
        f"{key}.{inner}" for key, names in _NESTED.items() if type(row.get(key)) is dict
        for inner in names if inner not in row[key]]
    if name == "sm_sx_mainnet_account_positions_read":
        if "marketHash" not in out:
            raise ReadError("INVALID_RESPONSE")
        if no_market:
            out["market"] = None
        # An outright group has its own hash: the difference is shown, not judged.
        inner = (out.get("market") or {}).get("marketHash")
        out["market_link"] = ("NOT_PROVIDED" if inner is None
                              else "SAME_HASH" if inner.lower() == out["marketHash"].lower() else "DIFFERENT_HASH")
    if name == "sm_sx_mainnet_account_ledger_read":
        pair = _address(row.get("tokenAddress")), _address(row.get("escrowAddress"))
        out |= {"token_address": pair[0], "escrow_address": pair[1], **_asset(*pair, active)}
    return out


class AccountReader:
    def __init__(self, credentials, *, request=None, clock=lambda: datetime.now(timezone.utc)):
        if type(credentials) is not Credentials:
            raise ReadError("OWNER_READ_SCOPE_DENIED")
        self._credentials = credentials
        self._source = "SX_MAINNET_PRIVATE_HTTPS_GET" if request is None else "ISOLATED_FIXTURE"
        self._request = _https_get if request is None else request
        self._clock = clock
        self._lock = asyncio.Lock()
        self._until = 0.0
        self._cursors = {}

    def _start(self, name, args):
        """The query of one page, decided before any request."""
        spec = READS.get(name)
        if spec is None or type(args) is not dict:
            raise ReadError("OWNER_READ_SCOPE_DENIED")
        if "cursor" in args and spec.rows != "balances":
            token = args["cursor"]
            now = monotonic()
            self._cursors = {k: v for k, v in self._cursors.items() if now - v[0] < CURSOR_TTL}
            if len(args) != 1 or type(token) is not str or not _CURSOR.fullmatch(token):
                raise ReadError("OWNER_READ_SCOPE_DENIED")
            if token not in self._cursors or self._cursors[token][1] != name:
                raise ReadError("CURSOR_UNAVAILABLE")
            return spec, *self._cursors[token][2:]
        if set(args) - {spec.argument} or spec.required and not args:
            raise ReadError("OWNER_READ_SCOPE_DENIED")
        choice = args.get(spec.argument) if args else None
        if args and (type(choice) is not str or choice not in spec.choices):
            raise ReadError("OWNER_READ_SCOPE_DENIED")
        return spec, choice, (), frozenset(), frozenset()

    async def read(self, name, args=None):
        require_sim_process(os.environ)
        async with self._lock:
            spec, choice, keys, seen_keys, seen_ids = self._start(name, {} if args is None else args)
            if monotonic() < self._until:
                raise ReadError("PROVIDER_RATE_LIMIT")
            try:
                key, safe = self._credentials.key, self._credentials.safe
                # The chain is checked before the key leaves the process, the owner before any account data.
                raw = await self._request(METADATA)
                active = SXMainnetPublicRead(lambda *_: (200, raw), _now).read("getMetadataObv3").data.get("activeAsset")
                proxy = _proxy(await self._request(PROXY_URL, key), safe)
                paged = spec.rows != "balances"
                pairs = () if not paged else (("perPage", str(PER_PAGE)), *spec.fixed,
                    *(() if choice is None else ((spec.query, spec.choices[choice]),)), *(("nextKey", k) for k in keys))
                body = await self._request(SX_ORIGIN + spec.path, key, pairs)
                result = {"provider": "sx_bet", "environment": "MAINNET", "source": self._source,
                          "received_at": self._clock().astimezone(timezone.utc).isoformat(),
                          "identity_pin": "SAFE_MATCHED_PROXY_DERIVED", "filter": choice}
                hidden = {key.lower(), proxy[2:], safe[2:]}
                if paged:
                    result |= self._page(name, spec, choice, _data(body), proxy, active, seen_keys, seen_ids, hidden)
                else:
                    result[spec.rows] = _balances(body, proxy, active)
                result |= {"coverage": "PROVIDER_OBSERVATION; NOT_COMPLETE_PORTFOLIO; NOT_ATOMIC",
                           "execution": "DISABLED", "certification": "NOT_RUN"}
                rendered = json.dumps(result).lower()
                if any(value in rendered for value in hidden):
                    raise ReadError("INVALID_RESPONSE")
                return result
            except ReadError as exc:
                if exc.http_status is not None and exc.http_status != 200:
                    self._until = monotonic() + exc.retry_after
                raise
            finally:
                self._until = max(self._until, monotonic() + MIN_CALL_GAP)

    def _page(self, name, spec, choice, data, proxy, active, seen_keys, seen_ids, hidden):
        rows = data.get(spec.rows)
        if type(rows) is not list or len(rows) > PER_PAGE or any(type(row) is not dict for row in rows):
            raise ReadError("INVALID_RESPONSE")
        hidden.update(row["userAddress"][2:].lower() for row in rows
                      if type(row.get("userAddress")) is str and _ADDRESS.fullmatch(row["userAddress"]))
        try:
            out = [_row(name, row, proxy, active) for row in rows]
        except ReadError as exc:
            # Only this reader's codes leave the shared Toronto projection.
            raise ReadError("OWNER_PIN_MISMATCH" if exc.code == "OWNER_PIN_MISMATCH" else "INVALID_RESPONSE") from None
        except ValueError:
            raise ReadError("INVALID_RESPONSE") from None
        if choice is not None and spec.rows != "positions" and any(row.get(spec.query) != choice for row in out):
            raise ReadError("INVALID_RESPONSE")
        ids = [row.get(spec.row_id) for row in out] if spec.row_id else []
        folded = {value.lower() for value in ids if type(value) is str}
        if len(folded) != len(ids):
            raise ReadError("INVALID_RESPONSE")
        token = None
        following = data.get("nextKey")
        if following is not None:
            if (type(following) is not str or not 1 <= len(following) <= 4096
                    or any(not 33 <= ord(c) <= 126 for c in following)):
                raise ReadError("INVALID_RESPONSE")
            if following in seen_keys:
                raise ReadError("PAGINATION_DRIFT")
            # The provider's cursor can describe the account: only a local token leaves the process.
            token = secrets.token_urlsafe(18)
            while len(self._cursors) >= MAX_CURSORS:
                self._cursors.pop(next(iter(self._cursors)))
            self._cursors[token] = (monotonic(), name, choice, (following,), seen_keys | {following}, seen_ids | folded)
        state = "MORE_PAGES" if token else "LAST_PAGE" if "nextKey" not in data else "END_NOT_PROVEN"
        return {spec.rows: out, "amount_unit": "BASE_UNITS", "page_state": state, "next_cursor": token,
                # Without a published id (ledger) a repeated row cannot be recognised.
                "rows_repeated_from_earlier_pages": len(folded & seen_ids) if spec.row_id else None}


def _tool(name, spec):
    properties = {} if spec.rows == "balances" else {
        "cursor": {"type": "string", "description": "next_cursor of the previous page, alone."}}
    if spec.argument:
        properties[spec.argument] = {"type": "string", "enum": list(spec.choices)}
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if spec.required:
        schema["description"] = f"Exactly one of {spec.argument} or cursor."
    return types.Tool(
        name=name, inputSchema=schema,
        description=(f"{spec.label} of the owner's pinned SX Bet Mainnet account, in base units as published. "
                     "Missing or null is unavailable, not zero. Never a complete portfolio."),
        annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                          idempotentHint=True, openWorldHint=True))


def build_server(reader):
    require_sim_process(os.environ)
    enforce_discovery(NAMES)
    if type(reader) is not AccountReader:
        raise ReadError("OWNER_READ_SCOPE_DENIED")
    server = sdk_compat.new_server("simmer-master-sx-mainnet-private-account")

    @sdk_compat.register_list_tools(server)
    async def tools():
        return [_tool(name, spec) for name, spec in READS.items()]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name, args):
        try:
            return await reader.read(name, args)
        except ReadError as exc:
            return _error(exc.code if exc.code in _CODES | {"OWNER_READ_SCOPE_DENIED"} else "OWNER_READ_UNAVAILABLE")
        except Exception:
            return _error("OWNER_READ_UNAVAILABLE")

    return server


def main(argv=None):
    logging.disable(logging.CRITICAL)
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--credentials-file", required=True, help=f"absolute path of a private {FILE}, or of {KEY_FILE} with {SAFE_FILE} beside it")
    args = parser.parse_args(argv)
    try:
        require_sim_process(os.environ)
        asyncio.run(_serve(build_server(AccountReader(load(args.credentials_file)))))
    except (Exception, KeyboardInterrupt):
        parser.exit(2, "OWNER_READ_CONFIGURATION_DENIED\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
