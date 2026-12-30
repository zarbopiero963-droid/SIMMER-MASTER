"""Private service-health backup verification: synthetic, read-only fixtures."""
import argparse
import ast
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock
from simmer_master.ops import health_inbox as inbox

OPS = Path(__file__).resolve().parents[1] / "src/simmer_master/ops/product_ops.py"

@unittest.skipUnless(os.name == "posix" and hasattr(os, "O_NOFOLLOW")
                     and hasattr(os, "O_DIRECTORY") and hasattr(os, "geteuid"),
                     "health inbox is POSIX-only")
class TestVerifyBackup(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        os.chmod(self.directory, 0o700)
        self.backup = self.directory / "health-inbox-backup.json"
        self.raw = b'{"schema":1,"records":[{"incident_id":1,"kind":"SERVICE_UNAVAILABLE","acknowledged":false,"resolved":false}]}'
        self.backup.write_bytes(self.raw)
        os.chmod(self.backup, 0o600)
        self.pin = hashlib.sha256(self.raw).hexdigest()

    def snapshot(self):
        values = []
        for f in sorted(self.directory.iterdir()):
            st=f.lstat()
            values.append((f.name,st.st_ino,st.st_mode,st.st_mtime_ns,st.st_ctime_ns,
                           f.read_bytes() if f.is_file() and not f.is_symlink() else None))
        return values

    def test_valid_read_only(self):
        before = self.snapshot()
        with mock.patch.object(inbox, "_confirm_durable", side_effect=AssertionError("not a durability check")), mock.patch.object(inbox, "_persist", side_effect=AssertionError("not a write")):
            self.assertEqual(inbox.verify_backup(self.directory, self.pin),
                             {"schema":1,"sha256":self.pin,"retained":1,"verified":True})
        self.assertEqual(before, self.snapshot())

    def denied(self, expected, code):
        before = self.snapshot()
        with self.assertRaisesRegex(inbox.HealthInboxError, "^"+code+"$"):
            inbox.verify_backup(self.directory, expected)
        self.assertEqual(before,self.snapshot())

    def test_invalid_pin(self):
        for v in (None, True, 141, "f"*63, "PRIVATE_FIXTURE", "A"*64):
            self.denied(v,"HEALTH_INBOX_BACKUP_PIN")

    def test_mismatch(self):
        self.denied("0"*64,"HEALTH_INBOX_BACKUP_PIN")

    def test_extra_file(self):
        (self.directory/"extra").write_text("PRIVATE_FIXTURE")
        self.denied(self.pin,"HEALTH_INBOX_BACKUP_LAYOUT")

    def test_missing_file(self):
        self.backup.unlink()
        self.denied(self.pin,"HEALTH_INBOX_BACKUP_LAYOUT")

    def test_wrong_schema(self):
        raw=b'{"schema":2,"records":[]}'
        self.backup.write_bytes(raw)
        self.denied(hashlib.sha256(raw).hexdigest(),"HEALTH_INBOX_INVALID")

    def test_duplicate_json(self):
        raw=b'{"schema":1,"records":[],"records":[]}'
        self.backup.write_bytes(raw)
        self.denied(hashlib.sha256(raw).hexdigest(),"HEALTH_INBOX_INVALID")

    def test_bad_permissions(self):
        os.chmod(self.backup,0o644)
        self.denied(self.pin,"HEALTH_INBOX_FILE")

    def test_symlink(self):
        self.backup.unlink()
        self.backup.symlink_to(self.directory/"missing")
        self.denied(self.pin,"HEALTH_INBOX_IO")

    def test_hardlink(self):
        with tempfile.TemporaryDirectory() as external:
            os.link(self.backup,Path(external)/"other")
            self.denied(self.pin,"HEALTH_INBOX_FILE")

    def test_cli_selected_dispatch(self):
        class SetupError(RuntimeError): pass
        tree=ast.parse(OPS.read_text())
        selected=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef))
                  and n.name in {"_PrivateParser","_status","_health_inbox_action","main"}]
        self.assertEqual(len(selected),4)
        env={"__doc__":"offline fixture","argparse":argparse,"json":json,"sys":sys,
             "setup":types.SimpleNamespace(SetupError=SetupError),"health_inbox":inbox,
             "_PUBLICATIONS":("atomic-v1","marked-directory-v2"),"ATOMIC_PUBLICATION":"atomic-v1"}
        exec(compile(ast.Module(body=selected,type_ignores=[]),str(OPS),"exec"),env)
        for pin,code in [(self.pin,0),("PRIVATE_FIXTURE",2)]:
            out,err=io.StringIO(),io.StringIO()
            args=["health-inbox-verify-backup","--backup-dir",str(self.directory),
                  "--expected-sha256",pin]
            before=self.snapshot()
            with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                self.assertEqual(env["main"](args),code)
            self.assertEqual(before,self.snapshot())
            if code==0:
                data=json.loads(out.getvalue())
                self.assertEqual(data["mode"],"PRIVATE_HEALTH_INBOX_BACKUP_VERIFY")
                self.assertEqual(data["sha256"],self.pin)
                self.assertEqual(data["provider_calls"],0)
                self.assertEqual(err.getvalue(),"")
            else:
                self.assertEqual(json.loads(err.getvalue())["code"],"HEALTH_INBOX_BACKUP_PIN")
                self.assertNotIn("PRIVATE_FIXTURE",err.getvalue())
                self.assertEqual(out.getvalue(),"")

if __name__=="__main__":
    unittest.main()
