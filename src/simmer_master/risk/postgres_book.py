"""Optional PostgreSQL persistence for the existing SIM accounting engine.

A database is dedicated to one ledger. The caller supplies an approved
psycopg 3 connection factory; this module never obtains credentials, opens
a provider session, or enables order dispatch.
"""
from contextlib import contextmanager, closing
from decimal import Decimal
from hmac import compare_digest
from secrets import token_hex

from .policy import ReserveBook, RiskRefusal, cents
from .writer_fence import Writer, _LEDGER, _TOKEN, _EPOCH_MAX, _token, FenceDenied


class _Rows:
    def __init__(self, cursor):
        self.cursor=cursor

    @staticmethod
    def _row(row):
        # PostgreSQL SUM(bigint) is numeric. Domain quantities are integral SIM cents.
        if row is None:
            return None
        result=[]
        for value in row:
            if type(value) is Decimal:
                if not value.is_finite() or value!=value.to_integral_value():
                    raise RiskRefusal("Nonintegral ledger aggregate")
                value=int(value)
            result.append(value)
        return tuple(result)

    def fetchone(self):
        return self._row(self.cursor.fetchone())

    def fetchall(self):
        return [self._row(row) for row in self.cursor.fetchall()]


class _Transaction:
    def __init__(self, conn):
        self.conn=conn

    def execute(self, query, params=()):
        # Only internal SQL templates reach this adapter. Data is always bound separately.
        return _Rows(self.conn.execute(query.replace("?","%s"),tuple(params)))


@contextmanager
def _tx(connect, *, bootstrap=False,readonly=False):
    with closing(connect()) as conn:
        # A caller-open transaction would turn this into a savepoint. Refuse it.
        if conn.info.transaction_status != 0:
            raise RiskRefusal("A fresh idle PostgreSQL connection is required")
        with conn.transaction():
            db=_Transaction(conn)
            if readonly:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            db.execute("SET LOCAL lock_timeout = '5s'")
            db.execute("SET LOCAL statement_timeout = '10s'")
            if bootstrap:
                db.execute("SET LOCAL search_path = pg_catalog")
                db.execute("SELECT pg_advisory_xact_lock(763451752332205390)")
                db.execute("CREATE SCHEMA IF NOT EXISTS simmer_ledger")
            db.execute("SET LOCAL search_path = simmer_ledger, pg_catalog")
            yield db



def _require_active_schema(db):
    if db.execute("SELECT pg_catalog.to_regclass('simmer_ledger.migration_quarantine')").fetchone()!=(None,):
        raise RiskRefusal("Restored ledger is quarantined for inspection")

def _state(db):
    row=db.execute("SELECT ledger,epoch,writer FROM writer_fence WHERE id=1 FOR UPDATE").fetchone()
    if (row is None or type(row[0]) is not str or not _LEDGER.fullmatch(row[0])
            or type(row[1]) is not int or not 0<=row[1]<=_EPOCH_MAX
            or row[2] is not None and (type(row[2]) is not str or not _TOKEN.fullmatch(row[2]))):
        raise RiskRefusal("Ledger writer state is invalid")
    return row


def _require(db, owner):
    _require_active_schema(db)
    try:
        token=_token(owner)
    except FenceDenied:
        raise RiskRefusal("No active PostgreSQL ledger writer") from None
    ledger,epoch,writer=_state(db)
    if (ledger,epoch)!=(owner.ledger,owner.epoch) or writer is None or not compare_digest(writer,token):
        raise RiskRefusal("No active PostgreSQL ledger writer")


def acquire_postgres(connect, ledger, cap):
    """Claim an idle paused book without lease expiry or automatic takeover."""
    cents(cap)
    if type(ledger) is not str or not _LEDGER.fullmatch(ledger):
        raise RiskRefusal("Invalid ledger identifier")
    with _tx(connect,bootstrap=True) as db:
        _require_active_schema(db)
        db.execute("""CREATE TABLE IF NOT EXISTS writer_fence(
          id INTEGER PRIMARY KEY CHECK(id=1),ledger TEXT NOT NULL,
          epoch BIGINT NOT NULL CHECK(epoch>=0),writer TEXT)""")
        db.execute("INSERT INTO writer_fence VALUES(1,?,0,NULL) ON CONFLICT(id) DO NOTHING",(ledger,))
        bound,epoch,active=_state(db)
        if bound!=ledger or epoch==_EPOCH_MAX or active is not None:
            raise RiskRefusal("Ledger is busy or bound to another identity")
        # Provisioning and ownership are atomic; do not leave a fence claimed on bad cap.
        db.execute("CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY CHECK(id=1),cap BIGINT NOT NULL,halt INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS holds(intent TEXT PRIMARY KEY,agent TEXT NOT NULL,strategy TEXT NOT NULL,amount BIGINT NOT NULL,state TEXT NOT NULL CHECK(state IN ('held','ambiguous','debited','rejected')))")
        db.execute("INSERT INTO config VALUES(1,?,1) ON CONFLICT(id) DO NOTHING",(cap,))
        if (db.execute("SELECT cap,halt FROM config WHERE id=1").fetchone()!=(cap,1)
                or db.execute("SELECT 1 FROM holds WHERE state IN ('held','ambiguous') LIMIT 1").fetchone()):
            raise RiskRefusal("Ledger must be paused with no held or ambiguous reservations")
        owner=Writer(ledger,epoch+1,token_hex(32))
        db.execute("UPDATE writer_fence SET epoch=?, writer=? WHERE id=1",(owner.epoch,_token(owner)))
        return owner


def release_postgres(connect, owner):
    with _tx(connect) as db:
        _require(db,owner)
        if (db.execute("SELECT halt FROM config WHERE id=1").fetchone()!=(1,)
                or db.execute("SELECT 1 FROM holds WHERE state IN ('held','ambiguous') LIMIT 1").fetchone()):
            raise RiskRefusal("Ledger must be paused with no held or ambiguous reservations")
        db.execute("UPDATE writer_fence SET writer=NULL WHERE id=1")


class PostgresReserveBook(ReserveBook):
    """Same reserve/budget logic and projection on a PostgreSQL transaction."""
    def __init__(self, connect, cap, *, writer):
        self._connect=connect
        self._writer=writer
        self._initialize(cap)

    @contextmanager
    def _write(self):
        with _tx(self._connect) as db:
            _require(db,self._writer)
            yield db
