"""Transactional attribution of offline receipts, never a transport or retry worker."""
from dataclasses import dataclass
import json

from .ledger import Account, Ledger, MAX_UNITS, _identifier, _integer


@dataclass(frozen=True)
class Intent:
    strategy: str
    position: str
    market: str
    outcome: str
    side: str
    units: int

    def __post_init__(self):
        for value in (self.strategy, self.position, self.market, self.outcome):
            _identifier(value)
        if self.side not in ("BUY", "SELL"):
            raise ValueError("Invalid intent side")
        _integer(self.units, 1, MAX_UNITS)


@dataclass(frozen=True)
class Receipt:
    account: Account
    intent_id: str
    reference: str
    fill: str
    units: int
    observed: int

    def __post_init__(self):
        if not isinstance(self.account, Account):
            raise ValueError("Explicit receipt account required")
        _identifier(self.intent_id)
        _identifier(self.reference)
        _identifier(self.fill)
        _integer(self.units, 1, MAX_UNITS)
        _integer(self.observed, 0, MAX_UNITS)


@dataclass(frozen=True)
class TerminalReceipt:
    """Explicit provider terminal status, never inferred from missing fills."""
    account: Account
    intent_id: str
    reference: str
    status: str
    total_filled: int
    observed: int

    def __post_init__(self):
        if not isinstance(self.account, Account):
            raise ValueError("Explicit receipt account required")
        _identifier(self.intent_id)
        _identifier(self.reference)
        if self.status not in ("FILLED", "CANCELED", "EXPIRED", "REJECTED"):
            raise ValueError("Explicit terminal status required")
        _integer(self.total_filled, 0, MAX_UNITS)
        _integer(self.observed, 0, MAX_UNITS)


