"""Durable local record of SX Bet Toronto single orders. No transport, no signing.

``record_intent`` registers an intent already handed over elsewhere; ``claim``
consumes, once and before the send, the operator's permission for a new one.
Acknowledgements and order/fills views come later and are reduced by
``sx_v3_order_fixture``. Nothing here builds, sends or resends an order, and
provenance of the evidence is the caller's responsibility.
"""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from .ledger import Account, MAX_UNITS, _identifier, _integer
from .sx_safe import TORONTO_CHAIN_ID
from .sx_v3_order_fixture import (
    AcceptedObservation, FillObservation, SingleBinding, _fill, _identities, _revision, _units,
    observe_cancel_ack, observe_create_ack, reconcile_fixture,
)
from .sx_v3_read import TORONTO

ODDS_SCALE = 10**20
_APPLICATION_ID = 0x53584A31
_SCHEMA_VERSION = 2
_ORDER_ID = re.compile(r"0x[0-9a-fA-F]{64}")
_UNBOUND = "unbound"
_NO_REVISION = datetime.min.replace(tzinfo=timezone.utc)

_SCHEMA = (
    "CREATE TABLE budget (scope TEXT NOT NULL, strategy TEXT NOT NULL, "
    "opening INTEGER NOT NULL CHECK(opening >= 0), PRIMARY KEY(scope,strategy))",
    "CREATE TABLE intent (scope TEXT NOT NULL, id TEXT NOT NULL, namespace TEXT NOT NULL, "
    "strategy TEXT NOT NULL, client_id TEXT NOT NULL, payload TEXT NOT NULL, stake INTEGER NOT NULL, "
    "sent_ms INTEGER NOT NULL, order_id TEXT, order_key TEXT, ack TEXT, cancel_ack TEXT, "
    "result TEXT, checkpoint TEXT, seen TEXT, conflict_ms INTEGER, "
    "uncovered INTEGER NOT NULL DEFAULT 0 CHECK(uncovered IN (0,1)), "
    "held INTEGER NOT NULL, realized INTEGER NOT NULL DEFAULT 0, fees INTEGER NOT NULL DEFAULT 0, "
    "incomplete INTEGER NOT NULL DEFAULT 1 CHECK(incomplete IN (0,1)), "
    "PRIMARY KEY(scope,id), FOREIGN KEY(scope,strategy) REFERENCES budget(scope,strategy), "
    "UNIQUE(namespace,client_id), UNIQUE(namespace,order_key))",
)
# Version 2. One row per permission consumed: it is never deleted, whatever the outcome.
_CLAIMS = ("CREATE TABLE claim (scope TEXT NOT NULL, id TEXT NOT NULL, grant_id TEXT NOT NULL, "
           "grant_terms TEXT NOT NULL, stake INTEGER NOT NULL, answer TEXT, "
           "PRIMARY KEY(scope,id), FOREIGN KEY(scope,id) REFERENCES intent(scope,id))")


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


@dataclass(frozen=True, slots=True)
class SendGrant:
    """The operator's cumulative permission. Its terms are fixed by the first claim that uses it."""
    grant_id: str
    strategy: str
    max_orders: int
    max_stake: int
    max_total_stake: int
    not_after_ms: int

    def __post_init__(self):
        _identifier(self.grant_id)
        _identifier(self.strategy)
        for value in (self.max_orders, self.max_stake, self.max_total_stake, self.not_after_ms):
            _integer(value, 1, MAX_UNITS)

    def terms(self):
        return _dump([self.strategy, self.max_orders, self.max_stake, self.max_total_stake, self.not_after_ms])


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
    if max(held, abs(realized), fees) > MAX_UNITS:
        raise JournalError("ACCOUNTING_OUT_OF_RANGE")
    return held, realized, fees, int(incomplete)


def _order_entry(revision, status, reason, remaining):
    return [revision.isoformat(), _dump([status, reason, remaining])]


def _fill_entry(item):
    return [item.revision.isoformat(), _dump({k: v for k, v in asdict(item).items() if k != "revision"})]


def _key(binding, item=None):
    # Another order, even under the same client id, can never account for this one.
    return f"order:{binding.order_id.lower()}" + ("" if item is None else f":fill:{item.id}")


