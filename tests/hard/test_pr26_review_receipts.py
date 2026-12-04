from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"fast"))
from test_pr26_review_boundary import A,P,REF,INTENT
from simmer_master.mcp.review_gateway import ReviewGateway
from simmer_master.wallet.profiles import WalletProfileError


class DurableReview(unittest.TestCase):
    def test_one_receipt_under_32_concurrent_attempts(self):
        with tempfile.TemporaryDirectory() as d:
            g=ReviewGateway(d,P,clock=lambda:1000,create=True)
            review=g.preview(A,INTENT)

            def one(_):
                try:
                    return g.record_fixture_receipt(A,REF,review.digest)
                except WalletProfileError:
                    return None

            with ThreadPoolExecutor(max_workers=8) as pool:
                receipts=[r for r in pool.map(one,range(32)) if r is not None]
            self.assertEqual(len(receipts),1)
            self.assertEqual(g.read_fixture_receipt(A,REF),receipts[0])

    def test_forced_process_exit_before_ack_and_safe_readback(self):
        with tempfile.TemporaryDirectory() as d:
            g=ReviewGateway(d,P,clock=lambda:1000,create=True)
            digest=g.preview(A,INTENT).digest
            raw="import os,sys; from test_pr26_review_boundary import A,P,REF; from simmer_master.mcp.review_gateway import ReviewGateway; ReviewGateway(sys.argv[1],P,clock=lambda:1000).record_fixture_receipt(A,REF,sys.argv[2]); os._exit(25)"
            env=dict(os.environ)
            env["PYTHONPATH"]=os.pathsep.join([str(Path(__file__).resolve().parents[1]/"fast"),
                                              env.get("PYTHONPATH","")])
            child=subprocess.run([sys.executable,"-c",raw,d,digest],env=env,timeout=10)
            self.assertEqual(child.returncode,25)
            reopened=ReviewGateway(d,P,clock=lambda:1000)
            self.assertEqual(reopened.read_fixture_receipt(A,REF).intent_digest,digest)
            with self.assertRaises(WalletProfileError):
                reopened.record_fixture_receipt(A,REF,digest)

    def test_cross_profile_open_denied(self):
        with tempfile.TemporaryDirectory() as d:
            ReviewGateway(d,P,clock=lambda:1000,create=True)
            other=type(P)("tenant_"+"f"*32,P.ledger_ref,P.agents)
            with self.assertRaises(WalletProfileError):
                ReviewGateway(d,other,clock=lambda:1000)
