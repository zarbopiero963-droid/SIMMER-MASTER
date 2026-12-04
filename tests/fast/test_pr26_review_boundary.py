import tempfile
import unittest

from simmer_master.financial_policy import deny_path, deny_tool
from simmer_master.mcp.review_gateway import ReviewGateway
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError

A = "agent_" + "a"*32
B = "agent_" + "b"*32
P = ManagedSIMProfile("tenant_"+"1"*32, "ledger_"+"2"*32, frozenset({A,B}))
REF = "req_" + "3"*32
INTENT = dict(request_ref=REF,action="TRADE_PARAMETERS",mode="fixture",expires_utc_seconds=1200)


class ReviewBoundary(unittest.TestCase):
    def test_denials_stay_in_place_and_inert_receipt(self):
        for tool in ("sm_confirmed_write_preview", "sm_confirmed_write_receipt"):
            self.assertTrue(deny_tool(tool))
        self.assertTrue(deny_path("/api/sdk/wallet/broadcast-tx"))
        with tempfile.TemporaryDirectory() as d:
            gateway = ReviewGateway(d,P,clock=lambda:1000,create=True)
            plan=gateway.preview(A,INTENT)
            self.assertFalse(plan.executable)
            with self.assertRaises(WalletProfileError):
                gateway.record_fixture_receipt(B,REF,plan.digest)
            with self.assertRaises(WalletProfileError):
                gateway.record_fixture_receipt(A,REF,"0"*64)
            receipt=gateway.record_fixture_receipt(A,REF,plan.digest)
            self.assertFalse(receipt.executed)
            self.assertIsNone(gateway.read_fixture_receipt(B,REF))
            self.assertEqual(gateway.read_fixture_receipt(A,REF),receipt)

    def test_reject_arbitrary_financial_payload_and_deadline(self):
        with tempfile.TemporaryDirectory() as d:
            g=ReviewGateway(d,P,clock=lambda:1000,create=True)
            for value in (INTENT|{"mode":"LIVE"},INTENT|{"mode":"SIM"},INTENT|{"raw_tx":"inert"},
                          INTENT|{"action":"BROADCAST"},INTENT|{"expires_utc_seconds":1000},
                          INTENT|{"expires_utc_seconds":1301},INTENT|{"expires_utc_seconds":True}):
                with self.subTest(value=value), self.assertRaises(WalletProfileError):
                    g.preview(A,value)

    def test_replay_expiry_and_rollback_denied(self):
        clock=[1000]
        with tempfile.TemporaryDirectory() as d:
            g=ReviewGateway(d,P,clock=lambda:clock[0],create=True)
            review=g.preview(A,INTENT)
            with self.assertRaises(WalletProfileError):
                g.preview(A,INTENT)
            clock[0]=999
            with self.assertRaises(WalletProfileError):
                g.record_fixture_receipt(A,REF,review.digest)
            clock[0]=1200
            with self.assertRaises(WalletProfileError):
                g.record_fixture_receipt(A,REF,review.digest)
            self.assertIsNone(g.read_fixture_receipt(A,REF))
