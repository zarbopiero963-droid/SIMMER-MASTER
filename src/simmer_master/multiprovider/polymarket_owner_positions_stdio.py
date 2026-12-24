"""Local Polymarket positions of one owner-configured wallet, public GET-only."""
from __future__ import annotations

import argparse
import asyncio
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import re
import stat
from time import monotonic
from uuid import uuid4

import jsonschema
from mcp import types
from mcp.server.stdio import stdio_server

from ..financial_policy import enforce_discovery, require_sim_process
from ..mcp import sdk_compat
from . import production_public as transport
from .polymarket_public import DATA, _asset, _bool, _bytes32, _constant, _integer, _object, _text, _unique
from .public_read_limits import RateLimitedGET, is_direct

URL = DATA + "/v2/positions"
POSITIONS = "sm_polymarket_owner_positions_read"
NAMES = (POSITIONS,)
MAX_BYTES = 2 * 1024 * 1024
MAX_PAGE = 100
MAX_CURSORS = 16
MAX_PAGES = 1000
CURSOR_TTL = 900
MAX_FILE = 256
_KEYS = frozenset({"user", "status", "limit", "include_archived", "cursor"})
_WALLET = re.compile(r"0x[0-9a-fA-F]{40}")
# The row states an answer may hold for each requested status. OPEN is the
# provider's superset; REDEEMABLE narrows it; CLOSED is exited positions.
_ROWS = {"OPEN": frozenset({"OPEN", "REDEEMABLE", "REDEEMABLE_LOST", "MERGEABLE"}),
         "REDEEMABLE": frozenset({"REDEEMABLE", "REDEEMABLE_LOST"}), "CLOSED": frozenset({"CLOSED"})}
_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "status": {"enum": sorted(_ROWS), "default": "OPEN"},
    "include_archived": {"type": "boolean", "default": False},
    "limit": {"type": "integer", "minimum": 1, "maximum": MAX_PAGE, "default": 20},
    "cursor": {"type": "string", "pattern": "^[a-f0-9]{32}$"}}}


class ReadDenied(ValueError):
    def __init__(self, code="POSITIONS_READ_UNAVAILABLE"):
        super().__init__(code)
        self.code = code


def _wallet(value):
    if type(value) is not str or not _WALLET.fullmatch(value) or int(value, 16) == 0:
        raise ReadDenied("OWNER_WALLET_INVALID")
    return value.lower()


def load_wallet(path):
    """One address in a private file: never an argument, variable or log entry."""
    path = Path(path)
    if (not path.is_absolute() or ".." in path.parts or not hasattr(os, "geteuid")
            or not getattr(os, "O_NOFOLLOW", 0)):
        raise ReadDenied("OWNER_WALLET_UNAVAILABLE")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            info, parent, uid = os.fstat(fd), os.lstat(path.parent), os.geteuid()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077
                    or not stat.S_ISDIR(parent.st_mode) or parent.st_uid != uid or parent.st_mode & 0o077):
                raise ReadDenied("OWNER_WALLET_UNAVAILABLE")
            raw = os.read(fd, MAX_FILE + 1)
        finally:
            os.close(fd)
    except OSError:
        raise ReadDenied("OWNER_WALLET_UNAVAILABLE") from None
    if len(raw) > MAX_FILE:
        raise ReadDenied("OWNER_WALLET_INVALID")
    return _wallet(raw.decode("ascii", "replace").strip())


def _get(method, url, pairs):
    if (method != "GET" or url != URL or type(pairs) is not tuple
            or any(type(p) is not tuple or len(p) != 2 or p[0] not in _KEYS for p in pairs)
            or len(dict(pairs)) != len(pairs) or "user" not in dict(pairs)):
        raise ReadDenied("TRANSPORT_DENIED")
    return transport._bounded_get(url, pairs, MAX_BYTES)


def _number(value, *, signed=False):
    # Exact decimal string: no float rounding, no exponent form.
    if type(value) not in (int, Decimal):
        raise ValueError
    d = Decimal(value)
    if (not d.is_finite() or len(d.as_tuple().digits) > 54 or d.adjusted() > 23
            or d.as_tuple().exponent < -340 or (d < 0 and not signed)):
        raise ValueError
    return format(d, "f")


