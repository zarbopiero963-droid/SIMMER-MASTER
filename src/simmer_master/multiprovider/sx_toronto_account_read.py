"""Private Toronto account observations with fixed identity, GETs and projections.

No executions, credential enrolment, signing, wallet instructions or account changes.
Do not infer ledger settlement or position ownership where the provider omits fields.
"""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import re
import json
import secrets
import threading
from time import monotonic
from urllib.parse import unquote_plus

from .ledger import Account
from .sx_production_projection import NAMES, without_breaks
from .sx_safe import SXSafeRead, TORONTO_CHAIN_ID, WALLET_READ, WalletReadBinding
from .sx_toronto_runtime import ReadConfig, _curl_get, _reject_secret_echo, _transport
from .sx_toronto_orders_read import TorontoOrdersRead, OrdersReadBinding, ORDERS_READ, _HEX, _CLIENT
from .sx_v3_contract import ROUTES
from .sx_v3_read import ORIGIN, ReadError, SXV3Read, TORONTO, MAX_RESPONSE_BYTES, _finite, _unique

ACCOUNT_OPS = ('getUserBalanceV3','getUserFeesV3','getTradesV3','getFillsV3','getPositionsV3','getLedgerV3')
POINT_OPS = ('getTradeV3ById','getUserPrivacyV3')
_TRADE_ID = r'[A-Za-z0-9_-]{1,256}'
_PAGES = {'getTradesV3':'trades','getFillsV3':'fills','getPositionsV3':'positions','getLedgerV3':'entries'}
_SCOPE = frozenset({'ACCOUNT_READ'})
_ADDRESS = re.compile(r'0x[0-9a-fA-F]{40}\Z')
_NUM = re.compile(r'-?[0-9]+(?:\.[0-9]+)?\Z')
_ID = re.compile(r'[A-Za-z0-9_.:-]{1,256}\Z')
_EMBEDDED_ADDRESS = re.compile(r'0x[0-9a-f]{40}(?![0-9a-f])',re.IGNORECASE)
_CURSOR = re.compile(r'[A-Za-z0-9_-]{24}\Z')

_AMOUNTS = ('availableAmount','pendingAvailableAmount','escrowedAmount','pendingEscrowAmount')
_FEES = ('refundFee','makerPayoutFee','takerPayoutFee','makerParlayPayoutFee','takerParlayPayoutFee')
_SETTLEMENT = ('outcome','settleReturnAmount','settleFeeAmount','settleCeRefundAmount','settleDate')
_TRADE = ('tradeId','marketHash','isBettingOutcomeOne','isMaker','isParlay','totalStake','totalReturn',
          'netTotalReturn','weightedAverageOdds','ceRefundAmount','ceRefundFeeAmount','usedBetCredits',
          'fillCount','ownOrderIds','status','betTime','gameTime','createdAt','updatedAt','settlement')
_FILL = ('id','matchId','orderId','tradeId','marketHash','quarterlineMarketHash','isParlay','fillAmount',
         'fillOdds','returnAmount','netReturnAmount','isBettingOutcomeOne','isMaker','status',
         'ceRefundAmount','ceRefundFeeAmount','usedBetCredits','clientOrderId','createdAt','updatedAt','settlement')
_POSITION = ('marketHash','market','totalStake','maxWin','netMaxWin','maxLoss','isOutcomeOneMaxWin',
             'odds','pnl','tradeCount','betTime','updatedAt')
_MARKET = ('marketHash','status','outcomeOneName','outcomeTwoName','outcomeVoidName','teamOneName',
           'teamTwoName','type','gameTime','line','sportXeventId','liveEnabled','sportLabel','sportId',
           'leagueId','leagueLabel','mainLine','isQuarterLineMarket','hasVolume','group1','group2','chainVersion')
