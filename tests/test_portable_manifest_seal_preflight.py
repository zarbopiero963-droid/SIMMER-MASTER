"""Synthetic wheel declarations only; never installs or reads actual packages."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PORTABLE = Path(__file__).resolve().parents[1]/"ops"/"portable"
APP = "simmer_master-0.0-py3-none-any.whl"
DUMMY = b"synthetic-not-an-installable-wheel"

class TestSealPreflight(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.wheels = self.root/"wheels"
        self.wheels.mkdir()
        self.manifest = self.root/"manifest.json"

    def wheel(self, name):
        (self.wheels/name).write_bytes(DUMMY)

    def call(self, script, *args):
        return subprocess.run([sys.executable,str(PORTABLE/script),*map(str,args)],
                              capture_output=True,text=True,timeout=15)

    def reject_without_publication(self):
        before = {p.name:p.read_bytes() for p in self.wheels.iterdir() if p.is_file()}
        run = self.call("seal.py",self.root)
        self.assertNotEqual(run.returncode,0)
        self.assertEqual(run.stdout,"")
        self.assertFalse(self.manifest.exists())
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.wheels.iterdir() if p.is_file()})

    def test_missing_app_no_manifest(self):
        self.wheel("dependency-0.0-py3-none-any.whl")
        self.reject_without_publication()

    def test_multiple_app_no_manifest(self):
        self.wheel(APP)
        self.wheel("simmer_master-0.1-py3-none-any.whl")
        self.reject_without_publication()

    @unittest.skipIf(os.name=="nt","case-insensitive filesystems may alias names")
    def test_case_collision_no_manifest(self):
        self.wheel(APP)
        self.wheel("Dependency-0.0-py3-none-any.whl")
        self.wheel("dependency-0.0-py3-none-any.whl")
        if len(list(self.wheels.iterdir())) != 3:
            self.skipTest("case-insensitive filesystem")
        self.reject_without_publication()

    def test_too_many_wheels_no_manifest(self):
        self.wheel(APP)
        for i in range(512):
            self.wheel(f"dep{i:04d}-0.0-py3-none-any.whl")
        self.reject_without_publication()

    def test_empty_no_manifest(self):
        self.reject_without_publication()

    def test_regular_valid_bytes_and_verifier(self):
        self.wheel(APP)
        dep="dependency-0.0-py3-none-any.whl"
        self.wheel(dep)
        expected=(json.dumps({"schema":1,"wheels":{
            name:hashlib.sha256(DUMMY).hexdigest() for name in (APP,dep)}},
            sort_keys=True,separators=(",",":"))+"\n").encode()
        pin=hashlib.sha256(expected).hexdigest()
        sealed=self.call("seal.py",self.root)
        self.assertEqual((sealed.returncode,sealed.stdout.strip(),sealed.stderr),(0,pin,""))
        self.assertEqual(self.manifest.read_bytes(),expected)
        verified=self.call("install.py",self.root,pin)
        self.assertEqual(verified.returncode,0,verified.stderr)
        self.assertEqual(json.loads(verified.stdout),{"application_wheel":APP,"verified_wheels":2,"installed":False})

    def test_existing_manifest_preserved(self):
        self.wheel(APP)
        self.manifest.write_bytes(b"existing private receipt")
        run=self.call("seal.py",self.root)
        self.assertNotEqual(run.returncode,0)
        self.assertEqual(run.stdout,"")
        self.assertEqual(self.manifest.read_bytes(),b"existing private receipt")

if __name__=="__main__":
    unittest.main()