def _view_evidence(binding, order, fills):
    """Identity-checked content of one view, usable even when the view proves no outcome."""
    entries = {}
    if order is not None:
        if (not _identities(binding, order) or order.get("id") != binding.order_id
                or _units(order.get("totalBetSize")) != binding.stake
                or order.get("status") not in ("PENDING", "ACTIVE", "INACTIVE")
                or type(order.get("inactiveReason")) not in (str, type(None))):
            raise ValueError("Malformed order evidence")
        entries[_key(binding)] = _order_entry(_revision(order) or _NO_REVISION, order["status"],
                                              order.get("inactiveReason"), _units(order.get("remainingSize")))
    if type(fills) not in (list, tuple, type(None)):
        raise ValueError("Malformed fill evidence")
    for row in fills or ():
        if type(row) is not dict:
            raise ValueError("Malformed fill evidence")
        item = _fill(binding, row, _revision(row) or _NO_REVISION)
        # Overlapping pages may repeat a fill: row order must not decide which one counts.
        entries = _merge_evidence(entries, {_key(binding, item): _fill_entry(item)})
    return entries


def _checkpoint_evidence(checkpoint):
    order = _order_entry(checkpoint.order_revision, checkpoint.status, checkpoint.reason, checkpoint.remaining)
    return {_key(checkpoint.binding): order} | {
        _key(checkpoint.binding, item): _fill_entry(item) for item in checkpoint.fills}


def _merge_evidence(seen, view):
    """Keep the newest content per order and fill; same revision, other content is ambiguous."""
    merged = dict(seen)
    for key, (revision, content) in view.items():
        old = merged.get(key)
        if old is None or datetime.fromisoformat(revision) > datetime.fromisoformat(old[0]):
            merged[key] = [revision, content]
        elif datetime.fromisoformat(revision) == datetime.fromisoformat(old[0]) and content != old[1]:
            merged[key] = [old[0], None]
    return merged


def _covers(view, seen):
    """True when nothing already seen is missing from ``view`` or contradicted by older content."""
    return all(key in view and (view[key][1] == content is not None
                                or datetime.fromisoformat(view[key][0]) > datetime.fromisoformat(revision))
               for key, (revision, content) in seen.items())


