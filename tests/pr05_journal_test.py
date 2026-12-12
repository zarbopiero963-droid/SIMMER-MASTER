"""Use isolated filesystem fixtures and force real process exits; never invoke providers."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from qa.pr05_fixture.journal import CHECKPOINTS, Denied, Journal

ROOT = Path(__file__).resolve().parents[1]
KEY = "fixture-r-1"
INTENT = dict(tenant="fixture-t",account="fixture-a",target="fixture-market",
              action="buy",side="yes",currency="SIM",quantity="12.3400")
IDENT = (INTENT["tenant"],INTENT["account"],KEY)


class JournalTests(unittest.TestCase):
    def make_directory(self):
        td=tempfile.TemporaryDirectory(prefix="simmer-pr05-fixture-")
        self.addCleanup(td.cleanup)
        return Path(td.name)

    def journal(self):
        j=Journal(self.make_directory())
        self.addCleanup(j.close)
        return j

    def cli(self, p, *arguments):
        return subprocess.run([sys.executable,"-m","qa.pr05_fixture.journal",str(p),*arguments],
                              capture_output=True, text=True, cwd=ROOT, timeout=10,
                              env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"})

    def test_three_process_exit_checkpoints_and_repeat_read(self):
        for i,state in enumerate(("INTENT_ONLY_OFFLINE","RECONCILE_READ_ONLY_NO_RETRY",
                                  "RETURN_STORED_FIXTURE_RECEIPT")):
            with self.subTest(state=state):
                p=self.make_directory()
                abruptly=self.cli(p,"crash","--at",CHECKPOINTS[i])
                self.assertEqual(abruptly.returncode,83,abruptly.stderr)
                first=self.cli(p,"inspect")
                self.assertEqual(first.returncode,0,first.stderr)
                got=json.loads(first.stdout)
                self.assertEqual(got["status"],state)
                self.assertEqual(got["history"],list(CHECKPOINTS[:i+1]))
                self.assertEqual(got["receipt"],"fixture-receipt-1" if i==2 else None)
                self.assertEqual(got["dispatch"],"NOT_AVAILABLE")
                self.assertEqual(self.cli(p,"inspect").stdout,first.stdout)
                self.assertEqual(self.cli(p,"crash","--at",CHECKPOINTS[i]).returncode,2)

    def test_same_intent_canonical_digest_no_new_history(self):
        j=self.journal()
        a=j.prepare(KEY,INTENT)
        b=j.prepare(KEY,dict(INTENT,quantity="12.34"))
        self.assertEqual(a,b)
        self.assertRegex(a["digest"],r"^sha256:[0-9a-f]{64}$")
        with self.assertRaises(Denied):
            j.prepare(KEY,dict(INTENT,quantity="12.35"))
        self.assertEqual(j.inspect(*IDENT),a)

    def test_evidence_no_skip_or_conflict_and_no_cross_tenant(self):
        j=self.journal(); j.prepare(KEY,INTENT)
        with self.assertRaises(Denied):
            j.advance_fixture_checkpoint(*IDENT,step=2,evidence="fixture-invalid")
        j.advance_fixture_checkpoint(*IDENT,step=1,evidence="fixture-one")
        a=j.advance_fixture_checkpoint(*IDENT,step=2,evidence="fixture-two")
        b=j.advance_fixture_checkpoint(*IDENT,step=2,evidence="fixture-two")
        self.assertEqual(a,b)
        with self.assertRaises(Denied):
            j.advance_fixture_checkpoint(*IDENT,step=2,evidence="fixture-inconsistent")
        self.assertEqual(j.inspect("fixture-another","fixture-a",KEY)["status"],"NOT_FOUND")

    def test_invalid_non_synthetic_and_precision_do_not_record(self):
        j=self.journal()
        for change in ({"currency":"USD"},{"account":"ordinary-account"},{"quantity":"1e-3"},
                       {"quantity":1},{"quantity":"0.0000"},{"quantity":"0.0000001"},
                       {"command":"not an accepted field"}):
            with self.subTest(change=change),self.assertRaises(Denied):
                j.prepare(KEY,dict(INTENT,**change))
        self.assertEqual(j.inspect(*IDENT)["status"],"NOT_FOUND")

    def test_nonfixture_path_fails_closed(self):
        self.assertEqual(self.cli(ROOT,"inspect").returncode,2)
        p=self.make_directory()
        (p/"journal.sqlite3").symlink_to(ROOT/"README.md")
        self.assertEqual(self.cli(p,"inspect").returncode,2)


if __name__=="__main__":
    unittest.main()
