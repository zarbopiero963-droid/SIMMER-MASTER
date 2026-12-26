import json, hashlib, pathlib, os, sys, tempfile, unittest, io
from unittest.mock import patch
from simmer_master.ops import product_ops as ops, product_setup as setup, cgroup_observation as cg, readonly_recovery as recovery
from test_readonly_recovery import evidence, sample, NS
results=[]
def check(name, cond):
    if not cond: raise AssertionError(name)
    results.append({'scenario':name,'result':'PASS'})
def fails(name, fn, code):
    try:fn()
    except setup.SetupError as e:check(name,str(e)==code)
    else: raise AssertionError(name+': no refusal')
# Targeted original regressions for existing parameter ordinals, not full suite.
names=[
 'test_product_ops.PrivateOpsTests.test_pin_mismatch_bad_schema_and_noncanonical',
 'test_log_footprint.LogFootprintTests.test_entry_limit',
 'test_log_footprint.LogFootprintTests.test_metadata_only_and_cli',
 'test_cgroup_observation.CgroupDiagnosticsTests.test_parse_metrics_reject',
 'test_cgroup_observation.CgroupDiagnosticsTests.test_metric_fd_pin_symlink_and_bound',
 'test_readonly_recovery.RecoveryAssessmentTest.test_invalid_clock_or_values',
 'test_readonly_recovery.RecoveryAssessmentTest.test_gap_and_window_not_false_early',
 'test_readonly_recovery.RecoveryAssessmentTest.test_freshness_boundary_and_cooldown',
 'test_readonly_recovery.RecoveryAssessmentTest.test_pure_assessment_no_io_or_process',
]
for name in names:
    suite=unittest.defaultTestLoader.loadTestsFromName(name)
    out=io.StringIO(); result=unittest.TextTestRunner(stream=out,verbosity=2).run(suite)
    if not result.wasSuccessful(): raise AssertionError(out.getvalue())
    check('existing:'+name,result.testsRun==1 and not result.skipped)
# Actual fixed limits using isolated synthetic data, not real configs/logs/host state.
base=len(ops._json_bytes({'x':''})); limit=ops._LIMIT
check('backup_limit_fixed',limit==16384)
check('backup_limit_exact',len(ops._json_bytes({'x':'a'*(limit-base)}))==limit)
fails('backup_limit_above',lambda:ops._json_bytes({'x':'a'*(limit-base+1)}),'BACKUP_SIZE')
with tempfile.TemporaryDirectory(prefix='neutral-log-fixture-') as d:
    p=pathlib.Path(d); limit=ops._LOG_ENTRY_LIMIT
    check('log_entry_limit_fixed',limit==4096)
    for i in range(limit):
        fd=os.open(p/f'fixture-{i:04d}',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
    with patch.object(setup,'_file',side_effect=AssertionError('unexpected content read')) as content:
        report=ops.inspect_log_footprint(p,max_bytes=1)
        check('log_entry_limit_exact',report['file_count']==limit and report['logical_bytes']==0 and report['log_contents_read'] is False and report['service_started'] is False)
        fd=os.open(p/'fixture-over',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
        fails('log_entry_limit_above',lambda:ops.inspect_log_footprint(p,max_bytes=1),'LOG_ENTRY_LIMIT_OR_DUPLICATE')
        check('log_no_content',not content.called)
check('cgroup_read_limit_fixed',cg._MAX_VALUE==16384)
# Recovery sample cap exact/over, evidence-only; no process, network or file operations.
limit=recovery._MAX_SAMPLES; check('recovery_sample_limit_fixed',limit==4096)
e=evidence(); e['samples']=[sample(10+i) for i in range(limit)]; e['now_ns']=(10+limit)*NS
report=recovery.assess_recovery(e)
check('recovery_sample_limit_exact',report['assessment']=='RECOVERY_WINDOW_SATISFIED' and report['launch_authorized'] is False and report['automatic_restart'] is False and report['h24']=='NOT_RUN')
e['samples'].append(sample(10+limit)); e['now_ns']+=NS
fails('recovery_sample_limit_above',lambda:recovery.assess_recovery(e),'RECOVERY_SAMPLES_INVALID')
check('timeunit_ns_fixed',recovery._NS==10**9)
mods=[ops,setup,cg,recovery]
print(json.dumps({'main_sha':'638d38d848edd65325bdeb9588492ddfd86c9bb3','python':sys.version.split()[0],'sources':{pathlib.Path(m.__file__).name:hashlib.sha256(pathlib.Path(m.__file__).read_bytes()).hexdigest() for m in mods},'scenarios':results,'count':len(results),'network':'NOT_RUN','financial':'NOT_RUN','service':'NOT_RUN','h24':'NOT_RUN'},indent=2))
