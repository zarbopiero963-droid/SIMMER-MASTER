import json, hashlib, pathlib, os, sys
from types import SimpleNamespace
from unittest.mock import patch
from simmer_master.ops import product_ops as ops, product_setup as setup
results=[]
def check(name, cond):
    if not cond: raise AssertionError(name)
    results.append({'scenario':name,'result':'PASS'})
def fails(name, fn, code):
    try: fn()
    except setup.SetupError as e: check(name,str(e)==code)
    else: raise AssertionError(name+': no refusal')
for value, expected in [(None,None),(1,1048576),(1048576,1099511627776)]:
    check('threshold_'+str(value),ops._threshold(value)==expected)
for value in [0,-1,1048577,True,1.0,'1']:
    fails('invalid_threshold_'+repr(value),lambda v=value:ops._threshold(v),'RESOURCE_THRESHOLD_INVALID')
for value,limit,code in [(None,None,'NOT_CONFIGURED'),(None,1,'NOT_VERIFIABLE'),(-1,1,'NOT_VERIFIABLE'),(0,1,'BELOW_THRESHOLD'),(1,1,'ABOVE_OR_EQUAL_THRESHOLD'),(2,1,'ABOVE_OR_EQUAL_THRESHOLD')]:
    check('assessment_'+repr((value,limit)),ops._assessment(value,limit)==code)
# No file, receipt, real host or credential read; mocks model the local interface.
config=SimpleNamespace(profile='SYNTHETIC_OFFLINE')
res={'ram_available_bytes':1048576,'disk_free_bytes':1048575}
for artifact,expected in [('MATCHED_LOCAL_INSTALL_RECEIPT','fixture-release'),('NOT_VERIFIED',None)]:
    with patch.object(ops,'_setup_config', return_value=config) as cfg, patch.object(setup,'_artifact',return_value=artifact) as art, patch.object(setup,'_resources',return_value=res) as resource:
        report=ops.diagnose('fixture-config','fixture-release',min_ram_mib=1,min_disk_mib=1)
        check('diagnose_'+artifact,report['thresholds']=={'ram_available':'ABOVE_OR_EQUAL_THRESHOLD','disk_free':'BELOW_THRESHOLD'} and report['thresholds_mib']=={'ram':1,'disk':1} and report['credentials']=='NOT_INSPECTED' and report['h24']=='NOT_RUN' and report['provider_calls']==0 and report['service_started'] is False)
        check('diagnose_route_'+artifact,resource.call_args.args==(expected,))
for args in [{'min_ram_mib':True},{'min_disk_mib':1048577}]:
    with patch.object(ops,'_setup_config') as cfg:
        fails('diagnose_invalid_'+next(iter(args)),lambda:ops.diagnose('fixture-config',**args),'RESOURCE_THRESHOLD_INVALID')
        check('diagnose_no_config_'+next(iter(args)),not cfg.called)
policy=dict(duration_seconds=120,interval_seconds=60,max_gap_seconds=90,min_ram_mib=1,min_disk_mib=1)
limit=ops._OBSERVATION_MAX_SAMPLES
check('observation_limit_exact',limit==10000)
a=ops._ObservationTranscriptValidator(**policy); a.count=limit-1
fails('incremental_at_limit_other_validation',lambda:a.sample({}),'OBSERVATION_TRANSCRIPT_INTEGER')
a.count=limit
fails('incremental_over_limit',lambda:a.sample({}),'OBSERVATION_TRANSCRIPT_SIZE')
with patch.object(setup,'_json',side_effect=AssertionError('unexpected parse')) as parse:
    fails('bulk_over_limit',lambda:ops._verify_observation_bytes(b'{}\n'*(limit+2),**policy),'OBSERVATION_TRANSCRIPT_SIZE')
    check('bulk_over_limit_before_parse',not parse.called)
fails('bulk_exact_line_cap_other_validation',lambda:ops._verify_observation_bytes(b'{}\n'*(limit+1),**policy),'OBSERVATION_TRANSCRIPT_INTEGER')
print(json.dumps({'main_sha':'638d38d848edd65325bdeb9588492ddfd86c9bb3','source_file':str(pathlib.Path(ops.__file__).resolve().name),'ops_sha256':hashlib.sha256(pathlib.Path(ops.__file__).read_bytes()).hexdigest(),'setup_sha256':hashlib.sha256(pathlib.Path(setup.__file__).read_bytes()).hexdigest(),'python':sys.version.split()[0],'scenarios':results,'count':len(results),'network':'NOT_RUN','financial':'NOT_RUN','service':'NOT_RUN','h24':'NOT_RUN'},indent=2))
