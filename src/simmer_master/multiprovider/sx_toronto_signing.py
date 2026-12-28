"""EIP-712 signature of one SX Bet Toronto test order. No transport, no key loading, no mainnet.

The signing domain is pinned here, not taken from the provider: a different
chain, escrow or token is refused, so a signature made by this module cannot be
valid on SX Bet mainnet. The signature alone sends nothing and authorizes nothing.
"""
from dataclasses import dataclass
import re

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import Prehashed, decode_dss_signature
from cryptography.hazmat.primitives.hashes import SHA256

from .ledger import MAX_UNITS, _integer
from .sx_safe import TORONTO_CHAIN_ID

ESCROW = "0x0Db3aBA7de0BCb41FF99D35306f366cFFEEede38"
BASE_TOKEN = "0x1BC6326EA6aF2aB8E4b6Bc83418044B1923b2956"
DOMAIN_NAME, DOMAIN_VERSION = "OBv3 Escrow", "1"
ODDS_SCALE = 10**20
_STEP_UNIT = 10**15
_ALWAYS_LEGAL = (10**17, 999 * 10**17)
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_MARKET = re.compile(r"0x[0-9a-fA-F]{64}")

_FIELD = 2**256 - 2**32 - 977
_ORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_BASE = (0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
         0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8)


class SigningError(ValueError):
    """Stable code; never carries a key, an address or provider data."""


def _round_constants():
    constants, state = [], 1
    for _ in range(24):
        value = 0
        for bit in range(7):
            if state & 1:
                value |= 1 << ((1 << bit) - 1)
            state = state << 1 ^ (0x171 if state & 0x80 else 0)
        constants.append(value)
    return tuple(constants)


_ROUNDS, _MASK = _round_constants(), 2**64 - 1


def _rotate(value, count):
    return (value << count | value >> (64 - count)) & _MASK


