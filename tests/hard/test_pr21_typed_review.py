import copy
import dataclasses
import json
from pathlib import Path
import subprocess
import sys
import unittest

from simmer_master.wallet.profiles import WalletProfileError
from simmer_master.wallet.typed_review import DOMAIN_FIELDS, DOMAINS, review_envelope, reconcile_review_receipts


def ref(kind, n):
    return f"{kind}_{n:032x}"


CONFIG = {"tenant_ref": ref("tenant", 1), "expected_owner": ref("agent", 1),
          "expected_request": ref("req", 1), "now": 111}


def fixture(operation="order"):
    if operation == "order":
        intent = {"side": "yes", "price": "0.5000", "tick": "0.01", "quantity": 10}
    else:
        intent = [dict(kind="allowance", asset="fictional-collateral", delegate="fictional-exchange",
                       units=100, native_value=0),
                  dict(kind="operator", asset="fictional-positions", delegate="fictional-exchange",
                       units=1, native_value=0)]
    return dict(domain=dict(zip(DOMAIN_FIELDS, DOMAINS[operation])), operation=operation,
                owner_ref=CONFIG["expected_owner"], request_ref=CONFIG["expected_request"],
                issued_at=100, deadline=200, intent=intent)


class PR21TypedReview(unittest.TestCase):
    def test_every_wrong_fixture_domain_and_chain_is_rejected(self):
        for operation in ("order", "approval"):
            good = fixture(operation)
            for name, variant in (
                    ("name", "unexpected"), ("version", "2"), ("chain_id", 137),
                    ("chain_id", str(good["domain"]["chain_id"])), ("verifier", "unknown")):
                bad = copy.deepcopy(good)
                bad["domain"][name] = variant
                with self.subTest(operation=operation, field=name), self.assertRaises(WalletProfileError):
                    review_envelope(bad, **CONFIG)
            with self.assertRaises(WalletProfileError):
                review_envelope(dict(good, operation="message"), **CONFIG)
            self.assertFalse(review_envelope(good, **CONFIG).executable)

    def test_scope_and_time_bound_to_review(self):
        good = fixture()
        result = review_envelope(good, **CONFIG)
        self.assertNotEqual(review_envelope(good, **dict(CONFIG, tenant_ref=ref("tenant", 2))).digest,
                            result.digest)
        for bad in (dict(good, owner_ref=ref("agent", 2)), dict(good, request_ref=ref("req", 2)),
                    dict(good, issued_at=112), dict(good, deadline=111), dict(good, deadline=401)):
            with self.assertRaises(WalletProfileError):
                review_envelope(bad, **CONFIG)
        self.assertEqual(set(dataclasses.asdict(result)),
                         {"operation", "digest", "deadline", "effect_count", "executable", "provenance"})

    def test_decimal_grid_and_receipt_completeness(self):
        good = fixture()
        digest = review_envelope(good, **CONFIG).digest
        equivalent = dict(good, intent=dict(good["intent"], price="0.5"))
        self.assertEqual(review_envelope(equivalent, **CONFIG).digest, digest)
        for price in ("0.503", "0e1", "0.000", 0.5):
            with self.assertRaises(WalletProfileError):
                review_envelope(dict(good, intent=dict(good["intent"], price=price)), **CONFIG)
        approved = review_envelope(fixture("approval"), **CONFIG)
        receipts = [dict(review_digest=approved.digest, index=i, status="observed_fixture") for i in (0, 1)]
        self.assertEqual(reconcile_review_receipts(approved, list(reversed(receipts))), 2)
        for rows in ([receipts[0]], [receipts[0], receipts[0]],
                     [receipts[0], dict(receipts[1], review_digest="0"*64)],
                     [receipts[0], dict(receipts[1], index=True)]):
            with self.assertRaises(WalletProfileError):
                reconcile_review_receipts(approved, rows)

    def test_fresh_process_recomputes_same_review_without_signing(self):
        root = str(Path(__file__).resolve().parents[2] / "src")
        command = """import json,sys
sys.path.insert(0,sys.argv[1])
from simmer_master.wallet.typed_review import review_envelope
document, config = json.load(sys.stdin)
print(review_envelope(document, **config).digest)
"""
        local = fixture("approval")
        expected = review_envelope(local, **CONFIG).digest
        for calls in (local["intent"], list(reversed(local["intent"]))):
            ran = subprocess.run([sys.executable, "-c", command, root],
                                 input=json.dumps([dict(local, intent=calls), CONFIG]),
                                 text=True, capture_output=True, check=True, timeout=10)
            self.assertEqual(ran.stdout.strip(), expected)
