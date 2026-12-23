"""Durable local record of SX Bet Toronto single orders. No transport, no signing.

Retrospective only: the caller registers an intent already handed over elsewhere
and later supplies acknowledgements and order/fills views, reduced by
``sx_v3_order_fixture``. Nothing here authorizes, builds, sends or resends an
order, and provenance of the evidence is the caller's responsibility.
"""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from .ledger import Account, MAX_UNITS, _identifier, _integer
from .sx_safe import TORONTO_CHAIN_ID
from .sx_v3_order_fixture import (
    AcceptedObservation, FillObservation, SingleBinding, _revision, observe_cancel_ack,
    observe_create_ack, reconcile_fixture,
)
from .sx_v3_read import TORONTO

ODDS_SCALE = 10**20
_APPLICATION_ID = 0x53584A31
_SCHEMA_VERSION = 1
_ORDER_ID = re.compile(r"0x[0-9a-fA-F]{64}")
_UNBOUND = "unbound"

_SCHEMA = (
    "CREATE TABLE budget (scope TEXT NOT NULL, strategy TEXT NOT NULL, "
    "opening INTEGER NOT NULL CHECK(opening >= 0), PRIMARY KEY(scope,strategy))",
    "CREATE TABLE intent (scope TEXT NOT NULL, id TEXT NOT NULL, namespace TEXT NOT NULL, "
    "strategy TEXT NOT NULL, client_id TEXT NOT NULL, payload TEXT NOT NULL, stake INTEGER NOT NULL, "
    "sent_ms INTEGER NOT NULL, order_id TEXT, order_key TEXT, ack TEXT, cancel_ack TEXT, "
    "result TEXT, checkpoint TEXT, conflict TEXT, "
    "held INTEGER NOT NULL, realized INTEGER NOT NULL DEFAULT 0, fees INTEGER NOT NULL DEFAULT 0, "
    "incomplete INTEGER NOT NULL DEFAULT 1 CHECK(incomplete IN (0,1)), "
    "PRIMARY KEY(scope,id), FOREIGN KEY(scope,strategy) REFERENCES budget(scope,strategy), "
    "UNIQUE(namespace,client_id), UNIQUE(namespace,order_key))",
)


class JournalError(ValueError):
    """Stable code; never carries provider data, addresses or credentials."""


@dataclass(frozen=True, slots=True)
class SingleIntent:
    """One immutable intent. Identical parameters under another id are not duplicates."""
    account: Account
    intent_id: str
    strategy: str
    client_order_id: str
    market_hash: str
    outcome_one: bool
    stake: int
    percentage_odds: int
    tif: str
    post_only: bool
    min_resting: int
    user_address: str
    wallet: str

    def __post_init__(self):
        if self.client_order_id is None:
            # The only documented lookup key left if the acknowledgement is lost.
            raise ValueError("Client order id required")
        _identifier(self.strategy)
        _integer(self.percentage_odds, 1, ODDS_SCALE - 1)
        self.binding(_UNBOUND, 0)

    def binding(self, order_id, sent_ms):
        return SingleBinding(
            self.account, TORONTO_CHAIN_ID, self.intent_id, self.client_order_id, order_id,
            self.market_hash, self.user_address, self.wallet, self.outcome_one, self.stake,
            self.tif, self.post_only, self.min_resting, sent_ms)