def _signed(value):
    return _number(value, signed=True)


def _label(value):
    return _text(value, allow_empty=True)


def _date(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError
    datetime.fromisoformat(value)
    return value


# Published fields kept as they are. The wallet, its profile name, pictures and
# any field unknown to this list are never returned.
_FIELDS = {
    **dict.fromkeys(("current_size", "total_size", "avg_price", "current_price", "current_value",
                     "entry_cost_usdc", "entry_fees_usdc", "total_cost_usdc"), _number),
    **dict.fromkeys(("realized_pnl", "unrealized_pnl", "total_pnl"), _signed),
    **dict.fromkeys(("redeemable", "mergeable", "negative_risk", "archived"), _bool),
    **dict.fromkeys(("title", "slug", "event_id", "event_slug", "event_title", "group_item_title",
                     "outcome", "opposite_outcome"), _label),
    "outcome_index": lambda x: _integer(x, hi=2**31 - 1), "end_date": _date,
    "last_event_at": _integer, "first_entry_at": _integer,
}


def _position(row, wallet, status):
    row = _object(row)
    if type(row["proxy_wallet"]) is not str or row["proxy_wallet"].lower() != wallet:
        raise ReadDenied("OWNER_WALLET_MISMATCH")
    state = row["status"]
    if type(state) is not str or state not in _ROWS[status]:
        raise ValueError
    result = {"condition_id": _bytes32(row["condition_id"]), "token_id": _asset(row["token_id"]), "status": state}
    # Absent stays absent and null stays null: neither is ever zero.
    result.update({name: None if row[name] is None else decode(row[name])
                   for name, decode in _FIELDS.items() if name in row})
    return result


def _page(raw, wallet, status, limit, archived):
    rows = raw["data"]
    if type(rows) is not list or len(rows) > limit:
        raise ValueError
    rows = [_position(row, wallet, status) for row in rows]
    if len({(r["condition_id"], r["token_id"]) for r in rows}) != len(rows):
        raise ValueError
    # Whether CLOSED leaves archived markets out is not documented.
    if status != "CLOSED" and not archived and any(r.get("archived") for r in rows):
        raise ValueError
    paging = _object(raw["pagination"])
    token = paging.get("next_cursor")
    if _bool(paging["has_more"]) != (token is not None):
        raise ValueError
    return rows, None if token is None else _text(token)


class PositionsReader:
    def __init__(self, wallet, *, request=None, clock=lambda: datetime.now(timezone.utc)):
        self._wallet = _wallet(wallet)
        self._request = RateLimitedGET(_get) if request is None else request
        if not callable(self._request) or not callable(clock):
            raise ReadDenied("TRANSPORT_OR_CLOCK_MISSING")
        self._clock = clock
        # Local handle -> (expiry, filters, provider token, tokens already used).
        self._cursors = OrderedDict()

    def __repr__(self):
        return "PositionsReader(wallet=[REDACTED])"

    async def read(self, args):
        # No await below: one bounded synchronous read at a time by construction.
        require_sim_process(os.environ)
        for key in [k for k, entry in self._cursors.items() if entry[0] <= monotonic()]:
            del self._cursors[key]
        handle, token, seen = args.get("cursor"), None, frozenset()
        if handle is None:
            filters = (args.get("status", "OPEN"), args.get("include_archived", False), int(args.get("limit", 20)))
        else:
            # The handle alone continues a walk: its cursor does not carry every
            # filter, so an omitted one can silently broaden the provider result.
            if handle not in self._cursors or len(args) != 1:
                raise ReadDenied("CURSOR_SCOPE_DENIED")
            _, filters, token, seen = self._cursors[handle]
        status, archived, limit = filters
        if status == "CLOSED" and archived:
            raise ReadDenied("INVALID_PARAMETERS")
        query = [("user", self._wallet), ("status", status), ("limit", str(limit))]
        if archived:
            query.append(("include_archived", "true"))
        if token is not None:
            query.append(("cursor", token))
        code, body = self._request("GET", URL, tuple(query))
        if code != 200:
            raise ReadDenied({400: "PROVIDER_BAD_REQUEST", 403: "PROVIDER_DENIED", 429: "PROVIDER_RATE_LIMIT",
                              503: "PROVIDER_UNAVAILABLE"}.get(code, "PROVIDER_HTTP_ERROR"))
        if type(body) is not bytes or len(body) > MAX_BYTES:
            raise ReadDenied("INVALID_RESPONSE")
        rows, following = _page(_object(json.loads(
            body, parse_float=Decimal, parse_constant=_constant, object_pairs_hook=_unique)),
            self._wallet, status, limit, archived)
        received = self._clock()
        if type(received) is not datetime or received.utcoffset() is None:
            raise ReadDenied("INVALID_CLOCK")
        entry = None
        if following is not None:
            digest = sha256(following.encode()).digest()
            if digest in seen:
                raise ReadDenied("TRAVERSAL_CURSOR_CYCLE")
            if len(seen) >= MAX_PAGES:
                raise ReadDenied("TRAVERSAL_LIMIT_INCOMPLETE")
            entry = (monotonic() + CURSOR_TTL, filters, following, seen | {digest})
        result = {"provider": "polymarket", "environment": "PRODUCTION",
                  "source": "POLYMARKET_PUBLIC_REST_HTTPS" if is_direct(self._request, _get) else "ISOLATED_FIXTURE",
                  "received_at": received.astimezone(timezone.utc).isoformat(),
                  "wallet": "LOCAL_CONFIGURATION; OWNERSHIP_NOT_PROVEN_BY_PUBLIC_DATA",
                  "status": status, "include_archived": archived, "positions": rows,
                  "next_cursor": None if entry is None else uuid4().hex,
                  "coverage": "NON_ATOMIC_PROVIDER_PAGE; NOT_COMPLETE_PORTFOLIO; INACTIVE_MARKETS_EXCLUDED",
                  "execution": "DISABLED", "certification": "NOT_RUN"}
        rendered = json.dumps(result, ensure_ascii=True).lower()
        if self._wallet[2:] in rendered:
            raise ReadDenied("INVALID_RESPONSE")
        if entry is not None:
            if handle is not None:
                self._cursors.move_to_end(handle)  # kept for a lost-response retry
            while len(self._cursors) >= MAX_CURSORS:
                self._cursors.popitem(last=False)
            self._cursors[result["next_cursor"]] = entry
        return result


def _error(code):
    return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=code)])


