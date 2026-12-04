"""Durable, bounded local review lifecycle, strictly not provider wallet state.

Uses a trusted local UTC clock and accepts opaque *local* references only.
No nonce, provider address, signed payload, identity, key or token is accepted.
"""
from contextlib import contextmanager
from dataclasses import dataclass, field
import sqlite3
import time

from simmer_master.storage.journal import private_dir, verify_files

from .import_review import OPERATIONS, classify
from .profiles import ManagedSIMProfile, WalletProfileError, local_ref

DB = "wallet-review.sqlite3"
TTL = 300
CAPACITY_PER_TENANT = 4096
MAX_EPOCH = 4102444800
SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE tenant (
    ref TEXT PRIMARY KEY NOT NULL,
    ledger TEXT NOT NULL UNIQUE,
    high_water INTEGER NOT NULL
);
CREATE TABLE review (
    tenant TEXT NOT NULL REFERENCES tenant(ref),
    request TEXT NOT NULL,
    agent TEXT NOT NULL,
    operation TEXT NOT NULL,
    deadline INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending','reviewed','cancelled','expired')),
    PRIMARY KEY (tenant, request)
);
PRAGMA user_version=1;
COMMIT;
"""


@dataclass(frozen=True)
class ReviewRecord:
    operation: str
    deadline: int
    state: str
    source: str = field(default="local_fixture", init=False)
    executable: bool = field(default=False, init=False)


def _utc_seconds():
    return time.time_ns() // 1_000_000_000


class WalletReviewLog:
    def __init__(self, directory, profile, *, create=False, clock=_utc_seconds):
        if type(profile) is not ManagedSIMProfile or type(create) is not bool or not callable(clock):
            raise WalletProfileError("Trusted managed SIM profile required")
        self.profile, self._clock = profile, clock
        self.root = private_dir(directory)
        self.path = self.root / DB
        verify_files(self.root, DB)
        if create:
            self.path.touch(mode=0o600, exist_ok=False)
            with self._connect() as conn:
                conn.executescript(SCHEMA)
                conn.execute("PRAGMA journal_mode=WAL")
        with self._connect() as conn:
            if (conn.execute("PRAGMA user_version").fetchone() != (1,) or
                    conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or
                    conn.execute("PRAGMA foreign_key_check").fetchone() is not None):
                raise WalletProfileError("Invalid local wallet review store")

    @contextmanager
    def _connect(self):
        verify_files(self.root, DB)
        try:
            conn = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=3)
            try:
                conn.execute("PRAGMA trusted_schema=OFF")
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA synchronous=FULL")
                with conn:
                    yield conn
            finally:
                conn.close()
        except sqlite3.Error:
            raise WalletProfileError("Local wallet review store refused the operation") from None

    def _now(self, conn):
        p = self.profile
        moment = self._clock()
        if type(moment) is not int or not 0 <= moment <= MAX_EPOCH - TTL:
            raise WalletProfileError("Invalid trusted wallet review clock")
        row = conn.execute("SELECT ledger, high_water FROM tenant WHERE ref=?", (p.tenant_ref,)).fetchone()
        if row is None:
            conn.execute("INSERT INTO tenant VALUES(?,?,?)", (p.tenant_ref, p.ledger_ref, moment))
        else:
            ledger, high_water = row
            if ledger != p.ledger_ref or type(high_water) is not int or not 0 <= high_water <= moment:
                raise WalletProfileError("Local wallet review clock or ledger conflict")
            if high_water != moment:
                conn.execute("UPDATE tenant SET high_water=? WHERE ref=?", (moment, p.tenant_ref))
        return moment

    def _change(self, agent, request, action, operation=None):
        p = self.profile
        p.require_agent(agent)
        local_ref("request_ref", request)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            now = self._now(conn)
            row = conn.execute("""SELECT agent,operation,deadline,state FROM review
                                  WHERE tenant=? AND request=?""", (p.tenant_ref, request)).fetchone()
            if row is None:
                if action != "create":
                    raise WalletProfileError("No matching local wallet review")
                count = conn.execute("SELECT count(*) FROM review WHERE tenant=?", (p.tenant_ref,)).fetchone()[0]
                if count >= CAPACITY_PER_TENANT:
                    raise WalletProfileError("Local wallet review capacity reached")
                expiry = now + TTL
                conn.execute("INSERT INTO review VALUES(?,?,?,?,?,?)",
                             (p.tenant_ref, request, agent, operation, expiry, "pending"))
                return ReviewRecord(operation, expiry, "pending")
            owner, stored_operation, expiry, state = row
            if (owner != agent or stored_operation not in OPERATIONS or
                    (operation is not None and stored_operation != operation) or
                    type(expiry) is not int or not 0 <= expiry <= MAX_EPOCH or
                    state not in ("pending", "reviewed", "cancelled", "expired")):
                raise WalletProfileError("Local wallet review conflict")
            new = state
            if state == "pending":
                if now >= expiry:
                    new = "expired"
                elif action == "review":
                    new = "reviewed"
                elif action == "cancel":
                    new = "cancelled"
            if new != state:
                conn.execute("UPDATE review SET state=? WHERE tenant=? AND request=?",
                             (new, p.tenant_ref, request))
            return ReviewRecord(stored_operation, expiry, new)

    def start_fixture(self, agent, request, *, operation):
        if classify(operation, fixture=True).status != "FIXTURE_ONLY":
            raise WalletProfileError("Wallet review requires an isolated fixture")
        return self._change(agent, request, "create", operation)

    def status(self, agent, request):
        return self._change(agent, request, "observe")

    def mark_reviewed(self, agent, request):
        return self._change(agent, request, "review")

    def cancel(self, agent, request):
        return self._change(agent, request, "cancel")
