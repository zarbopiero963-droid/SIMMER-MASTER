"""Conservative shared SIM allocation, with no route to provider execution."""
from contextlib import contextmanager, closing
from pathlib import Path
import re
import sqlite3

from .writer_fence import FenceDenied, require_writer

_ID = re.compile(r"[A-Za-z0-9_-]{1,96}")
_MAX = 10**12  # integer hundredths of SIM; no implicit currency conversion


class RiskRefusal(ValueError):
    """A local policy check refused the proposed allocation."""


def identifier(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise RiskRefusal("Invalid scope or intent identifier")
    return value


def cents(value):
    if type(value) is not int or not 1 <= value <= _MAX:
        raise RiskRefusal("Amount must be positive bounded integer SIM cents")
    return value


class ReserveBook:
    """One trusted DB per shared SIM wallet, not one DB per agent.

    The caller provisions the budget from an independently established SIM
    balance. Lower cap changes and balance reconciliation are separate from
    this component; a confirmed debit stays allocated. No deadline releases an
    ambiguous debit. Never use a fixture book as an upstream authorization.
    """
    def __init__(self, path: Path, cap: int, *, writer=None):
        self._writer = writer
        self.path = Path(path).resolve()
        self._initialize(cap)

    def _initialize(self, cap):
        cents(cap)
        with self._write() as db:
            db.execute("CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY CHECK(id=1),cap BIGINT NOT NULL,halt INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS budgets(agent TEXT NOT NULL,strategy TEXT NOT NULL,cap BIGINT NOT NULL,PRIMARY KEY(agent,strategy))")
            db.execute("CREATE TABLE IF NOT EXISTS holds(intent TEXT PRIMARY KEY,agent TEXT NOT NULL,strategy TEXT NOT NULL,amount BIGINT NOT NULL,state TEXT NOT NULL CHECK(state IN ('held','ambiguous','debited','rejected')))")
            db.execute("INSERT INTO config VALUES(1,?,1) ON CONFLICT(id) DO NOTHING", (cap,))
            if db.execute("SELECT cap FROM config").fetchone() != (cap,):
                raise RiskRefusal("Existing global cap mismatch")

    @contextmanager
    def _write(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    require_writer(db, self._writer)
                except FenceDenied:
                    raise RiskRefusal("No active ledger writer credential") from None
                yield db

    def halt(self, enabled: bool):
        if type(enabled) is not bool:
            raise RiskRefusal("Invalid kill switch")
        with self._write() as db:
            db.execute("UPDATE config SET halt=?", (int(enabled),))

    def set_budget(self, agent: str, cap: int, *, strategy: str | None = None):
        agent, cap = identifier(agent), cents(cap)
        scope = "" if strategy is None else identifier(strategy)
        with self._write() as db:
            global_cap, = db.execute("SELECT cap FROM config").fetchone()
            parent = self._cap(db, agent)
            allocation = self._used(db, agent, scope or None)
            child_cap = db.execute("SELECT coalesce(max(cap),0) FROM budgets WHERE agent=? AND strategy<>''", (agent,)).fetchone()[0]
            if cap > global_cap or cap < allocation or (scope and (parent is None or cap > parent)) or (not scope and cap < child_cap):
                raise RiskRefusal("Inconsistent budget or existing allocation")
            db.execute("INSERT INTO budgets VALUES(?,?,?) ON CONFLICT(agent,strategy) DO UPDATE SET cap=excluded.cap",
                       (agent, scope, cap))

    @staticmethod
    def _cap(db, agent, strategy=""):
        row = db.execute("SELECT cap FROM budgets WHERE agent=? AND strategy=?", (agent, strategy)).fetchone()
        return row[0] if row else None

    @staticmethod
    def _used(db, agent=None, strategy=None):
        sql, params = "SELECT coalesce(sum(amount),0) FROM holds WHERE state<>'rejected'", []
        if agent is not None:
            sql += " AND agent=?"
            params.append(agent)
        if strategy is not None:
            sql += " AND strategy=?"
            params.append(strategy)
        return db.execute(sql, params).fetchone()[0]

    def reserve(self, *, venue, intent, agent, strategy, amount):
        if venue != "sim":
            raise RiskRefusal("Only SIM allocation is permitted")
        intent, agent, strategy = map(identifier, (intent, agent, strategy))
        amount = cents(amount)
        with self._write() as db:
            return self._reserve_in(db, intent, agent, strategy, amount)

    def _reserve_in(self, db, intent, agent, strategy, amount):
        # Caller holds BEGIN IMMEDIATE and validates all arguments.
        row = db.execute("SELECT agent,strategy,amount,state FROM holds WHERE intent=?", (intent,)).fetchone()
        if row is not None:
            if row[:3] != (agent, strategy, amount):
                raise RiskRefusal("Conflicting intent reuse")
            return row[3]
        cap, halt = db.execute("SELECT cap,halt FROM config").fetchone()
        if halt:
            raise RiskRefusal("Kill switch engaged")
        agent_cap, strategy_cap = self._cap(db, agent), self._cap(db, agent, strategy)
        if (agent_cap is None or strategy_cap is None or self._used(db)+amount > cap
                or self._used(db, agent)+amount > agent_cap
                or self._used(db, agent, strategy)+amount > strategy_cap):
            raise RiskRefusal("Insufficient allocation")
        db.execute("INSERT INTO holds VALUES(?,?,?,?,'held')", (intent, agent, strategy, amount))
        return "held"

    def record(self, intent, state):
        """Trusted local caller only. Terminal 'rejected' requires proof of zero debit."""
        intent = identifier(intent)
        allowed = {"held":{"ambiguous","rejected"}, "ambiguous":{"debited","rejected"},
                   "debited":set(), "rejected":set()}
        if type(state) is not str or state not in allowed or state == "held":
            raise RiskRefusal("Invalid outcome")
        with self._write() as db:
            row = db.execute("SELECT state FROM holds WHERE intent=?", (intent,)).fetchone()
            if row is None or (row[0] != state and state not in allowed[row[0]]):
                raise RiskRefusal("Inconsistent outcome")
            db.execute("UPDATE holds SET state=? WHERE intent=?", (state,intent))