def _dump(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _intent_payload(intent):
    data = {name: getattr(intent, name) for name in SingleIntent.__slots__ if name != "account"}
    # Up to 10**20, beyond the range some JSON readers keep exact.
    return _dump(data | {"percentage_odds": str(intent.percentage_odds)})


def _load_intent(scope, payload):
    data = json.loads(payload)
    return SingleIntent(Account.from_key(scope), **(data | {"percentage_odds": int(data["percentage_odds"])}))


def _dump_checkpoint(value):
    return _dump({"observed": value.observed, "order_revision": value.order_revision.isoformat(),
                  "status": value.status, "reason": value.reason, "remaining": value.remaining,
                  "fills": [asdict(f) | {"revision": f.revision.isoformat()} for f in value.fills]})


def _load_checkpoint(binding, raw):
    if raw is None:
        return None
    data = json.loads(raw)
    fills = tuple(FillObservation(**(f | {"revision": datetime.fromisoformat(f["revision"])}))
                  for f in data["fills"])
    return AcceptedObservation(binding, data["observed"], datetime.fromisoformat(data["order_revision"]),
                               data["status"], data["reason"], data["remaining"], fills)


def _recorded_order(intent, order_id, checkpoint):
    """Replay the accepted terminal order state, which the reducer treats as immutable.

    The provider drops inactive orders after minutes, while fills settle much later.
    """
    return {"id": order_id, "clientOrderId": intent.client_order_id, "marketHash": intent.market_hash,
            "userAddress": intent.user_address, "wallet": intent.wallet,
            "isBettingOutcomeOne": intent.outcome_one, "percentageOdds": str(intent.percentage_odds),
            "totalBetSize": str(intent.stake), "remainingSize": str(checkpoint.remaining),
            "status": checkpoint.status, "inactiveReason": checkpoint.reason,
            "updatedAt": checkpoint.order_revision.isoformat()}


def _accounting(stake, checkpoint):
    """Absolute values recomputed from the checkpoint, so a replay cannot add twice."""
    held = realized = fees = consumed = 0
    # Final only once nothing can still trade; an open order is not a closed account.
    incomplete = checkpoint.status != "INACTIVE"
    for item in checkpoint.fills:
        if item.status == "FAILED":
            continue
        consumed += item.stake
        for fee in (item.refund_fee, item.settle_fee):
            fees += fee or 0
        if item.settled_pnl is None:
            held += item.stake
        else:
            realized += item.settled_pnl
        # Absent provider amounts stay unknown; they are not a zero fee.
        incomplete |= (item.settled_pnl is None or item.settle_fee is None
                       or item.received_refund != 0 and item.refund_fee is None)
    if checkpoint.status != "INACTIVE":
        held += stake - consumed
    return held, realized, fees, int(incomplete)


def _merge_conflict(raw, observed_ms, order, fills):
    """Remember the strongest contradicting evidence seen so far."""
    old = json.loads(raw) if raw else {"observed": 0, "revision": None, "fills": []}
    revision = _revision(order)
    if old["revision"] is not None:
        revision = max(revision, datetime.fromisoformat(old["revision"]))
    return _dump({"observed": max(old["observed"], observed_ms), "revision": revision.isoformat(),
                  "fills": sorted({f["id"] for f in fills} | set(old["fills"]))})


def _supersedes(raw, observed_ms, order, fills):
    """Only a provider order view newer than the contradiction, keeping its fills, can end it."""
    seen = json.loads(raw)
    return (order is not None and observed_ms > seen["observed"]
            and _revision(order) >= datetime.fromisoformat(seen["revision"])
            and set(seen["fills"]) <= {f["id"] for f in fills})


def _status(row):
    if row["conflict"] is not None:
        return "ESITO_INCERTO"
    if row["result"] is not None:
        return {"OPEN": "INVIATO", "AWAITING_LOCK": "INVIATO",
                "TERMINAL_ZERO": "CHIUSO_SENZA_ESECUZIONE"}.get(row["result"], "CONFERMATO")
    if row["ack"] is None or row["ack"] in ("REPORTED_FAILED", "CONFLICTING"):
        return "ESITO_INCERTO"
    return "INVIATO"


class SXSingleJournal:
    """One owner-only SQLite file."""

    def __init__(self, path):
        if not path or str(path) == ":memory:":
            raise ValueError("A local journal file is required")
        self._path = Path(path).absolute()
        try:
            os.close(os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            pass
        try:
            self._open()
        except sqlite3.DatabaseError as error:
            if error.sqlite_errorcode != sqlite3.SQLITE_NOTADB:
                raise
            raise JournalError("JOURNAL_FILE_NOT_RECOGNIZED") from None

    def _open(self):
        with self._tx() as db:
            identity = (db.execute("PRAGMA application_id").fetchone()[0],
                        db.execute("PRAGMA user_version").fetchone()[0])
            if identity == (_APPLICATION_ID, _SCHEMA_VERSION):
                return
            if identity != (0, 0) or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                raise JournalError("JOURNAL_FILE_NOT_RECOGNIZED")
            for statement in _SCHEMA:
                db.execute(statement)
            db.execute(f"PRAGMA application_id={_APPLICATION_ID}")
            db.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")

    @contextmanager
    def _tx(self):
        info = os.lstat(self._path)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077 \
                or info.st_nlink != 1:
            raise JournalError("JOURNAL_FILE_NOT_PRIVATE")
        db = sqlite3.connect(self._path, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _scope(account):
        if type(account) is not Account or account.profile != TORONTO:
            raise JournalError("TORONTO_ACCOUNT_REQUIRED")
        return account.key()

    @staticmethod
    def _namespace(account):
        # Client and order ids belong to the provider account, not to a portfolio.
        return _dump((account.profile.provider, account.profile.environment.value, account.account))

    @staticmethod
    def _row(db, scope, intent_id):
        row = db.execute("SELECT * FROM intent WHERE scope=? AND id=?", (scope, intent_id)).fetchone()
        if row is None:
            raise JournalError("UNKNOWN_INTENT")
        return row

    @staticmethod
    def _totals(db, scope, strategy):
        row = db.execute("SELECT opening FROM budget WHERE scope=? AND strategy=?", (scope, strategy)).fetchone()
        if row is None:
            raise JournalError("UNKNOWN_STRATEGY_BUDGET")
        # Summed here: SQLite integers would overflow on extreme recorded stakes.
        rows = db.execute("SELECT held,realized,fees,incomplete FROM intent WHERE scope=? AND strategy=?",
                          (scope, strategy)).fetchall()
        held, realized, fees = (sum(r[column] for r in rows) for column in ("held", "realized", "fees"))
        incomplete = any(r["incomplete"] for r in rows)
        return {"opening": row["opening"], "held": held, "realized_pnl": realized,
                "available": row["opening"] + realized - held, "reported_fees": fees,
                "accounting_complete": not incomplete}

    def open_budget(self, account, strategy, opening):
        """Fix one virtual opening budget. Not a deposit and not a provider balance."""
        scope = self._scope(account)
        _identifier(strategy)
        _integer(opening, 0, MAX_UNITS)
        with self._tx() as db:
            row = db.execute("SELECT opening FROM budget WHERE scope=? AND strategy=?", (scope, strategy)).fetchone()
            if row is None:
                db.execute("INSERT INTO budget VALUES (?,?,?)", (scope, strategy, opening))
            elif row["opening"] != opening:
                raise JournalError("BUDGET_IS_IMMUTABLE")

    def record_intent(self, intent, *, sent_ms):
        """Register one intent handed over at ``sent_ms``; its outcome starts unknown.

        A fact is recorded even when it exceeds the budget: ``available`` then
        turns negative. Replaying the same record changes nothing.
        """
        if type(intent) is not SingleIntent:
            raise ValueError("Explicit single intent required")
        _integer(sent_ms, 0, MAX_UNITS)
        scope, payload = self._scope(intent.account), _intent_payload(intent)
        with self._tx() as db:
            row = db.execute("SELECT * FROM intent WHERE scope=? AND id=?", (scope, intent.intent_id)).fetchone()
            if row is not None:
                if (row["payload"], row["sent_ms"]) != (payload, sent_ms):
                    raise JournalError("INTENT_REUSED_WITH_DIFFERENT_INPUT")
                return _status(row)
            self._totals(db, scope, intent.strategy)
            try:
                db.execute("INSERT INTO intent (scope,id,namespace,strategy,client_id,payload,stake,sent_ms,held) "
                           "VALUES (?,?,?,?,?,?,?,?,?)",
                           (scope, intent.intent_id, self._namespace(intent.account), intent.strategy,
                            intent.client_order_id, payload, intent.stake, sent_ms, intent.stake))
            except sqlite3.IntegrityError:
                raise JournalError("CLIENT_ORDER_ID_REUSED") from None
            return "ESITO_INCERTO"

    @staticmethod
    def _bind_order(db, row, order_id):
        if type(order_id) is not str or _ORDER_ID.fullmatch(order_id) is None:
            raise JournalError("INVALID_ORDER_ID")
        try:
            db.execute("UPDATE intent SET order_id=?,order_key=? WHERE scope=? AND id=?",
                       (order_id, order_id.lower(), row["scope"], row["id"]))
        except sqlite3.IntegrityError:
            raise JournalError("ORDER_ID_ALREADY_ATTRIBUTED") from None

    def record_create_ack(self, account, intent_id, rows):
        """Keep a create acknowledgement. It never proves a fill or permits a resend."""
        scope = self._scope(account)
        with self._tx() as db:
            row = self._row(db, scope, intent_id)
            intent = _load_intent(scope, row["payload"])
            order_id = row["order_id"]
            if order_id is None:
                if type(rows) not in (list, tuple):
                    raise JournalError("INVALID_CREATE_EVIDENCE")
                own = [r for r in rows if type(r) is dict and r.get("clientOrderId") == intent.client_order_id]
                if not own:
                    return _status(row)
                order_id = own[0].get("orderId")
                self._bind_order(db, row, order_id)
            ack = observe_create_ack(intent.binding(order_id, row["sent_ms"]), rows)
            previous = row["ack"]
            if ack == "UNKNOWN":
                ack = previous
            elif previous is not None and previous != ack and "REPORTED_FAILED" in (previous, ack):
                ack = "CONFLICTING"
            elif previous == "CONFLICTING":
                ack = previous
            db.execute("UPDATE intent SET ack=? WHERE scope=? AND id=?", (ack, scope, intent_id))
            return _status(self._row(db, scope, intent_id))

    def record_cancel_ack(self, account, intent_id, response):
        """Keep a cancel acknowledgement. The hold changes only through ``observe``."""
        scope = self._scope(account)
        with self._tx() as db:
            row = self._row(db, scope, intent_id)
            if row["order_id"] is None:
                raise JournalError("ORDER_ID_UNKNOWN")
            ack = observe_cancel_ack(row["order_id"], response)
            if ack == "UNKNOWN" and row["cancel_ack"] is not None:
                ack = row["cancel_ack"]
            db.execute("UPDATE intent SET cancel_ack=? WHERE scope=? AND id=?", (ack, scope, intent_id))
            return ack

    def observe(self, account, intent_id, *, order, fills, observed_ms, fresh_since_ms, complete, now_ms):
        """Reduce one order/fills view and store checkpoint and accounting together.

        ``order=None`` is accepted only once a terminal order state is on record;
        otherwise a missing order proves nothing. It can never end a conflict.
        """
        scope = self._scope(account)
        _integer(now_ms, 0, MAX_UNITS)
        _integer(observed_ms, 0, now_ms)
        with self._tx() as db:
            row = self._row(db, scope, intent_id)
            intent = _load_intent(scope, row["payload"])
            order_id = row["order_id"]
            if order_id is None:
                if order is None:
                    return _status(row)
                if type(order) is not dict or order.get("clientOrderId") != intent.client_order_id:
                    raise JournalError("ORDER_IDENTITY_NOT_PROVEN")
                order_id = order.get("id")
                self._bind_order(db, row, order_id)
            binding = intent.binding(order_id, row["sent_ms"])
            previous = _load_checkpoint(binding, row["checkpoint"])
            observed_order = order
            if order is None and previous is not None and previous.status == "INACTIVE":
                order = _recorded_order(intent, order_id, previous)
            if type(order) is dict and order.get("percentageOdds") != str(intent.percentage_odds):
                raise JournalError("ORDER_ODDS_MISMATCH")
            result = reconcile_fixture(
                binding, account=intent.account, intent_id=intent.intent_id, chain_id=TORONTO_CHAIN_ID,
                observed=observed_ms, fresh_since=fresh_since_ms, complete=complete, order=order, fills=fills,
                previous=previous)
            if result.state == "CONFLICT":
                # The outcome is unknown again, so the whole stake is held until it is settled.
                db.execute("UPDATE intent SET conflict=?,held=stake,incomplete=1 WHERE scope=? AND id=?",
                           (_merge_conflict(row["conflict"], observed_ms, order, fills), scope, intent_id))
            elif result.state == "UNKNOWN" or row["conflict"] is not None and not _supersedes(
                    row["conflict"], observed_ms, observed_order, fills):
                # Not evidence: undo the tentative order id as well.
                db.execute("UPDATE intent SET order_id=?,order_key=? WHERE scope=? AND id=?",
                           (row["order_id"], row["order_key"], scope, intent_id))
            else:
                db.execute("UPDATE intent SET conflict=NULL,result=?,checkpoint=?,held=?,realized=?,fees=?,incomplete=? "
                           "WHERE scope=? AND id=?",
                           (result.state, _dump_checkpoint(result.checkpoint),
                            *_accounting(intent.stake, result.checkpoint), scope, intent_id))
            return _status(self._row(db, scope, intent_id))

    # Reports, without wallet or user address

    def intent(self, account, intent_id):
        with self._tx() as db:
            row = self._row(db, self._scope(account), intent_id)
            return {"intent_id": row["id"], "strategy": row["strategy"], "status": _status(row),
                    "detail": row["result"], "create_ack": row["ack"], "cancel_ack": row["cancel_ack"],
                    "order_id": row["order_id"], "client_order_id": row["client_id"],
                    "stake": row["stake"], "held": row["held"], "realized_pnl": row["realized"],
                    "reported_fees": row["fees"], "accounting_complete": not row["incomplete"],
                    "evidence": "CALLER_SUPPLIED", "executable": False}

    def strategy(self, account, strategy):
        with self._tx() as db:
            return self._totals(db, self._scope(account), strategy)

    def unresolved(self, account):
        """Intents whose outcome or accounting is not final, oldest first. Never a resend list."""
        with self._tx() as db:
            rows = db.execute("SELECT id FROM intent WHERE scope=? AND incomplete=1 ORDER BY sent_ms,id",
                              (self._scope(account),))
            return tuple(r["id"] for r in rows)
