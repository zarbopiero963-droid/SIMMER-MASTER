"""Lossless logical snapshot of a paused reserve/strategy book.

The operation journal is a separate store. Bundle exports explicitly say
that the captures are independent and cannot authorize a writer handoff.
"""
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
import json

from simmer_master.risk.policy import RiskRefusal, identifier
from simmer_master.risk.writer_fence import _LEDGER

from . import portable_journal

FORMAT="simmer-accounting-inspection-v1"
MAX_BYTES=64*1024*1024
MAX_ROWS=100_000

@dataclass(frozen=True)
class Table:
    columns: tuple[str,...]
    order: str
    ddl: str
    width: str


TABLES={
    "config":Table(("id","cap","halt"),"id",
                   "id INTEGER PRIMARY KEY CHECK(id=1),cap BIGINT NOT NULL,halt INTEGER NOT NULL","iii"),
    "budgets":Table(("agent","strategy","cap"),"agent,strategy",
                    "agent TEXT NOT NULL,strategy TEXT NOT NULL,cap BIGINT NOT NULL,PRIMARY KEY(agent,strategy)","ssi"),
    "holds":Table(("intent","agent","strategy","amount","state"),"intent",
                  "intent TEXT PRIMARY KEY,agent TEXT NOT NULL,strategy TEXT NOT NULL,amount BIGINT NOT NULL,state TEXT NOT NULL","sssis"),
    "job_policy":Table(("id","wallet_rpm","agent_rpm","strategy_rpm","watermark"),"id",
                       "id INTEGER PRIMARY KEY CHECK(id=1),wallet_rpm INTEGER NOT NULL,agent_rpm INTEGER NOT NULL,strategy_rpm INTEGER NOT NULL,watermark BIGINT NOT NULL","iiiii"),
    "actor_flags":Table(("agent","enabled"),"agent","agent TEXT PRIMARY KEY,enabled INTEGER NOT NULL","si"),
    "strategy_jobs":Table(("intent","agent","strategy","submit_sec","body"),"intent",
                          "intent TEXT PRIMARY KEY,agent TEXT NOT NULL,strategy TEXT NOT NULL,submit_sec BIGINT NOT NULL,body TEXT NOT NULL","sssis"),
    "sim_settlements":Table(("intent","receipt","returned"),"intent",
                            "intent TEXT PRIMARY KEY,receipt TEXT UNIQUE NOT NULL,returned BIGINT NOT NULL","ssi"),
    "managed_book":Table(("id","tenant","ledger","plan","roster_hash"),"id",
                         "id INTEGER PRIMARY KEY CHECK(id=1),tenant TEXT NOT NULL,ledger TEXT NOT NULL,plan TEXT NOT NULL,roster_hash TEXT NOT NULL","issss"),
}
MAX_INT=10**15
HEX=set("0123456789abcdef")


def _digest(value):
    return type(value) is str and len(value)==64 and set(value)<=HEX


def _bytes(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False).encode("ascii")