def _status(row):
    if row["conflict_ms"] is not None or row["uncovered"]:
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
            if error.sqlite_errorcode & 0xFF not in (sqlite3.SQLITE_NOTADB, sqlite3.SQLITE_CORRUPT):
                raise
            raise JournalError("JOURNAL_FILE_NOT_RECOGNIZED") from None

    def _open(self):
        with self._tx() as db:
            identity = (db.execute("PRAGMA application_id").fetchone()[0],
                        db.execute("PRAGMA user_version").fetchone()[0])
            if identity == (_APPLICATION_ID, _SCHEMA_VERSION):
                return
            if identity == (_APPLICATION_ID, 1):  # additive: nothing recorded changes
                db.execute(_CLAIMS)
                db.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")
                return
            if identity != (0, 0) or db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                raise JournalError("JOURNAL_FILE_NOT_RECOGNIZED")
            for statement in (*_SCHEMA, _CLAIMS):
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
            # Not FULL: it leaves the end of a commit out of the directory, and a machine stopping
            # right after a send could then bring back a ledger that does not know it.
            db.execute("PRAGMA synchronous=EXTRA")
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
            self._insert(db, scope, intent, payload, sent_ms)
            return "ESITO_INCERTO"

    def _insert(self, db, scope, intent, payload, sent_ms):
        try:
            db.execute("INSERT INTO intent (scope,id,namespace,strategy,client_id,payload,stake,sent_ms,held) "
                       "VALUES (?,?,?,?,?,?,?,?,?)",
                       (scope, intent.intent_id, self._namespace(intent.account), intent.strategy,
                        intent.client_order_id, payload, intent.stake, sent_ms, intent.stake))
        except sqlite3.IntegrityError:
            raise JournalError("CLIENT_ORDER_ID_REUSED") from None

    def claim(self, intent, grant, *, order_id, clock_ms, allowed):
        """Consume the permission for one send, durably and before it. It is never given back.

        Refusals leave no trace. After a return the order may have been sent,
        even if the process dies at once: an intent can be claimed only once and
        what follows is reconciliation. ``clock_ms`` is read once the ledger is
        held, so waiting for it cannot outlive the grant; ``allowed`` is the
        kill switch, asked last.
        """
        if type(intent) is not SingleIntent or type(grant) is not SendGrant:
            raise ValueError("Explicit single intent and grant required")
        scope, payload = self._scope(intent.account), _intent_payload(intent)
        wallet = intent.wallet.lower()
        if intent.account != Account(TORONTO, wallet, wallet, "USDC"):  # the identity every Toronto read uses
            raise JournalError("ACCOUNT_NOT_CANONICAL")
        with self._tx() as db:
            now_ms = clock_ms()
            _integer(now_ms, 0, MAX_UNITS)
            # The whole ledger, not one account. Recorded intents may carry any label for the same
            # signer, and a grant names no account: neither may be used again under another one.
            if db.execute("SELECT 1 FROM intent WHERE id=?", (intent.intent_id,)).fetchone():
                raise JournalError("INTENT_ALREADY_CLAIMED")
            if db.execute("SELECT 1 FROM intent WHERE client_id=?", (intent.client_order_id,)).fetchone():
                raise JournalError("CLIENT_ORDER_ID_REUSED")
            used = db.execute("SELECT grant_terms,stake FROM claim WHERE grant_id=?", (grant.grant_id,)).fetchall()
            if any(row["grant_terms"] != grant.terms() for row in used):
                raise JournalError("GRANT_IS_IMMUTABLE")
            if intent.strategy != grant.strategy or now_ms > grant.not_after_ms:
                raise JournalError("GRANT_NOT_VALID")
            if (intent.stake > grant.max_stake or len(used) >= grant.max_orders
                    or sum(row["stake"] for row in used) + intent.stake > grant.max_total_stake):
                raise JournalError("GRANT_EXHAUSTED")
            if self._totals(db, scope, intent.strategy)["available"] < intent.stake:
                raise JournalError("BUDGET_EXCEEDED")
            self._insert(db, scope, intent, payload, now_ms)
            self._bind_order(db, self._row(db, scope, intent.intent_id), order_id)
            db.execute("INSERT INTO claim (scope,id,grant_id,grant_terms,stake) VALUES (?,?,?,?,?)",
                       (scope, intent.intent_id, grant.grant_id, grant.terms(), intent.stake))
            if allowed() is not True:
                raise JournalError("KILL_SWITCH")

    def record_answer(self, account, intent_id, answer):
        """Keep the first thing learnt about the send itself, as a code. It closes nothing."""
        scope = self._scope(account)
        if type(answer) is not str or re.fullmatch(r"[A-Z0-9_]{1,64}", answer) is None:
            raise JournalError("INVALID_ANSWER")
        with self._tx() as db:
            if not db.execute("UPDATE claim SET answer=coalesce(answer,?) WHERE scope=? AND id=?",
                              (answer, scope, intent_id)).rowcount:
                raise JournalError("UNKNOWN_CLAIM")

    def sent_order(self, account, intent_id):
        """The order id, if known, and the address that signed it: for the sender, not for reports."""
        scope = self._scope(account)
        with self._tx() as db:
            row = self._row(db, scope, intent_id)
            return row["order_id"], _load_intent(scope, row["payload"]).user_address.lower()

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
        Every valid order and fill supplied is remembered, even from a view that
        proves no outcome, and a later view must account for all of them.
        ``complete`` may be a function, called while the ledger is held with the
        order this view is judged by (the recorded one if it is no longer
        supplied) and the fill ids already on record.
        """
        return self.accept_view(account, intent_id, order=order, fills=fills, observed_ms=observed_ms,
                                fresh_since_ms=fresh_since_ms, complete=complete, now_ms=now_ms)[0]

    def accept_view(self, account, intent_id, *, order, fills, observed_ms, fresh_since_ms, complete, now_ms):
        """``observe``, also saying whether this very view was accepted: the times on record cannot tell."""
        scope = self._scope(account)
        _integer(now_ms, 0, MAX_UNITS)
        _integer(observed_ms, 0, now_ms)
        with self._tx() as db:
            row = self._row(db, scope, intent_id)
            intent = _load_intent(scope, row["payload"])
            order_id = row["order_id"]
            if order_id is None:
                source, key = order, "id"
                if order is None:
                    if type(fills) not in (list, tuple) or not fills:
                        return _status(row), False
                    source, key = fills[0], "orderId"
                if type(source) is not dict or source.get("clientOrderId") != intent.client_order_id:
                    raise JournalError("ORDER_IDENTITY_NOT_PROVEN")
                order_id = source.get(key)
                self._bind_order(db, row, order_id)
            binding = intent.binding(order_id, row["sent_ms"])
            previous = _load_checkpoint(binding, row["checkpoint"])
            observed_order = order
            if order is None and previous is not None and previous.status == "INACTIVE":
                order = _recorded_order(intent, order_id, previous)
            if type(order) is dict and order.get("percentageOdds") != str(intent.percentage_odds):
                raise JournalError("ORDER_ODDS_MISMATCH")
            view = _view_evidence(binding, order, fills)
            seen = json.loads(row["seen"]) if row["seen"] else {}
            if callable(complete):
                prefix = _key(binding) + ":fill:"
                complete = complete(order, frozenset(k.removeprefix(prefix) for k in seen if k.startswith(prefix)))
            result = reconcile_fixture(
                binding, account=intent.account, intent_id=intent.intent_id, chain_id=TORONTO_CHAIN_ID,
                observed=observed_ms, fresh_since=fresh_since_ms, complete=complete, order=order, fills=fills,
                previous=previous)
            conflict_ms = row["conflict_ms"]
            accepted = (result.state not in ("UNKNOWN", "CONFLICT") and _covers(view, seen)
                        and (conflict_ms is None or observed_order is not None and observed_ms > conflict_ms))
            seen = _merge_evidence(seen, view)
            if accepted:
                db.execute("UPDATE intent SET seen=?,conflict_ms=NULL,uncovered=0,result=?,checkpoint=?,"
                           "held=?,realized=?,fees=?,incomplete=? WHERE scope=? AND id=?",
                           (_dump(seen), result.state, _dump_checkpoint(result.checkpoint),
                            *_accounting(intent.stake, result.checkpoint), scope, intent_id))
                return _status(self._row(db, scope, intent_id)), True
            if result.state == "CONFLICT":
                conflict_ms = max(conflict_ms or 0, observed_ms)
            elif result.state == "UNKNOWN":
                # Not proof of the order: undo the tentative id. Its evidence stays.
                db.execute("UPDATE intent SET order_id=?,order_key=? WHERE scope=? AND id=?",
                           (row["order_id"], row["order_key"], scope, intent_id))
            # A closed order no longer explains everything seen: its outcome is open again.
            uncovered = int(previous is not None and previous.status == "INACTIVE"
                            and not _covers(_checkpoint_evidence(previous), seen))
            if conflict_ms is not None or uncovered or previous is None:
                # Worst case until settled: whole stake held, no result counted.
                amounts = intent.stake, 0, 0, 1
            else:
                amounts = _accounting(intent.stake, previous)
            db.execute("UPDATE intent SET seen=?,conflict_ms=?,uncovered=?,held=?,realized=?,fees=?,incomplete=? "
                       "WHERE scope=? AND id=?",
                       (_dump(seen), conflict_ms, uncovered, *amounts, scope, intent_id))
            return _status(self._row(db, scope, intent_id)), False

    # Reports, without wallet or user address

    def intent(self, account, intent_id):
        with self._tx() as db:
            row = self._row(db, self._scope(account), intent_id)
            claim = db.execute("SELECT grant_id,answer FROM claim WHERE scope=? AND id=?",
                               (row["scope"], intent_id)).fetchone()
            return {"grant_id": claim and claim["grant_id"], "send_answer": claim and claim["answer"],
                    "intent_id": row["id"], "strategy": row["strategy"], "status": _status(row),
                    "detail": row["result"], "create_ack": row["ack"], "cancel_ack": row["cancel_ack"],
                    "order_id": row["order_id"], "client_order_id": row["client_id"],
                    "stake": row["stake"], "held": row["held"], "realized_pnl": row["realized"],
                    "accepted_ms": row["checkpoint"] and json.loads(row["checkpoint"])["observed"],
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
