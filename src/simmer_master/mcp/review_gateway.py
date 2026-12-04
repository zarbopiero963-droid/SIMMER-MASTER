"""Non-routed offline review ledger. No authority, signer, HTTP or execution path."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import sqlite3

from simmer_master.storage.journal import private_dir, verify_files
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError, local_ref

DB = "intent-review.sqlite3"
_HEX = re.compile(r"[0-9a-f]{64}")
_ACTIONS = ("TRADE_PARAMETERS", "APPROVAL_REVIEW", "REDEMPTION_REVIEW")


@dataclass(frozen=True)
class Review:
    digest: str
    valid_until: int
    executable: bool = False
    provenance: str = "local_fixture"


@dataclass(frozen=True)
class Receipt:
    intent_digest: str
    review_digest: str
    status: str = "RECORDED_OFFLINE"
    executed: bool = False
    provenance: str = "local_fixture"


def _now(clock):
    value = clock()
    if type(value) is not int or not 1 <= value < 2**53 - 301:
        raise WalletProfileError("Local review clock unavailable.")
    return value


def _digest(fields):
    return sha256(json.dumps(fields, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()


class ReviewGateway:
    """Trusted local use only; no MCP discovery or SIM mutation registration."""

    def __init__(self, path, profile, *, clock, create=False):
        if type(profile) is not ManagedSIMProfile or type(create) is not bool or not callable(clock):
            raise WalletProfileError("Trusted local review configuration required.")
        self._profile, self._clock = profile, clock
        self._dir = private_dir(path)
        self._file = self._dir / DB
        verify_files(self._dir, DB)
        if create:
            self._file.touch(mode=0o600, exist_ok=False)
            with self._connect() as con:
                con.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE state(id INTEGER PRIMARY KEY CHECK(id=1), tenant TEXT NOT NULL,
                                       ledger TEXT NOT NULL, last_sec INTEGER NOT NULL);
                    CREATE TABLE review(ref TEXT PRIMARY KEY, agent TEXT NOT NULL, digest TEXT NOT NULL,
                                        expiry INTEGER NOT NULL, receipt TEXT UNIQUE);
                    PRAGMA user_version=1;
                    COMMIT;
                """)
                con.execute("PRAGMA journal_mode=WAL")
                con.execute("INSERT INTO state VALUES(1,?,?,?)",
                            (profile.tenant_ref, profile.ledger_ref, _now(clock)))
        with self._connect(read_only=True) as con:
            if (con.execute("PRAGMA user_version").fetchone() != (1,)
                    or con.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                    or con.execute("SELECT tenant,ledger FROM state WHERE id=1").fetchone()
                    != (profile.tenant_ref, profile.ledger_ref)):
                raise WalletProfileError("Unexpected local review ledger.")

    @contextmanager
    def _connect(self, *, read_only=False):
        verify_files(self._dir, DB)
        try:
            mode = "ro" if read_only else "rw"
            con = sqlite3.connect(self._file.as_uri() + f"?mode={mode}", uri=True, timeout=3)
            try:
                con.execute("PRAGMA trusted_schema=OFF")
                if not read_only:
                    con.execute("PRAGMA synchronous=FULL")
                with con:
                    yield con
            finally:
                con.close()
        except sqlite3.Error:
            raise WalletProfileError("Local review store unavailable.") from None

    def _begin(self, con):
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT last_sec,tenant,ledger FROM state WHERE id=1").fetchone()
        now = _now(self._clock)
        if (row is None or row[1:] != (self._profile.tenant_ref, self._profile.ledger_ref)
                or type(row[0]) is not int or now < row[0]):
            raise WalletProfileError("Local review identity or clock invalid.")
        con.execute("UPDATE state SET last_sec=? WHERE id=1", (now,))
        return now

    def preview(self, agent, intent):
        self._profile.require_agent(agent)
        if type(intent) is not dict or set(intent) != {"request_ref", "action", "mode", "expires_utc_seconds"}:
            raise WalletProfileError("Invalid closed review intent.")
        ref = local_ref("request_ref", intent["request_ref"])
        action, expires = intent["action"], intent["expires_utc_seconds"]
        if intent["mode"] != "fixture" or type(action) is not str or action not in _ACTIONS or type(expires) is not int:
            raise WalletProfileError("Only non-executable fixture review is allowed.")
        digest = _digest(["review-v1", self._profile.tenant_ref, self._profile.ledger_ref, agent, ref, action, expires])
        with self._connect() as con:
            now = self._begin(con)
            if not now < expires <= now + 300:
                raise WalletProfileError("Local review intent expired or deadline invalid.")
            if con.execute("SELECT 1 FROM review WHERE ref=?", (ref,)).fetchone():
                raise WalletProfileError("Local review replay refused.")
            con.execute("INSERT INTO review VALUES(?,?,?,?,NULL)", (ref, agent, digest, expires))
        return Review(digest, expires)

    def record_fixture_receipt(self, agent, request_ref, intent_digest):
        self._profile.require_agent(agent)
        ref = local_ref("request_ref", request_ref)
        if type(intent_digest) is not str or not _HEX.fullmatch(intent_digest):
            raise WalletProfileError("Invalid local intent digest.")
        with self._connect() as con:
            now = self._begin(con)
            row = con.execute("SELECT digest,expiry,receipt FROM review WHERE ref=? AND agent=?", (ref, agent)).fetchone()
            if not row or row[0] != intent_digest or type(row[1]) is not int or row[1] <= now or row[2] is not None:
                raise WalletProfileError("Local review receipt refused.")
            digest = _digest(["fixture-receipt-v1", intent_digest, now])
            con.execute("UPDATE review SET receipt=? WHERE ref=?", (digest, ref))
        return Receipt(intent_digest, digest)

    def read_fixture_receipt(self, agent, request_ref):
        """Read prior durable evidence; does not resume or retry an intent."""
        self._profile.require_agent(agent)
        ref = local_ref("request_ref", request_ref)
        with self._connect(read_only=True) as con:
            if con.execute("SELECT tenant,ledger FROM state WHERE id=1").fetchone() != (
                    self._profile.tenant_ref, self._profile.ledger_ref):
                raise WalletProfileError("Invalid local review identity.")
            row = con.execute("SELECT digest,receipt FROM review WHERE ref=? AND agent=?", (ref, agent)).fetchone()
        if row is None or row[1] is None:
            return None
        if any(type(x) is not str or not _HEX.fullmatch(x) for x in row):
            raise WalletProfileError("Invalid local review receipt.")
        return Receipt(*row)
