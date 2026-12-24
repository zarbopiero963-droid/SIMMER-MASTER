"""Owner-scoped Toronto order observation, GET only. No signing or order writes.

Four official Orders:read routes. A not-found or omitted order is unknown,
never proof of cancellation, fill, or final history. Provider values remain
observations, not dispatch instructions or ledger effects.
"""
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
import json
from math import isfinite
import re
import secrets
from time import monotonic

from .ledger import Account,MAX_UNITS
from .sx_v3_read import TORONTO,ORIGIN,MAX_RESPONSE_BYTES
from .sx_safe import TORONTO_CHAIN_ID

ORDERS_READ='ORDERS_READ'
_HEX=r'0x[0-9a-fA-F]{64}'
_ADDRESS=r'0x[0-9a-fA-F]{40}'
_CLIENT=r'[A-Za-z0-9_-]{1,64}'
_CURSOR=r'[A-Za-z0-9_-]{24}'
_FINAL={'FILLED','USER_REQUESTED','EXPIRED','NO_LIQUIDITY','INSUFFICIENT_BALANCE','EVENT_LIFECYCLE','MARKET_HALTED','HEARTBEAT_TIMEOUT','POST_ONLY_WOULD_CROSS','SYSTEM'}


def _match(v,pattern):
    return type(v) is str and re.fullmatch(pattern,v) is not None


def _text(v,maximum,minimum=1):
    # A lone surrogate cannot leave as UTF-8: refuse it before a page is cached.
    if type(v) is not str or not minimum<=len(v)<=maximum or any(ord(c)<32 or ord(c)==127 or 0xd800<=ord(c)<=0xdfff for c in v):
        raise ValueError('SX_ORDER_INVALID_VALUE')
    return v


def _amount(v,limit):
    if not _match(v,r'[0-9]{1,21}') or not 0<=int(v)<=limit:
        raise ValueError('SX_ORDER_INVALID_AMOUNT')
    return int(v)


def _instant(v):
    try:
        if type(v) is not str or 'T' not in v or len(v)>40:
            raise ValueError()
        d=datetime.fromisoformat(v.replace('Z','+00:00'))
        if d.utcoffset() is None: raise ValueError()
        return d
    except (ValueError,TypeError,OverflowError):
        raise ValueError('SX_ORDER_INVALID_TIME') from None


def _unique(items):
    d=dict(items)
    if len(d)!=len(items): raise ValueError('SX_ORDER_DUPLICATE_FIELD')
    return d


@dataclass(frozen=True)
class OrdersReadBinding:
    account: Account
    chain_id: int
    scopes: frozenset

    def __post_init__(self):
        if (type(self.account) is not Account or self.account.profile!=TORONTO or
            type(self.chain_id) is not int or self.chain_id!=TORONTO_CHAIN_ID or
            not _match(self.account.account,_ADDRESS) or self.account.currency!='USDC' or
            type(self.scopes) is not frozenset or self.scopes!=frozenset({ORDERS_READ})):
            raise ValueError('SX_ORDER_INVALID_READ_BINDING')


def _project(binding,row):
    if type(row) is not dict or not _match(row.get('wallet'),_ADDRESS) or row['wallet'].lower()!=binding.account.account.lower():
        raise ValueError('SX_ORDER_SCOPE_MISMATCH')
    if not _match(row.get('userAddress'),_ADDRESS) or not _match(row.get('id'),_HEX) or not _match(row.get('marketHash'),_HEX):
        raise ValueError('SX_ORDER_INVALID_IDENTITY')
    status=row.get('status');reason=row.get('inactiveReason')
    if status not in ('PENDING','ACTIVE','INACTIVE') or (status!='INACTIVE' and reason is not None):
        raise ValueError('SX_ORDER_INVALID_STATUS')
    if reason is not None:
        _text(reason,128)
    total=_amount(row.get('totalBetSize'),MAX_UNITS);remaining=_amount(row.get('remainingSize'),MAX_UNITS)
    odds=_amount(row.get('percentageOdds'),10**20)
    if total<=0 or remaining>total or odds<=0 or odds>=10**20 or type(row.get('isBettingOutcomeOne')) is not bool:
        raise ValueError('SX_ORDER_INVALID_AMOUNT')
    created=_instant(row.get('createdAt'));updated=_instant(row.get('updatedAt'))
    expiry=row.get('expiry')
    if expiry is not None: _instant(expiry)
    expiry_state='VALUE' if expiry is not None else 'NULL' if 'expiry' in row else 'NOT_RETURNED'
    if updated<created: raise ValueError('SX_ORDER_INVALID_TIME')
    event=_text(row.get('eventId'),64,2)
    client=row.get('clientOrderId')
    if client is not None and not _match(client,_CLIENT): raise ValueError('SX_ORDER_INVALID_CLIENT_ID')
    # Do not expose wallet/user address, signature, raw response, or derive final
    # fill/settlement from the remaining amount. Unknown reasons remain unknown.
    return {'id':row['id'],'marketHash':row['marketHash'],'eventId':event,'clientOrderId':client,
            'isBettingOutcomeOne':row['isBettingOutcomeOne'],'percentageOdds':row['percentageOdds'],
            'totalBetSize':row['totalBetSize'],'remainingSize':row['remainingSize'],'status':status,
            'inactiveReason':reason if reason in _FINAL else None,
            'inactiveReasonState':'KNOWN' if reason in _FINAL else 'ABSENT' if reason is None else 'UNRECOGNIZED',
            'expiry':expiry,'expiryState':expiry_state,'createdAt':row['createdAt'],'updatedAt':row['updatedAt'],
            'settlement':'NOT_INFERRED','executable':False}


