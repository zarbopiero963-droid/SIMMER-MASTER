"""The SX Bet reads of the PAPER program: a fixed list of GETs, on Mainnet or on Toronto, never mixed.

Only the order book needs a key, and only the book read carries it. The environment follows from the name of the
private file and of its variable, so a Toronto key is never sent to Mainnet or the reverse.
"""
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from threading import Lock

from . import sx_v3_read as sx
from .production_public import SX_CHAIN_ID, SX_ORIGIN, ReadError, _bounded_get, _invoke, _sx_validate_context
from .public_read_limits import RateLimitedGET
from .sx_production_projection import project_public
from .sx_safe import TORONTO_CHAIN_ID
from .sx_v3_contract import ROUTES

BOOK = "getMarketOrderbookSnapshotV3"
PUBLIC = frozenset({"getMetadataObv3", "getSports", "getActiveLeagues", "getActiveMarkets", "findMarkets"})
ENVIRONMENTS = {"SX_BET": (SX_ORIGIN, SX_CHAIN_ID), "SX_BET_TORONTO": (sx.ORIGIN, TORONTO_CHAIN_ID)}
_ONE = 10**20


def load_key(path):
    """(provider, key) from one of the two private files that the other SX Bet programs already use."""
    from . import sx_mainnet_owner_balance_stdio as mainnet, sx_toronto_runtime as toronto  # heavy, and seldom needed
    if Path(path).name == mainnet.FILE:
        return "SX_BET", mainnet.load(path).key
    return "SX_BET_TORONTO", toronto.load_read_env(path).key


def _get(provider, key):
    """The one transport of a provider: these addresses only, the key on the book only."""
    origin = ENVIRONMENTS[provider][0]
    public, book = {origin + ROUTES[name][0] for name in PUBLIC}, origin + ROUTES[BOOK][0]

    def get(method, url, pairs):
        if method != "GET" or url not in public and (url != book or key is None):
            raise ReadError("TRANSPORT_DENIED")
        status, body = _bounded_get(url, pairs, sx.MAX_RESPONSE_BYTES, key=key if url == book else None)
        if key is not None and key.encode() in body:
            raise ReadError("SECRET_IN_RESPONSE")
        return status, body
    return get


@dataclass(frozen=True)
class Page:
    data: object
    cursor: str | None


@dataclass
class SXPaperRead:
    """``priced``: whether it may ask for a book. The chain is verified once, before the first answer is used."""
    provider: str
    books: object = field(repr=False)
    catalogue: object = field(repr=False)
    priced: bool
    _known: bool = False
    _lock: object = field(default_factory=Lock, repr=False)

    @classmethod
    def direct(cls, provider, key=None):
        get = _get(provider, key)
        books = RateLimitedGET(get)  # one pause of the provider holds both
        return cls(provider, books, RateLimitedGET(get, beside=books), key is not None)

    def _read(self, operation, params, transport):
        path, _, spec, shape, arrays = ROUTES[operation]
        try:
            query = sx._query(operation, params, spec)
            sx._semantic_query(operation, params)
            status, body = _invoke(transport, ENVIRONMENTS[self.provider][0] + path, query)
            return sx._decode_response(operation, status, body, shape, arrays)["data"]
        except sx.ReadError as exc:
            raise ReadError(exc.code, exc.http_status) from None

    def _verify(self):
        with self._lock:
            if not self._known:
                data, chain = self._read("getMetadataObv3", {}, self.catalogue), ENVIRONMENTS[self.provider][1]
                domain, asset = data.get("domain"), data.get("activeAsset")
                if type(domain) is not dict or not type(data.get("chainId")) is type(domain.get("chainId")) is int or (
                        data["chainId"], domain["chainId"]) != (chain, chain):
                    raise ReadError("CHAIN_MISMATCH")
                if type(asset) is not dict or type(asset.get("decimals")) is not int or asset["decimals"] != 6:
                    raise ReadError("ASSET_UNSUPPORTED")  # every size would be read wrong
                self._known = True

    def read(self, operation, **params):
        if operation not in PUBLIC:
            raise ReadError("OPERATION_NOT_AVAILABLE")
        self._verify()
        data = self._read(operation, params, self.catalogue)
        try:
            data = project_public(operation, data)
            _sx_validate_context(operation, data, params)
        except ReadError:
            raise
        except (ValueError, TypeError, KeyError, RecursionError):
            raise ReadError("INVALID_RESPONSE") from None
        return Page(data, data.get("nextKey") if type(data) is dict else None)

    def market(self, market):
        """The row of one market, or None when the provider returns none."""
        rows = self.read("findMarkets", marketHashes=[market]).data
        if len(rows) > 1 or rows and rows[0]["marketHash"].lower() != market:
            raise ReadError("MARKET_OUTSIDE_PARENT")
        return rows[0] if rows else None

    def book(self, market):
        """(version, (bids, asks) of outcome one, (bids, asks) of outcome two): prices of a share that pays 1, quantities in shares.

        A resting order wants the outcome of its side. It is a bid for that outcome, and an ask for the other one at one
        minus its price; its stake buys stake / price shares, and a taker gets as many of the other.
        """
        if not self.priced:
            raise ReadError("OPERATION_NOT_AVAILABLE")
        self._verify()
        data = self._read(BOOK, {"marketHash": market}, self.books)
        if data["marketHash"].lower() != market:
            raise ReadError("MARKET_OUTSIDE_PARENT")
        one, two = (tuple(filter(None, map(_level, data[side]))) for side in ("outcomeOne", "outcomeTwo"))
        def bids(rows):
            return tuple((format(price, "f"), quantity) for price, quantity in rows)
        def asks(rows):
            return tuple((format(1 - price, "f"), quantity) for price, quantity in rows)
        return data["version"], (bids(one), asks(two)), (bids(two), asks(one))


def _level(row):
    """(price, whole micro-shares, rounded down) or None for less than one of them. A price that is not one is an error."""
    odds, stake = row["percentageOdds"], row["size"]
    if not odds.isdecimal() or not stake.isdecimal() or not 0 < int(odds) < _ONE or int(odds) % 100 or len(stake) > 24:
        raise ReadError("INVALID_RESPONSE")
    price = Decimal(int(odds)).scaleb(-20).normalize()
    micro = int(stake) * _ONE // int(odds)  # USDC has six decimals
    return (price, f"{micro // 10**6}.{micro % 10**6:06d}") if micro else None
