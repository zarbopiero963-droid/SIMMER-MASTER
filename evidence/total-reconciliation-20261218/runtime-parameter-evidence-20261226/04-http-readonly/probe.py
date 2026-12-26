import json, hashlib, pathlib, sys, anyio
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
from simmer_master.mcp import request_context as rc, toronto_http as tor
results=[]
def check(name, cond):
    if not cond: raise AssertionError(name)
    results.append({'scenario':name,'result':'PASS'})
now=[10.0]; a=rc.RateBucket(2,30,clock=lambda:now[0]); b=rc.RateBucket(1,60,clock=lambda:now[0]);
check('clock_atomic_initial',rc.admit(a,b) is None and a.tokens==1 and b.tokens==0)
check('clock_atomic_denied_no_debit',rc.admit(a,b)==1 and a.tokens==1 and b.tokens==0)
now[0]=10.5;check('clock_fractional_wait',rc.admit(a,b)==1 and a.tokens==1.25 and b.tokens==0.5)
now[0]=9.0;check('clock_backward_no_refill',rc.admit(a,b)==1 and a.tokens==1.25 and b.tokens==0.5)
now[0]=11.0;check('clock_fractional_admit',rc.admit(a,b) is None and a.tokens==0.5 and b.tokens==0)
now[0]=12.0;check('clock_second_admit',rc.admit(a,b) is None and a.tokens==0 and b.tokens==0)
now[0]=100.0;check('clock_capacity_bound',rc.admit(a,b) is None and a.tokens==1 and b.tokens==0)
check('toronto_cap_default',tor.MAX_BODY==65536)
async def exercise(parts, expected_status, expected_verify, expected_reads):
    # Synthetic bearer-shaped marker is never a credential or authorized;
    # stub always denies, and there is no real OAuth/client/manager invocation.
    oauth=SimpleNamespace(resource='https://fixture.invalid/mcp',issuer='https://fixture.invalid',verify=AsyncMock(return_value=(401,False)))
    manager=SimpleNamespace(handle_request=AsyncMock(side_effect=AssertionError('unexpected downstream dispatch')))
    frames=[{'type':'http.request','body':part,'more_body':i<len(parts)-1} for i,part in enumerate(parts)]
    messages=[]; reads=0
    async def receive():
        nonlocal reads
        if reads>=len(frames):raise AssertionError('unexpected frame read')
        out=frames[reads];reads+=1;return out
    async def send(message):messages.append(message)
    scope={'type':'http','client':('127.0.0.1',12345),'scheme':'http','method':'POST','path':'/mcp','raw_path':b'/mcp','query_string':b'','headers':[(b'host',b'127.0.0.1:12345'),(b'authorization',b'Bearer synthetic-fixture-denied'),(b'content-type',b'application/json')]}
    with patch.object(tor,'StreamableHTTPSessionManager',return_value=manager) as create,patch.object(tor,'validate_routing',side_effect=AssertionError('unexpected parse')) as parsing:
        app=tor._protected_app(port=12345,oauth=oauth,path='/mcp',well_known='/fixture-metadata',required_scope='fixture-read-only',extra_scope='fixture-extra',basic=object(),extended=None)
        await app(scope,receive,send)
        start=[x for x in messages if x['type']=='http.response.start']
        check('toronto_status_'+str(sum(map(len,parts))),len(start)==1 and start[0]['status']==expected_status and (b'cache-control',b'no-store') in start[0]['headers'])
        check('toronto_guard_'+str(sum(map(len,parts))),reads==expected_reads and oauth.verify.await_count==expected_verify and manager.handle_request.await_count==0 and not parsing.called and create.call_args.kwargs['max_request_body_size']==tor.MAX_BODY)
async def main():
    n=tor.MAX_BODY
    await exercise([b'x'*(n//2),b'x'*(n//2-1)],401,1,2)
    await exercise([b'x'*(n//2),b'x'*(n//2)],401,1,2)
    await exercise([b'x'*(n//2),b'x'*(n//2+1)],413,0,2)
    await exercise([b'x'*n,b'x',b'unread'],413,0,2)
anyio.run(main)
mods=[rc,tor];print(json.dumps({'main_sha':'152e2705d928b1f439ebce29d09dcc35d19f573d','python':sys.version.split()[0],'sources':{pathlib.Path(m.__file__).name:hashlib.sha256(pathlib.Path(m.__file__).read_bytes()).hexdigest() for m in mods},'scenarios':results,'count':len(results),'network':'NOT_RUN','financial':'NOT_RUN','service':'NOT_RUN','h24':'NOT_RUN','auth':'SYNTHETIC_ALWAYS_DENY_STUB','generic_http_max_body':'NOT_RUN'},indent=2))
