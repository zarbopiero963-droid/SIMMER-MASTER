"""Offline neutral health-inbox backup tests; only exact source helpers loaded. No service/provider imports."""
import argparse,contextlib,io,ast,ctypes,hashlib,hmac,importlib.util,json,multiprocessing,os,re,secrets,stat,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
OPS=ROOT/"src/simmer_master/ops"

def import_src(path,name):
    spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module);return module

def extract(path,names,ns):
    tree=ast.parse(path.read_text());nodes=[x for x in tree.body if isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name in names]
    assert set(x.name for x in nodes)==set(names)
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),"exec"),ns)

health=import_src(OPS/'health_inbox.py','fixture_health_inbox')
policy={}
tree=ast.parse((ROOT/'src/simmer_master/financial_policy.py').read_text())
nodes=[n for n in tree.body if (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='FORBIDDEN_ENV' for t in n.targets)) or (isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in {'FinancialBoundaryError','require_sim_process'})]
exec(compile(ast.Module(body=nodes,type_ignores=[]),'financial_guard_fixture','exec'),policy)
setup_ns={'os':os,'stat':stat,'Path':Path,'sys':sys,**policy}
extract(OPS/'product_setup.py',{'SetupError','_directory','_financial_guard'},setup_ns)
setup=types.SimpleNamespace(**setup_ns,_SHA=re.compile(r'[a-f0-9]{64}\Z'))
ops={"os":os,"stat":stat,"Path":Path,"sys":sys,"ctypes":ctypes,"secrets":secrets,"hashlib":hashlib,"compare_digest":hmac.compare_digest,"setup":setup,"health_inbox":health,"_LIMIT":16384,"argparse":argparse,"json":json,"_PUBLICATIONS":("atomic-v1","marked-directory-v2"),"ATOMIC_PUBLICATION":"atomic-v1"}
extract(OPS/'product_ops.py',{"_PrivateParser","main","_guard","_status","_rename_noreplace","_inode","_private_entry","_verify_staged","_new_private_file","_health_paths","backup_health_inbox","restore_health_inbox"},ops)
backup=ops["backup_health_inbox"];restore=ops["restore_health_inbox"]
def seed(source):
    source.mkdir(mode=0o700);health.initialize(source)
    health.record(source,"SERVICE_UNAVAILABLE");health.resolve(source,1)
    health.record(source,"RESOURCE_BELOW_THRESHOLD")
    file=source/health._STATE
    raw=json.dumps(health.report(source),indent=2).encode()+b"\n"
    file.write_bytes(raw)
    return raw
def cap_failure(fn,*args):
    try: fn(*args)
    except (health.HealthInboxError,setup.SetupError,OSError) as exc: return str(exc)
    raise AssertionError("Unexpected success")