class AttributionLedger(Ledger):
    """Use a single local ledger file; timestamps are caller-supplied UTC integers."""

    def __init__(self, path):
        super().__init__(path)
        with self._transaction(write=True) as db:
            for statement in (
                "CREATE TABLE IF NOT EXISTS mp_intent_v1 (scope TEXT NOT NULL REFERENCES mp_balance_v1(scope), id TEXT NOT NULL, namespace TEXT NOT NULL, payload TEXT NOT NULL, minimum INTEGER NOT NULL, state TEXT NOT NULL, filled INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(scope,id))",
                "CREATE TABLE IF NOT EXISTS mp_position_v1 (scope TEXT NOT NULL REFERENCES mp_balance_v1(scope), strategy TEXT NOT NULL, position TEXT NOT NULL, market TEXT NOT NULL, outcome TEXT NOT NULL, units INTEGER NOT NULL, PRIMARY KEY(scope,strategy,position))",
                "CREATE TABLE IF NOT EXISTS mp_reference_v1 (namespace TEXT NOT NULL, reference TEXT NOT NULL, scope TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(namespace,reference), FOREIGN KEY(scope,id) REFERENCES mp_intent_v1(scope,id), UNIQUE(scope,id))",
                "CREATE TABLE IF NOT EXISTS mp_fill_v1 (namespace TEXT NOT NULL, fill TEXT NOT NULL, reference TEXT NOT NULL, units INTEGER NOT NULL, PRIMARY KEY(namespace,fill), FOREIGN KEY(namespace,reference) REFERENCES mp_reference_v1(namespace,reference))",
                "CREATE TABLE IF NOT EXISTS mp_terminal_pending_v1 (scope TEXT NOT NULL, id TEXT NOT NULL, status TEXT NOT NULL, units INTEGER NOT NULL, PRIMARY KEY(scope,id), FOREIGN KEY(scope,id) REFERENCES mp_intent_v1(scope,id))",
                "CREATE TABLE IF NOT EXISTS mp_terminal_v1 (scope TEXT NOT NULL, id TEXT NOT NULL, status TEXT NOT NULL, units INTEGER NOT NULL, observed INTEGER NOT NULL, PRIMARY KEY(scope,id), FOREIGN KEY(scope,id) REFERENCES mp_intent_v1(scope,id))",
                "CREATE TABLE IF NOT EXISTS mp_contest_v1 (event INTEGER PRIMARY KEY, namespace TEXT NOT NULL, reference TEXT NOT NULL, scope TEXT NOT NULL, id TEXT NOT NULL, owner_scope TEXT NOT NULL, owner_id TEXT NOT NULL, reason TEXT NOT NULL, observed INTEGER NOT NULL)",
                "CREATE INDEX IF NOT EXISTS mp_contest_ref_v1 ON mp_contest_v1(namespace,reference)",
            ):
                db.execute(statement)

    @staticmethod
    def _namespace(account):
        return json.dumps((account.profile.provider, account.profile.environment.value, account.account))

    @staticmethod
    def _held(db, namespace):
        return db.execute(
            "SELECT 1 FROM mp_intent_v1 WHERE namespace=? AND state IN ('UNKNOWN','CONTESTED') LIMIT 1",
            (namespace,),
        ).fetchone() is not None

    def can_reactivate(self, account):
        with self._transaction() as db:
            self._balance(db, account.key())
            return not self._held(db, self._namespace(account))

    def submit(self, account, intent_id, intent: Intent, *, not_before):
        """Record one intent, not an instruction to dispatch or retry."""
        _identifier(intent_id)
        _integer(not_before, 0, MAX_UNITS)
        payload = json.dumps(vars(intent), sort_keys=True)
        scope, namespace = account.key(), self._namespace(account)
        with self._transaction(write=True) as db:
            self._balance(db, scope)
            previous = db.execute("SELECT payload,minimum,state FROM mp_intent_v1 WHERE scope=? AND id=?",
                                  (scope,intent_id)).fetchone()
            if previous:
                if previous[:2] != (payload,not_before):
                    raise ValueError("Intent identity reused with different input")
                return previous[2]
            if self._held(db, namespace):
                raise ValueError("Reconciliation required")
            db.execute("INSERT INTO mp_intent_v1 VALUES (?,?,?,?,?,'PENDING',0)",
                       (scope,intent_id,namespace,payload,not_before))
            return "PENDING"

    def mark_unknown(self, account, intent_id):
        with self._transaction(write=True) as db:
            if not db.execute("UPDATE mp_intent_v1 SET state='UNKNOWN' WHERE scope=? AND id=? AND state IN ('PENDING','PARTIAL','UNKNOWN')",
                              (account.key(),intent_id)).rowcount:
                raise ValueError("Intent cannot become unknown")

    def shares(self, account, strategy, position):
        with self._transaction() as db:
            row = db.execute("SELECT units FROM mp_position_v1 WHERE scope=? AND strategy=? AND position=?",
                             (account.key(),strategy,position)).fetchone()
            return row[0] if row else 0

    @staticmethod
    def _contest(db, ns, receipt, current, owner, reason):
        db.execute("INSERT INTO mp_contest_v1 VALUES (NULL,?,?,?,?,?,?,?,?)",
                   (ns,receipt.reference,*current,*owner,reason,receipt.observed))
        for scope, intent_id in {current,owner}:
            db.execute("UPDATE mp_intent_v1 SET state='CONTESTED' WHERE scope=? AND id=?", (scope,intent_id))
        return "CONTESTED"

    def reconcile(self, account, intent_id, receipt: Receipt, *, complete, fresh_since):
        """Apply one normalized fill from complete, fresh history; no heuristic matching."""
        _integer(fresh_since, 0, MAX_UNITS)
        current = (account.key(), intent_id)
        if (receipt.account, receipt.intent_id) != (account, intent_id):
            raise ValueError("Receipt scope and intent must match exactly")
        ns = self._namespace(account)
        with self._transaction(write=True) as db:
            row = db.execute("SELECT payload,minimum,state,filled FROM mp_intent_v1 WHERE scope=? AND id=?",current).fetchone()
            if row is None:
                raise ValueError("Unknown intent")
            payload, minimum, state, filled = row
            if complete is not True or receipt.observed < max(minimum,fresh_since):
                return state
            dispute = db.execute(
                "SELECT scope,id FROM mp_contest_v1 WHERE namespace=? AND reference=? ORDER BY event LIMIT 1",
                (ns,receipt.reference),
            ).fetchone()
            if dispute:
                if state == "CONTESTED":
                    return state
                return self._contest(db,ns,receipt,current,dispute,"REFERENCE_QUARANTINED")
            owner = db.execute("SELECT scope,id FROM mp_reference_v1 WHERE namespace=? AND reference=?",(ns,receipt.reference)).fetchone()
            if owner and owner != current:
                return self._contest(db,ns,receipt,current,owner,"REFERENCE_COLLISION")
            old = db.execute("SELECT reference FROM mp_reference_v1 WHERE scope=? AND id=?",current).fetchone()
            if old and old[0] != receipt.reference:
                return self._contest(db,ns,receipt,current,current,"REFERENCE_CHANGED")
            prior = db.execute("SELECT reference,units FROM mp_fill_v1 WHERE namespace=? AND fill=?",(ns,receipt.fill)).fetchone()
            if prior:
                if prior == (receipt.reference,receipt.units):
                    return state
                original = db.execute("SELECT scope,id FROM mp_reference_v1 WHERE namespace=? AND reference=?",(ns,prior[0])).fetchone()
                return self._contest(db,ns,receipt,current,original,"FILL_COLLISION")
            if state == "CONTESTED":
                return state
            if db.execute("SELECT 1 FROM mp_terminal_v1 WHERE scope=? AND id=?",current).fetchone():
                return self._contest(db,ns,receipt,current,current,"FILL_AFTER_TERMINAL")
            data = Intent(**json.loads(payload))
            pk = (current[0],data.strategy,data.position)
            position = db.execute("SELECT market,outcome,units FROM mp_position_v1 WHERE scope=? AND strategy=? AND position=?",pk).fetchone()
            available = position[2] if position else 0
            remaining = available + (receipt.units if data.side == "BUY" else -receipt.units)
            total = filled + receipt.units
            pending = db.execute("SELECT units FROM mp_terminal_pending_v1 WHERE scope=? AND id=?",current).fetchone()
            if (total > data.units or pending and total > pending[0] or not 0 <= remaining <= MAX_UNITS
                    or position and position[:2] != (data.market,data.outcome)):
                return self._contest(db,ns,receipt,current,current,"QUANTITY_OR_POSITION_CONFLICT")
            if not owner:
                db.execute("INSERT INTO mp_reference_v1 VALUES (?,?,?,?)",(ns,receipt.reference,*current))
            db.execute("INSERT INTO mp_fill_v1 VALUES (?,?,?,?)",(ns,receipt.fill,receipt.reference,receipt.units))
            db.execute("INSERT INTO mp_position_v1 VALUES (?,?,?,?,?,?) ON CONFLICT(scope,strategy,position) DO UPDATE SET units=excluded.units",
                       (*pk,data.market,data.outcome,remaining))
            next_state = "UNKNOWN" if pending else ("CONFIRMED" if total == data.units else
                                                    "UNKNOWN" if state == "UNKNOWN" else "PARTIAL")
            db.execute("UPDATE mp_intent_v1 SET state=?,filled=? WHERE scope=? AND id=?",(next_state,total,*current))
            return next_state

    def settle(self, account, intent_id, receipt: TerminalReceipt, *, complete, fresh_since):
        """Close the intent only when authoritative terminal totals match booked fills."""
        _integer(fresh_since, 0, MAX_UNITS)
        if type(receipt) is not TerminalReceipt or (receipt.account, receipt.intent_id) != (account, intent_id):
            raise ValueError("Explicit terminal evidence must match the intent")
        current = (account.key(), intent_id)
        ns = self._namespace(account)
        with self._transaction(write=True) as db:
            row = db.execute("SELECT payload,minimum,state,filled FROM mp_intent_v1 WHERE scope=? AND id=?",current).fetchone()
            if row is None:
                raise ValueError("Unknown intent")
            payload, minimum, state, filled = row
            if complete is not True or receipt.observed < max(minimum,fresh_since):
                return state
            dispute = db.execute(
                "SELECT scope,id FROM mp_contest_v1 WHERE namespace=? AND reference=? ORDER BY event LIMIT 1",
                (ns,receipt.reference),
            ).fetchone()
            if dispute:
                if state == "CONTESTED":
                    return state
                return self._contest(db,ns,receipt,current,dispute,"REFERENCE_QUARANTINED")
            owner = db.execute("SELECT scope,id FROM mp_reference_v1 WHERE namespace=? AND reference=?",(ns,receipt.reference)).fetchone()
            if owner and owner != current:
                return self._contest(db,ns,receipt,current,owner,"REFERENCE_COLLISION")
            old = db.execute("SELECT reference FROM mp_reference_v1 WHERE scope=? AND id=?",current).fetchone()
            if old and old[0] != receipt.reference:
                return self._contest(db,ns,receipt,current,current,"REFERENCE_CHANGED")
            if state == "CONTESTED":
                return state
            prior = db.execute("SELECT status,units FROM mp_terminal_v1 WHERE scope=? AND id=?",current).fetchone()
            if prior:
                if prior == (receipt.status,receipt.total_filled):
                    return state
                return self._contest(db,ns,receipt,current,current,"TERMINAL_CONFLICT")
            requested = Intent(**json.loads(payload)).units
            if (receipt.total_filled < filled or receipt.total_filled > requested
                    or receipt.status == "FILLED" and receipt.total_filled != requested
                    or receipt.status == "REJECTED" and receipt.total_filled != 0):
                return self._contest(db,ns,receipt,current,current,"INVALID_TERMINAL_TOTAL")
            pending = db.execute("SELECT status,units FROM mp_terminal_pending_v1 WHERE scope=? AND id=?",current).fetchone()
            if pending and pending != (receipt.status,receipt.total_filled):
                return self._contest(db,ns,receipt,current,current,"TERMINAL_CONFLICT")
            if not owner:
                db.execute("INSERT INTO mp_reference_v1 VALUES (?,?,?,?)",(ns,receipt.reference,*current))
            if receipt.total_filled > filled:
                # Evidence of unbooked fills cannot manufacture those movements.
                if not pending:
                    db.execute("INSERT INTO mp_terminal_pending_v1 VALUES (?,?,?,?)",
                               (*current,receipt.status,receipt.total_filled))
                db.execute("UPDATE mp_intent_v1 SET state='UNKNOWN' WHERE scope=? AND id=?",current)
                return "UNKNOWN"
            db.execute("DELETE FROM mp_terminal_pending_v1 WHERE scope=? AND id=?",current)
            db.execute("INSERT INTO mp_terminal_v1 VALUES (?,?,?,?,?)",
                       (*current,receipt.status,receipt.total_filled,receipt.observed))
            final = "CONFIRMED" if filled == requested else "TERMINAL_PARTIAL" if filled else "TERMINAL_ZERO"
            db.execute("UPDATE mp_intent_v1 SET state=? WHERE scope=? AND id=?",(final,*current))
            return final

    def contests(self, account):
        with self._transaction() as db:
            return tuple(db.execute("SELECT * FROM mp_contest_v1 WHERE namespace=? ORDER BY event", (self._namespace(account),)))
