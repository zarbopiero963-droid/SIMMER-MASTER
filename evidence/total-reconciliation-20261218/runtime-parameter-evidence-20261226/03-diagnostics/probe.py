import importlib.util, pathlib, hashlib, json, os, sys, itertools, contextlib
from types import SimpleNamespace
from unittest.mock import patch
from simmer_master.ops import readonly_listener as listener, remote_bootstrap as rb
root=pathlib.Path(sys.argv[1]); source=root/'ops/hosting/review_plan.py'; spec=importlib.util.spec_from_file_location('neutral_hosting_plan',source); plan=importlib.util.module_from_spec(spec); spec.loader.exec_module(plan)
results=[]
def check(name, cond):
    if not cond: raise AssertionError(name)
    results.append({'scenario':name,'result':'PASS'})
def fails(name, fn, types):
    try:fn()
    except types:check(name,True)
    else: raise AssertionError(name+': no refusal')
raw=plan.PROFILE_FILE.read_bytes(); variant=b'\n'+raw+b'\n'; commit='a'*40; pin='b'*64
with patch.object(plan,'PROFILE_FILE') as f:
    f.read_bytes.side_effect=AssertionError('unexpected fallback')
    a=plan.review('linux-vps',commit,pin,raw=raw);b=plan.review('linux-vps',commit,pin,raw=variant)
    check('hosting_raw_pin_exact',a['profiles_sha256']==hashlib.sha256(raw).hexdigest())
    check('hosting_raw_whitespace_pin',b['profiles_sha256']==hashlib.sha256(variant).hexdigest() and a['profiles_sha256']!=b['profiles_sha256'] and {k:v for k,v in a.items() if k!='profiles_sha256'}=={k:v for k,v in b.items() if k!='profiles_sha256'})
    check('hosting_raw_non_deployable',not a['deployable'] and not a['live_enabled'] and not a['public_ingress'] and not a['cost_approved'] and a['provider_calls']==0 and a['running_services']==0)
    for value,label in [(b'','empty'),(b'{','malformed'),(b'{"schema":1,"schema":1,"profiles":{}}','duplicate'),(raw.decode(),'not_bytes')]:
        fails('hosting_raw_'+label,lambda v=value:plan.review('linux-vps',commit,pin,raw=v),(ValueError,TypeError))
    check('hosting_raw_no_fallback',not f.read_bytes.called)
check('listener_fds_default',listener._MAX_FDS==4096)
for count in (4095,4096,4097):
    items=[SimpleNamespace(name=str(i)) for i in range(count)]
    with patch.object(listener.os,'open',return_value=9) as op,patch.object(listener.os,'close') as close,patch.object(listener.os,'scandir',return_value=contextlib.nullcontext(iter(items))),patch.object(listener.os,'readlink',side_effect=lambda name,dir_fd: 'socket:[12]' if name=='0' else 'fixture-only-nonsocket') as rd:
        if count<=4096:check('listener_fds_'+str(count),listener._owned_sockets(8)=={12})
        else:fails('listener_fds_over',lambda:listener._owned_sockets(8),ValueError)
        check('listener_fds_calls_'+str(count),rd.call_count==min(count,4096) and close.call_args.args==(9,) and op.call_count==1)
check('listener_rows_default',listener._MAX_ROWS==8192)
header='sl local_address rem_address st tx_queue rx_queue tr uid timeout inode\n'
row=f' 0: {listener._IPV4_LOOPBACK}:4321 00000000:0000 0A 0 0 0 1000 0 12\n'
unrelated=' 0: 00000000:0000 00000000:0000 01 0 0 0 1000 0 999\n'
for count in (8191,8192,8193):
    rawtable=(header+row+unrelated*(count-1)).encode()
    if count<=8192:check('listener_rows_'+str(count),listener._matching_listener(rawtable,{12},0x4321)==12)
    else:fails('listener_rows_over',lambda:listener._matching_listener(rawtable,{12},0x4321),ValueError)
check('counter_bucket_default',rb._MAX_BUCKETS==512)
def never_called(*a,**k):raise AssertionError('unexpected app invocation')
observer=rb.BootstrapCounters(never_called)
# Only fixed existing public diagnostic enum labels, not request payloads or identity.
keys=list(itertools.islice(itertools.product(sorted(rb._METHODS),sorted(set(rb._ROUTES.values())),sorted(rb._PROTOCOL_VERSIONS.values()),sorted(rb._MCP_METHODS.values()),(False,True),(False,True)),513))
for k in keys[:511]:observer._record(k,'START')
check('counter_511_entries',len(observer.snapshot())==511 and observer._overflow==0)
observer._record(keys[511],'START'); before=dict(observer._counts);check('counter_512_entries',len(observer.snapshot())==512 and observer._overflow==0)
observer._record(keys[512],'START');check('counter_513_overflow',len(observer._counts)==512 and dict(observer._counts)==before and observer._overflow==1 and len(observer.snapshot())==513)
observer._record(keys[0],'START');check('counter_existing_updated',len(observer._counts)==512 and observer._counts[(*keys[0],'START')]==2 and observer._overflow==1)
check('counter_snapshot_detached',observer.snapshot()[-1]['phase']=='OVERFLOW' and observer.snapshot()[-1]['count']==1)
paths=[source,plan.PROFILE_FILE,pathlib.Path(listener.__file__),pathlib.Path(rb.__file__)]
print(json.dumps({'main_sha':'152e2705d928b1f439ebce29d09dcc35d19f573d','python':sys.version.split()[0],'sources':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},'scenarios':results,'count':len(results),'network':'NOT_RUN','financial':'NOT_RUN','service':'NOT_RUN','h24':'NOT_RUN'},indent=2))