@unittest.skipUnless(sys.platform == "linux", "Linux private atomic publication")
class NeutralTransfer(unittest.TestCase):
    def setUp(self):
        environment=patch.dict(os.environ,{},clear=True);environment.start();self.addCleanup(environment.stop)
        self.temp=tempfile.TemporaryDirectory(prefix="neutral-c18-transfer-");self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.root.chmod(0o700)
        self.src=self.root/'source';self.bak=self.root/'archive';self.dst=self.root/'restored'
        self.raw=seed(self.src);self.pin=hashlib.sha256(self.raw).hexdigest()

    def test_roundtrip_exact_raw_and_history(self):
        out=backup(self.src,self.bak);self.assertEqual(out['sha256'],self.pin)
        self.assertEqual(set(x.name for x in self.bak.iterdir()),{health._BACKUP})
        self.assertEqual((self.bak/health._BACKUP).read_bytes(),self.raw)
        self.assertEqual(stat.S_IMODE(self.bak.stat().st_mode),0o700)
        self.assertEqual(stat.S_IMODE((self.bak/health._BACKUP).stat().st_mode),0o600)
        self.assertEqual(restore(self.bak,self.pin,self.dst)['history_consultation'],'FULL_SNAPSHOT_ONLY')
        self.assertEqual((self.dst/health._STATE).read_bytes(),self.raw)
        self.assertEqual(health.report(self.dst),health.report(self.src))
        self.assertEqual((self.src/health._STATE).read_bytes(),self.raw)
        with self.assertRaises(health.HealthInboxError):health.report(self.bak)
        self.assertEqual(health.record(self.dst,'DIAGNOSTIC_UNAVAILABLE')['incident_id'],3)
        self.assertEqual((self.src/health._STATE).read_bytes(),self.raw)

    def test_wrong_digest_and_layout(self):
        backup(self.src,self.bak)
        cap_failure(restore,self.bak,'0'*64,self.dst);self.assertFalse(self.dst.exists())
        cap_failure(restore,self.bak,'invalid',self.dst);self.assertFalse(self.dst.exists())
        (self.bak/'extra').write_text('dummy')
        cap_failure(restore,self.bak,self.pin,self.dst);self.assertFalse(self.dst.exists())

    def test_overlap_invalid_dest_never_overwrites(self):
        for dst in (self.src,self.src/'inside',self.root,Path('relative'),self.root/'..'/'outside'):
            cap_failure(backup,self.src,dst)
        self.bak.mkdir();existing=self.bak/'keep';existing.write_text('fixture')
        cap_failure(backup,self.src,self.bak);self.assertEqual(existing.read_text(),'fixture')
        self.assertEqual((self.src/health._STATE).read_bytes(),self.raw)

    def test_source_file_types_and_invalid_data(self):
        f=self.src/health._STATE
        for kind in ('symlink','fifo','hardlink','mode','schema2','badjson','duplicate','oversize'):
            with self.subTest(kind=kind):
                f.unlink()
                if kind=='symlink':
                    target=self.root/'symlink-target';target.write_bytes(self.raw);target.chmod(0o600);f.symlink_to(target)
                elif kind=='fifo':os.mkfifo(f,0o600)
                elif kind=='hardlink':
                    target=self.root/'hard-target';target.write_bytes(self.raw);target.chmod(0o600);os.link(target,f)
                else:
                    values={'mode':self.raw,'schema2':b'{"schema":2,"records":[]}',
                        'badjson':b'bad','duplicate':b'{"schema":1,"schema":1,"records":[]}', 'oversize':b' '*131073}
                    f.write_bytes(values[kind]);f.chmod(0o644 if kind=='mode' else 0o600)
                cap_failure(backup,self.src,self.bak);self.assertFalse(self.bak.exists())
        f.unlink();f.write_bytes(self.raw);f.chmod(0o600)
        self.assertEqual(backup(self.src,self.bak)['sha256'],self.pin)

    def test_backup_cannot_restore_on_symlink_or_existing_destination(self):
        backup(self.src,self.bak)
        f=self.bak/health._BACKUP;f.unlink();f.symlink_to(self.src/health._STATE)
        cap_failure(restore,self.bak,self.pin,self.dst);self.assertFalse(self.dst.exists())
        f.unlink();f.write_bytes(self.raw);f.chmod(0o600)
        target=self.root/'existing';target.mkdir();(target/'keep').write_text('fixture')
        self.dst.symlink_to(target,target_is_directory=True)
        cap_failure(restore,self.bak,self.pin,self.dst)
        self.assertEqual((target/'keep').read_text(),'fixture')
        self.dst.unlink();self.dst.mkdir()
        cap_failure(restore,self.bak,self.pin,self.dst);self.assertEqual(list(self.dst.iterdir()),[])

    def test_crash_before_rename_and_after_rename_no_overwrite(self):
        ctx=multiprocessing.get_context('fork')
        for before in (True,False):
            dest=self.root/f'archive-crash-{before}'
            original=ops['_rename_noreplace']
            def crash(parent,stage,target):
                if not before:original(parent,stage,target)
                os._exit(73)
            def child():
                ops['_rename_noreplace']=crash
                backup(self.src,dest)
            p=ctx.Process(target=child);p.start();p.join(5)
            if p.is_alive():p.kill();p.join();self.fail('owned child timeout')
            self.assertEqual(p.exitcode,73)
            self.assertEqual((self.src/health._STATE).read_bytes(),self.raw)
            if before:
                self.assertFalse(dest.exists())
                self.assertEqual(backup(self.src,dest)['sha256'],self.pin)
            else:
                self.assertEqual((dest/health._BACKUP).read_bytes(),self.raw)
                cap_failure(backup,self.src,dest)
                self.assertEqual((dest/health._BACKUP).read_bytes(),self.raw)

    def test_parent_fsync_error_after_publication_keeps_evidence(self):
        orig=os.fsync
        match_inode=(self.root.stat().st_dev,self.root.stat().st_ino)
        def fail(fd):
            info=os.fstat(fd)
            if (info.st_dev,info.st_ino)==match_inode and self.bak.exists():raise OSError(5,'dummy')
            return orig(fd)
        with patch.object(os,'fsync',side_effect=fail):
            cap_failure(backup,self.src,self.bak)
        self.assertEqual((self.bak/health._BACKUP).read_bytes(),self.raw)
        cap_failure(backup,self.src,self.bak)

