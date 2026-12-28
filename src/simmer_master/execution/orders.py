"""Fixture SIM limit-order lifecycle. No upstream CLOB or funds mutation."""
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import json
import re
import time

from ..projections import fields, page, typed
from ..provider_http import ProviderError
from ..storage.journal import Journal

TIF = {"FAK":"take_partial_cancel_remainder", "FOK":"fill_all_or_cancel",
       "GTC":"rest_until_canceled", "GTD":"rest_until_expiration"}
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
_UNITS = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:[.][0-9]{1,6})?")
_SCALE = 1_000_000


def fail(code):
    raise ProviderError(code,"SIM fixture order could not be verified.")


def ident(x, rule=_ID):
    if type(x) is not str or not rule.fullmatch(x):
        fail("VALIDATION_ERROR")
    return x


def units(x, *, zero=False, upper=Decimal(500)):
    if type(x) is not str or not _UNITS.fullmatch(x):
        fail("VALIDATION_ERROR")
    d=Decimal(x)
    if d>upper or (d==0 and not zero):
        fail("VALIDATION_ERROR")
    return int(d*_SCALE)


def amount(n):
    s=format(Decimal(n)/_SCALE,"f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class Limit:
    market: str
    side: str
    action: str
    tif: str
    quantity: str
    price: str
    expires_at: int | None = None

    def checked(self,now):
        ident(self.market)
        if (self.side not in ("yes","no") or self.action not in ("buy","sell") or
                type(self.tif) is not str or self.tif not in TIF):
            fail("VALIDATION_ERROR")
        q = units(self.quantity)
        p = units(self.price,upper=Decimal(1))
        if self.tif=="GTD":
            if type(self.expires_at) is not int or not now<self.expires_at<=now+604800:
                fail("VALIDATION_ERROR")
        elif self.expires_at is not None:
            fail("VALIDATION_ERROR")
        return q,p


class FixtureOrders:
    """SQLite state plus compare-and-swap revision; fixture-only persistence."""
    def __init__(self,journal,*,clock=lambda:int(time.time())):
        if type(journal) is not Journal:
            raise ValueError("Scoped fixture journal required")
        self.journal,self.clock=journal,clock
        with journal.connect() as conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS fixture_orders (
              scope TEXT NOT NULL, ref TEXT NOT NULL, market TEXT NOT NULL,
              side TEXT NOT NULL, action TEXT NOT NULL, tif TEXT NOT NULL,
              requested INTEGER NOT NULL CHECK(requested>0), price INTEGER NOT NULL,
              filled INTEGER NOT NULL CHECK(filled>=0 AND filled<=requested),
              state TEXT NOT NULL CHECK(state IN ('open','filled','canceled','expired')),
              expires_at INTEGER, revision INTEGER NOT NULL, PRIMARY KEY(scope,ref)
            );
            CREATE TABLE IF NOT EXISTS fixture_order_commands (
              scope TEXT NOT NULL, command_hash TEXT NOT NULL, binding TEXT NOT NULL,
              result TEXT NOT NULL, PRIMARY KEY(scope,command_hash)
            );""")

    def _command(self,key,verb,params,apply):
        ident(key,_KEY)
        key_hash=fingerprint(key)
        binding=fingerprint([verb,params])
        with self.journal.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            found=conn.execute("""SELECT binding,result FROM fixture_order_commands
                                 WHERE scope=? AND command_hash=?""",(self.journal.scope,key_hash)).fetchone()
            if found:
                if found[0]!=binding:
                    fail("IDEMPOTENCY_CONFLICT")
                return json.loads(found[1])
            result=apply(conn)
            conn.execute("INSERT INTO fixture_order_commands VALUES(?,?,?,?)",
                         (self.journal.scope,key_hash,binding,json.dumps(result,sort_keys=True)))
        return result

    def _read(self,conn,ref):
        ident(ref)
        conn.row_factory=__import__("sqlite3").Row
        r=conn.execute("SELECT * FROM fixture_orders WHERE scope=? AND ref=?",
                       (self.journal.scope,ref)).fetchone()
        if r is None:
            fail("SCOPE_DENIED")
        return dict(r)

    @staticmethod
    def _public(r):
        return {k:v for k,v in r.items() if k!="scope"}

    def _create(self,conn,key,intent,available,quote,now):
        q,p=intent.checked(now)
        depth=units(available,zero=True)
        executable=units(quote,upper=Decimal(1))
        crosses = executable<=p if intent.action=="buy" else executable>=p
        fill=min(q,depth) if crosses else 0
        if intent.tif=="FOK" and fill<q:
            fill=0
        state="filled" if fill==q else "canceled" if intent.tif in ("FAK","FOK") else "open"
        ref="fixord_"+fingerprint([self.journal.scope,key])[:48]
        conn.execute("INSERT INTO fixture_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                     (self.journal.scope,ref,intent.market,intent.side,intent.action,intent.tif,
                      q,p,fill,state,intent.expires_at,0))
        return self._public(self._read(conn,ref))

    def submit(self,key,intent,*,available,quote):
        if type(intent) is not Limit:
            fail("VALIDATION_ERROR")
        return self._command(key,"submit",[intent.__dict__,available,quote],
                 lambda c:self._create(c,key,intent,available,quote,self.clock()))

    def _active(self,conn,ref,revision):
        row=self._read(conn,ref)
        if type(revision) is not int or row["revision"]!=revision or row["state"]!="open":
            fail("AMBIGUOUS_COMMIT")
        if row["expires_at"] is not None and row["expires_at"]<=self.clock():
            fail("POLICY_DENIED")
        return row

    def _set(self,conn,ref,revision,state,filled):
        n=conn.execute("""UPDATE fixture_orders SET state=?,filled=?,revision=revision+1
                           WHERE scope=? AND ref=? AND revision=?""",
                       (state,filled,self.journal.scope,ref,revision)).rowcount
        if n!=1:
            fail("AMBIGUOUS_COMMIT")
        return self._public(self._read(conn,ref))

    def fill(self,key,ref,revision,*,qty,price):
        def apply(c):
            row=self._active(c,ref,revision)
            quantity=units(qty)
            p=units(price,upper=Decimal(1))
            new=row["filled"]+quantity
            if (new>row["requested"] or (row["action"]=="buy" and p>row["price"])
                    or (row["action"]=="sell" and p<row["price"])):
                fail("POLICY_DENIED")
            return self._set(c,ref,revision,"filled" if new==row["requested"] else "open",new)
        return self._command(key,"fill",[ref,revision,qty,price],apply)

    def cancel(self,key,ref,revision):
        def apply(c):
            row=self._active(c,ref,revision)
            return self._set(c,ref,revision,"canceled",row["filled"])
        return self._command(key,"cancel",[ref,revision],apply)

    def replace(self,key,ref,revision,intent,*,available,quote):
        if type(intent) is not Limit:
            fail("VALIDATION_ERROR")
        def apply(c):
            old=self._active(c,ref,revision)
            if (intent.market,intent.side,intent.action)!=(old["market"],old["side"],old["action"]):
                fail("SCOPE_DENIED")
            now=self.clock()
            q,_=intent.checked(now)
            if q>old["requested"]-old["filled"]:
                fail("POLICY_DENIED")
            self._set(c,ref,revision,"canceled",old["filled"])
            return self._create(c,key,intent,available,quote,now)
        # One local transaction. Not an upstream cancel/replace or atomicity guarantee.
        return self._command(key,"replace",[ref,revision,intent.__dict__,available,quote],apply)

    def expire(self):
        with self.journal.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            return conn.execute("""UPDATE fixture_orders SET state='expired',revision=revision+1
                  WHERE scope=? AND state='open' AND expires_at<=?""",
                  (self.journal.scope,self.clock())).rowcount

    def open(self):
        self.expire()
        with self.journal.connect(write=False) as conn:
            rows=conn.execute("""SELECT ref,market,side,action,tif,requested,filled,revision FROM fixture_orders
                        WHERE scope=? AND state='open' ORDER BY ref LIMIT 201""",(self.journal.scope,)).fetchall()
        records=[dict(record_id=ref,fields=fields(market_id=("string",market,None),
                    side=("string",side,None),action=("string",act,None),tif=("string",tif,None),
                    semantics=("string",TIF[tif],None),
                    remaining=("decimal",amount(q-f),"shares"),revision=("integer",rev,None)))
                 for ref,market,side,act,tif,q,f,rev in rows[:200]]
        return typed("fixture-sim-order-book-v1",records,page(200,more=len(rows)>200))

    def cancel_preview(self,*,order_ref,venue,dry_run,idempotency_key):
        if venue!="sim" or type(dry_run) is not bool:
            fail("POLICY_DENIED")
        if not dry_run:
            fail("BLOCKED_PROVIDER_CONTRACT")
        ident(idempotency_key,_KEY)
        with self.journal.connect(write=False) as conn:
            row=self._read(conn,order_ref)
        if row["state"]!="open" or row["expires_at"] is not None and row["expires_at"]<=self.clock():
            fail("POLICY_DENIED")
        return preview_result(idempotency_key,[order_ref])

    @staticmethod
    def review_only(**_args):
        fail("POLICY_DENIED")


def preview_result(key, refs):
    return dict(currency="SIM",state="preview",request_key=key,
                receipt_ref=None,reconciliation="not_applicable",atomicity="not_asserted",
                legs=[dict(leg_ref=ref,state="preview",receipt_ref=None,
                           filled_shares=None,fill_price=None) for ref in refs])
