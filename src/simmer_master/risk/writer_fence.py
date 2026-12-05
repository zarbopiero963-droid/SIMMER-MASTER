"""Transactional single writer for a local SIM reserve book.

A fence is not trading authority. No timer promotes a replacement writer.
This boundary covers the reserve book DB, not separate hosts or the order journal.
"""
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
from pathlib import Path
import re
import sqlite3
from secrets import token_hex


class FenceDenied(ValueError):
    """Ledger writer state cannot be proved."""


_LEDGER = re.compile(r"[A-Za-z0-9_-]{1,96}")
_TOKEN = re.compile(r"[a-f0-9]{64}")
_EPOCH_MAX = (1 << 63) - 1
_SCHEMA = """CREATE TABLE writer_fence (
 id INTEGER PRIMARY KEY CHECK(id=1), ledger TEXT NOT NULL,
 epoch INTEGER NOT NULL CHECK(epoch>=0), writer TEXT
)"""


@dataclass(frozen=True)
class Writer:
    ledger: str
    epoch: int
    nonce: str = field(repr=False)


def _token(owner):
    if (type(owner) is not Writer or type(owner.ledger) is not str or not _LEDGER.fullmatch(owner.ledger)
            or type(owner.nonce) is not str or not _TOKEN.fullmatch(owner.nonce)
            or type(owner.epoch) is not int or not 1<=owner.epoch<=_EPOCH_MAX):
        raise FenceDenied("Invalid ledger writer credential")
    return sha256(owner.nonce.encode("ascii")).hexdigest()


def _status(db):
    kind=db.execute("SELECT type FROM sqlite_master WHERE name='writer_fence'").fetchone()
    if kind is None:
        return None
    if kind!=("table",):
        raise FenceDenied("Ledger writer table is invalid")
    state=db.execute("SELECT ledger,epoch,writer FROM writer_fence WHERE id=1").fetchone()
    if (state is None or type(state[1]) is not int or not 0<=state[1]<=_EPOCH_MAX
            or type(state[0]) is not str or not _LEDGER.fullmatch(state[0])
            or state[2] is not None and (type(state[2]) is not str or not _TOKEN.fullmatch(state[2]))):
        raise FenceDenied("Ledger writer state is invalid")
    return state


def require_writer(db, owner):
    """Call only inside the same transaction that will write accounting rows."""
    state=_status(db)
    if state is None and owner is None:
        return  # Historical, unfenced SIM fixtures remain readable/usable.
    digest=_token(owner)
    if state is None or state[:2]!=(owner.ledger,owner.epoch) or state[2] is None or not compare_digest(state[2],digest):
        raise FenceDenied("Ledger writer credential is inactive")


@contextmanager
def _edit(path):
    path=Path(path).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=rw",uri=True,timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def _paused_and_clear(db):
    if (db.execute("SELECT halt FROM config WHERE id=1").fetchone()!=(1,)
            or db.execute("SELECT 1 FROM holds WHERE state IN ('held','ambiguous') LIMIT 1").fetchone()):
        raise FenceDenied("Ledger must be paused with no held or ambiguous reservations")


def acquire(path, ledger):
    """Claim an idle book; never steal or expire an existing owner."""
    if type(ledger) is not str or not _LEDGER.fullmatch(ledger):
        raise FenceDenied("Invalid ledger identifier")
    with _edit(path) as db:
        _paused_and_clear(db)
        state=_status(db)
        if state is None:
            db.execute(_SCHEMA)
            db.execute("INSERT INTO writer_fence VALUES(1,?,0,NULL)",(ledger,))
            state=(ledger,0,None)
        bound, epoch, current=state
        if bound!=ledger or epoch==_EPOCH_MAX or current is not None:
            raise FenceDenied("Ledger is busy or bound to another identity")
        owner=Writer(ledger,epoch+1,token_hex(32))
        db.execute("UPDATE writer_fence SET epoch=?, writer=? WHERE id=1",(owner.epoch,_token(owner)))
        return owner


def release(path, owner):
    """Release a paused, cleared book; an abandoned token cannot promote itself."""
    _token(owner)
    with _edit(path) as db:
        require_writer(db,owner)
        _paused_and_clear(db)
        db.execute("UPDATE writer_fence SET writer=NULL WHERE id=1")