@unittest.skipUnless(sys.platform == "linux", "Linux private atomic publication")
class CliTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='neutral-cli-');self.addCleanup(temp.cleanup);self.root=Path(temp.name);self.root.chmod(0o700)
        self.src=self.root/'source';self.bak=self.root/'backup';self.dst=self.root/'restore';self.raw=seed(self.src);self.pin=hashlib.sha256(self.raw).hexdigest()
    def call(self,args,env=None):
        out,err=io.StringIO(),io.StringIO()
        with patch.dict(os.environ,env or {},clear=True),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            code=ops['main'](args)
        return code,out.getvalue(),err.getvalue()
    def test_explicit_local_cli_roundtrip(self):
        code,out,err=self.call(['health-inbox-backup','--health-inbox-dir',str(self.src),'--destination',str(self.bak)])
        self.assertEqual(code,0);r=json.loads(out);self.assertEqual(r['sha256'],self.pin);self.assertFalse(r['service_started']);self.assertEqual(r['provider_calls'],0)
        self.assertNotIn(str(self.root),out);self.assertEqual(err,'')
        code,out,err=self.call(['health-inbox-restore','--backup-dir',str(self.bak),'--expected-sha256',self.pin,'--destination',str(self.dst)])
        self.assertEqual(code,0);self.assertEqual(json.loads(out)['history_consultation'],'FULL_SNAPSHOT_ONLY');self.assertEqual((self.dst/health._STATE).read_bytes(),self.raw)
    def test_real_guard_denies_dummy_reserved_flags(self):
        for flag in ('SIMMER_MASTER_ENABLE_LIVE','WALLET_PRIVATE_KEY'):
            with self.subTest(flag=flag):
                code,out,err=self.call(['health-inbox-backup','--health-inbox-dir',str(self.src),'--destination',str(self.bak)],{flag:'SYNTHETIC_DUMMY'})
                self.assertEqual(code,2);self.assertFalse(self.bak.exists());self.assertNotIn('SYNTHETIC_DUMMY',err);self.assertEqual(json.loads(err)['code'],'FINANCIAL_CONFIGURATION_DENIED')
    def test_wrong_digest_and_cli_missing_pin_block(self):
        self.assertEqual(self.call(['health-inbox-backup','--health-inbox-dir',str(self.src),'--destination',str(self.bak)])[0],0)
        for args in (['health-inbox-restore','--backup-dir',str(self.bak),'--expected-sha256','0'*64,'--destination',str(self.dst)],['health-inbox-restore','--backup-dir',str(self.bak),'--destination',str(self.dst)]):
            code,out,err=self.call(args);self.assertEqual(code,2);self.assertFalse(self.dst.exists());self.assertNotIn(str(self.root),err)

if __name__=='__main__':
    unittest.main(verbosity=2)