def _permute(lanes):
    for constant in _ROUNDS:
        parity = [lanes[x] ^ lanes[x + 5] ^ lanes[x + 10] ^ lanes[x + 15] ^ lanes[x + 20] for x in range(5)]
        for x in range(5):
            mix = parity[x - 1] ^ _rotate(parity[(x + 1) % 5], 1)
            for y in range(0, 25, 5):
                lanes[x + y] ^= mix
        x, y, current = 1, 0, lanes[1]
        for step in range(24):
            x, y = y, (2 * x + 3 * y) % 5
            lanes[x + 5 * y], current = _rotate(current, (step + 1) * (step + 2) // 2 % 64), lanes[x + 5 * y]
        for y in range(0, 25, 5):
            row = lanes[y:y + 5]
            for x in range(5):
                lanes[x + y] = row[x] ^ (~row[(x + 1) % 5] & _MASK & row[(x + 2) % 5])
        lanes[0] ^= constant


def keccak256(data):
    """The original Keccak padding used by Ethereum; not the standard library's SHA3-256."""
    padded = bytearray(data) + bytearray(136 - len(data) % 136)
    padded[len(data)] ^= 0x01
    padded[-1] ^= 0x80
    lanes = [0] * 25
    for start in range(0, len(padded), 136):
        for lane in range(17):
            lanes[lane] ^= int.from_bytes(padded[start + 8 * lane:start + 8 * lane + 8], "little")
        _permute(lanes)
    return b"".join(lane.to_bytes(8, "little") for lane in lanes[:4])


def _word(value):
    return int(value).to_bytes(32, "big")


def _hex_word(value):
    return bytes.fromhex(value[2:]).rjust(32, b"\0")


_ORDER_TYPE = keccak256(b"Order(bytes32 marketHash,address baseToken,uint256 totalBetSize,uint256 percentageOdds,"
                        b"uint256 salt,uint256 expiry,address maker,bool isMakerBettingOutcomeOne)")
_DOMAIN = keccak256(
    keccak256(b"EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)")
    + keccak256(DOMAIN_NAME.encode()) + keccak256(DOMAIN_VERSION.encode()) + _word(TORONTO_CHAIN_ID) + _hex_word(ESCROW))


@dataclass(frozen=True, slots=True)
class TorontoLimits:
    """The dynamic part of ``/metadata/obv3``, accepted only for the pinned test network."""
    ladder_step: int
    minimum: int
    resting: int

    @classmethod
    def from_metadata(cls, data):
        try:
            domain, asset, limits = data["domain"], data["activeAsset"], data["limits"]
            pinned = (type(data["chainId"]) is type(domain["chainId"]) is int
                      and data["chainId"] == domain["chainId"] == TORONTO_CHAIN_ID
                      and (domain["name"], domain["version"]) == (DOMAIN_NAME, DOMAIN_VERSION)
                      and domain["verifyingContract"].lower() == asset["escrowAddress"].lower() == ESCROW.lower()
                      and asset["baseToken"].lower() == BASE_TOKEN.lower()
                      and type(asset["decimals"]) is int and asset["decimals"] == 6)
            step = data["oddsLadderStepSize"]
            sizes = limits["orderSizeMinimumBaseUnits"], limits["minRestingOrderSizeBaseUnits"]
            if any(type(size) is not str or re.fullmatch(r"[0-9]{1,19}", size) is None for size in sizes):
                raise TypeError
            minimum, resting = map(int, sizes)
        except (AttributeError, KeyError, TypeError):
            raise SigningError("METADATA_INVALID") from None
        if not pinned:
            raise SigningError("NOT_TORONTO")
        if type(step) is not int or not 1 <= step <= 1000 or not all(1 <= size <= MAX_UNITS for size in (minimum, resting)):
            raise SigningError("METADATA_INVALID")
        return cls(step, minimum, resting)

    def check(self, stake, percentage_odds, min_resting):
        if min_resting != self.resting:
            raise SigningError("MIN_RESTING_MISMATCH")
        if stake < self.minimum:
            raise SigningError("STAKE_BELOW_MINIMUM")
        if percentage_odds not in _ALWAYS_LEGAL and percentage_odds % (self.ladder_step * _STEP_UNIT):
            raise SigningError("ODDS_NOT_ON_LADDER")


@dataclass(frozen=True, slots=True)
class TorontoOrder:
    """The eight signed fields; token and domain are fixed by this module."""
    market_hash: str
    stake: int
    percentage_odds: int
    salt: int
    expiry_s: int
    maker: str
    outcome_one: bool

    def __post_init__(self):
        if (type(self.market_hash) is not str or _MARKET.fullmatch(self.market_hash) is None
                or type(self.maker) is not str or _ADDRESS.fullmatch(self.maker) is None
                or type(self.outcome_one) is not bool):
            raise SigningError("ORDER_INVALID")
        _integer(self.stake, 1, MAX_UNITS)
        _integer(self.percentage_odds, 1, ODDS_SCALE - 1)
        _integer(self.salt, 1, 2**256 - 1)
        _integer(self.expiry_s, 1, 2**40)  # seconds: a millisecond stamp is refused

    def digest(self):
        fields = (_hex_word(self.market_hash), _hex_word(BASE_TOKEN), _word(self.stake), _word(self.percentage_odds),
                  _word(self.salt), _word(self.expiry_s), _hex_word(self.maker), _word(self.outcome_one))
        return keccak256(b"\x19\x01" + _DOMAIN + keccak256(_ORDER_TYPE + b"".join(fields)))

    @property
    def order_id(self):
        """The provider's own order id, known before anything is sent: a lost answer can be looked up."""
        return "0x" + self.digest().hex()


def _add(first, second):
    if first is None or second is None:
        return first or second
    (x1, y1), (x2, y2) = first, second
    if x1 == x2 and (y1 + y2) % _FIELD == 0:
        return None
    slope = (3 * x1 * x1 * pow(2 * y1, -1, _FIELD) if first == second
             else (y2 - y1) * pow(x2 - x1, -1, _FIELD)) % _FIELD
    x = (slope * slope - x1 - x2) % _FIELD
    return x, (slope * (x1 - x) - y1) % _FIELD


def _times(scalar, point):
    """Public values only: this arithmetic is not constant time and never sees the key."""
    total = None
    while scalar:
        if scalar & 1:
            total = _add(total, point)
        point, scalar = _add(point, point), scalar >> 1
    return total


class TorontoSigner:
    """Holds one test key in memory. It signs ``TorontoOrder`` for its own address and nothing else."""
    __slots__ = ("_key", "_point", "address")

    def __init__(self, secret):
        if type(secret) is not bytes or len(secret) != 32 or not 0 < int.from_bytes(secret, "big") < _ORDER:
            raise SigningError("KEY_INVALID")
        self._key = ec.derive_private_key(int.from_bytes(secret, "big"), ec.SECP256K1())
        numbers = self._key.public_key().public_numbers()
        self._point = numbers.x, numbers.y
        self.address = "0x" + keccak256(_word(numbers.x) + _word(numbers.y))[-20:].hex()

    def __repr__(self):
        return "TorontoSigner(<hidden>)"

    def __reduce__(self):
        raise SigningError("KEY_NOT_EXPORTABLE")

    def sign(self, order):
        if type(order) is not TorontoOrder:
            raise SigningError("ORDER_INVALID")
        if order.maker.lower() != self.address:
            raise SigningError("MAKER_MISMATCH")
        digest = order.digest()
        r, s = decode_dss_signature(self._key.sign(
            digest, ec.ECDSA(Prehashed(SHA256()), deterministic_signing=True)))
        s = min(s, _ORDER - s)
        inverse = pow(s, -1, _ORDER)
        point = _add(_times(int.from_bytes(digest, "big") * inverse % _ORDER, _BASE),
                     _times(r * inverse % _ORDER, self._point))
        if point is None or point[0] != r:  # also the one signature in 2**128 that needs another recovery id
            raise SigningError("SIGNATURE_NOT_VERIFIED")
        return "0x" + (_word(r) + _word(s) + bytes([27 + point[1] % 2])).hex()