def _validate(tables):
    if type(tables) is not dict or set(tables)!=TABLES.keys():
        raise RiskRefusal("Portable accounting table inventory mismatch")
    for name,spec in TABLES.items():
        rows=tables[name]
        if type(rows) is not list or len(rows)>MAX_ROWS:
            raise RiskRefusal("Portable accounting table capacity exceeded")
        keys=[]
        nk=2 if name=="budgets" else 1
        for row in rows:
            if type(row) is not list or len(row)!=len(spec.width):
                raise RiskRefusal("Invalid portable accounting row")
            for value,kind in zip(row,spec.width):
                if kind=="i":
                    ok=type(value) is int and 0<=value<=MAX_INT
                else:
                    ok=type(value) is str and (value=="" if name=="budgets" else False)
                    if not ok:
                        ok=bool(identifier(value))
                if not ok:
                    raise RiskRefusal("Invalid portable accounting value")
            keys.append(tuple(row[:nk]))
        if keys!=sorted(keys) or len(keys)!=len(set(keys)):
            raise RiskRefusal("Noncanonical or duplicate portable accounting rows")
    cfg=tables["config"]
    pol=tables["job_policy"]
    if len(cfg)!=1 or cfg[0][0]!=1 or not 1<=cfg[0][1]<=10**12 or cfg[0][2]!=1:
        raise RiskRefusal("Portable source book must be paused")
    if len(pol)!=1 or pol[0][0]!=1 or not 1<=pol[0][3]<=pol[0][2]<=pol[0][1]<=600:
        raise RiskRefusal("Invalid job policy")
    total_cap=cfg[0][1]
    budgets={(a,s):cap for a,s,cap in tables["budgets"]}
    if any(not 1<=cap<=total_cap or s and cap>budgets.get((a,""),0) for (a,s),cap in budgets.items()):
        raise RiskRefusal("Invalid portable budget")
    allocated={}
    total=0
    holds={r[0]:r for r in tables["holds"]}
    for _,a,s,amount,state in tables["holds"]:
        if (not s or (a,s) not in budgets or not 1<=amount<=10**12
                or state not in {"held","ambiguous","debited","rejected"}):
            raise RiskRefusal("Invalid reservation")
        if state!="rejected":
            total+=amount
            for key in ((a,s),(a,"")):
                allocated[key]=allocated.get(key,0)+amount
    if total>total_cap or any(amount>budgets.get(key,0) for key,amount in allocated.items()):
        raise RiskRefusal("Invalid reservation allocation")
    for agent, enabled in tables["actor_flags"]:
        if (agent,"") not in budgets or enabled not in {0,1}:
            raise RiskRefusal("Invalid actor flag")
    jobs={}
    for intent,agent,strategy,epoch,digest in tables["strategy_jobs"]:
        if (intent not in holds or holds[intent][1:3]!=[agent,strategy]
                or not 1<=epoch<=4_102_444_800 or epoch>pol[0][4] or not _digest(digest)):
            raise RiskRefusal("Invalid strategy intent")
        jobs[intent]=True
    seen=set()
    for intent,receipt,returned in tables["sim_settlements"]:
        if (intent not in jobs or holds[intent][-1]!="debited" or not _digest(receipt)
                or receipt in seen or returned>10**12):
            raise RiskRefusal("Invalid or duplicate settlement receipt")
        seen.add(receipt)
    scope=tables["managed_book"]
    if (len(scope)>1 or scope and (scope[0][0]!=1 or scope[0][3] not in {"free","pro","elite"} or not _digest(scope[0][4]))):
        raise RiskRefusal("Invalid managed-wallet scope")


def read_tables(db):
    result={}
    for name,spec in TABLES.items():
        # Both identifiers come exclusively from the closed schema above.
        cursor=db.execute(f"SELECT {','.join(spec.columns)} FROM {name} LIMIT ?",(MAX_ROWS+1,))
        rows=[list(row) for row in cursor.fetchall()]
        # Do not let PostgreSQL locale versus SQLite collation change the bytes.
        result[name]=sorted(rows,key=lambda row:row[:2] if name=="budgets" else row[:1])
    _validate(result)
    return result


def capture(book, *, ledger, journal, journal_scope):
    """Export a paused book; read the separate operation journal without changing it."""
    if type(ledger) is not str or not _LEDGER.fullmatch(ledger) or getattr(book,"_writer",None) is None:
        raise RiskRefusal("Fenced ledger identity required")
    if book._writer.ledger!=ledger:
        raise RiskRefusal("Ledger writer scope mismatch")
    with book._write() as db:
        accounting=read_tables(db)
        raw,digest=portable_journal.capture_sqlite(journal)
        portable_journal.checked_image(raw,digest,journal_scope)
    obj={"format":FORMAT,"ledger":ledger,"accounting":accounting,
         "journal":raw.decode("ascii"),"journal_sha256":digest,"atomic_handoff":False}
    payload=_bytes(obj)
    if len(payload)>MAX_BYTES:
        raise RiskRefusal("Portable accounting size exceeded")
    return payload,sha256(payload).hexdigest()


def validate(raw,digest,*,ledger,journal_scope):
    if (type(raw) is not bytes or len(raw)>MAX_BYTES or not _digest(digest)
            or not compare_digest(sha256(raw).hexdigest(),digest)
            or type(ledger) is not str or not _LEDGER.fullmatch(ledger)):
        raise RiskRefusal("Invalid portable accounting digest or ledger")
    try:
        bundle=json.loads(raw.decode("ascii"),object_pairs_hook=portable_journal._unique_pairs)
        if (type(bundle) is not dict or set(bundle)!={"format","ledger","accounting","journal","journal_sha256","atomic_handoff"}
                or bundle["format"]!=FORMAT or bundle["ledger"]!=ledger or bundle["atomic_handoff"] is not False
                or _bytes(bundle)!=raw or type(bundle["journal"]) is not str):
            raise RiskRefusal("Invalid portable accounting envelope")
        _validate(bundle["accounting"])
        portable_journal.checked_image(bundle["journal"].encode("ascii"),bundle["journal_sha256"],journal_scope)
    except (ValueError,TypeError,UnicodeError,RecursionError) as err:
        if isinstance(err,RiskRefusal):
            raise
        raise RiskRefusal("Invalid portable accounting bytes or journal") from None
    return bundle