_LEDGER = ('eventType','eventStatus',*_AMOUNTS,'tradeId','orderId','marketHash','depositType','withdrawalType','createdAt')
_FIELDS = {'getTradesV3':_TRADE,'getFillsV3':_FILL,'getPositionsV3':_POSITION,'getLedgerV3':_LEDGER}
_DECIMALS = frozenset((*_AMOUNTS,*_FEES,'totalStake','totalReturn','netTotalReturn','weightedAverageOdds',
                       'ceRefundAmount','ceRefundFeeAmount','fillAmount','fillOdds','returnAmount','netReturnAmount',
                       'maxWin','netMaxWin','maxLoss','pnl','settleReturnAmount','settleFeeAmount','settleCeRefundAmount'))
_BOOLEANS = frozenset({'isBettingOutcomeOne','isMaker','isParlay','usedBetCredits','isOutcomeOneMaxWin',
                        'liveEnabled','mainLine','isQuarterLineMarket','hasVolume'})
_INTEGERS = frozenset({'fillCount','tradeCount','outcome','type'})
_IDS = frozenset({'tradeId','orderId','id','matchId','clientOrderId','sportXeventId'})
_HASHES = frozenset({'marketHash','quarterlineMarketHash'})



def _address(v):
    return type(v) is str and _ADDRESS.fullmatch(v) is not None


def _fingerprint(address):
    if not _address(address): raise ReadError('INVALID_RESPONSE')
    return sha256(address.lower().encode('ascii')).hexdigest()


def _value(value):
    # No unrestricted nested provider objects, binary or credential fields.
    if value is None or type(value) is bool: return value
    if type(value) is int and abs(value)<=2**53: return value
    if type(value) is Decimal and value.is_finite() and len(str(value))<=256: return str(value)
    # A lone surrogate cannot leave as UTF-8: refuse it before a page is cached.
    if type(value) is str and len(value)<=512 and not any(ord(c)<32 or ord(c)==127 or 0xd800<=ord(c)<=0xdfff for c in value) and not _EMBEDDED_ADDRESS.search(value):
        return value
    raise ReadError('INVALID_RESPONSE')


def _project_fields(row, fields):
    if type(row) is not dict: raise ReadError('INVALID_RESPONSE')
    out = {}
    for key in fields:
        if key not in row: continue
        v=row[key]
        if key=='settlement':
            out[key]=None if v is None else _project_fields(v,_SETTLEMENT)
        elif key=='market':
            out[key]=_project_fields(v,_MARKET)
        elif key=='odds':
            out[key]=_project_fields(v,('outcomeOne','outcomeTwo'))
        elif key=='ownOrderIds':
            if type(v) is not list or len(v)>1000 or any(type(x) is not str or not re.fullmatch(_HEX,x) for x in v):
                raise ReadError('INVALID_RESPONSE')
            out[key]=list(v)
        else:
            if key in _DECIMALS and v is not None and (type(v) is not str or len(v)>256 or not _NUM.fullmatch(v)):
                raise ReadError('INVALID_RESPONSE')
            if key in _BOOLEANS and type(v) is not bool: raise ReadError('INVALID_RESPONSE')
            if key in _INTEGERS and (type(v) is not int or abs(v)>2**53): raise ReadError('INVALID_RESPONSE')
            if key in _IDS and (type(v) is not str or not _ID.fullmatch(v)): raise ReadError('INVALID_RESPONSE')
            if key in _HASHES and not (key=='quarterlineMarketHash' and v is None) and (type(v) is not str or not re.fullmatch(_HEX,v)):
                raise ReadError('INVALID_RESPONSE')
            checked=_value(without_breaks(v) if key in NAMES else v)
            out[key]=v if key in NAMES and type(v) is str else checked
    return out


