"""Owner-local revocable capabilities for non-executable M1 drafts only.

No network, provider credentials, order permissions, trading grant or MCP admin
surface. Draft mutations and revocation serialize on the same SQLite database.
"""
from dataclasses import dataclass
import json
from threading import Lock
from time import time

from .strategy_drafts import DraftError, DraftStore, _id

_PERMISSIONS=frozenset({'read','edit','confirm'})


def _seconds(v):
    if type(v) is not int or not 0<=v<2**53:
        raise DraftError('Invalid local access timestamp')
    return v


def _now(clock):
    try:
        v=clock()
        if type(v) not in (int,float) or not 0<=v<2**53:
            raise ValueError()
        return _seconds(int(v))
    except (ValueError,TypeError,OverflowError) as exc:
        raise DraftError('Local access clock unavailable') from exc


class DraftAccessClock:
    """Process-local fail-closed clock shared by the read/edit/confirm guards."""
    def __init__(self,source=time):
        if not callable(source): raise DraftError('Invalid draft access clock')
        self.source=source;self.high=None;self.failed=False;self.lock=Lock()

    def __call__(self):
        with self.lock:
            if self.failed: raise DraftError('Local access clock uncertain')
            value=_now(self.source)
            if self.high is not None and value < self.high:
                self.failed=True
                raise DraftError('Local access clock regressed')
            self.high=value
            return value


@dataclass(frozen=True)
class DraftAccessGuard:
    client: str
    grant: str
    write_permission: str | None = None
    clock: object = time

    def __post_init__(self):
        _id(self.client);_id(self.grant)
        if self.write_permission not in (None,'edit','confirm') or not callable(self.clock):
            raise DraftError('Invalid local draft access guard')
        if type(self.clock) is not DraftAccessClock:
            object.__setattr__(self,'clock',DraftAccessClock(self.clock))

    def check(self,db,scope,*,write):
        purpose=self.write_permission if write else 'read'
        if purpose is None:
            raise DraftError('Draft write permission denied')
        row=db.execute('SELECT client,permissions,issued,expires,revoked FROM m1_draft_access_v1 WHERE scope=? AND grant_id=?',(scope,self.grant)).fetchone()
        if row is None:
            raise DraftError('Draft access unavailable')
        client,raw,issued,expires,revoked=row
        now=_now(self.clock)
        if client!=self.client or revoked!=0 or not _seconds(issued)<=now<_seconds(expires):
            raise DraftError('Draft access denied or expired')
        try:
            permissions=json.loads(raw)
        except (ValueError,TypeError) as exc:
            raise DraftError('Draft access invalid') from exc
        if (type(permissions) is not list or any(type(p) is not str for p in permissions)
                or permissions!=sorted(set(permissions)) or not set(permissions)<=_PERMISSIONS
                or 'read' not in permissions or 'confirm' in permissions and 'edit' not in permissions
                or purpose not in permissions):
            raise DraftError('Draft access permission denied')


class DraftAccessAdmin:
    """Trusted local owner operation; never exposed through M1 tools."""
    def __init__(self,store,*,clock=time):
        if type(store) is not DraftStore or store.read_only or store.access_guard is not None or not callable(clock):
            raise DraftError('Owner-local unguarded draft store required for access administration')
        self.store=store;self.clock=clock
        with store._tx(write=True) as db:
            db.execute('CREATE TABLE IF NOT EXISTS m1_draft_event_v1 (scope TEXT NOT NULL, seq INTEGER NOT NULL, draft TEXT NOT NULL, revision INTEGER NOT NULL, kind TEXT NOT NULL, recorded_at TEXT NOT NULL, PRIMARY KEY(scope,seq), UNIQUE(scope,draft,revision,kind))')
            db.execute('CREATE TABLE IF NOT EXISTS m1_draft_access_v1 (scope TEXT NOT NULL, grant_id TEXT NOT NULL, client TEXT NOT NULL, permissions TEXT NOT NULL, issued INTEGER NOT NULL, expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1)), revoked_at INTEGER, PRIMARY KEY(scope,grant_id))')

    def issue(self,*,client,grant,permissions,expires):
        _id(client);_id(grant);_seconds(expires)
        if type(permissions) is not tuple or any(type(x) is not str for x in permissions):
            raise DraftError('Explicit local draft permissions required')
        values=set(permissions)
        if not values<=_PERMISSIONS or 'read' not in values or 'confirm' in values and 'edit' not in values:
            raise DraftError('Invalid local draft permissions')
        with self.store._tx(write=True) as db:
            now=_now(self.clock)
            if now>=expires:
                raise DraftError('Cannot issue expired draft access')
            key=(self.store._scope,grant)
            if db.execute('SELECT 1 FROM m1_draft_access_v1 WHERE scope=? AND grant_id=?',key).fetchone():
                raise DraftError('Draft access grant ID cannot be reused')
            db.execute('INSERT INTO m1_draft_access_v1 VALUES (?,?,?,?,?,?,0,NULL)',(*key,client,json.dumps(sorted(values),separators=(',',':')),now,expires))

    def revoke(self,grant):
        _id(grant)
        with self.store._tx(write=True) as db:
            row=db.execute('SELECT issued FROM m1_draft_access_v1 WHERE scope=? AND grant_id=? AND revoked=0',(self.store._scope,grant)).fetchone()
            if row is None:
                return False
            try:
                at=_now(self.clock)
                if at<row[0]: at=None
            except DraftError:
                at=None
            db.execute('UPDATE m1_draft_access_v1 SET revoked=1,revoked_at=? WHERE scope=? AND grant_id=?',(at,self.store._scope,grant))
            return True

    def audit(self):
        with self.store._tx() as db:
            rows=db.execute('SELECT grant_id,client,permissions,issued,expires,revoked,revoked_at FROM m1_draft_access_v1 WHERE scope=? ORDER BY grant_id',(self.store._scope,)).fetchall()
        return [{'grant':g,'client':c,'permissions':json.loads(p),'issued':i,'expires':e,'revoked':bool(r),'revoked_at':a} for g,c,p,i,e,r,a in rows]
