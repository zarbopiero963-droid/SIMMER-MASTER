"""Closed synthetic D1 reference catalog using the existing official-shaped readers.

A developer/operator-provided fixture is not provider availability, liquidity,
execution rights or a fresh provider response. No network transport is present.
"""

from simmer_master.mcp import sdk_compat
import json
from pathlib import Path
import stat

from ..mcp.registry import unique_pairs
from .sx_v3_read import ORIGIN,TORONTO
from .sx_mcp import CATALOG,CONTEXT,build_isolated_registry

_PATHS={'/sports','/leagues/active','/fixture/active','/markets/active'}


def _pairs(seq):
    if type(seq) not in (list,tuple) or len(seq)>1000:
        raise ValueError('Invalid synthetic D1 query')
    result=[]
    for p in seq:
        if type(p) not in (list,tuple) or len(p)!=2 or any(type(v) is not str or len(v)>8192 for v in p):
            raise ValueError('Invalid synthetic D1 query pair')
        result.append(tuple(p))
    return tuple(result)


class D1FixtureReference:
    def __init__(self,raw):
        if type(raw) is not bytes or not 1<=len(raw)<=1024*1024:
            raise ValueError('Expected bounded synthetic D1 fixture')
        body=json.loads(raw,object_pairs_hook=unique_pairs)
        if type(body) is not dict or set(body)!={'source','reference_environment','responses'} or body['source']!='synthetic' or body['reference_environment']!='TORONTO':
            raise ValueError('Expected explicit synthetic Toronto reference')
        rows=body['responses']
        if type(rows) is not list or not 1<=len(rows)<=1000:
            raise ValueError('Invalid fixture response list')
        self._responses={}
        for row in rows:
            if type(row) is not dict or set(row)!={'path','query','status','data'} or type(row['path']) is not str or row['path'] not in _PATHS or type(row['status']) is not int or row['status'] not in (200,400,403,404,429,503):
                raise ValueError('Invalid D1 fixture response')
            key=ORIGIN+row['path'],_pairs(row['query'])
            if key in self._responses:
                raise ValueError('Duplicate D1 fixture response')
            data=json.dumps({'status':'success','data':row['data']},allow_nan=False,separators=(',',':')).encode()
            self._responses[key]=(row['status'],data)
        self._registry=build_isolated_registry(profile=TORONTO,public_transport=self._read,discovery=True,read_source='ISOLATED_BACKEND')

    @classmethod
    def from_file(cls,path):
        p=Path(path);s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_mode&0o077 or not 1<=s.st_size<=1024*1024:
            raise ValueError('Private bounded regular reference file required')
        with p.open('rb') as f: return cls(f.read(1024*1024+1))

    def _read(self,url,pairs):
        # Exactly matching closed fixture request only, no fallback or network.
        return self._responses.get((url,_pairs(pairs)),(503,b''))

    def schemas(self):
        return {t.name:sdk_compat.tool_input_schema(t) for t in self._registry.tools() if t.name in (CONTEXT,CATALOG)}

    def read(self,kind,request):
        name={'context':CONTEXT,'markets':CATALOG}.get(kind)
        if name is None or not self._registry.accepts(name,'inputSchema',request):
            raise ValueError('Invalid synthetic D1 request')
        value=self._registry.dispatch[name](**request)
        if not self._registry.accepts(name,'outputSchema',value):
            raise ValueError('Invalid synthetic D1 result')
        # Wrap explicit provenance; D1 internal age is fixture read timing,
        # never proof of freshness of a live provider.
        return {'source':'D1_SYNTHETIC_REFERENCE','reference_environment':'TORONTO',
                'provider_availability':'NOT_PROBED','live_freshness':'NOT_VERIFIED',
                'executable':False,'catalog':value}