class AccountRead:
    """Single trusted, pinned proxy per process; no request-selected identity."""
    def __init__(self, config, *, request=_curl_get):
        if type(config) is not ReadConfig or not _address(config.proxy_address) or not callable(request):
            raise ValueError('TOR_ACCOUNT_EXPLICIT_PROXY_REQUIRED')
        self.account=Account(TORONTO,config.proxy_address.lower(),config.proxy_address.lower(),'USDC')
        self.source='TORONTO_HTTPS_GET' if request is _curl_get else 'ISOLATED_FIXTURE'
        self._gate=[threading.Lock(),0.0,0.0]
        self._lock=threading.RLock()
        self._cursors={}
        self._high=None

        def guarded(url,key):
            if config.key in unquote_plus(url): raise ReadError('TORONTO_QUERY_DENIED')
            result=request(url,key)
            if result[0]==200: _reject_secret_echo(result[1],config.key)
            return result
        self._guarded=guarded
        self._key=config.key
        self._public=_transport(frozenset({'/metadata/obv3'}),self._gate,guarded)
        self._proxy=_transport(frozenset({'/user/proxy'}),self._gate,guarded,config.key)
        paths=frozenset(ROUTES[op][0] for op in ACCOUNT_OPS)
        self._scoped=_transport(paths,self._gate,guarded,config.key)
        self._read=SXV3Read(TORONTO,public_transport=self._public,scoped_transport=self._scoped,
                            account=self.account.account,scopes=_SCOPE)

        def order_get(url,pairs):
            path=url.removeprefix(ORIGIN)
            if not url.startswith(ORIGIN) or (path not in ('/orders-v3','/orders-v3/batch')
                and not re.fullmatch('/orders-v3/'+_HEX,path) and not re.fullmatch('/orders-v3/client/'+_CLIENT,path)):
                raise ReadError('TORONTO_ROUTE_DENIED')
            with self._lock:
                self._verify()
                return _transport(frozenset({path}),self._gate,guarded,config.key)(url,pairs)
        self.orders=TorontoOrdersRead(OrdersReadBinding(self.account,TORONTO_CHAIN_ID,frozenset({ORDERS_READ})),
                                     order_get,source=self.source)

    def _verify(self):
        meta=SXV3Read(TORONTO,public_transport=self._public).read('getMetadataObv3')['data']
        domain=meta.get('domain')
        if (type(meta.get('chainId')) is not int or meta['chainId']!=TORONTO_CHAIN_ID or
            type(domain) is not dict or type(domain.get('chainId')) is not int or domain['chainId']!=TORONTO_CHAIN_ID):
            raise ReadError('TORONTO_CHAIN_MISMATCH')
        binding=WalletReadBinding(TORONTO,self.account,TORONTO_CHAIN_ID,frozenset({WALLET_READ}),
                                  proxy_address=self.account.account)
        proxy=SXSafeRead(binding,lambda method,url,pairs:self._proxy(url,pairs)).read(
            'getUserProxy',profile=TORONTO,account=self.account,chain_id=TORONTO_CHAIN_ID)['data']
        if not _address(proxy.get('obv3ProxyWalletAddress')) or proxy['obv3ProxyWalletAddress'].lower()!=self.account.account:
            raise ReadError('TORONTO_OWNER_MISMATCH')
        return meta.get('activeAsset')

    def _wallet(self,row):
        if not _address(row.get('wallet')) or row['wallet'].lower()!=self.account.account:
            raise ReadError('TORONTO_OWNER_MISMATCH')

    def _asset(self,row,active):
        token=row.get('tokenAddress')
        escrow=row.get('escrowAddress')
        if token is not None and not _address(token) or escrow is not None and not _address(escrow): raise ReadError('INVALID_RESPONSE')
        fingerprint=None if token is None else _fingerprint(token)
        known=(_address(token) and type(active) is dict and _address(active.get('baseToken')) and active['baseToken'].lower()==token.lower()
               and _address(active.get('escrowAddress')) and _address(escrow)
               and escrow.lower()==active['escrowAddress'].lower()
               and type(active.get('symbol')) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,16}',active['symbol'])
               and type(active.get('decimals')) is int and 0<=active['decimals']<=36)
        return {'assetFingerprint':fingerprint,'escrowFingerprint':None if escrow is None else _fingerprint(escrow),
                'assetSymbol':active['symbol'] if known else None,'assetDecimals':active['decimals'] if known else None,
                'assetIdentity':'MATCHED_TORONTO_METADATA' if known else 'UNVERIFIED',
                'amountUnit':'PROVIDER_ORIGINAL'}

    def _projection(self,op,data,active):
        if op=='getUserFeesV3':
            return _project_fields(data,_FEES)
        if op=='getUserBalanceV3':
            rows=data.get('balances')
            if type(rows) is not list: raise ReadError('INVALID_RESPONSE')
            out=[]
            for row in rows:
                self._wallet(row)
                out.append(_project_fields(row,_AMOUNTS)|self._asset(row,active))
            return {'balances':out}
        rows=data.get(_PAGES[op])
        if type(rows) is not list or len(rows)>100: raise ReadError('INVALID_RESPONSE')
        out=[]
        for row in rows:
            if type(row) is not dict: raise ReadError('INVALID_RESPONSE')
            if op in ('getTradesV3','getFillsV3'): self._wallet(row)
            if op=='getPositionsV3':
                market=row.get('market')
                if type(market) is not dict or not isinstance(row.get('marketHash'),str) or not re.fullmatch(_HEX,row['marketHash']) or ('marketHash' in market and (type(market['marketHash']) is not str or market['marketHash'].lower()!=row['marketHash'].lower())):
                    raise ReadError('INVALID_RESPONSE')
            projected=_project_fields(row,_FIELDS[op])
            if op=='getLedgerV3': projected.update(self._asset(row,active))
            out.append(projected)
        return {_PAGES[op]:out}

    def _now(self):
        now=monotonic()
        if self._high is not None and now<self._high:
            self._cursors.clear()
            raise ReadError('TOR_ACCOUNT_CURSOR_UNAVAILABLE')
        self._high=now
        self._cursors={k:v for k,v in self._cursors.items() if now-v[0]<120}
        return now

    def _page(self,op,filters,key,seen,protect=None):
        active=self._verify()
        params=dict(filters)
        if key is not None: params['nextKey']=key
        raw=self._read.read(op,account=self.account.account,**params)['data']
        value=self._projection(op,raw,active)
        if op in _PAGES and len(value[_PAGES[op]])>filters.get('perPage',50): raise ReadError('INVALID_RESPONSE')
        token=None
        nxt=raw.get('nextKey') if op in _PAGES else None
        if nxt is not None:
            # Unusable in a later query: refuse the page, not every resume of it.
            if type(nxt) is str and any(ord(c)<32 or ord(c)==127 or 0xd800<=ord(c)<=0xdfff for c in nxt):
                raise ReadError('INVALID_RESPONSE')
            if type(nxt) is not str or not 1<=len(nxt)<=8192 or nxt in seen:
                raise ReadError('TOR_ACCOUNT_CURSOR_DRIFT')
            token=secrets.token_urlsafe(18)
            if token in self._cursors: raise ReadError('TOR_ACCOUNT_CURSOR_UNAVAILABLE')
            now=self._now()
            if len(self._cursors)>=128:
                self._cursors.pop(next(k for k in self._cursors if k!=protect))
            self._cursors[token]=(now,op,dict(filters),nxt,seen|{nxt},None)
        return {'source':self.source,'reference_environment':'TORONTO','scope':'OWNER_ACCOUNT_READ',
                'operation':op,'data':value,'nextCursor':token,
                'coverage':'NON_ATOMIC_PROVIDER_PAGE' if op in _PAGES else 'SCOPED_OBSERVATION',
                'freshness':'OBSERVED_NOW','settlement':'NOT_INFERRED','executable':False}

    def point(self,op,**params):
        """Two documented scoped GETs outside the historical generic ROUTES."""
        if op=='getTradeV3ById':
            trade_id=params.get('trade_id')
            if set(params)!={'trade_id'} or type(trade_id) is not str or not re.fullmatch(_TRADE_ID,trade_id):
                raise ReadError('INVALID_QUERY')
            path='/trades-v3/'+trade_id
        elif op=='getUserPrivacyV3' and not params:
            path='/user/privacy-v3'
        else:
            raise ReadError('INVALID_QUERY')
        with self._lock:
            self._verify()
            status,body=_transport(frozenset({path}),self._gate,self._guarded,self._key)(ORIGIN+path,())
            if type(status) is not int: raise ReadError('INVALID_RESPONSE')
            if status==404 and op=='getTradeV3ById':
                data={'trade':None};coverage='NOT_RETURNED_UNKNOWN'
            else:
                if status!=200:
                    raise ReadError({401:'PROVIDER_UNAUTHENTICATED',403:'PROVIDER_DENIED',404:'PROVIDER_NOT_FOUND',
                                     429:'PROVIDER_RATE_LIMIT',503:'PROVIDER_UNAVAILABLE'}.get(status,'PROVIDER_HTTP_ERROR'))
                if type(body) is not bytes or len(body)>MAX_RESPONSE_BYTES: raise ReadError('INVALID_RESPONSE')
                try:
                    value=json.loads(body,parse_float=Decimal,parse_constant=_finite,object_pairs_hook=_unique)
                except (ValueError,RecursionError,ArithmeticError): raise ReadError('INVALID_RESPONSE') from None
                if type(value) is not dict or value.get('status')!='success' or type(value.get('data')) is not dict:
                    raise ReadError('INVALID_RESPONSE')
                raw=value['data'];coverage='SCOPED_OBSERVATION'
                if op=='getTradeV3ById':
                    row=raw.get('trade')
                    if type(row) is not dict or row.get('tradeId')!=trade_id: raise ReadError('INVALID_RESPONSE')
                    self._wallet(row);data={'trade':_project_fields(row,_TRADE)}
                else:
                    if type(raw.get('isPrivate')) is not bool: raise ReadError('INVALID_RESPONSE')
                    data={'isPrivate':raw['isPrivate']}
            return {'source':self.source,'reference_environment':'TORONTO','scope':'OWNER_ACCOUNT_READ',
                    'operation':op,'data':data,'nextCursor':None,'coverage':coverage,
                    'freshness':'OBSERVED_NOW','settlement':'NOT_INFERRED','executable':False}

    def read(self,op,filters=None,cursor=None):
        with self._lock:
            self._now()
            if op not in ACCOUNT_OPS: raise ReadError('OPERATION_NOT_AVAILABLE')
            if cursor is None:
                if type(filters) is not dict or 'nextKey' in filters: raise ReadError('INVALID_QUERY')
                # Validate before provider preflight, including semantic filters.
                from .sx_v3_read import _query,_semantic_query
                _query(op,filters,ROUTES[op][2]); _semantic_query(op,filters)
                return self._page(op,filters,None,set())
            if filters is not None or not isinstance(cursor,str) or not _CURSOR.fullmatch(cursor) or cursor not in self._cursors:
                raise ReadError('TOR_ACCOUNT_CURSOR_UNAVAILABLE')
            ts,prior,filters,key,seen,cached=self._cursors[cursor]
            if prior!=op: raise ReadError('TOR_ACCOUNT_CURSOR_UNAVAILABLE')
            if cached is not None: return deepcopy(cached)|{'freshness':'HISTORICAL_PAGE_REPLAY'}
            result=self._page(op,filters,key,seen,protect=cursor)
            if cursor in self._cursors: self._cursors[cursor]=(ts,op,filters,key,seen,deepcopy(result))
            return result
