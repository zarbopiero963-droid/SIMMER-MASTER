"""Local SIM-only journal. This module has no dispatcher or network access."""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import stat
from contextlib import contextmanager
from decimal import Decimal
from fractions import Fraction
from importlib.resources import files
from pathlib import Path
from time import time_ns
from uuid import uuid4

HEX = re.compile(r"[0-9a-f]{64}")
OP = re.compile(r"op_[0-9a-f]{32}")
RECORD = re.compile(r"(?:op_|review_)[0-9a-f]{32}")
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
SCOPE = re.compile(r"[A-Za-z0-9_-]{1,128}")
GRANT = re.compile(r"(?:grant|budget_b|budget_s|budget_bs)_[a-f0-9]{32}")
DB = "operations.sqlite3"
RESTORED_INSPECTION = 0x534D5235


class JournalDenied(ValueError):
    """Fixed-message policy error."""


class SimReferenceChanged(JournalDenied):
    """The provider reference evaluated for a confirmation is no longer exclusive."""


class StrategyAuthorizationDenied(JournalDenied):
    """The strategy grant is missing, inactive or out of scope."""


def match(rule, value):
    if type(value) is not str or not rule.fullmatch(value):
        raise JournalDenied("Invalid journal identifier or digest")
    return value


def journal_scope(agent):
    return hashlib.sha256(("sim/local/v1:" + match(SCOPE, agent)).encode("ascii")).hexdigest()


def private_dir(directory):
    path = Path(directory).absolute()
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077:
        raise JournalDenied("Journal requires a private directory")
    return path


