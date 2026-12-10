"""Offline synthetic position/order-intent preview qualification (no dispatch)."""
import itertools
import unittest

from simmer_master.execution.sim_preview import PreviewRejected, preview_fixture_order


def payload(action, side):
    return {"market_id":"fixture-market-01","action":action,"side":side,"venue":"sim",
            "dry_run":True,"idempotency_key":"fixture-local-01",
            "amount" if action=="buy" else "shares":"2.5000"}


class SimPreviewIsolationTests(unittest.TestCase):
    def preview(self, value, scope="fixture-owner-01"):
        return preview_fixture_order(value,fixture_scope=scope)

    def test_virtual_four_way_operation_matrix_is_non_effectful(self):
        identities=set()
        for action,side in itertools.product(("buy","sell"),("yes","no")):
            with self.subTest(action=action,side=side):
                value=payload(action,side)
                canonical=value | {"amount" if action=="buy" else "shares":"2.5"}
                original=self.preview(value)
                self.assertEqual(self.preview(canonical),original)
                self.assertEqual(original["provenance"],"fixture")
                self.assertEqual(original["status"],"preview")
                self.assertIsNone(original["data"]["receipt_ref"])
                [leg]=original["data"]["legs"]
                self.assertTrue(all(leg[key] is None for key in ("receipt_ref","filled_shares","fill_price")))
                identities.add(original["request_id"])
                for changed in (canonical | {"market_id":"fixture-market-02"},
                                canonical | {"idempotency_key":"fixture-local-02"}):
                    self.assertNotEqual(self.preview(changed)["request_id"],original["request_id"])
                self.assertNotEqual(self.preview(canonical,"fixture-owner-02")["request_id"],original["request_id"])
        self.assertEqual(len(identities),4)

    def test_adversarial_matrix_never_creates_receipts(self):
        for action,side in itertools.product(("buy","sell"),("yes","no")):
            v=payload(action,side)
            correct="amount" if action=="buy" else "shares"
            wrong="shares" if action=="buy" else "amount"
            for bad in ({"venue":"polymarket"},{"venue":"live"},{"venue":"SIM"},{"dry_run":False},
                        {"dry_run":1},{"market_id":"real-market"},{"agent_id":"must_not_echo"},
                        {"wallet":"must_not_echo"},{"proof":"must_not_echo"},{wrong:"2"},
                        {correct:"1e2"},{correct:True},{correct:"0"},{correct:1.0}):
                with self.subTest(action=action,side=side,bad=bad), self.assertRaises(PreviewRejected) as caught:
                    self.preview(v | bad)
                self.assertNotIn("must_not_echo",str(caught.exception))
            for absent in ("venue","dry_run",correct):
                with self.assertRaises(PreviewRejected):
                    self.preview({k: x for k,x in v.items() if k != absent})
