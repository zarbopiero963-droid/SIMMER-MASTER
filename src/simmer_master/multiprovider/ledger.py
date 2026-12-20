"""Local provider-neutral balances and holds; no execution or credential use."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import sqlite3

from .core import Environment, Profile

MAX_UNITS = (1 << 63) - 1


def _identifier(value):
    if type(value) is not str or not value or value.strip() != value or "\x00" in value:
        raise ValueError("Invalid ledger identifier")


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("Expected bounded integer units")


@dataclass(frozen=True)
class Account:
    profile: Profile
    account: str
    portfolio: str
    currency: str

    def __post_init__(self):
        if not isinstance(self.profile, Profile):
            raise ValueError("Explicit provider profile required")
        for field in (self.profile.provider, self.account, self.portfolio, self.currency):
            _identifier(field)

    def key(self):
        return json.dumps((self.profile.provider, self.profile.environment.value,
                           self.account, self.portfolio, self.currency), ensure_ascii=True,
                          separators=(",", ":"))

    @classmethod
    def from_key(cls, key):
        p, e, a, w, c = json.loads(key)
        result = cls(Profile(p, Environment(e)), a, w, c)
        if result.key() != key:
            raise ValueError("Noncanonical accounting identity")
        return result


@dataclass(frozen=True)
class Balance:
    scale: int
    available: int
    held: int

    @property
    def total(self):
        return self.available + self.held


@dataclass(frozen=True)
class Snapshot:
    """A: portable logical image. B: normalized local SQLite storage."""
    accounts: tuple[tuple[str, int, int], ...]
    reservations: tuple[tuple[str, str, int, int], ...]


_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS mp_balance_v1 "
    "(scope TEXT PRIMARY KEY NOT NULL, scale INTEGER NOT NULL CHECK(scale BETWEEN 0 AND 18), "
    "units INTEGER NOT NULL CHECK(units >= 0))",
    "CREATE TABLE IF NOT EXISTS mp_reservation_v1 "
    "(scope TEXT NOT NULL REFERENCES mp_balance_v1(scope), reservation TEXT NOT NULL, "
    "units INTEGER NOT NULL CHECK(units > 0), active INTEGER NOT NULL CHECK(active IN (0,1)), "
    "PRIMARY KEY(scope,reservation))",
)


class Ledger:
    """Offline ledger on a caller-selected local file; never routes to a provider."""

    def __init__(self, path):
        # Multiple connections need a durable file, not SQLite's ephemeral URI modes.
        if not path or str(path) == ":memory:":
            raise ValueError("A local ledger file is required")
        self.path = path
        with self._transaction(write=True) as db:
            for statement in _SCHEMA:
                db.execute(statement)

    @contextmanager
    def _transaction(self, *, write=False):
        db = sqlite3.connect(self.path, isolation_level=None)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def open(self, account: Account, *, scale: int, units: int):
        _integer(scale, 0, 18)
        _integer(units, 0, MAX_UNITS)
        with self._transaction(write=True) as db:
            try:
                db.execute("INSERT INTO mp_balance_v1 VALUES (?,?,?)", (account.key(), scale, units))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Accounting identity already exists") from exc

    @staticmethod
    def _balance(db, key):
        row = db.execute("SELECT scale,units FROM mp_balance_v1 WHERE scope=?", (key,)).fetchone()
        if row is None:
            raise ValueError("Unknown accounting identity")
        scale, total = row
        held, = db.execute("SELECT COALESCE(SUM(units),0) FROM mp_reservation_v1 "
                           "WHERE scope=? AND active=1", (key,)).fetchone()
        if not 0 <= held <= total:
            raise ValueError("Broken balance invariant")
        return Balance(scale, total - held, held)

    def balance(self, account: Account):
        with self._transaction() as db:
            return self._balance(db, account.key())

    def reserve(self, account: Account, reservation: str, units: int):
        _identifier(reservation)
        _integer(units, 1, MAX_UNITS)
        key = account.key()
        with self._transaction(write=True) as db:
            if units > self._balance(db, key).available:
                raise ValueError("Insufficient available balance")
            try:
                db.execute("INSERT INTO mp_reservation_v1 VALUES (?,?,?,1)", (key, reservation, units))
            except sqlite3.IntegrityError as exc:
                raise ValueError("Reservation identity already exists") from exc

    def release(self, account: Account, reservation: str):
        _identifier(reservation)
        with self._transaction(write=True) as db:
            cursor = db.execute("UPDATE mp_reservation_v1 SET active=0 "
                                "WHERE scope=? AND reservation=? AND active=1", (account.key(), reservation))
            if cursor.rowcount != 1:
                raise ValueError("No matching active reservation")

    def snapshot(self):
        with self._transaction() as db:
            accounts = tuple(db.execute("SELECT * FROM mp_balance_v1 ORDER BY scope"))
            holds = tuple(db.execute("SELECT * FROM mp_reservation_v1 ORDER BY scope,reservation"))
            result = Snapshot(accounts, holds)
            self._validate(result)
            return result

    @staticmethod
    def _validate(image):
        if (type(image) is not Snapshot or type(image.accounts) is not tuple
                or type(image.reservations) is not tuple
                or any(type(row) is not tuple or len(row) != 3 for row in image.accounts)
                or any(type(row) is not tuple or len(row) != 4 for row in image.reservations)):
            raise ValueError("Expected ledger snapshot A")
        totals, active, reservations = {}, {}, set()
        for key, scale, units in image.accounts:
            Account.from_key(key)
            _integer(scale, 0, 18)
            _integer(units, 0, MAX_UNITS)
            if key in totals:
                raise ValueError("Duplicate account in ledger snapshot")
            totals[key] = units
        for key, ref, units, state in image.reservations:
            _identifier(ref)
            _integer(units, 1, MAX_UNITS)
            _integer(state, 0, 1)
            if key not in totals or (key, ref) in reservations or units > totals[key]:
                raise ValueError("Invalid reservation in ledger snapshot")
            reservations.add((key, ref))
            if state:
                active[key] = active.get(key, 0) + units
                if active[key] > totals[key]:
                    raise ValueError("Overallocated ledger snapshot")

    def restore(self, image: Snapshot):
        """Migrate A to a fresh B ledger only. Never overwrite an existing balance."""
        self._validate(image)
        with self._transaction(write=True) as db:
            if db.execute("SELECT 1 FROM mp_balance_v1 LIMIT 1").fetchone():
                raise ValueError("Ledger target is not empty")
            db.executemany("INSERT INTO mp_balance_v1 VALUES (?,?,?)", image.accounts)
            db.executemany("INSERT INTO mp_reservation_v1 VALUES (?,?,?,?)", image.reservations)
