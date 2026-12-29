"""Standalone CLI verify-only, dummy wheel bytes; no install or venv."""
import hashlib, json, os, stat, subprocess, sys, tempfile, unittest
from pathlib import Path
CANDIDATE=Path(__file__).resolve().parents[1]/'ops'/'portable'/'install.py'
DUMMY=b'not a real wheel'
NAME='simmer_master-0.0-py3-none-any.whl'
def hash_bytes(x):return hashlib.sha256(x).hexdigest()
class Case(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='PRIVATE_FIXTURE_')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.bundle=self.root/'PRIVATE_FIXTURE_bundle'
        self.bundle.mkdir(mode=0o700)
        self.wheels=self.bundle/'wheels';self.wheels.mkdir(mode=0o700)
        self.wheel=self.wheels/NAME;self.wheel.write_bytes(DUMMY)
        self.m=self.bundle/'manifest.json'
        self.raw=json.dumps({'schema':1,'wheels':{NAME:hash_bytes(DUMMY)}}).encode()
        self.m.write_bytes(self.raw)
    def call(self,path,bundle=None,pin=None):
        target=self.bundle if bundle is None else bundle
        pin=hash_bytes(self.raw) if pin is None else pin
        return subprocess.run([sys.executable,'-I',str(path),str(target),pin],capture_output=True,timeout=10,text=True)
    def snapshots(self):
        ans=[]
        for p in sorted(self.root.rglob('*')):
            s=p.lstat()
            ans.append((str(p.relative_to(self.root)),s.st_mode,s.st_size,s.st_mtime_ns,hash_bytes(p.read_bytes()) if stat.S_ISREG(s.st_mode) else None))
        return ans
    def invalid(self,bundle=None,pin=None,reason=''):
        before=self.snapshots()
        new=self.call(CANDIDATE,bundle,pin)
        self.assertEqual((new.returncode,new.stdout,new.stderr),(2,'','WHEELHOUSE_VERIFICATION_FAILED'+reason+'\n'))
        self.assertEqual(before,self.snapshots())
    def replace(self,b):
        self.raw=b;self.m.write_bytes(b)
    def test_success_unchanged(self):
        before=self.snapshots()
        b=self.call(CANDIDATE)
        self.assertEqual((b.returncode,b.stderr),(0,''))
        self.assertEqual(json.loads(b.stdout),{'application_wheel':NAME,'verified_wheels':1,'installed':False})
        self.assertEqual(before,self.snapshots())
    def test_invalid_json(self):self.replace(b'bad PRIVATE_FIXTURE');self.invalid()
    def test_deep_json(self):self.replace(b'['*5000+b']'*5000);self.invalid()
    def test_invalid_utf8(self):self.replace(b'\xff');self.invalid()
    def test_bad_pin(self):self.invalid(pin='PRIVATE_FIXTURE')
    def test_wrong_pin(self):self.invalid(pin='0'*64,reason=': Manifest SHA-256 mismatch')
    def test_diagnostic_text_in_bad_manifest(self):
        self.replace(b'Manifest SHA-256 mismatch PRIVATE_FIXTURE')
        self.invalid()
    def test_missing_path(self):self.invalid(bundle=self.root/'missing')
    @unittest.skipIf(os.name=='nt', 'symlink loop requires OS-specific privileges')
    def test_self_loop_bundle(self):
        loop=self.root/'self-loop';loop.symlink_to(loop);self.invalid(bundle=loop)
    @unittest.skipIf(os.name=='nt', 'symlink loop requires OS-specific privileges')
    def test_cycle_bundle(self):
        first=self.root/'cycle-a';second=self.root/'cycle-b'
        first.symlink_to(second);second.symlink_to(first);self.invalid(bundle=first)
    @unittest.skipUnless(hasattr(os,'mkfifo'), 'FIFO unavailable')
    def test_manifest_fifo(self):self.m.unlink();os.mkfifo(self.m);self.invalid()
    @unittest.skipIf(os.name=='nt', 'symlink requires OS-specific privileges')
    def test_manifest_symlink(self):
        self.m.rename(self.root/'old');self.m.symlink_to(self.root/'old');self.invalid()
    def test_duplicate_key(self):self.replace(b'{"schema":1,"schema":1,"wheels":{}}');self.invalid()
    def test_oversize(self):self.replace(b' '*1048577);self.invalid()
    def test_missing_wheel(self):self.wheel.unlink();self.invalid()
    def test_tampered_wheel(self):self.wheel.write_bytes(b'changed');self.invalid()
    def test_extra_wheel(self):(self.wheels/'other.whl').write_bytes(b'extra');self.invalid()
    def test_missing_wheelhouse_directory(self):
        self.wheels.rename(self.root/'old-wheels')
        self.invalid(reason=': Invalid wheelhouse directory')
    @unittest.skipIf(os.name=='nt', 'symlink requires OS-specific privileges')
    def test_wheelhouse_symlink(self):
        target=self.root/'old-wheels';self.wheels.rename(target);self.wheels.symlink_to(target, target_is_directory=True)
        self.invalid(reason=': Invalid wheelhouse directory')
    def test_not_a_folder(self):
        point=self.root/'file';point.write_bytes(b'not a directory');self.invalid(bundle=point)
if __name__=='__main__':unittest.main(verbosity=2)