class TorontoOrdersRead:
    def __init__(self,binding,transport,*,source='ISOLATED_FIXTURE'):
        if type(binding) is not OrdersReadBinding or not callable(transport) or source not in ('ISOLATED_FIXTURE','TORONTO_HTTPS_GET'):
            raise ValueError('SX_ORDER_INVALID_READ_BINDING')
        self.binding=binding;self._transport=transport;self.source=source

    def _get(self,path,query):
        try: status,body=self._transport(ORIGIN+path,tuple(query))
        except Exception: raise ValueError('SX_ORDER_TRANSPORT_FAILED') from None
        if type(status) is not int: raise ValueError('SX_ORDER_INVALID_RESPONSE')
        if status==404: return None
        if status!=200:
            raise ValueError({400:'SX_ORDER_BAD_REQUEST',401:'SX_ORDER_UNAUTHENTICATED',403:'SX_ORDER_DENIED',429:'SX_ORDER_RATE_LIMIT',503:'SX_ORDER_UNAVAILABLE'}.get(status,'SX_ORDER_HTTP_ERROR'))
        if type(body) is not bytes or not 1<=len(body)<=MAX_RESPONSE_BYTES: raise ValueError('SX_ORDER_INVALID_RESPONSE')
        try: r=json.loads(body,object_pairs_hook=_unique,parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        except (ValueError,RecursionError): raise ValueError('SX_ORDER_INVALID_RESPONSE') from None
        if type(r) is not dict or r.get('status')!='success' or type(r.get('data')) is not dict: raise ValueError('SX_ORDER_INVALID_RESPONSE')
        return r['data']

    def _result(self,orders,*,coverage,missing=None,next_key=None):
        return {'source':self.source,'environment':'TORONTO','scope':'OWNER_ORDERS_READ','orders':orders,
                'coverage':coverage,'not_returned':missing or [],'next_key_internal':next_key,
                'settlement':'NOT_INFERRED','executable':False}

    def _single(self,path,predicate):
        d=self._get(path,())
        if d is None: return self._result([],coverage='NOT_RETURNED_UNKNOWN')
        o=_project(self.binding,d.get('order'))
        if not predicate(o): raise ValueError('SX_ORDER_LOOKUP_MISMATCH')
        return self._result([o],coverage='OWN_ORDER_OBSERVED')

    def by_id(self,order_id):
        if not _match(order_id,_HEX): raise ValueError('SX_ORDER_INVALID_ID')
        return self._single('/orders-v3/'+order_id,lambda o:o['id'].lower()==order_id.lower())

    def by_client_id(self,client_id):
        if not _match(client_id,_CLIENT): raise ValueError('SX_ORDER_INVALID_CLIENT_ID')
        return self._single('/orders-v3/client/'+client_id,lambda o:o['clientOrderId']==client_id)

    def batch(self,order_ids):
        if type(order_ids) is not list or not 1<=len(order_ids)<=100 or any(not _match(i,_HEX) for i in order_ids):
            raise ValueError('SX_ORDER_INVALID_ID_LIST')
        requested={i.lower() for i in order_ids}
        if len(requested)!=len(order_ids): raise ValueError('SX_ORDER_DUPLICATE_ID')
        d=self._get('/orders-v3/batch',[('orderIds',','.join(order_ids))])
        if d is None: return self._result([],coverage='NOT_RETURNED_UNKNOWN',missing=sorted(requested))
        orders=self._rows(d,len(order_ids));returned={o['id'].lower() for o in orders}
        if not returned<=requested: raise ValueError('SX_ORDER_LOOKUP_MISMATCH')
        return self._result(orders,coverage='PARTIAL_NOT_RETURNED_UNKNOWN' if returned!=requested else 'REQUESTED_IDS_OBSERVED',missing=sorted(requested-returned))

    def _rows(self,d,max_rows):
        rows=d.get('orders')
        if type(rows) is not list or len(rows)>max_rows: raise ValueError('SX_ORDER_INVALID_RESPONSE')
        out=[_project(self.binding,o) for o in rows]
        if len({o['id'].lower() for o in out})!=len(out): raise ValueError('SX_ORDER_DUPLICATE_ID')
        return out

    def list_active_page(self,filters,*,next_key=None):
        if type(filters) is not dict or set(filters)-{'marketHash','eventId','sortBy','sortAsc','perPage'} or {'marketHash','eventId'}<=set(filters):
            raise ValueError('SX_ORDER_INVALID_FILTER')
        params=dict(filters);params.setdefault('perPage',50)
        size=params['perPage']
        if type(size) is not int or not 1<=size<=100: raise ValueError('SX_ORDER_INVALID_FILTER')
        if 'marketHash' in params and not _match(params['marketHash'],_HEX): raise ValueError('SX_ORDER_INVALID_FILTER')
        if 'eventId' in params: _text(params['eventId'],64,2)
        if 'sortBy' in params and params['sortBy'] not in ('createdAt','event','totalBetSize'): raise ValueError('SX_ORDER_INVALID_FILTER')
        if 'sortAsc' in params and type(params['sortAsc']) is not bool: raise ValueError('SX_ORDER_INVALID_FILTER')
        if next_key is not None: params['nextKey']=_text(next_key,8192)
        query=[(k,str(v).lower() if type(v) is bool else str(v)) for k,v in sorted(params.items())]
        d=self._get('/orders-v3',query)
        if d is None: raise ValueError('SX_ORDER_UNAVAILABLE')
        orders=self._rows(d,size)
        if any(o['status']!='ACTIVE' or 'eventId' in filters and o['eventId']!=filters['eventId'] for o in orders): raise ValueError('SX_ORDER_LOOKUP_MISMATCH')
        # marketHash can refer to an outright group: do not infer equality or membership.
        nxt=d.get('nextKey')
        if nxt is not None: _text(nxt,8192)
        return self._result(orders,coverage='ACTIVE_ORDERS_PAGE_ONLY_NOT_HISTORY',next_key=nxt)


class ActiveOrderPager:
    """Owner/process-bound continuation tokens, no raw provider cursor in MCP."""
    def __init__(self,reader,*,clock=monotonic):
        if type(reader) is not TorontoOrdersRead or not callable(clock): raise ValueError('SX_ORDER_INVALID_PAGER')
        self.reader=reader;self.clock=clock;self.high=None;self.pages={}

    def _now(self):
        now=self.clock()
        if type(now) not in (int,float) or not isfinite(now) or self.high is not None and now<self.high:
            self.pages.clear();raise ValueError('SX_ORDER_CURSOR_UNAVAILABLE')
        self.high=now
        self.pages={k:v for k,v in self.pages.items() if now-v[0]<120}
        return now

    def _load(self,filters,key,ids,cursors,protect=None):
        r=self.reader.list_active_page(filters,next_key=key);newids={o['id'].lower() for o in r['orders']}
        nxt=r.pop('next_key_internal')
        if ids&newids or nxt is not None and nxt in cursors:
            return r|{'orders':[],'coverage':'PAGINATION_DRIFT_UNKNOWN','nextCursor':None,'complete_active_traversal':False,'atomic_snapshot':False,'freshness':'UNAVAILABLE'}
        token=None
        if nxt is not None:
            now=self._now()
            token=secrets.token_urlsafe(18)
            if token in self.pages: raise ValueError("SX_ORDER_CURSOR_UNAVAILABLE")
            if len(self.pages)>=128:
                self.pages.pop(next(k for k in self.pages if k!=protect))
            self.pages[token]=(now,dict(filters),nxt,ids|newids,cursors|{nxt},None)
        return r|{'nextCursor':token,'complete_active_traversal':nxt is None,'atomic_snapshot':False,'freshness':'WITHIN_READ_WINDOW'}

    def open(self,filters):
        self._now();return self._load(filters,None,set(),set())

    def resume(self,cursor):
        self._now()
        if not _match(cursor,_CURSOR) or cursor not in self.pages: raise ValueError('SX_ORDER_CURSOR_UNAVAILABLE')
        start,filters,key,ids,cursors,cached=self.pages[cursor]
        if cached is None:
            cached=self._load(filters,key,ids,cursors,protect=cursor)
            if cursor in self.pages: self.pages[cursor]=(start,filters,key,ids,cursors,deepcopy(cached))
            return cached
        # A retry returns the observed page; it is not fresh provider data.
        out=deepcopy(cached)
        if out['freshness']!='UNAVAILABLE': out['freshness']='HISTORICAL_PAGE_REPLAY'
        return out
