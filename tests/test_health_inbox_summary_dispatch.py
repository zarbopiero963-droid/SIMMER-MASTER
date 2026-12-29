"""Offline selected-function harness; never imports or executes product_setup."""
import argparse, ast, contextlib, io, json, os, sys, tempfile, types, unittest
from pathlib import Path
from simmer_master.ops import health_inbox as candidate
OPS=Path(__file__).resolve().parents[1]/'src'/'simmer_master'/'ops'/'product_ops.py'

class SetupError(RuntimeError): pass
def load_file(path, health):
    tree=ast.parse(Path(path).read_text())
    chosen={'_PrivateParser','_status','_health_inbox_action','main'}
    selected=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in chosen]
    assert len(selected)==4
    env={'__doc__':'neutral service-health fixture','argparse':argparse,'json':json,'sys':sys,'setup':types.SimpleNamespace(SetupError=SetupError),'health_inbox':health,'_PUBLICATIONS':('atomic-v1','marked-directory-v2'),'ATOMIC_PUBLICATION':'atomic-v1'}
    module=ast.Module(body=selected,type_ignores=[]);exec(compile(module,path,'exec'),env)
    return env['main']

@unittest.skipUnless(os.name=='posix' and hasattr(os,'O_NOFOLLOW') and hasattr(os,'O_DIRECTORY') and hasattr(os,'geteuid'), 'health inbox is POSIX-only')
class CLI(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.d=Path(self.temp.name);os.chmod(self.d,0o700)
        self.p=self.d/'health-inbox.json'
        candidate.initialize(self.d)
        self.new=load_file(str(OPS),candidate)
    def call(self,main,*args):
        o,e=io.StringIO(),io.StringIO()
        with contextlib.redirect_stdout(o),contextlib.redirect_stderr(e):
            rc=main(list(args))
        return rc,json.loads(o.getvalue()) if o.getvalue() else None,json.loads(e.getvalue()) if e.getvalue() else None
    def arg(self): return ('--health-inbox-dir',str(self.d))
    def test_summary(self):
        candidate.record(self.d,'SERVICE_UNAVAILABLE')
        before=self.p.read_bytes();rc,out,err=self.call(self.new,'health-inbox-summary',*self.arg())
        self.assertEqual((rc,err),(0,None));self.assertEqual(out['result'],candidate.summary(self.d));self.assertEqual(out['action'],'health-inbox-summary')
        self.assertEqual((out['network'],out['provider_calls'],out['service_started'],out['external_delivery'],out['h24']),('NOT_RUN',0,False,'NOT_RUN','NOT_RUN'))
        self.assertEqual(self.p.read_bytes(),before)
    def test_original_report(self):
        candidate.record(self.d,'OBSERVATION_GAP')
        rc,out,err=self.call(self.new,'health-inbox-report',*self.arg())
        self.assertEqual((rc,err),(0,None))
        self.assertEqual(out['result'],candidate.report(self.d))
    def test_query_combines_exact_filters(self):
        candidate.record(self.d,'SERVICE_UNAVAILABLE')
        candidate.record(self.d,'OBSERVATION_GAP')
        candidate.acknowledge(self.d,2)
        before=self.p.read_bytes()
        rc,out,err=self.call(self.new,'health-inbox-query',*self.arg(),
                             '--kind','SERVICE_UNAVAILABLE','--state','open',
                             '--ack','unacknowledged','--incident-id','1')
        self.assertEqual((rc,err),(0,None))
        self.assertEqual(out['result'],candidate.query(self.d,incident_id=1,
            kind='SERVICE_UNAVAILABLE',resolved=False,acknowledged=False))
        self.assertEqual(out['result']['matched'],1)
        self.assertEqual(self.p.read_bytes(),before)
    def test_query_redacts_bad_filters(self):
        for args,code in [(('--kind','PRIVATE_FIXTURE'),'HEALTH_INBOX_KIND'),
                          (('--state','PRIVATE_FIXTURE'),'ARGUMENTS_INVALID'),
                          (('--ack','PRIVATE_FIXTURE'),'ARGUMENTS_INVALID'),
                          (('--incident-id','0'),'HEALTH_INBOX_ID')]:
            rc,out,e=self.call(self.new,'health-inbox-query',*self.arg(),*args)
            self.assertEqual((rc,out,e['code']),(2,None,code))
            self.assertNotIn('PRIVATE_FIXTURE',json.dumps(e))
    def test_missing_path(self):
        rc,out,e=self.call(self.new,'health-inbox-summary')
        self.assertEqual((rc,out,e['code']),(2,None,'ARGUMENTS_INVALID'))
    def test_forbidden_id_or_extra(self):
        for extra in [('--incident-id','1'),('--unknown','PRIVATE_FIXTURE')]:
            rc,out,e=self.call(self.new,'health-inbox-summary',*self.arg(),*extra)
            self.assertEqual((rc,out,e['code']),(2,None,'ARGUMENTS_INVALID'));self.assertNotIn('PRIVATE_FIXTURE',json.dumps(e))
    def test_missing_state(self):
        self.p.unlink();rc,out,e=self.call(self.new,'health-inbox-summary',*self.arg())
        self.assertEqual((rc,out,e['code']),(2,None,'HEALTH_INBOX_NOT_INITIALIZED'));self.assertFalse(self.p.exists())
    def test_invalid_state(self):
        self.p.write_text('broken PRIVATE_FIXTURE')
        rc,out,e=self.call(self.new,'health-inbox-summary',*self.arg())
        self.assertEqual((rc,out,e['code']),(2,None,'HEALTH_INBOX_INVALID'));self.assertNotIn('PRIVATE_FIXTURE',json.dumps(e))
    def test_permission_denied(self):
        os.chmod(self.p,0o644);rc,out,e=self.call(self.new,'health-inbox-summary',*self.arg())
        self.assertEqual((rc,out,e['code']),(2,None,'HEALTH_INBOX_FILE'))

if __name__=='__main__':unittest.main(verbosity=2)