def side_file(path):
    """lstat of a SQLite side file, or None when it is absent.

    SQLite removes these files while other connections open the database. A file
    unlinked during the call is still described, with no links left: it is gone.
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return None if os.name != "nt" and stat.S_ISREG(info.st_mode) and info.st_nlink == 0 else info


def verify_files(root, name=DB):
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = root / (name + suffix)
        if suffix:
            item = side_file(path)
        else:
            try:
                item = path.lstat()
            except FileNotFoundError:
                item = None
        if item is None:
            continue
        if suffix and item.st_nlink == 0 and stat.S_ISREG(item.st_mode):
            continue  # SQLite unlinked this side file while it was being read: it is gone
        if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or item.st_mode & 0o177:
            raise JournalDenied("Unsafe journal file")


def inspection_only(conn):
    value = conn.execute("PRAGMA application_id").fetchone()
    if value not in {(0,), (RESTORED_INSPECTION,)}:
        raise JournalDenied("Unrecognized journal application identifier")
    return value == (RESTORED_INSPECTION,)


def _has_strategy_tables(conn):
    count, = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN "
        "('sim_strategy_grants', 'sim_strategy_attempts')"
    ).fetchone()
    if count == 1:
        raise JournalDenied("Incomplete SIM strategy authorization state")
    return count == 2


def verify_state(conn):
    inspection_only(conn)
    if (conn.execute("PRAGMA user_version").fetchone()[0] != 1
            or conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or conn.execute("PRAGMA foreign_key_check").fetchone() is not None
            or conn.execute("""
              SELECT 1 FROM operations o LEFT JOIN operation_events e ON o.id=e.id
              GROUP BY o.id HAVING count(e.seq) != coalesce(max(e.seq), -1) + 1
                 OR count(e.seq)=0
            """).fetchone() is not None
            or conn.execute("""
              SELECT 1 FROM operation_events e JOIN operations o ON o.id=e.id
              WHERE (e.seq IN (0, 1) AND e.evidence_hash != o.intent_hash)
               OR (substr(o.id, 1, 7) = 'review_' AND e.seq != 0)
            """).fetchone() is not None):
        raise JournalDenied("Invalid journal state")
    for op, scope, request_hash, intent_hash in conn.execute(
            "SELECT id,scope,request_hash,intent_hash FROM operations"):
        match(RECORD, op)
        for value in (scope, request_hash, intent_hash):
            match(HEX, value)
    for (digest,) in conn.execute("SELECT evidence_hash FROM operation_events"):
        match(HEX, digest)
    if _has_strategy_tables(conn) and conn.execute("""
        SELECT 1 FROM sim_strategy_attempts a
          JOIN operations o ON a.operation=o.id
          JOIN sim_strategy_grants g ON a.grant_id=g.grant_id
          LEFT JOIN operation_events e ON a.operation=e.id AND e.seq=1
         WHERE o.scope!=g.scope OR substr(o.id, 1, 3)!='op_'
            OR (e.id IS NULL)!=(a.claimed_at IS NULL)
            OR a.claimed_at<g.starts_at OR a.claimed_at>=g.expires_at
         LIMIT 1
    """).fetchone() is not None:
        raise JournalDenied("Invalid SIM strategy claim history")


class Journal:
    def __init__(self, directory, scope, *, create=False):
        self.root = private_dir(directory)
        self.scope = journal_scope(scope)
        self.path = self.root / DB
        verify_files(self.root)
        if create:
            self.path.touch(mode=0o600, exist_ok=False)
            with self.connect() as conn:
                conn.executescript(files("simmer_master.storage").joinpath("migrations/v1.sql").read_text())
                conn.execute("PRAGMA journal_mode=WAL")
        with self.connect(write=False) as conn:
            verify_state(conn)

    @contextmanager
    def connect(self, *, write=True):
        verify_files(self.root)
        conn = sqlite3.connect(self.path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                               uri=True, timeout=5)
        try:
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA foreign_keys=ON")
            if write:
                if inspection_only(conn):
                    raise JournalDenied("Restored journals are for inspection only")
                conn.execute("PRAGMA synchronous=FULL")
            with conn:
                yield conn
        finally:
            conn.close()

    def prepare(self, request_key, intent_hash, *, venue):
        if venue != "sim":
            raise JournalDenied("Non-SIM operation denied")
        return self._prepare(request_key, intent_hash, prefix="op_")

    def prepare_review(self, request_key, intent_hash):
        """Persist a local review that can never be claimed for dispatch."""
        return self._prepare(request_key, intent_hash, prefix="review_")

    def _prepare(self, request_key, intent_hash, *, prefix, strategy_claim=None):
        key = hashlib.sha256(match(KEY, request_key).encode("ascii")).hexdigest()
        match(HEX, intent_hash)
        with self.connect(write=False) as read:
            if inspection_only(read):
                if strategy_claim is not None:
                    raise JournalDenied("Restored journals cannot prepare strategy operations")
                row = read.execute("SELECT id,intent_hash FROM operations WHERE scope=? AND request_hash=?",
                                   (self.scope, key)).fetchone()
                if not row or row[1] != intent_hash or not row[0].startswith(prefix):
                    raise JournalDenied("Restored journals cannot prepare operations")
                self._events(read, row[0])
                return row[0]
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT id,intent_hash FROM operations WHERE scope=? AND request_hash=?",
                               (self.scope, key)).fetchone()
            if row:
                if row[1] != intent_hash or not row[0].startswith(prefix):
                    raise JournalDenied("Idempotency conflict")
                binding = self._strategy_binding(conn, row[0])
                if (binding[:3] if binding else None) != strategy_claim:
                    raise JournalDenied("Idempotency conflict")
                return row[0]
            op = prefix + uuid4().hex
            conn.execute("INSERT INTO operations VALUES(?,?,?,?)", (op, self.scope, key, intent_hash))
            conn.execute("INSERT INTO operation_events VALUES(?,0,'PREPARED',?)", (op, intent_hash))
            if strategy_claim is not None:
                conn.execute(
                    "INSERT INTO sim_strategy_attempts (operation, grant_id, action, quantity) VALUES(?,?,?,?)",
                    (op, *strategy_claim),
                )
            return op

    def _events(self, conn, op):
        rows = conn.execute("""
            SELECT e.seq,e.state,e.evidence_hash,o.intent_hash
            FROM operations o JOIN operation_events e ON o.id=e.id
            WHERE o.id=? AND o.scope=? ORDER BY e.seq""", (op, self.scope)).fetchall()
        if rows and ([r[0] for r in rows] != list(range(len(rows))) or
                     tuple(r[1] for r in rows) not in {
                         ("PREPARED",), ("PREPARED", "AMBIGUOUS"),
                         ("PREPARED", "AMBIGUOUS", "CONFIRMED"),
                         ("PREPARED", "AMBIGUOUS", "REJECTED"),
                     } or any(r[2] != r[3] for r in rows[:2])):
            raise JournalDenied("Invalid journal state")
        if op.startswith("review_") and len(rows) > 1:
            raise JournalDenied("Review record cannot contain a dispatch checkpoint")
        for row in rows:
            match(HEX, row[2])
        return rows

    def _append(self, op, seq, state, digest):
        match(OP, op)
        match(HEX, digest)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = self._events(conn, op)
            if seq > len(rows) or not rows:
                raise JournalDenied("Missing previous operation checkpoint")
            if seq == 1 and rows[0][3] != digest:
                raise JournalDenied("Attempt digest must match the prepared operation")
            if seq == len(rows):
                if seq == 1 and self._strategy_binding(conn, op) is not None:
                    raise JournalDenied("Strategy operation requires an authorized claim")
                conn.execute("INSERT INTO operation_events VALUES(?,?,?,?)", (op, seq, state, digest))
            elif tuple(rows[seq][:3]) != (seq, state, digest):
                raise JournalDenied("Checkpoint evidence conflict")

    def mark_ambiguous(self, op, attempt_hash):
        """Persist before a potentially ambiguous action. This is not a dispatch permit."""
        self._append(op, 1, "AMBIGUOUS", attempt_hash)

    def claim_sim_attempt(self, op, attempt_hash, *, strategy_grant=None):
        """Atomically consume the single attempt before any transport call."""
        match(OP, op)
        match(HEX, attempt_hash)
        if strategy_grant is not None:
            match(GRANT, strategy_grant)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = self._events(conn, op)
            if not rows:
                raise JournalDenied("Operation is outside the configured journal")
            if rows[0][3] != attempt_hash:
                raise JournalDenied("Attempt digest must match the prepared operation")
            if len(rows) != 1:
                return False
            binding = self._strategy_binding(conn, op)
            if strategy_grant is not None or binding is not None:
                if binding is None or strategy_grant != binding[0] or binding[3] is not None:
                    raise JournalDenied("Strategy claim does not match the prepared operation")
                grant = self._strategy_grant(conn, strategy_grant)
                now = time_ns() // 1_000_000_000
                self._require_active_strategy_grant(grant, binding[1], binding[2], now=now)
                self._require_strategy_budget(conn, grant, binding[1], binding[2])
                conn.execute("UPDATE sim_strategy_attempts SET claimed_at=? WHERE operation=?", (now, op))
            conn.execute("INSERT INTO operation_events VALUES(?,1,'AMBIGUOUS',?)",
                         (op, attempt_hash))
        return True

    def issue_sim_strategy_grant(self, *, agent, strategy, market, side, max_buy_sim=None,
                                 max_sell_shares=None, starts_at, expires_at,
                                 total_buy_sim=None, total_sell_shares=None):
        """Create a private SIM grant with optional cumulative limits on claimed attempts."""
        from ..execution.sim_preview import _positive_quantity

        if journal_scope(agent) != self.scope:
            raise JournalDenied("Strategy grant belongs to another journal agent")
        match(SCOPE, strategy)
        match(SCOPE, market)
        if type(side) is not str or side not in ("yes", "no"):
            raise JournalDenied("Invalid strategy grant outcome")
        if (type(starts_at) is not int or type(expires_at) is not int
                or not 0 <= starts_at < expires_at <= (1 << 63) - 1):
            raise JournalDenied("Invalid UTC strategy grant window")
        if max_buy_sim is None and max_sell_shares is None:
            raise JournalDenied("Strategy grant must permit a SIM action")
        if (total_buy_sim is not None and max_buy_sim is None
                or total_sell_shares is not None and max_sell_shares is None):
            raise JournalDenied("A cumulative SIM budget requires its action to be authorized")
        try:
            buy, sell, buy_budget, sell_budget = (
                None if value is None else _positive_quantity(value)
                for value in (max_buy_sim, max_sell_shares, total_buy_sim, total_sell_shares)
            )
        except ValueError:
            raise JournalDenied("Invalid SIM strategy quantity limit") from None
        # Legacy readers must reject grants whose cumulative constraints they cannot enforce.
        actions = ("b" if buy_budget else "") + ("s" if sell_budget else "")
        grant = (f"budget_{actions}_" if actions else "grant_") + uuid4().hex
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sim_strategy_grants (
                    grant_id TEXT PRIMARY KEY NOT NULL,
                    scope TEXT NOT NULL, strategy TEXT NOT NULL, market TEXT NOT NULL,
                    side TEXT NOT NULL CHECK(side IN ('yes', 'no')),
                    max_buy_sim TEXT, max_sell_shares TEXT,
                    starts_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                    revoked_at INTEGER,
                    CHECK(max_buy_sim IS NOT NULL OR max_sell_shares IS NOT NULL),
                    CHECK(0 <= starts_at AND starts_at < expires_at)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sim_strategy_attempts (
                    operation TEXT PRIMARY KEY NOT NULL REFERENCES operations(id),
                    grant_id TEXT NOT NULL REFERENCES sim_strategy_grants(grant_id),
                    action TEXT NOT NULL CHECK(action IN ('buy', 'sell')),
                    quantity TEXT NOT NULL,
                    claimed_at INTEGER
                )
            """)
            conn.execute("""
                INSERT INTO sim_strategy_grants VALUES(?,?,?,?,?,?,?,?,?,NULL)
            """, (grant, self.scope, strategy, market, side, buy, sell, starts_at, expires_at))
            if buy_budget is not None or sell_budget is not None:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS sim_strategy_budgets (
                        grant_id TEXT PRIMARY KEY NOT NULL REFERENCES sim_strategy_grants(grant_id),
                        total_buy_sim TEXT, total_sell_shares TEXT,
                        CHECK(total_buy_sim IS NOT NULL OR total_sell_shares IS NOT NULL)
                    )
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS sim_strategy_claimed_action
                        ON sim_strategy_attempts (grant_id, action) WHERE claimed_at IS NOT NULL
                """)
                conn.execute("INSERT INTO sim_strategy_budgets VALUES(?,?,?)",
                             (grant, buy_budget, sell_budget))
        return grant

    def _strategy_grant(self, conn, grant_id):
        match(GRANT, grant_id)
        if not _has_strategy_tables(conn):
            return None
        row = conn.execute("""
            SELECT grant_id, strategy, market, side, max_buy_sim, max_sell_shares,
                   starts_at, expires_at, revoked_at
              FROM sim_strategy_grants WHERE grant_id=? AND scope=?
        """, (grant_id, self.scope)).fetchone()
        if row is None:
            return None
        limits = None
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sim_strategy_budgets'"
        ).fetchone() is not None:
            limits = conn.execute("""
                SELECT total_buy_sim, total_sell_shares FROM sim_strategy_budgets WHERE grant_id=?
            """, (grant_id,)).fetchone()
        if grant_id.startswith("budget_"):
            buy, sell = limits or (None, None)
            actions = ("b" if buy else "") + ("s" if sell else "")
            if not grant_id.startswith(f"budget_{actions}_"):
                raise JournalDenied("Missing or inconsistent SIM strategy budget")
        return dict(zip(("grant_id", "strategy", "market", "side", "max_buy_sim", "max_sell_shares",
                         "starts_at", "expires_at", "revoked_at", "total_buy_sim", "total_sell_shares"),
                        (*row, *(limits or (None, None)))))

    @staticmethod
    def _require_active_strategy_grant(grant, action, quantity, *, now):
        if (grant is None or grant["revoked_at"] is not None
                or not grant["starts_at"] <= now < grant["expires_at"]):
            raise StrategyAuthorizationDenied("SIM strategy grant is not active")
        limit = grant["max_buy_sim"] if action == "buy" else grant["max_sell_shares"]
        if limit is None or Decimal(quantity) > Decimal(limit):
            raise StrategyAuthorizationDenied("SIM strategy quantity exceeds its authorized limit")

    @staticmethod
    def _require_strategy_budget(conn, grant, action, quantity):
        limit = grant["total_buy_sim"] if action == "buy" else grant["total_sell_shares"]
        if limit is None:
            return
        remaining = Fraction(limit) - Fraction(quantity)
        claims = conn.execute("""
            SELECT quantity FROM sim_strategy_attempts
             WHERE grant_id=? AND action=? AND claimed_at IS NOT NULL
        """, (grant["grant_id"], action))
        for (prior,) in claims:
            remaining -= Fraction(prior)
            if remaining < 0:
                break
        if remaining < 0:
            raise StrategyAuthorizationDenied("SIM strategy cumulative budget would be exceeded")

    @staticmethod
    def _strategy_binding(conn, op):
        if not _has_strategy_tables(conn):
            return None
        return conn.execute("""
            SELECT grant_id, action, quantity, claimed_at FROM sim_strategy_attempts WHERE operation=?
        """, (op,)).fetchone()

    def authorize_sim_strategy(self, grant_id, *, agent, strategy, market, side, action, quantity):
        """Check static scope and current status before reads; a claim checks again atomically."""
        from ..execution.sim_preview import _positive_quantity

        match(SCOPE, strategy)
        match(SCOPE, market)
        if (journal_scope(agent) != self.scope or type(action) is not str or action not in ("buy", "sell")
                or type(side) is not str or side not in ("yes", "no")):
            raise JournalDenied("Invalid SIM strategy request scope")
        try:
            quantity = _positive_quantity(quantity)
        except ValueError:
            raise JournalDenied("Invalid SIM strategy request quantity") from None
        with self.connect(write=False) as conn:
            grant = self._strategy_grant(conn, grant_id)
        if grant is None or (grant["strategy"], grant["market"], grant["side"]) != (strategy, market, side):
            raise StrategyAuthorizationDenied("SIM strategy request is outside the grant")
        self._require_active_strategy_grant(grant, action, quantity, now=time_ns() // 1_000_000_000)
        return quantity

    def prepare_sim_strategy_attempt(self, request_key, intent_hash, grant_id, *, agent, strategy,
                                     market, side, action, quantity):
        quantity = self.authorize_sim_strategy(grant_id, agent=agent, strategy=strategy, market=market,
                                               side=side, action=action, quantity=quantity)
        return self._prepare(request_key, intent_hash, prefix="op_",
                             strategy_claim=(grant_id, action, quantity))

    def revoke_sim_strategy_grant(self, grant_id):
        """Revoke this grant before its next claim. Prior claims remain in the journal."""
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            grant = self._strategy_grant(conn, grant_id)
            if grant is None or grant["revoked_at"] is not None:
                return False
            now = time_ns() // 1_000_000_000
            conn.execute("UPDATE sim_strategy_grants SET revoked_at=? WHERE grant_id=? AND scope=?",
                         (now, grant_id, self.scope))
            return True

    def sim_strategy_grant_status(self, grant_id):
        """Read the scoped policy and immutable revocation timestamp in private."""
        with self.connect(write=False) as conn:
            return self._strategy_grant(conn, grant_id)

    def sim_strategy_claim(self, operation_id):
        """Read the private strategy authorization used for a consumed attempt."""
        match(OP, operation_id)
        with self.connect(write=False) as conn:
            rows = self._events(conn, operation_id)
            if len(rows) < 2:
                return None
            binding = self._strategy_binding(conn, operation_id)
        if binding is None or binding[3] is None:
            return None
        return dict(zip(("grant_id", "action", "quantity", "claimed_at"), binding))

    def _acknowledgement_rows(self, conn, operation, receipt_digest):
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sim_acknowledgements'"
        ).fetchone() is None:
            return []
        return conn.execute(
            """SELECT operation, receipt_digest, conflicted FROM sim_acknowledgements
               WHERE scope=? AND (operation=? OR receipt_digest=?)""",
            (self.scope, operation, receipt_digest),
        ).fetchall()

    def _sim_receipt_conflicted(self, conn, receipt_digest):
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sim_receipt_conflicts'"
        ).fetchone() is None:
            return False
        return conn.execute(
            "SELECT 1 FROM sim_receipt_conflicts WHERE scope=? AND receipt_digest=?",
            (self.scope, receipt_digest),
        ).fetchone() is not None

    def bind_sim_acknowledgement(self, operation, intent_hash, receipt_digest):
        """Reserve a provider receipt for one attempt and persist any conflicts."""
        match(OP, operation)
        match(HEX, intent_hash)
        match(HEX, receipt_digest)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            events = self._events(conn, operation)
            if len(events) < 2 or events[0][3] != intent_hash:
                raise JournalDenied("SIM receipt does not match a consumed attempt")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sim_acknowledgements (
                    operation TEXT PRIMARY KEY NOT NULL REFERENCES operations(id),
                    scope TEXT NOT NULL, receipt_digest TEXT,
                    conflicted INTEGER NOT NULL DEFAULT 0 CHECK(conflicted IN (0,1)),
                    UNIQUE(scope, receipt_digest)
                )
            """)
            rows = self._acknowledgement_rows(conn, operation, receipt_digest)
            rejected = self._sim_receipt_conflicted(conn, receipt_digest)
            # F-R1: an uncertain reference is a binding too. The digest kept
            # for another attempt, or a different (or conflicted) reference
            # kept for this one, makes the receipt non-exclusive.
            uncertain = []
            if self._table(conn, "sim_uncertain_receipts"):
                uncertain = [r for r in conn.execute(
                    "SELECT operation, receipt_digest FROM sim_uncertain_receipts "
                    "WHERE scope=? AND (operation=? OR receipt_digest=?)",
                    (self.scope, operation, receipt_digest)) if tuple(r) != (operation, receipt_digest)]
                rejected = rejected or bool(uncertain)
            if not rows and not rejected:
                conn.execute(
                    "INSERT INTO sim_acknowledgements(operation,scope,receipt_digest) VALUES(?,?,?)",
                    (operation, self.scope, receipt_digest),
                )
                return True
            if rows == [(operation, receipt_digest, 0)] and not rejected:
                return True
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sim_receipt_conflicts (
                    scope TEXT NOT NULL, receipt_digest TEXT NOT NULL,
                    PRIMARY KEY(scope, receipt_digest)
                )
            """)
            for digest in {receipt_digest} | {r[1] for r in uncertain if r[1] is not None}:
                conn.execute(
                    "INSERT INTO sim_receipt_conflicts VALUES(?,?) ON CONFLICT DO NOTHING",
                    (self.scope, digest),
                )
            conn.execute(
                """UPDATE sim_acknowledgements SET conflicted=1
                   WHERE scope=? AND (operation=? OR receipt_digest=?)""",
                (self.scope, operation, receipt_digest),
            )
            conn.execute(
                """INSERT INTO sim_acknowledgements(operation,scope,conflicted) VALUES(?,?,1)
                   ON CONFLICT(operation) DO NOTHING""",
                (operation, self.scope),
            )
        return False

    def sim_acknowledgement_consistent(self, operation, receipt_digest):
        """Check the durable binding, allowing pre-index records when no conflict is known."""
        match(OP, operation)
        match(HEX, receipt_digest)
        with self.connect(write=False) as conn:
            conn.execute("BEGIN")
            if inspection_only(conn) or self._sim_receipt_conflicted(conn, receipt_digest):
                return False
            rows = self._acknowledgement_rows(conn, operation, receipt_digest)
        return not rows or rows == [(operation, receipt_digest, 0)]

    # 102-B: durable reconciliation inputs. Tables are created lazily, like
    # sim_acknowledgements: a journal without them simply has no such inputs.
    @staticmethod
    def _ensure_reconciliation_tables(conn):
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sim_uncertain_receipts (
                operation TEXT PRIMARY KEY NOT NULL REFERENCES operations(id),
                scope TEXT NOT NULL, receipt_digest TEXT,
                UNIQUE(scope, receipt_digest)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sim_accounting_before (
                operation TEXT PRIMARY KEY NOT NULL REFERENCES operations(id),
                scope TEXT NOT NULL, evidence_ref TEXT NOT NULL
            )
        """)

    @staticmethod
    def _table(conn, name):
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                            (name,)).fetchone() is not None

    def record_sim_uncertain_receipt(self, operation, intent_hash, receipt_digest):
        """Keep a provider trade reference seen in a response that was not accepted.

        The attempt stays ESITO INCERTO. The reference is a lookup key for a
        later read-only reconciliation, never a receipt, a fill or a retry
        permit. A reference that is not exclusive to this attempt is refused.
        """
        match(OP, operation)
        match(HEX, intent_hash)
        match(HEX, receipt_digest)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            events = self._events(conn, operation)
            if len(events) != 2 or events[0][3] != intent_hash:
                raise JournalDenied("SIM reference does not match an unresolved attempt")
            self._ensure_reconciliation_tables(conn)
            rows = conn.execute(
                "SELECT operation, receipt_digest FROM sim_uncertain_receipts "
                "WHERE scope=? AND (operation=? OR receipt_digest=?)",
                (self.scope, operation, receipt_digest)).fetchall()
            if self._table(conn, "sim_acknowledgements"):
                rows += [("ack:" + str(r[0]), r[1]) for r in conn.execute(
                    "SELECT operation, receipt_digest FROM sim_acknowledgements "
                    "WHERE scope=? AND (receipt_digest=? OR operation=?) "
                    "AND NOT (operation=? AND receipt_digest IS ?)",
                    (self.scope, receipt_digest, operation, operation, receipt_digest))]
            rejected = self._sim_receipt_conflicted(conn, receipt_digest)
            if not rows and not rejected:
                conn.execute("INSERT INTO sim_uncertain_receipts VALUES(?,?,?)",
                             (operation, self.scope, receipt_digest))
                return True
            if rows == [(operation, receipt_digest)] and not rejected:
                return True
            # Shared or changed reference: persist the conflict for every digest
            # involved and leave this attempt with a conflicted (NULL) marker,
            # so no attempt that names it can be confirmed from history.
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sim_receipt_conflicts (
                    scope TEXT NOT NULL, receipt_digest TEXT NOT NULL,
                    PRIMARY KEY(scope, receipt_digest)
                )
            """)
            for digest in {receipt_digest} | {r[1] for r in rows if r[1] is not None}:
                conn.execute("INSERT INTO sim_receipt_conflicts VALUES(?,?) ON CONFLICT DO NOTHING",
                             (self.scope, digest))
            conn.execute("""INSERT INTO sim_uncertain_receipts VALUES(?,?,NULL)
                            ON CONFLICT(operation) DO UPDATE SET receipt_digest=NULL""",
                         (operation, self.scope))
        return False

    def record_sim_accounting_before(self, operation, intent_hash, evidence_ref):
        """Bind the private pre-claim accounting observation to a prepared attempt."""
        match(OP, operation)
        match(HEX, intent_hash)
        if type(evidence_ref) is not str or not re.fullmatch(r"sha256:[0-9a-f]{64}", evidence_ref):
            raise JournalDenied("Invalid SIM accounting reference")
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            events = self._events(conn, operation)
            if len(events) != 1 or events[0][3] != intent_hash:
                raise JournalDenied("SIM accounting reference requires a prepared attempt")
            self._ensure_reconciliation_tables(conn)
            row = conn.execute("SELECT evidence_ref FROM sim_accounting_before WHERE operation=? AND scope=?",
                               (operation, self.scope)).fetchone()
            if row is None:
                conn.execute("INSERT INTO sim_accounting_before VALUES(?,?,?)",
                             (operation, self.scope, evidence_ref))
            elif row != (evidence_ref,):
                raise JournalDenied("SIM accounting reference conflict")

    def _sim_reference(self, conn, operation):
        """The exclusive provider reference of one attempt, read inside conn's transaction."""
        ack = unc = None
        if self._table(conn, "sim_acknowledgements"):
            ack = conn.execute("SELECT receipt_digest, conflicted FROM sim_acknowledgements "
                               "WHERE operation=? AND scope=?", (operation, self.scope)).fetchone()
        if self._table(conn, "sim_uncertain_receipts"):
            unc = conn.execute("SELECT receipt_digest FROM sim_uncertain_receipts "
                               "WHERE operation=? AND scope=?", (operation, self.scope)).fetchone()

        def exclusive(digest):
            if self._sim_receipt_conflicted(conn, digest):
                return False
            owners = set()
            if self._table(conn, "sim_acknowledgements"):
                owners |= {r[0] for r in conn.execute(
                    "SELECT operation FROM sim_acknowledgements WHERE scope=? AND receipt_digest=?",
                    (self.scope, digest))}
            if self._table(conn, "sim_uncertain_receipts"):
                owners |= {r[0] for r in conn.execute(
                    "SELECT operation FROM sim_uncertain_receipts WHERE scope=? AND receipt_digest=?",
                    (self.scope, digest))}
            return owners == {operation}

        if ack is not None and (ack[1] or ack[0] is None):
            return ("CONFLICTED", None)
        if ack is not None:
            return ("ACKNOWLEDGED", ack[0]) if (
                exclusive(ack[0]) and (unc is None or unc[0] == ack[0])) else ("CONFLICTED", None)
        if unc is not None:
            return ("UNCERTAIN", unc[0]) if (
                unc[0] is not None and exclusive(unc[0])) else ("CONFLICTED", None)
        return (None, None)

    def confirm_sim_reconciliation(self, operation, intent_hash, reference, observation_hash):
        """Commit CONFIRMED only if the evaluated reference is still exclusive (N-R1).

        The exclusivity is re-read in the same write transaction as the
        append, so a conflict recorded between evaluation and commit makes
        the commit fail with SimReferenceChanged. An identical earlier
        confirmation is idempotent only while the reference is still exclusive
        (B1): a stale identical commit after a later conflict is refused with
        SimReferenceChanged, never reported as a success. Any other terminal
        event is a conflict.
        """
        match(OP, operation)
        match(HEX, intent_hash)
        match(HEX, observation_hash)
        if (type(reference) is not tuple or len(reference) != 2
                or reference[0] not in ("ACKNOWLEDGED", "UNCERTAIN")):
            raise JournalDenied("An exclusive SIM reference is required")
        match(HEX, reference[1])
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            events = self._events(conn, operation)
            if not events or events[0][3] != intent_hash:
                raise JournalDenied("Operation is outside the exact journal intent")
            if len(events) == 3 and tuple(events[2][:3]) == (2, "CONFIRMED", observation_hash):
                if self._sim_reference(conn, operation) != reference:
                    raise SimReferenceChanged("SIM reference is no longer exclusive")
                return
            if len(events) != 2 or events[1][1] != "AMBIGUOUS":
                raise JournalDenied("Checkpoint evidence conflict")
            if self._sim_reference(conn, operation) != reference:
                raise SimReferenceChanged("SIM reference is no longer exclusive")
            conn.execute("INSERT INTO operation_events VALUES(?,?,?,?)",
                         (operation, 2, "CONFIRMED", observation_hash))

    def sim_reconciliation_inputs(self, operation, intent_hash):
        """Read the durable inputs of one attempt in a single snapshot.

        reference is ("ACKNOWLEDGED"|"UNCERTAIN", digest), ("CONFLICTED", None)
        or (None, None). A digest bound to two attempts, in either table or in
        the conflict list, is CONFLICTED for every attempt that names it.
        """
        match(OP, operation)
        match(HEX, intent_hash)
        with self.connect(write=False) as conn:
            conn.execute("BEGIN")
            events = self._events(conn, operation)
            if not events or events[0][3] != intent_hash:
                raise JournalDenied("Operation is outside the exact journal intent")
            before = None
            if self._table(conn, "sim_accounting_before"):
                before = conn.execute("SELECT evidence_ref FROM sim_accounting_before "
                                      "WHERE operation=? AND scope=?", (operation, self.scope)).fetchone()
            reference = self._sim_reference(conn, operation)
        return {"checkpoint": tuple(events[-1][:2]), "evidence": events[-1][2],
                "reference": reference, "before_ref": before[0] if before else None}

    def sim_intent_checkpoint(self, op, attempt_hash):
        """Read a scoped, exact-intent checkpoint; absence is not PREPARED."""
        match(OP, op)
        match(HEX, attempt_hash)
        with self.connect(write=False) as conn:
            rows = self._events(conn, op)
        return rows[-1][:2] if rows and rows[0][3] == attempt_hash else None

    def inspect_sim_fixture_legs(self, legs, *, confirmed_observations=None):
        """Read fixture bindings, optionally requiring all exact terminal evidence."""
        if confirmed_observations is not None and type(confirmed_observations) is not dict:
            raise JournalDenied("Invalid fixture observation bindings")
        result = {}
        with self.connect(write=False) as conn:
            conn.execute("BEGIN")
            for key, op, intent, receipt in legs:
                key_hash = hashlib.sha256(match(KEY, key).encode("ascii")).hexdigest()
                match(OP, op)
                match(HEX, intent)
                row = conn.execute(
                    "SELECT request_hash FROM operations WHERE id=? AND scope=?",
                    (op, self.scope),
                ).fetchone()
                events = self._events(conn, op)
                if row != (key_hash,) or not events or events[0][3] != intent:
                    raise JournalDenied("Fixture leg is outside the exact journal intent")
                if receipt is not None:
                    match(HEX, receipt)
                    if (self._sim_receipt_conflicted(conn, receipt)
                            or self._acknowledgement_rows(conn, op, receipt) != [(op, receipt, 0)]):
                        raise JournalDenied("Fixture evidence lacks an exclusive journal receipt")
                if confirmed_observations is not None:
                    digest = match(HEX, confirmed_observations.get(key))
                    if receipt is None or tuple(events[-1][:3]) != (2, "CONFIRMED", digest):
                        raise JournalDenied("Fixture observation is not the committed confirmation")
                result[key] = events[-1][1]
        if confirmed_observations is not None and set(confirmed_observations) != set(result):
            raise JournalDenied("Unexpected fixture observation bindings")
        return result

    def has_sim_attempt(self, op, attempt_hash):
        """Check the durable intent/attempt binding without changing the state."""
        checkpoint = self.sim_intent_checkpoint(op, attempt_hash)
        return checkpoint is not None and checkpoint[0] >= 1

    def reconcile(self, op, *, verdict, observation_hash):
        """Commit a caller-verified read observation, never replay the action."""
        if verdict not in ("CONFIRMED", "REJECTED"):
            raise JournalDenied("A conclusive read observation is required")
        self._append(op, 2, verdict, observation_hash)

    def operation_status(self, operation_id):
        match(RECORD, operation_id)
        with self.connect(write=False) as conn:
            events = self._events(conn, operation_id)
        state, seq = "NOT_FOUND", None
        if events:
            seq, state = events[-1][:2]
        return {
            "status": state,
            "checkpoint": seq,
            "resolution": {"NOT_FOUND": "NONE", "PREPARED": "NO_DISPATCH",
                           "AMBIGUOUS": "RECONCILE_READ_ONLY_NO_RETRY",
                           "CONFIRMED": "RETURN_RECORDED_RESULT",
                           "REJECTED": "RETURN_RECORDED_RESULT"}[state],
        }