def build_server(reader):
    require_sim_process(os.environ)
    enforce_discovery(NAMES)
    if type(reader) is not PositionsReader:
        raise ReadDenied("OWNER_WALLET_INVALID")
    server = sdk_compat.new_server("simmer-master-polymarket-owner-positions")

    @sdk_compat.register_list_tools(server)
    async def tools():
        return [types.Tool(
            name=POSITIONS, inputSchema=deepcopy(_SCHEMA),
            description=("One page of the public positions of the locally configured Polymarket wallet. "
                         "Never a complete portfolio, balance or proof of ownership. Null means unavailable, "
                         "not zero; prices are not probabilities. To continue, send only the cursor."),
            annotations=types.ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                                              idempotentHint=True, openWorldHint=True))]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call(name, args):
        if name != POSITIONS:
            return _error("POSITIONS_READ_DENIED")
        try:
            jsonschema.validate(args, _SCHEMA)
        except jsonschema.ValidationError:
            return _error("INVALID_PARAMETERS")
        try:
            return await reader.read(args)
        except (ReadDenied, transport.ReadError) as exc:
            return _error(exc.code)
        except (ValueError, KeyError, TypeError, RecursionError, ArithmeticError):
            return _error("INVALID_RESPONSE")
        except Exception:
            return _error("POSITIONS_READ_UNAVAILABLE")

    return server


async def _serve(server):
    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "POSITIONS_READ_CONFIGURATION_DENIED\n")


def main(argv=None):
    logging.disable(logging.CRITICAL)  # httpx logs the whole URL, wallet included, at INFO
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--wallet-file", required=True, help="absolute path of a private file with one address")
    args = parser.parse_args(argv)
    try:
        require_sim_process(os.environ)
        asyncio.run(_serve(build_server(PositionsReader(load_wallet(args.wallet_file)))))
    except (Exception, KeyboardInterrupt):
        parser.exit(2, "POSITIONS_READ_CONFIGURATION_DENIED\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
